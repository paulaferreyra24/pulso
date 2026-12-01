"""The PostgreSQL adapter honours the MonitorRepository contract, including ADR-0002."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from pulso.application.models import Monitor
from pulso.application.use_cases import create_monitor, monitor_overview, run_due_checks
from pulso.domain.check import CheckResult, Outcome, Probe, ProbeError
from pulso.domain.incident import IncidentOpened, IncidentResolved, MonitorState, Status
from pulso.domain.monitor import MonitorSettings, StatusRange
from pulso.infrastructure.repository import SqlMonitorRepository
from tests.fakes import FakeClock, FakeNotifier, FakeProber
from tests.integration.conftest import WS_ID

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def monitor(**kw: object) -> Monitor:
    settings = MonitorSettings(
        name="API",
        url="https://api.example.com",
        keyword="ok",
        expected_status=StatusRange(200, 204),
        failure_threshold=3,
    )
    base = Monitor(uuid4(), WS_ID, settings, MonitorState(), False, NOW, NOW)
    return replace(base, **kw)  # type: ignore[arg-type]


async def test_round_trip_keeps_settings_and_state(repo: SqlMonitorRepository) -> None:
    state = MonitorState(Status.DOWN, 3, 0, NOW, Outcome.TIMEOUT)
    m = monitor(state=state)
    await repo.add(m)
    assert await repo.get(m.id) == m
    assert await repo.list_all(WS_ID) == [m]


async def test_claim_takes_only_due_active_monitors_and_reschedules(
    repo: SqlMonitorRepository,
) -> None:
    due, later, paused = monitor(), monitor(next_check_at=NOW + timedelta(minutes=5)), monitor()
    for m in (due, later, paused):
        await repo.add(m)
    await repo.set_paused(paused.id, True, NOW)

    claimed = await repo.claim_due(NOW, limit=10)
    assert [m.id for m in claimed] == [due.id]
    stored = await repo.get(due.id)
    assert stored is not None
    assert stored.next_check_at == NOW + timedelta(seconds=60)
    assert await repo.claim_due(NOW, limit=10) == []  # nothing due twice


async def test_concurrent_workers_never_claim_the_same_monitor_adr_0002(
    engine: AsyncEngine,
) -> None:
    repos = [SqlMonitorRepository(engine) for _ in range(4)]
    for _ in range(40):
        await repos[0].add(monitor())
    batches = await asyncio.gather(*(r.claim_due(NOW, limit=15) for r in repos))
    ids = [m.id for batch in batches for m in batch]
    assert len(ids) == 40
    assert len(set(ids)) == 40


async def test_incidents_open_and_resolve(repo: SqlMonitorRepository) -> None:
    m = monitor()
    await repo.add(m)
    fail = CheckResult(NOW, Outcome.TIMEOUT, 10_000)
    down = MonitorState(Status.DOWN, 3, 0, NOW, Outcome.TIMEOUT)
    await repo.record_check(m.id, fail, down, [IncidentOpened(NOW, Outcome.TIMEOUT)])
    [open_incident] = await repo.incidents(m.id, NOW - timedelta(days=1))
    assert open_incident.resolved_at is None
    assert open_incident.cause is Outcome.TIMEOUT

    later = NOW + timedelta(minutes=5)
    await repo.record_check(
        m.id,
        CheckResult(later, Outcome.UP, 120, 200),
        MonitorState(Status.UP, 0, 1),
        [IncidentResolved(NOW, later)],
    )
    [resolved] = await repo.incidents(m.id, NOW - timedelta(days=1))
    assert resolved.resolved_at == later
    assert [c.outcome for c in await repo.checks(m.id, 10)] == [Outcome.UP, Outcome.TIMEOUT]
    assert await repo.latency_samples(m.id, NOW - timedelta(days=1)) == [(later, 120.0)]


async def test_database_forbids_two_open_incidents_for_one_monitor(
    repo: SqlMonitorRepository,
) -> None:
    m = monitor()
    await repo.add(m)
    fail = CheckResult(NOW, Outcome.TIMEOUT, 10_000)
    opened = [IncidentOpened(NOW, Outcome.TIMEOUT)]
    await repo.record_check(m.id, fail, m.state, opened)
    with pytest.raises(IntegrityError):
        await repo.record_check(m.id, fail, m.state, opened)


async def test_pauses_are_recorded_as_intervals(repo: SqlMonitorRepository) -> None:
    m = monitor()
    await repo.add(m)
    await repo.set_paused(m.id, True, NOW)
    await repo.set_paused(m.id, False, NOW + timedelta(hours=1))
    [p] = await repo.pauses(m.id, NOW - timedelta(days=1))
    assert (p.start, p.end) == (NOW, NOW + timedelta(hours=1))


async def test_deleted_monitors_disappear_but_keep_history(repo: SqlMonitorRepository) -> None:
    m = monitor()
    await repo.add(m)
    await repo.record_check(m.id, CheckResult(NOW, Outcome.UP, 50, 200), m.state, [])
    await repo.delete(m.id)
    assert await repo.get(m.id) is None
    assert await repo.claim_due(NOW, 10) == []
    assert len(await repo.checks(m.id, 10)) == 1  # history kept (US-02 AC2)


async def test_full_check_cycle_on_postgres(repo: SqlMonitorRepository) -> None:
    clock, prober, notifier = FakeClock(NOW), FakeProber(), FakeNotifier()
    m = await create_monitor(
        repo, clock, WS_ID, MonitorSettings(name="Site", url="https://site.dev")
    )
    down = Probe(latency_ms=10_000, error=ProbeError.DNS)
    prober.will_return("https://site.dev", down, down, Probe(80, status_code=200))
    for _ in range(3):
        await run_due_checks(repo, prober, notifier, clock)
        clock.advance(seconds=60)
    assert [type(e) for _, e in notifier.sent] == [IncidentOpened, IncidentResolved]
    overview = await monitor_overview(repo, clock, WS_ID, m.id)
    assert overview.monitor.state.status is Status.UP
    assert len(overview.recent_incidents) == 1
