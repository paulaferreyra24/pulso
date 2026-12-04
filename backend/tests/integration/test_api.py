"""The HTTP API, end to end against PostgreSQL, including authentication and isolation."""

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from pulso.api.app import create_app
from pulso.application.use_cases import run_due_checks
from pulso.domain.check import Probe, ProbeError
from pulso.domain.throttle import LOGIN_PER_EMAIL
from pulso.infrastructure.repository import SqlMonitorRepository
from tests.fakes import FakeClock, FakeHasher, FakeProber

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
SITE = {"name": "Portfolio", "url": "https://paula.dev"}
PASSWORD = "correct horse battery"

Client = httpx.AsyncClient
SignUp = Callable[[str, str], Awaitable[Client]]


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(NOW)


@pytest.fixture
async def anon(engine: AsyncEngine, clock: FakeClock) -> AsyncIterator[Client]:
    app = create_app(engine=engine, clock=clock, hasher=FakeHasher())
    async with Client(transport=httpx.ASGITransport(app), base_url="http://t") as c:
        yield c


@pytest.fixture
def sign_up(engine: AsyncEngine, clock: FakeClock) -> SignUp:
    """Returns a client signed in as a new account with its own workspace."""

    async def make(email: str, workspace: str) -> Client:
        app = create_app(engine=engine, clock=clock, hasher=FakeHasher())
        c = Client(transport=httpx.ASGITransport(app), base_url="http://t")
        r = await c.post(
            "/auth/signup",
            json={"email": email, "password": PASSWORD, "workspace_name": workspace},
        )
        assert r.status_code == 201, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        return c

    return make


@pytest.fixture
async def api(sign_up: SignUp) -> AsyncIterator[Client]:
    c = await sign_up("paula@example.com", "Paula Labs")
    yield c
    await c.aclose()


# ── Accounts (US-09, US-10) ──────────────────────────────────────────────────


async def test_sign_up_creates_a_workspace_with_a_slug(api: Client) -> None:
    me = (await api.get("/me")).json()
    assert me["email"] == "paula@example.com"
    assert me["workspace"]["slug"] == "paula-labs"
    assert me["workspace"]["alert_email"] == "paula@example.com"


async def test_login_logout_and_generic_errors(anon: Client, api: Client) -> None:
    ok = await anon.post("/auth/login", json={"email": "PAULA@example.com", "password": PASSWORD})
    assert ok.status_code == 200
    wrong = await anon.post(
        "/auth/login", json={"email": "paula@example.com", "password": "x" * 12}
    )
    unknown = await anon.post(
        "/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )
    # Same answer for a wrong password and an unknown email: no account enumeration.
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()

    assert (await api.post("/auth/logout")).status_code == 204
    assert (await api.get("/me")).status_code == 401


async def test_too_many_sign_ins_answer_429_with_retry_after_adr_0007(
    engine: AsyncEngine, clock: FakeClock, api: Client
) -> None:
    app = create_app(engine=engine, clock=clock, hasher=FakeHasher())

    def client_from(address: str) -> Client:
        transport = httpx.ASGITransport(app, client=(address, 50000))
        return Client(transport=transport, base_url="http://t")

    wrong = {"email": "paula@example.com", "password": "x" * 12}
    async with client_from("10.0.0.1") as one, client_from("10.0.0.2") as two:
        for n in range(LOGIN_PER_EMAIL.attempts):
            r = await (one if n % 2 else two).post("/auth/login", json=wrong)
            assert r.status_code == 401
        refused = await one.post(
            "/auth/login", json={"email": "paula@example.com", "password": PASSWORD}
        )
        assert refused.status_code == 429
        assert refused.headers["retry-after"] == str(int(LOGIN_PER_EMAIL.window.total_seconds()))
        assert refused.json() == {"detail": "Too many attempts. Try again in 15 minutes."}
        # Other accounts can still sign in from either address.
        other = await two.post(
            "/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
        )
        assert other.status_code == 401


async def test_duplicate_email_and_weak_password(anon: Client, api: Client) -> None:
    dup = await anon.post(
        "/auth/signup",
        json={"email": "paula@example.com", "password": PASSWORD, "workspace_name": "Other"},
    )
    assert dup.status_code == 422
    assert "already exists" in dup.json()["detail"]
    weak = await anon.post(
        "/auth/signup", json={"email": "new@example.com", "password": "123", "workspace_name": "X"}
    )
    assert "at least 10" in weak.json()["detail"]


async def test_slugs_are_unique_and_editable(sign_up: SignUp, api: Client) -> None:
    other = await sign_up("ana@example.com", "Paula Labs")
    assert (await other.get("/me")).json()["workspace"]["slug"] == "paula-labs-2"
    taken = await other.put("/workspace", json={"name": "Ana", "slug": "paula-labs"})
    assert taken.status_code == 422
    ok = await other.put(
        "/workspace", json={"name": "Ana", "slug": "ana", "telegram_chat_id": "123456"}
    )
    assert ok.json()["slug"] == "ana"
    assert ok.json()["telegram_chat_id"] == "123456"
    await other.aclose()


async def test_monitor_routes_require_a_session(anon: Client) -> None:
    assert (await anon.get("/monitors")).status_code == 401
    assert (await anon.post("/monitors", json=SITE)).status_code == 401


async def test_workspaces_cannot_see_each_others_monitors(sign_up: SignUp, api: Client) -> None:
    mid = (await api.post("/monitors", json=SITE)).json()["id"]
    intruder = await sign_up("eve@example.com", "Eve")
    assert (await intruder.get("/monitors")).json() == []
    # Another workspace's monitor is "not found", not "forbidden": its existence does not leak.
    for r in (
        await intruder.get(f"/monitors/{mid}"),
        await intruder.get(f"/monitors/{mid}/overview"),
        await intruder.post(f"/monitors/{mid}/pause"),
        await intruder.delete(f"/monitors/{mid}"),
    ):
        assert r.status_code == 404
    assert (await api.get(f"/monitors/{mid}")).status_code == 200
    await intruder.aclose()


# ── Monitors (US-01 … US-04) ─────────────────────────────────────────────────


async def test_create_and_read_a_monitor_us01(api: Client) -> None:
    r = await api.post("/monitors", json=SITE)
    assert r.status_code == 201
    created = r.json()
    assert created["interval_s"] == 60
    assert created["status"] == "unknown"
    assert created["next_check_at"].startswith("2026-12-01T12:00:00")  # due now (AC3)
    assert (await api.get(f"/monitors/{created['id']}")).json() == created
    assert [m["id"] for m in (await api.get("/monitors")).json()] == [created["id"]]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"name": "x", "url": "paula.dev"}, "http:// or https://"),
        ({"name": "x", "url": "https://paula.dev", "interval_s": 5}, "between 30 s"),
    ],
)
async def test_invalid_monitor_gets_a_clear_message_us01_ac2(
    api: Client, body: dict[str, object], message: str
) -> None:
    r = await api.post("/monitors", json=body)
    assert r.status_code == 422
    assert message in r.json()["detail"]


