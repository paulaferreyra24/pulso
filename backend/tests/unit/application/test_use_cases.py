from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from pulso.application.use_cases import (
    MonitorNotFound,
    create_monitor,
    delete_monitor,
    deliver_alerts,
    latency_series,
    monitor_overview,
    purge,
    run_due_checks,
    set_paused,
    status_page,
    update_monitor,
)
from pulso.domain.alerts import MAX_ATTEMPTS
from pulso.domain.check import Outcome, Probe, ProbeError
from pulso.domain.incident import Status
from pulso.domain.monitor import MonitorSettings
from pulso.domain.status_page import Overall
from tests.fakes import (
    FakeChannel,
    FakeClock,
    FakeProber,
    InMemoryAccountRepository,
    InMemoryMonitorRepository,
    InMemoryOutbox,
)

URL = "https://api.example.com/health"
WS = uuid4()
DOWN = Probe(latency_ms=10_000, error=ProbeError.TIMEOUT)
UP = Probe(latency_ms=120, status_code=200)


Ctx = tuple[InMemoryMonitorRepository, FakeProber, FakeClock]


@pytest.fixture
def ctx() -> Ctx:
    return InMemoryMonitorRepository(), FakeProber(), FakeClock()


async def state_of(repo: InMemoryMonitorRepository, monitor_id: UUID) -> Status:
    monitor = await repo.get(monitor_id)
    assert monitor is not None
    return monitor.state.status


async def tick(ctx: Ctx, seconds: float = 0) -> int:
    repo, prober, clock = ctx
    clock.advance(seconds=seconds)
    return await run_due_checks(repo, prober, clock)


async def test_new_monitor_is_checked_on_the_next_round_us01_ac3(ctx: Ctx) -> None:
    repo, prober, clock = ctx
    await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    assert await tick(ctx) == 1
    assert prober.calls == [URL]
    assert await tick(ctx, 30) == 0  # not due again before its 60 s interval
    assert await tick(ctx, 30) == 1


async def test_outage_opens_one_incident_and_queues_one_alert_per_channel_us04_us05(
    ctx: Ctx,
) -> None:
    repo, prober, clock = ctx
    repo.channels[WS] = [("email", "ops@example.com"), ("telegram", "123")]
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    prober.will_return(URL, UP, DOWN, DOWN, DOWN, DOWN, UP)
    for _ in range(6):
        await tick(ctx, 60)
    queued = [(r["channel"], r["kind"]) for r in repo.alert_rows]
    assert queued == [
        ("email", "opened"),
        ("telegram", "opened"),
        ("email", "resolved"),
        ("telegram", "resolved"),
    ]
    assert repo.alert_rows[0]["cause"] is Outcome.TIMEOUT
    assert (await state_of(repo, m.id)) is Status.UP
    [incident] = await repo.incidents(m.id, clock.now() - timedelta(days=1))
    assert incident.resolved_at is not None


async def test_paused_monitor_is_not_checked_us02_ac1(ctx: Ctx) -> None:
    repo, _prober, clock = ctx
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    await set_paused(repo, clock, WS, m.id, True)
    assert await tick(ctx, 600) == 0
    await set_paused(repo, clock, WS, m.id, False)
    assert await tick(ctx) == 1  # resuming makes it due right away


async def _queue_one_outage(ctx: Ctx) -> InMemoryOutbox:
    repo, prober, _ = ctx
    repo.channels[WS] = [("email", "ops@example.com")]
    await create_monitor(repo, ctx[2], WS, MonitorSettings(name="API", url=URL))
    prober.will_return(URL, DOWN, DOWN)
    await tick(ctx)
    await tick(ctx, 60)
    return InMemoryOutbox(repo)


async def test_alerts_are_delivered_once_us05_ac2(ctx: Ctx) -> None:
    outbox, channel = await _queue_one_outage(ctx), FakeChannel()
    assert await deliver_alerts(outbox, {"email": channel}, ctx[2]) == (1, 0)
    assert await deliver_alerts(outbox, {"email": channel}, ctx[2]) == (0, 0)
    [(to, message)] = channel.sent
    assert to == "ops@example.com"
    assert message.subject == "🔴 API is down"


async def test_a_failing_channel_is_retried_with_backoff_adr_0006(ctx: Ctx) -> None:
    repo, _, clock = ctx
    outbox, channel = await _queue_one_outage(ctx), FakeChannel(failures=2)
    assert await deliver_alerts(outbox, {"email": channel}, clock) == (0, 1)
    assert await deliver_alerts(outbox, {"email": channel}, clock) == (0, 0)  # waiting 30 s
    clock.advance(seconds=30)
    assert await deliver_alerts(outbox, {"email": channel}, clock) == (0, 1)
    clock.advance(seconds=60)
    assert await deliver_alerts(outbox, {"email": channel}, clock) == (1, 0)
    assert repo.alert_rows[0]["attempts"] == 2
    assert len(channel.sent) == 1


async def test_gives_up_after_max_attempts_and_keeps_the_error(ctx: Ctx) -> None:
    repo, _, clock = ctx
    outbox, channel = await _queue_one_outage(ctx), FakeChannel(failures=100)
    for _ in range(MAX_ATTEMPTS):
        await deliver_alerts(outbox, {"email": channel}, clock)
        clock.advance(hours=1)
    row = repo.alert_rows[0]
    assert row["failed_at"] is not None
    assert row["attempts"] == MAX_ATTEMPTS
    assert "SMTP down" in str(row["last_error"])


