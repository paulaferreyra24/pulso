"""In-memory implementations of the ports, for use-case tests (CLAUDE.md §4).

They follow the same contract as the PostgreSQL adapter, which the integration tests check.
"""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pulso.application.models import Incident, Monitor, PendingAlert, Principal, Workspace
from pulso.domain.alerts import AlertMessage
from pulso.domain.check import CheckResult, Probe
from pulso.domain.incident import Event, IncidentOpened, IncidentResolved, MonitorState
from pulso.domain.monitor import MonitorSettings
from pulso.domain.uptime import Interval


class FakeClock:
    def __init__(self, start: datetime | None = None) -> None:
        self.current = start or datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.current

    def advance(self, **kw: float) -> None:
        self.current += timedelta(**kw)


class FakeProber:
    """Returns queued probes per URL; a plain 200 when the queue is empty."""

    def __init__(self) -> None:
        self.queued: dict[str, list[Probe]] = {}
        self.calls: list[str] = []

    def will_return(self, url: str, *probes: Probe) -> None:
        self.queued.setdefault(url, []).extend(probes)

    async def probe(self, settings: MonitorSettings) -> Probe:
        self.calls.append(settings.url)
        queue = self.queued.get(settings.url)
        return queue.pop(0) if queue else Probe(latency_ms=100, status_code=200)


@dataclass
class FakeChannel:
    """Records what it sends; fails the first `failures` sends."""

    sent: list[tuple[str, AlertMessage]] = field(default_factory=list)
    failures: int = 0

    async def send(self, destination: str, message: AlertMessage) -> None:
        if self.failures > 0:
            self.failures -= 1
            raise ConnectionError("SMTP down")
        self.sent.append((destination, message))