async def test_pause_resume_update_delete_us02(api: Client) -> None:
    mid = (await api.post("/monitors", json=SITE)).json()["id"]
    assert (await api.post(f"/monitors/{mid}/pause")).json()["status"] == "paused"
    assert (await api.post(f"/monitors/{mid}/resume")).json()["paused"] is False
    r = await api.put(f"/monitors/{mid}", json=SITE | {"interval_s": 120})
    assert r.json()["interval_s"] == 120
    assert (await api.delete(f"/monitors/{mid}")).status_code == 204
    assert (await api.get(f"/monitors/{mid}")).status_code == 404


async def _outage(engine: AsyncEngine, clock: FakeClock, url: str, rounds: int) -> None:
    prober = FakeProber()
    down = Probe(latency_ms=10_000, error=ProbeError.TIMEOUT)
    prober.will_return(url, down, down, Probe(95, status_code=200))
    repo = SqlMonitorRepository(engine)
    for _ in range(rounds):
        await run_due_checks(repo, prober, clock)
        clock.advance(seconds=60)


async def test_history_after_an_outage_us03_us04(
    api: Client, engine: AsyncEngine, clock: FakeClock
) -> None:
    mid = (await api.post("/monitors", json=SITE)).json()["id"]
    await _outage(engine, clock, SITE["url"], 3)

    checks = (await api.get(f"/monitors/{mid}/checks")).json()
    assert [c["outcome"] for c in checks] == ["up", "timeout", "timeout"]
    overview = (await api.get(f"/monitors/{mid}/overview")).json()
    assert overview["monitor"]["status"] == "up"
    [incident] = overview["recent_incidents"]
    assert incident["cause"] == "timeout"
    assert incident["duration_s"] == 120
    assert len(overview["daily_uptime"]) == 90
    assert overview["latency_24h"]["p50_ms"] == 95


async def test_latency_series_endpoint_us07(api: Client) -> None:
    mid = (await api.post("/monitors", json=SITE)).json()["id"]
    assert len((await api.get(f"/monitors/{mid}/latency")).json()) == 24
    assert len((await api.get(f"/monitors/{mid}/latency?window=7d")).json()) == 28
    assert (await api.get(f"/monitors/{mid}/latency?window=1y")).status_code == 422


# ── Public (US-06, US-08) ────────────────────────────────────────────────────


async def test_public_status_page_by_slug_hides_urls_us06(
    anon: Client, api: Client, engine: AsyncEngine, clock: FakeClock
) -> None:
    await api.post("/monitors", json=SITE)
    await api.post("/monitors", json={"name": "API", "url": "https://api.internal.example"})
    await _outage(engine, clock, "https://api.internal.example", 2)

    r = await anon.get("/status/paula-labs")
    page = r.json()
    assert page["workspace_name"] == "Paula Labs"
    assert page["overall"] == "partial_outage"
    assert [m["name"] for m in page["monitors"]] == ["API", "Portfolio"]  # ties by name
    assert page["incidents"][0]["monitor_name"] == "API"
    assert "internal.example" not in r.text
    assert "paula.dev" not in r.text
    assert (await anon.get("/status/nobody-here")).status_code == 404


async def test_uptime_badge_us08(
    anon: Client, api: Client, engine: AsyncEngine, clock: FakeClock
) -> None:
    mid = (await api.post("/monitors", json=SITE)).json()["id"]
    before = await anon.get(f"/badge/{mid}.svg")
    assert before.headers["content-type"] == "image/svg+xml"
    assert "no data" in before.text
    await _outage(engine, clock, SITE["url"], 3)
    after = await anon.get(f"/badge/{mid}.svg")
    assert "uptime 30d" in after.text
    assert "33.33%" in after.text  # down 2 of the 3 observed minutes
    assert after.headers["cache-control"] == "public, max-age=300"
