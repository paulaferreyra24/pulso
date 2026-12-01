"""Use cases. Each takes its ports as arguments; the composition roots wire them."""

import asyncio
import logging
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

from pulso.application.models import Monitor, Overview, PublicIncident, StatusPage
from pulso.application.ports import Clock, MonitorRepository, Notifier, Prober
from pulso.domain.check import CheckResult, evaluate
from pulso.domain.incident import MonitorState, transition
from pulso.domain.latency import LatencyBucket, bucketize, summarize
from pulso.domain.monitor import MonitorSettings
from pulso.domain.status_page import overall_status
from pulso.domain.uptime import Interval, as_percent, daily_uptime, uptime_ratio

log = logging.getLogger(__name__)

STATUS_PAGE_DAYS = 90
RECENT_INCIDENTS = 10


class MonitorNotFound(LookupError):
    pass


async def _require(repo: MonitorRepository, workspace_id: UUID, monitor_id: UUID) -> Monitor:
    """Another workspace's monitor is reported as missing, not forbidden: no existence leak."""
    monitor = await repo.get(monitor_id)
    if monitor is None or monitor.workspace_id != workspace_id:
        raise MonitorNotFound(monitor_id)
    return monitor


# ── Managing monitors (US-01, US-02) ─────────────────────────────────────────


async def create_monitor(
    repo: MonitorRepository, clock: Clock, workspace_id: UUID, settings: MonitorSettings
) -> Monitor:
    now = clock.now()
    # Due immediately: the first check runs on the worker's next round (US-01 AC3).
    monitor = Monitor(
        uuid4(), workspace_id, settings, MonitorState(), False, next_check_at=now, created_at=now
    )
    await repo.add(monitor)
    return monitor


async def update_monitor(
    repo: MonitorRepository,
    clock: Clock,
    workspace_id: UUID,
    monitor_id: UUID,
    settings: MonitorSettings,
) -> Monitor:
    current = await _require(repo, workspace_id, monitor_id)
    # A shorter interval takes effect now; a longer one does not delay a check already due.
    next_at = min(current.next_check_at, clock.now() + timedelta(seconds=settings.interval_s))
    await repo.update_settings(monitor_id, settings, next_at)
    return replace(current, settings=settings, next_check_at=next_at)


async def set_paused(
    repo: MonitorRepository, clock: Clock, workspace_id: UUID, monitor_id: UUID, paused: bool
) -> Monitor:
    current = await _require(repo, workspace_id, monitor_id)
    if current.paused != paused:
        await repo.set_paused(monitor_id, paused, clock.now())
    return replace(current, paused=paused)


async def delete_monitor(repo: MonitorRepository, workspace_id: UUID, monitor_id: UUID) -> None:
    await _require(repo, workspace_id, monitor_id)
    await repo.delete(monitor_id)


# ── Running checks (US-03, US-04, US-05) ─────────────────────────────────────


async def run_due_checks(
    repo: MonitorRepository,
    prober: Prober,
    notifier: Notifier,
    clock: Clock,
    batch: int = 50,
    concurrency: int = 20,
) -> int:
    """Checks every due monitor once. Returns how many were checked."""
    due = await repo.claim_due(clock.now(), batch)
    gate = asyncio.Semaphore(concurrency)

    async def check(monitor: Monitor) -> None:
        async with gate:
            probe = await prober.probe(monitor.settings)
        result = evaluate(monitor.settings, probe, clock.now())
        s = monitor.settings
        state, events = transition(monitor.state, result, s.failure_threshold, s.recovery_threshold)
        await repo.record_check(monitor.id, result, state, events)
        for event in events:
            try:
                await notifier.notify(monitor, event)
            except Exception:
                # An alert channel being down must never lose the check (it is already saved).
                log.exception("notification failed for monitor %s", monitor.id)

    await asyncio.gather(*(check(m) for m in due))
    return len(due)


# ── Reading (US-06, US-07) ───────────────────────────────────────────────────


async def get_monitor(repo: MonitorRepository, workspace_id: UUID, monitor_id: UUID) -> Monitor:
    return await _require(repo, workspace_id, monitor_id)