class InMemoryMonitorRepository:
    def __init__(self) -> None:
        self.monitors: dict[UUID, Monitor] = {}
        self.results: dict[UUID, list[CheckResult]] = {}
        self.incident_rows: list[Incident] = []
        self.pause_rows: dict[UUID, list[Interval]] = {}
        self.deleted_at: dict[UUID, datetime] = {}
        # Outbox: alert channels per workspace, and the rows record_check queues.
        self.channels: dict[UUID, list[tuple[str, str]]] = {}
        self.alert_rows: list[dict[str, object]] = []

    async def add(self, monitor: Monitor) -> None:
        self.monitors[monitor.id] = monitor

    async def get(self, monitor_id: UUID) -> Monitor | None:
        return self.monitors.get(monitor_id)

    async def list_all(self, workspace_id: UUID) -> list[Monitor]:
        return sorted(
            (m for m in self.monitors.values() if m.workspace_id == workspace_id),
            key=lambda m: (m.created_at, m.settings.name),
        )

    async def update_settings(
        self, monitor_id: UUID, settings: MonitorSettings, next_check_at: datetime
    ) -> None:
        m = self.monitors[monitor_id]
        self.monitors[monitor_id] = replace(m, settings=settings, next_check_at=next_check_at)

    async def set_paused(self, monitor_id: UUID, paused: bool, now: datetime) -> None:
        m = self.monitors[monitor_id]
        rows = self.pause_rows.setdefault(monitor_id, [])
        if paused:
            rows.append(Interval(now))
        elif rows and rows[-1].end is None:
            rows[-1] = Interval(rows[-1].start, now)
        next_at = m.next_check_at if paused else now
        self.monitors[monitor_id] = replace(m, paused=paused, next_check_at=next_at)

    async def delete(self, monitor_id: UUID, now: datetime) -> None:
        self.deleted_at[monitor_id] = now
        del self.monitors[monitor_id]

    async def purge_deleted(self, deleted_before: datetime) -> int:
        gone = [m for m, at in self.deleted_at.items() if at < deleted_before]
        for m in gone:
            del self.deleted_at[m]
            self.results.pop(m, None)
        return len(gone)

    async def claim_due(self, now: datetime, limit: int) -> list[Monitor]:
        due = sorted(
            (m for m in self.monitors.values() if not m.paused and m.next_check_at <= now),
            key=lambda m: m.next_check_at,
        )[:limit]
        for m in due:
            nxt = now + timedelta(seconds=m.settings.interval_s)
            self.monitors[m.id] = replace(m, next_check_at=nxt)
        return due

    async def record_check(
        self, monitor_id: UUID, result: CheckResult, state: MonitorState, events: list[Event]
    ) -> None:
        self.results.setdefault(monitor_id, []).append(result)
        self.monitors[monitor_id] = replace(self.monitors[monitor_id], state=state)
        for e in events:
            if isinstance(e, IncidentOpened):
                self.incident_rows.append(
                    Incident(
                        UUID(int=len(self.incident_rows) + 1),
                        monitor_id,
                        e.started_at,
                        None,
                        e.cause,
                    )
                )
            elif isinstance(e, IncidentResolved):
                for i, inc in enumerate(self.incident_rows):
                    if inc.monitor_id == monitor_id and inc.resolved_at is None:
                        self.incident_rows[i] = replace(inc, resolved_at=e.resolved_at)
            monitor = self.monitors[monitor_id]
            for channel, destination in self.channels.get(monitor.workspace_id, []):
                opened = isinstance(e, IncidentOpened)
                self.alert_rows.append(
                    {
                        "id": len(self.alert_rows) + 1,
                        "channel": channel,
                        "destination": destination,
                        "monitor_id": monitor_id,
                        "kind": "opened" if opened else "resolved",
                        "started_at": e.started_at,
                        "resolved_at": None if opened else e.resolved_at,  # type: ignore[union-attr]
                        "cause": e.cause if opened else None,  # type: ignore[union-attr]
                        "attempts": 0,
                        "next_attempt_at": result.checked_at,
                        "sent_at": None,
                        "failed_at": None,
                        "last_error": None,
                    }
                )

    async def incidents(self, monitor_id: UUID, since: datetime) -> list[Incident]:
        rows = [
            i
            for i in self.incident_rows
            if i.monitor_id == monitor_id and (i.resolved_at is None or i.resolved_at > since)
        ]
        return sorted(rows, key=lambda i: i.started_at, reverse=True)

    async def latency_samples(
        self, monitor_id: UUID, since: datetime
    ) -> list[tuple[datetime, float]]:
        return [
            (r.checked_at, r.latency_ms)
            for r in self.results.get(monitor_id, [])
            if r.ok and r.checked_at > since
        ]

    async def checks(self, monitor_id: UUID, limit: int) -> list[CheckResult]:
        return list(reversed(self.results.get(monitor_id, [])))[:limit]

    async def pauses(self, monitor_id: UUID, since: datetime) -> list[Interval]:
        return [p for p in self.pause_rows.get(monitor_id, []) if p.end is None or p.end > since]

    async def first_check_at(self, monitor_id: UUID) -> datetime | None:
        results = self.results.get(monitor_id)
        return results[0].checked_at if results else None


class FakeHasher:
    """Fast stand-in for Argon2 in tests. Never use outside tests."""

    def hash(self, password: str) -> str:
        return f"fake${password[::-1]}"

    def verify(self, password_hash: str, password: str) -> bool:
        return password_hash == self.hash(password)


