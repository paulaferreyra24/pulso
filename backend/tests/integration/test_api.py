"""The HTTP API, end to end against PostgreSQL."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from pulso.api.app import create_app
from pulso.application.use_cases import run_due_checks
from pulso.domain.check import Probe, ProbeError
from pulso.infrastructure.repository import SqlMonitorRepository
from tests.fakes import FakeClock, FakeNotifier, FakeProber

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
SITE = {"name": "Portfolio", "url": "https://paula.dev"}


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(NOW)


@pytest.fixture
async def api(engine: AsyncEngine, clock: FakeClock) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(engine=engine, clock=clock)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t") as c:
        yield c


async def test_create_and_read_a_monitor_us01(api: httpx.AsyncClient) -> None:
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
    api: httpx.AsyncClient, body: dict[str, object], message: str
) -> None:
    r = await api.post("/monitors", json=body)
    assert r.status_code == 422
    assert message in r.json()["detail"]


async def test_pause_resume_update_delete_us02(api: httpx.AsyncClient) -> None:
    mid = (await api.post("/monitors", json=SITE)).json()["id"]
    assert (await api.post(f"/monitors/{mid}/pause")).json()["status"] == "paused"
    assert (await api.post(f"/monitors/{mid}/resume")).json()["paused"] is False
    r = await api.put(f"/monitors/{mid}", json=SITE | {"interval_s": 120})
    assert r.json()["interval_s"] == 120
    assert (await api.delete(f"/monitors/{mid}")).status_code == 204
    assert (await api.get(f"/monitors/{mid}")).status_code == 404


async def test_history_after_an_outage_us03_us04(
    api: httpx.AsyncClient, engine: AsyncEngine, clock: FakeClock
) -> None:
    mid = (await api.post("/monitors", json=SITE)).json()["id"]
    prober = FakeProber()
    down = Probe(latency_ms=10_000, error=ProbeError.TIMEOUT)
    prober.will_return(SITE["url"], down, down, Probe(95, status_code=200))
    repo = SqlMonitorRepository(engine)
    for _ in range(3):
        await run_due_checks(repo, prober, FakeNotifier(), clock)
        clock.advance(seconds=60)

    checks = (await api.get(f"/monitors/{mid}/checks")).json()
    assert [c["outcome"] for c in checks] == ["up", "timeout", "timeout"]
    overview = (await api.get(f"/monitors/{mid}/overview")).json()
    assert overview["monitor"]["status"] == "up"
    [incident] = overview["recent_incidents"]
    assert incident["cause"] == "timeout"
    assert incident["duration_s"] == 120
    assert len(overview["daily_uptime"]) == 90
    assert overview["latency_24h"]["p50_ms"] == 95


async def test_unknown_monitor_is_404(api: httpx.AsyncClient) -> None:
    r = await api.get("/monitors/00000000-0000-0000-0000-000000000000/overview")
    assert r.status_code == 404


async def test_public_status_page_hides_urls_us06(
    api: httpx.AsyncClient, engine: AsyncEngine, clock: FakeClock
) -> None:
    await api.post("/monitors", json=SITE)
    await api.post("/monitors", json={"name": "API", "url": "https://api.internal.example"})
    prober = FakeProber()
    down = Probe(latency_ms=10_000, error=ProbeError.CONNECTION)
    prober.will_return("https://api.internal.example", down, down)
    repo = SqlMonitorRepository(engine)
    for _ in range(2):
        await run_due_checks(repo, prober, FakeNotifier(), clock)
        clock.advance(seconds=60)

    r = await api.get("/status")
    page = r.json()
    assert page["overall"] == "partial_outage"
    assert [m["name"] for m in page["monitors"]] == ["API", "Portfolio"]  # ties by name
    assert page["incidents"][0]["monitor_name"] == "API"
    assert "internal.example" not in r.text
    assert "paula.dev" not in r.text


async def test_latency_series_endpoint_us07(api: httpx.AsyncClient) -> None:
    mid = (await api.post("/monitors", json=SITE)).json()["id"]
    assert len((await api.get(f"/monitors/{mid}/latency")).json()) == 24
    assert len((await api.get(f"/monitors/{mid}/latency?window=7d")).json()) == 28
    assert (await api.get(f"/monitors/{mid}/latency?window=1y")).status_code == 422