async def recent_checks(
    repo: MonitorRepository, workspace_id: UUID, monitor_id: UUID, limit: int
) -> list[CheckResult]:
    await _require(repo, workspace_id, monitor_id)
    return await repo.checks(monitor_id, limit)


async def monitor_overview(
    repo: MonitorRepository, clock: Clock, workspace_id: UUID, monitor_id: UUID
) -> Overview:
    monitor = await _require(repo, workspace_id, monitor_id)
    return await _overview(repo, clock, monitor)


async def _overview(repo: MonitorRepository, clock: Clock, monitor: Monitor) -> Overview:
    monitor_id = monitor.id
    now = clock.now()
    since = now - timedelta(days=STATUS_PAGE_DAYS)
    incidents = await repo.incidents(monitor_id, since)
    pauses = await repo.pauses(monitor_id, since)
    intervals = [Interval(i.started_at, i.resolved_at) for i in incidents]

    # Before the first check nothing was known, so it is neither up nor down (ADR-0003).
    observed_from = await repo.first_check_at(monitor_id) or now

    def window(days: int) -> str:
        start = max(now - timedelta(days=days), observed_from)
        if start >= now:
            return as_percent(None)
        return as_percent(uptime_ratio(intervals, start, now, pauses))

    unobserved = Interval(now - timedelta(days=STATUS_PAGE_DAYS + 1), observed_from)
    daily = daily_uptime(intervals, STATUS_PAGE_DAYS, now, [*pauses, unobserved])
    return Overview(
        monitor=monitor,
        uptime_24h=window(1),
        uptime_7d=window(7),
        uptime_90d=window(STATUS_PAGE_DAYS),
        daily=[None if d is None else as_percent(d) for d in daily],
        latency_24h=summarize(
            [v for _, v in await repo.latency_samples(monitor_id, now - timedelta(days=1))]
        ),
        recent_incidents=incidents[:RECENT_INCIDENTS],
    )


async def status_page(repo: MonitorRepository, clock: Clock, workspace_id: UUID) -> StatusPage:
    """The public page (US-06): active monitors, overall state, recent incidents."""
    active = [m for m in await repo.list_all(workspace_id) if not m.paused]
    overviews = [await _overview(repo, clock, m) for m in active]
    incidents = sorted(
        (PublicIncident(o.monitor.settings.name, i) for o in overviews for i in o.recent_incidents),
        key=lambda p: p.incident.started_at,
        reverse=True,
    )[:RECENT_INCIDENTS]
    return StatusPage(overall_status(m.state.status for m in active), overviews, incidents)


LATENCY_WINDOWS = {"24h": (timedelta(hours=24), 24), "7d": (timedelta(days=7), 28)}


async def latency_series(
    repo: MonitorRepository, clock: Clock, workspace_id: UUID, monitor_id: UUID, window: str
) -> list[LatencyBucket]:
    """Median and p95 over time: 24 one-hour buckets, or 28 six-hour buckets (US-07 AC1)."""
    await _require(repo, workspace_id, monitor_id)
    span, buckets = LATENCY_WINDOWS[window]
    now = clock.now()
    samples = await repo.latency_samples(monitor_id, now - span)
    return bucketize(samples, now - span, now, buckets)


BADGE_DAYS = 30


async def badge_uptime(repo: MonitorRepository, clock: Clock, monitor_id: UUID) -> str:
    """30-day uptime for the public SVG badge (US-08). The monitor id is the only key."""
    monitor = await repo.get(monitor_id)
    if monitor is None:
        raise MonitorNotFound(monitor_id)
    now = clock.now()
    observed_from = await repo.first_check_at(monitor_id)
    if observed_from is None:
        return as_percent(None)
    start = max(now - timedelta(days=BADGE_DAYS), observed_from)
    if start >= now:
        return as_percent(None)
    incidents = await repo.incidents(monitor_id, start)
    pauses = await repo.pauses(monitor_id, start)
    intervals = [Interval(i.started_at, i.resolved_at) for i in incidents]
    return as_percent(uptime_ratio(intervals, start, now, pauses))