class InMemoryAccountRepository:
    def __init__(self) -> None:
        self.accounts: dict[str, tuple[UUID, str, UUID]] = {}  # email -> (id, hash, workspace)
        self.workspaces: dict[UUID, Workspace] = {}
        self.sessions: dict[str, tuple[UUID, datetime]] = {}
        self.attempts: dict[int, tuple[str, datetime]] = {}  # id -> (key, at)
        self._next_attempt = 0

    async def create(
        self, account_id: UUID, email: str, password_hash: str, workspace: Workspace, now: datetime
    ) -> None:
        self.workspaces[workspace.id] = workspace
        self.accounts[email] = (account_id, password_hash, workspace.id)

    async def find_by_email(self, email: str) -> tuple[UUID, str] | None:
        found = self.accounts.get(email)
        return (found[0], found[1]) if found else None

    async def add_session(
        self, token_hash: str, account_id: UUID, now: datetime, expires_at: datetime
    ) -> None:
        self.sessions[token_hash] = (account_id, expires_at)

    async def principal_for(self, token_hash: str, now: datetime) -> Principal | None:
        session = self.sessions.get(token_hash)
        if session is None or session[1] <= now:
            return None
        for email, (account_id, _, ws_id) in self.accounts.items():
            if account_id == session[0]:
                return Principal(account_id, email, self.workspaces[ws_id])
        return None

    async def delete_session(self, token_hash: str) -> None:
        self.sessions.pop(token_hash, None)

    async def workspace_by_slug(self, slug: str) -> Workspace | None:
        return next((w for w in self.workspaces.values() if w.slug == slug), None)

    async def get_workspace(self, workspace_id: UUID) -> Workspace | None:
        return self.workspaces.get(workspace_id)

    async def update_workspace(self, workspace: Workspace) -> None:
        self.workspaces[workspace.id] = workspace

    async def purge_expired_sessions(self, now: datetime) -> int:
        expired = [t for t, (_, exp) in self.sessions.items() if exp <= now]
        for t in expired:
            del self.sessions[t]
        return len(expired)

    async def note_attempt(
        self, key: str, now: datetime, since: datetime
    ) -> tuple[int, list[datetime]]:
        self._next_attempt += 1
        earlier = [at for (k, at) in self.attempts.values() if k == key and at > since]
        self.attempts[self._next_attempt] = (key, now)
        return self._next_attempt, earlier

    async def forget_attempt(self, attempt_id: int) -> None:
        self.attempts.pop(attempt_id, None)

    async def clear_attempts(self, key: str) -> None:
        for attempt_id in [i for i, (k, _) in self.attempts.items() if k == key]:
            del self.attempts[attempt_id]

    async def purge_attempts(self, before: datetime) -> int:
        old = [i for i, (_, at) in self.attempts.items() if at < before]
        for attempt_id in old:
            del self.attempts[attempt_id]
        return len(old)


class InMemoryOutbox:
    """Outbox over the fake repository's queued rows, same contract as SqlAlertOutbox."""

    def __init__(self, repo: InMemoryMonitorRepository) -> None:
        self.repo = repo

    def row(self, alert_id: int) -> dict[str, object]:
        return next(r for r in self.repo.alert_rows if r["id"] == alert_id)

    async def claim_due(self, now: datetime, limit: int, lease: timedelta) -> list[PendingAlert]:
        due = [
            r
            for r in self.repo.alert_rows
            if r["sent_at"] is None and r["failed_at"] is None and r["next_attempt_at"] <= now  # type: ignore[operator]
        ][:limit]
        claimed = []
        for r in due:
            r["next_attempt_at"] = now + lease
            m = self.repo.monitors[r["monitor_id"]]  # type: ignore[index]
            claimed.append(
                PendingAlert(
                    id=r["id"],  # type: ignore[arg-type]
                    channel=r["channel"],  # type: ignore[arg-type]
                    destination=r["destination"],  # type: ignore[arg-type]
                    monitor_name=m.settings.name,
                    url=m.settings.url,
                    kind=r["kind"],  # type: ignore[arg-type]
                    started_at=r["started_at"],  # type: ignore[arg-type]
                    resolved_at=r["resolved_at"],  # type: ignore[arg-type]
                    cause=r["cause"],  # type: ignore[arg-type]
                    attempts=r["attempts"],  # type: ignore[arg-type]
                )
            )
        return claimed

    async def mark_sent(self, alert_id: int, now: datetime) -> None:
        self.row(alert_id).update(sent_at=now, last_error=None)

    async def mark_retry(
        self, alert_id: int, attempts: int, next_attempt_at: datetime, error: str
    ) -> None:
        self.row(alert_id).update(
            attempts=attempts, next_attempt_at=next_attempt_at, last_error=error
        )

    async def mark_failed(self, alert_id: int, attempts: int, now: datetime, error: str) -> None:
        self.row(alert_id).update(attempts=attempts, failed_at=now, last_error=error)
