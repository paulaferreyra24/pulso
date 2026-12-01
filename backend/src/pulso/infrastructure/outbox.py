"""PostgreSQL alert outbox (ADR-0006): queueing inside record_check, claiming for delivery."""

from datetime import datetime, timedelta

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from pulso.application.models import PendingAlert
from pulso.domain.check import Outcome
from pulso.domain.incident import Event, IncidentOpened
from pulso.infrastructure.tables import alerts, monitors

# One row per configured channel of the monitor's workspace, captured at event time.
_QUEUE = text(
    """
    INSERT INTO alerts (monitor_id, channel, destination, kind, started_at, resolved_at, cause,
                        created_at, next_attempt_at)
    SELECT m.id, c.channel, c.destination, :kind, :started_at, :resolved_at, :cause, :now, :now
    FROM monitors m
    JOIN workspaces w ON w.id = m.workspace_id
    CROSS JOIN LATERAL (VALUES ('email', w.alert_email), ('telegram', w.telegram_chat_id))
         AS c(channel, destination)
    WHERE m.id = :monitor_id AND c.destination IS NOT NULL
    """
)


async def queue_alerts(
    conn: AsyncConnection, monitor_id: object, event: Event, now: datetime
) -> None:
    """Called by the monitor repository inside record_check's transaction."""
    opened = isinstance(event, IncidentOpened)
    await conn.execute(
        _QUEUE,
        {
            "monitor_id": monitor_id,
            "kind": "opened" if opened else "resolved",
            "started_at": event.started_at,
            "resolved_at": None if opened else event.resolved_at,  # type: ignore[union-attr]
            "cause": event.cause.value if opened else None,  # type: ignore[union-attr]
            "now": now,
        },
    )


class SqlAlertOutbox:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def claim_due(self, now: datetime, limit: int, lease: timedelta) -> list[PendingAlert]:
        async with self.engine.begin() as conn:
            rows = (
                (
                    await conn.execute(
                        select(alerts, monitors.c.name, monitors.c.url)
                        .join(monitors, monitors.c.id == alerts.c.monitor_id)
                        .where(
                            alerts.c.sent_at.is_(None),
                            alerts.c.failed_at.is_(None),
                            alerts.c.next_attempt_at <= now,
                        )
                        .order_by(alerts.c.next_attempt_at, alerts.c.id)
                        .limit(limit)
                        .with_for_update(of=alerts, skip_locked=True)
                    )
                )
                .mappings()
                .all()
            )
            if rows:
                await conn.execute(
                    update(alerts)
                    .where(alerts.c.id.in_([r["id"] for r in rows]))
                    .values(next_attempt_at=now + lease)
                )
        return [
            PendingAlert(
                id=r["id"],
                channel=r["channel"],
                destination=r["destination"],
                monitor_name=r["name"],
                url=r["url"],
                kind=r["kind"],
                started_at=r["started_at"],
                resolved_at=r["resolved_at"],
                cause=Outcome(r["cause"]) if r["cause"] else None,
                attempts=r["attempts"],
            )
            for r in rows
        ]

    async def mark_sent(self, alert_id: int, now: datetime) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                update(alerts).where(alerts.c.id == alert_id).values(sent_at=now, last_error=None)
            )

    async def mark_retry(
        self, alert_id: int, attempts: int, next_attempt_at: datetime, error: str
    ) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                update(alerts)
                .where(alerts.c.id == alert_id)
                .values(attempts=attempts, next_attempt_at=next_attempt_at, last_error=error)
            )

    async def mark_failed(self, alert_id: int, attempts: int, now: datetime, error: str) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                update(alerts)
                .where(alerts.c.id == alert_id)
                .values(attempts=attempts, failed_at=now, last_error=error)
            )