async def test_an_unconfigured_channel_fails_clearly_instead_of_retrying(ctx: Ctx) -> None:
    repo, _, clock = ctx
    outbox = await _queue_one_outage(ctx)
    assert await deliver_alerts(outbox, {}, clock) == (0, 1)
    assert "not configured" in str(repo.alert_rows[0]["last_error"])
    assert repo.alert_rows[0]["failed_at"] is not None


async def test_a_broken_alert_channel_never_loses_the_check(ctx: Ctx) -> None:
    repo, _, clock = ctx
    outbox = await _queue_one_outage(ctx)
    await deliver_alerts(outbox, {"email": FakeChannel(failures=100)}, clock)
    [m] = await repo.list_all(WS)
    assert m.state.status is Status.DOWN
    assert len(await repo.checks(m.id, 10)) == 2


async def test_purge_removes_monitors_deleted_over_30_days_ago_us02_ac2(ctx: Ctx) -> None:
    repo, _, clock = ctx
    accounts = InMemoryAccountRepository()
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    await tick(ctx)
    await delete_monitor(repo, clock, WS, m.id)
    clock.advance(days=29)
    assert await purge(repo, accounts, clock) == 0
    assert await repo.checks(m.id, 10) != []
    clock.advance(days=2)
    assert await purge(repo, accounts, clock) == 1
    assert await repo.checks(m.id, 10) == []


async def test_shortening_the_interval_applies_immediately(ctx: Ctx) -> None:
    repo, _, clock = ctx
    s = MonitorSettings(name="API", url=URL, interval_s=3600)
    m = await create_monitor(repo, clock, WS, s)
    await tick(ctx)  # next check in one hour
    updated = await update_monitor(
        repo, clock, WS, m.id, MonitorSettings(name="API", url=URL, interval_s=60)
    )
    assert updated.next_check_at == clock.now() + timedelta(seconds=60)


async def test_overview_reports_uptime_latency_and_incidents_us06_us07(ctx: Ctx) -> None:
    repo, prober, clock = ctx
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    # 22 h up, 2 h down (incident starts at the first failure), then up again.
    prober.will_return(URL, *([UP] * 22 * 60), *([DOWN] * 120), UP)
    for _ in range(22 * 60 + 121):
        await tick(ctx, 60)
    ov = await monitor_overview(repo, clock, WS, m.id)
    assert ov.uptime_24h == "91.66"  # 2 h of 24 h down, truncated (ADR-0003)
    assert len(ov.daily) == 90
    assert ov.daily[0] is None  # before the monitor existed
    assert ov.latency_24h is not None
    assert ov.latency_24h.p50 == 120
    assert len(ov.recent_incidents) == 1


async def test_unknown_monitor(ctx: Ctx) -> None:
    repo, _, clock = ctx
    with pytest.raises(MonitorNotFound):
        await monitor_overview(repo, clock, WS, uuid4())
    with pytest.raises(MonitorNotFound):
        await delete_monitor(repo, clock, WS, uuid4())


async def test_time_before_the_first_check_is_not_counted_as_up_adr_0003(ctx: Ctx) -> None:
    """Found running the system: a monitor down from its first check showed ~4 % uptime."""
    repo, prober, clock = ctx
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    clock.advance(minutes=10)  # the worker was not running yet: nothing is known
    prober.will_return(URL, DOWN, DOWN, DOWN)
    for _ in range(3):
        await tick(ctx, 60)
    ov = await monitor_overview(repo, clock, WS, m.id)
    assert ov.uptime_24h == "0.00"


async def test_a_monitor_never_checked_has_no_uptime(ctx: Ctx) -> None:
    repo, _, clock = ctx
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    clock.advance(hours=1)
    ov = await monitor_overview(repo, clock, WS, m.id)
    assert ov.uptime_24h == "—"
    assert set(ov.daily) == {None}


async def test_status_page_shows_active_monitors_and_overall_state_us06(ctx: Ctx) -> None:
    repo, prober, clock = ctx
    await create_monitor(repo, clock, WS, MonitorSettings(name="Web", url="https://web.dev"))
    api = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    hidden = await create_monitor(
        repo, clock, WS, MonitorSettings(name="Old", url="https://old.dev")
    )
    await set_paused(repo, clock, WS, hidden.id, True)
    prober.will_return(URL, DOWN, DOWN)
    for _ in range(2):
        await tick(ctx, 60)
    page = await status_page(repo, clock, WS)
    assert page.overall is Overall.PARTIAL_OUTAGE
    assert [o.monitor.settings.name for o in page.monitors] == ["API", "Web"]  # ties by name
    [incident] = page.incidents
    assert incident.monitor_name == "API"
    assert incident.incident.monitor_id == api.id


async def test_latency_series_us07(ctx: Ctx) -> None:
    repo, _, clock = ctx
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    for _ in range(120):  # two hours of checks at the fake prober's default 100 ms
        await tick(ctx, 60)
    day = await latency_series(repo, clock, WS, m.id, "24h")
    week = await latency_series(repo, clock, WS, m.id, "7d")
    assert (len(day), len(week)) == (24, 28)
    assert [b.p50 for b in day[-2:]] == [100, 100]
    assert day[0].p50 is None
