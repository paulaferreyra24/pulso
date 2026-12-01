from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from pulso.application.use_cases import (
    MonitorNotFound,
    create_monitor,
    delete_monitor,
    latency_series,
    monitor_overview,
    run_due_checks,
    set_paused,
    status_page,
    update_monitor,
)
from pulso.domain.check import Outcome, Probe, ProbeError
from pulso.domain.incident import IncidentOpened, IncidentResolved, Status
from pulso.domain.monitor import MonitorSettings
from pulso.domain.status_page import Overall
from tests.fakes import FakeClock, FakeNotifier, FakeProber, InMemoryMonitorRepository

URL = "https://api.example.com/health"
WS = uuid4()
DOWN = Probe(latency_ms=10_000, error=ProbeError.TIMEOUT)
UP = Probe(latency_ms=120, status_code=200)


Ctx = tuple[InMemoryMonitorRepository, FakeProber, FakeNotifier, FakeClock]


@pytest.fixture
def ctx() -> Ctx:
    return InMemoryMonitorRepository(), FakeProber(), FakeNotifier(), FakeClock()


async def state_of(repo: InMemoryMonitorRepository, monitor_id: UUID) -> Status:
    monitor = await repo.get(monitor_id)
    assert monitor is not None
    return monitor.state.status


async def tick(ctx: Ctx, seconds: float = 0) -> int:
    repo, prober, notifier, clock = ctx
    clock.advance(seconds=seconds)
    return await run_due_checks(repo, prober, notifier, clock)


async def test_new_monitor_is_checked_on_the_next_round_us01_ac3(ctx: Ctx) -> None:
    repo, prober, _, clock = ctx
    await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    assert await tick(ctx) == 1
    assert prober.calls == [URL]
    assert await tick(ctx, 30) == 0  # not due again before its 60 s interval
    assert await tick(ctx, 30) == 1


async def test_outage_opens_one_incident_and_alerts_once_us04_us05(ctx: Ctx) -> None:
    repo, prober, notifier, clock = ctx
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    prober.will_return(URL, UP, DOWN, DOWN, DOWN, DOWN, UP)
    for _ in range(6):
        await tick(ctx, 60)
    kinds = [type(e) for _, e in notifier.sent]
    assert kinds == [IncidentOpened, IncidentResolved]
    opened = notifier.sent[0][1]
    assert isinstance(opened, IncidentOpened)
    assert opened.cause is Outcome.TIMEOUT
    assert (await state_of(repo, m.id)) is Status.UP
    [incident] = await repo.incidents(m.id, clock.now() - timedelta(days=1))
    assert incident.resolved_at is not None


async def test_paused_monitor_is_not_checked_us02_ac1(ctx: Ctx) -> None:
    repo, _prober, _, clock = ctx
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    await set_paused(repo, clock, WS, m.id, True)
    assert await tick(ctx, 600) == 0
    await set_paused(repo, clock, WS, m.id, False)
    assert await tick(ctx) == 1  # resuming makes it due right away


async def test_a_broken_alert_channel_never_loses_the_check(ctx: Ctx) -> None:
    repo, prober, notifier, clock = ctx
    notifier.broken = True
    m = await create_monitor(
        repo, clock, WS, MonitorSettings(name="API", url=URL, failure_threshold=1)
    )
    prober.will_return(URL, DOWN)
    await tick(ctx)
    assert (await state_of(repo, m.id)) is Status.DOWN
    assert len(await repo.checks(m.id, 10)) == 1


async def test_shortening_the_interval_applies_immediately(ctx: Ctx) -> None:
    repo, _, _, clock = ctx
    s = MonitorSettings(name="API", url=URL, interval_s=3600)
    m = await create_monitor(repo, clock, WS, s)
    await tick(ctx)  # next check in one hour
    updated = await update_monitor(
        repo, clock, WS, m.id, MonitorSettings(name="API", url=URL, interval_s=60)
    )
    assert updated.next_check_at == clock.now() + timedelta(seconds=60)


async def test_overview_reports_uptime_latency_and_incidents_us06_us07(ctx: Ctx) -> None:
    repo, prober, _, clock = ctx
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
    repo, _, _, clock = ctx
    with pytest.raises(MonitorNotFound):
        await monitor_overview(repo, clock, WS, uuid4())
    with pytest.raises(MonitorNotFound):
        await delete_monitor(repo, WS, uuid4())


async def test_time_before_the_first_check_is_not_counted_as_up_adr_0003(ctx: Ctx) -> None:
    """Found running the system: a monitor down from its first check showed ~4 % uptime."""
    repo, prober, _, clock = ctx
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    clock.advance(minutes=10)  # the worker was not running yet: nothing is known
    prober.will_return(URL, DOWN, DOWN, DOWN)
    for _ in range(3):
        await tick(ctx, 60)
    ov = await monitor_overview(repo, clock, WS, m.id)
    assert ov.uptime_24h == "0.00"


async def test_a_monitor_never_checked_has_no_uptime(ctx: Ctx) -> None:
    repo, _, _, clock = ctx
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    clock.advance(hours=1)
    ov = await monitor_overview(repo, clock, WS, m.id)
    assert ov.uptime_24h == "—"
    assert set(ov.daily) == {None}


async def test_status_page_shows_active_monitors_and_overall_state_us06(ctx: Ctx) -> None:
    repo, prober, _, clock = ctx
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
    repo, _, _, clock = ctx
    m = await create_monitor(repo, clock, WS, MonitorSettings(name="API", url=URL))
    for _ in range(120):  # two hours of checks at the fake prober's default 100 ms
        await tick(ctx, 60)
    day = await latency_series(repo, clock, WS, m.id, "24h")
    week = await latency_series(repo, clock, WS, m.id, "7d")
    assert (len(day), len(week)) == (24, 28)
    assert [b.p50 for b in day[-2:]] == [100, 100]
    assert day[0].p50 is None
