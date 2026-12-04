"""Use cases. Each takes its ports as arguments; the composition roots wire them."""

import asyncio
import logging
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

from pulso.application.models import (
    Monitor,
    Overview,
    PendingAlert,
    PublicIncident,
    StatusPage,
)
from pulso.application.ports import (
    AccountRepository,
    AlertChannel,
    AlertOutbox,
    Clock,
    MonitorRepository,
    Prober,
)
from pulso.domain.alerts import (
    AlertMessage,
    render_opened,
    render_resolved,
    retry_delay,
    should_give_up,
)
from pulso.domain.check import CheckResult, evaluate
from pulso.domain.incident import MonitorState, transition
from pulso.domain.latency import LatencyBucket, bucketize, summarize
from pulso.domain.monitor import MonitorSettings
from pulso.domain.status_page import overall_status
from pulso.domain.throttle import ATTEMPTS_KEPT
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


async def delete_monitor(
    repo: MonitorRepository, clock: Clock, workspace_id: UUID, monitor_id: UUID
) -> None:
    await _require(repo, workspace_id, monitor_id)
    await repo.delete(monitor_id, clock.now())


# ── Running checks (US-03, US-04, US-05) ─────────────────────────────────────


async def run_due_checks(
    repo: MonitorRepository,
    prober: Prober,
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
        # Alerts are queued in the same transaction; deliver_alerts sends them (ADR-0006).
        await repo.record_check(monitor.id, result, state, events)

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


# ── Alert delivery (US-05, ADR-0006) ─────────────────────────────────────────

ALERT_LEASE = timedelta(minutes=5)


def _render(alert: PendingAlert) -> AlertMessage:
    if alert.kind == "opened":
        assert alert.cause is not None  # opened alerts always carry their cause
        return render_opened(alert.monitor_name, alert.url, alert.started_at, alert.cause)
    assert alert.resolved_at is not None  # resolved alerts always carry their end time
    return render_resolved(alert.monitor_name, alert.url, alert.started_at, alert.resolved_at)


async def deliver_alerts(
    outbox: AlertOutbox,
    channels: dict[str, AlertChannel],
    clock: Clock,
    batch: int = 50,
) -> tuple[int, int]:
    """Sends due alerts once each; failures are retried with backoff. Returns (sent, failed)."""
    sent = failed = 0
    for alert in await outbox.claim_due(clock.now(), batch, ALERT_LEASE):
        attempts = alert.attempts + 1
        channel = channels.get(alert.channel)
        try:
            if channel is None:
                raise RuntimeError(f"{alert.channel} alerts are not configured on this server")
            await channel.send(alert.destination, _render(alert))
        except Exception as exc:
            failed += 1
            error = f"{type(exc).__name__}: {exc}"[:500]
            log.warning(
                "alert %s via %s failed (attempt %d): %s", alert.id, alert.channel, attempts, error
            )
            if should_give_up(attempts) or channel is None:
                await outbox.mark_failed(alert.id, attempts, clock.now(), error)
            else:
                await outbox.mark_retry(
                    alert.id, attempts, clock.now() + retry_delay(attempts), error
                )
            continue
        await outbox.mark_sent(alert.id, clock.now())
        sent += 1
    return sent, failed


# ── Housekeeping ─────────────────────────────────────────────────────────────

DELETED_RETENTION = timedelta(days=30)


async def purge(repo: MonitorRepository, accounts: AccountRepository, clock: Clock) -> int:
    """Drops monitors deleted over 30 days ago (US-02 AC2), expired sessions and old sign-in
    attempts (ADR-0007)."""
    now = clock.now()
    removed = await repo.purge_deleted(now - DELETED_RETENTION)
    await accounts.purge_expired_sessions(now)
    await accounts.purge_attempts(now - ATTEMPTS_KEPT)
    return removed
