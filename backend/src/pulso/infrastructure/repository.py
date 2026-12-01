"""PostgreSQL implementation of application.ports.MonitorRepository."""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import RowMapping, and_, delete, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from pulso.application.models import Incident, Monitor
from pulso.domain.check import CheckResult, Outcome
from pulso.domain.incident import Event, IncidentOpened, IncidentResolved, MonitorState, Status
from pulso.domain.monitor import MonitorSettings, StatusRange
from pulso.domain.uptime import Interval
from pulso.infrastructure.outbox import queue_alerts
from pulso.infrastructure.tables import checks, incidents, monitors, pauses

ACTIVE = monitors.c.deleted_at.is_(None)


def _settings_columns(s: MonitorSettings) -> dict[str, Any]:
    return {
        "name": s.name,
        "url": s.url,
        "method": s.method,
        "interval_s": s.interval_s,
        "timeout_s": s.timeout_s,
        "status_low": s.expected_status.low,
        "status_high": s.expected_status.high,
        "keyword": s.keyword,
        "failure_threshold": s.failure_threshold,
        "recovery_threshold": s.recovery_threshold,
    }


def _state_columns(s: MonitorState) -> dict[str, Any]:
    return {
        "state_status": s.status.value,
        "consecutive_failures": s.consecutive_failures,
        "consecutive_successes": s.consecutive_successes,
        "failing_since": s.failing_since,
        "failing_cause": s.failing_cause.value if s.failing_cause else None,
    }


def _to_monitor(r: RowMapping) -> Monitor:
    settings = MonitorSettings(
        name=r["name"],
        url=r["url"],
        method=r["method"],
        interval_s=r["interval_s"],
        timeout_s=r["timeout_s"],
        expected_status=StatusRange(r["status_low"], r["status_high"]),
        keyword=r["keyword"],
        failure_threshold=r["failure_threshold"],
        recovery_threshold=r["recovery_threshold"],
    )
    state = MonitorState(
        status=Status(r["state_status"]),
        consecutive_failures=r["consecutive_failures"],
        consecutive_successes=r["consecutive_successes"],
        failing_since=r["failing_since"],
        failing_cause=Outcome(r["failing_cause"]) if r["failing_cause"] else None,
    )
    return Monitor(
        r["id"],
        r["workspace_id"],
        settings,
        state,
        r["paused"],
        r["next_check_at"],
        r["created_at"],
    )


def _to_incident(r: RowMapping) -> Incident:
    return Incident(
        r["id"], r["monitor_id"], r["started_at"], r["resolved_at"], Outcome(r["cause"])
    )


class SqlMonitorRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def add(self, monitor: Monitor) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                insert(monitors).values(
                    id=monitor.id,
                    workspace_id=monitor.workspace_id,
                    paused=monitor.paused,
                    next_check_at=monitor.next_check_at,
                    created_at=monitor.created_at,
                    **_settings_columns(monitor.settings),
                    **_state_columns(monitor.state),
                )
            )

    async def get(self, monitor_id: UUID) -> Monitor | None:
        async with self.engine.connect() as conn:
            row = (
                (await conn.execute(select(monitors).where(monitors.c.id == monitor_id, ACTIVE)))
                .mappings()
                .first()
            )
        return _to_monitor(row) if row else None

    async def list_all(self, workspace_id: UUID) -> list[Monitor]:
        async with self.engine.connect() as conn:
            rows = await conn.execute(
                select(monitors)
                .where(ACTIVE, monitors.c.workspace_id == workspace_id)
                .order_by(monitors.c.created_at, monitors.c.name)
            )
            return [_to_monitor(r) for r in rows.mappings()]

    async def update_settings(
        self, monitor_id: UUID, settings: MonitorSettings, next_check_at: datetime
    ) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                update(monitors)
                .where(monitors.c.id == monitor_id)
                .values(next_check_at=next_check_at, **_settings_columns(settings))
            )

    async def set_paused(self, monitor_id: UUID, paused: bool, now: datetime) -> None:
        async with self.engine.begin() as conn:
            values: dict[str, Any] = {"paused": paused}
            if paused:
                await conn.execute(insert(pauses).values(monitor_id=monitor_id, started_at=now))
            else:
                await conn.execute(
                    update(pauses)
                    .where(pauses.c.monitor_id == monitor_id, pauses.c.ended_at.is_(None))
                    .values(ended_at=now)
                )
                values["next_check_at"] = now  # check right after resuming
            await conn.execute(update(monitors).where(monitors.c.id == monitor_id).values(values))

    async def delete(self, monitor_id: UUID, now: datetime) -> None:
        # Soft delete: history stays for 30 days (US-02 AC2); a purge job removes it later.
        async with self.engine.begin() as conn:
            await conn.execute(
                update(monitors).where(monitors.c.id == monitor_id).values(deleted_at=now)
            )

    async def claim_due(self, now: datetime, limit: int) -> list[Monitor]:
        """ADR-0002: lock due rows, skip rows another worker holds, reschedule, commit."""
        async with self.engine.begin() as conn:
            rows = (
                (
                    await conn.execute(
                        select(monitors)
                        .where(monitors.c.next_check_at <= now, ~monitors.c.paused, ACTIVE)
                        .order_by(monitors.c.next_check_at)
                        .limit(limit)
                        .with_for_update(skip_locked=True)
                    )
                )
                .mappings()
                .all()
            )
            for r in rows:
                await conn.execute(
                    update(monitors)
                    .where(monitors.c.id == r["id"])
                    .values(next_check_at=now + timedelta(seconds=r["interval_s"]))
                )
        return [_to_monitor(r) for r in rows]

    async def record_check(
        self, monitor_id: UUID, result: CheckResult, state: MonitorState, events: list[Event]
    ) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                insert(checks).values(
                    monitor_id=monitor_id,
                    checked_at=result.checked_at,
                    outcome=result.outcome.value,
                    latency_ms=result.latency_ms,
                    status_code=result.status_code,
                )
            )
            await conn.execute(
                update(monitors).where(monitors.c.id == monitor_id).values(_state_columns(state))
            )
            for e in events:
                if isinstance(e, IncidentOpened):
                    await conn.execute(
                        insert(incidents).values(
                            id=uuid4(),
                            monitor_id=monitor_id,
                            started_at=e.started_at,
                            cause=e.cause.value,
                        )
                    )
                elif isinstance(e, IncidentResolved):
                    await conn.execute(
                        update(incidents)
                        .where(
                            incidents.c.monitor_id == monitor_id, incidents.c.resolved_at.is_(None)
                        )
                        .values(resolved_at=e.resolved_at)
                    )
                # Same transaction as the incident: an alert is never lost or invented (ADR-0006).
                await queue_alerts(conn, monitor_id, e, result.checked_at)

    async def incidents(self, monitor_id: UUID, since: datetime) -> list[Incident]:
        async with self.engine.connect() as conn:
            rows = await conn.execute(
                select(incidents)
                .where(
                    incidents.c.monitor_id == monitor_id,
                    or_(incidents.c.resolved_at.is_(None), incidents.c.resolved_at > since),
                )
                .order_by(incidents.c.started_at.desc())
            )
            return [_to_incident(r) for r in rows.mappings()]

    async def latency_samples(
        self, monitor_id: UUID, since: datetime
    ) -> list[tuple[datetime, float]]:
        async with self.engine.connect() as conn:
            rows = await conn.execute(
                select(checks.c.checked_at, checks.c.latency_ms)
                .where(
                    and_(
                        checks.c.monitor_id == monitor_id,
                        checks.c.checked_at > since,
                        checks.c.outcome == Outcome.UP.value,
                    )
                )
                .order_by(checks.c.checked_at)
            )
            return [(r.checked_at, float(r.latency_ms)) for r in rows]

    async def checks(self, monitor_id: UUID, limit: int) -> list[CheckResult]:
        async with self.engine.connect() as conn:
            rows = await conn.execute(
                select(checks)
                .where(checks.c.monitor_id == monitor_id)
                .order_by(checks.c.checked_at.desc(), checks.c.id.desc())
                .limit(limit)
            )
            return [
                CheckResult(
                    r["checked_at"], Outcome(r["outcome"]), r["latency_ms"], r["status_code"]
                )
                for r in rows.mappings()
            ]

    async def pauses(self, monitor_id: UUID, since: datetime) -> list[Interval]:
        async with self.engine.connect() as conn:
            rows = await conn.execute(
                select(pauses.c.started_at, pauses.c.ended_at).where(
                    pauses.c.monitor_id == monitor_id,
                    or_(pauses.c.ended_at.is_(None), pauses.c.ended_at > since),
                )
            )
            return [Interval(r.started_at, r.ended_at) for r in rows]

    async def first_check_at(self, monitor_id: UUID) -> datetime | None:
        async with self.engine.connect() as conn:
            first: datetime | None = await conn.scalar(
                select(func.min(checks.c.checked_at)).where(checks.c.monitor_id == monitor_id)
            )
            return first

    async def purge_deleted(self, deleted_before: datetime) -> int:
        async with self.engine.begin() as conn:
            result = await conn.execute(
                delete(monitors).where(monitors.c.deleted_at < deleted_before)
            )
            return result.rowcount  # history goes with it: ON DELETE CASCADE
