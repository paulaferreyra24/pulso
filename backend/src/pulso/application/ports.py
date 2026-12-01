"""Interfaces the use cases need. Adapters in infrastructure/ implement them."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from pulso.application.models import Incident, Monitor, Principal, Workspace
from pulso.domain.check import CheckResult, Probe
from pulso.domain.incident import Event, MonitorState
from pulso.domain.monitor import MonitorSettings
from pulso.domain.uptime import Interval


class Clock(Protocol):
    def now(self) -> datetime: ...


class Prober(Protocol):
    async def probe(self, settings: MonitorSettings) -> Probe:
        """Performs one request. Never raises for network problems: they are a Probe.error."""
        ...


class Notifier(Protocol):
    async def notify(self, monitor: Monitor, event: Event) -> None: ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool: ...


class AccountRepository(Protocol):
    async def create(
        self, account_id: UUID, email: str, password_hash: str, workspace: Workspace, now: datetime
    ) -> None:
        """Creates the workspace and its owner account together."""
        ...

    async def find_by_email(self, email: str) -> tuple[UUID, str] | None:
        """(account id, password hash) for a normalized email."""
        ...

    async def add_session(
        self, token_hash: str, account_id: UUID, now: datetime, expires_at: datetime
    ) -> None: ...

    async def principal_for(self, token_hash: str, now: datetime) -> Principal | None:
        """The session's account and workspace, if the session exists and has not expired."""
        ...

    async def delete_session(self, token_hash: str) -> None: ...

    async def workspace_by_slug(self, slug: str) -> Workspace | None: ...

    async def get_workspace(self, workspace_id: UUID) -> Workspace | None: ...

    async def update_workspace(self, workspace: Workspace) -> None: ...


class MonitorRepository(Protocol):
    async def add(self, monitor: Monitor) -> None: ...

    async def get(self, monitor_id: UUID) -> Monitor | None:
        """Any workspace's monitor; use cases check ownership."""
        ...

    async def list_all(self, workspace_id: UUID) -> list[Monitor]: ...

    async def update_settings(
        self, monitor_id: UUID, settings: MonitorSettings, next_check_at: datetime
    ) -> None: ...

    async def set_paused(self, monitor_id: UUID, paused: bool, now: datetime) -> None:
        """Also opens or closes the pause interval used by uptime (US-02 AC1)."""
        ...

    async def delete(self, monitor_id: UUID) -> None: ...

    async def claim_due(self, now: datetime, limit: int) -> list[Monitor]:
        """Atomically takes up to `limit` due, unpaused monitors and moves each one's
        `next_check_at` to `now + interval`, so no other worker takes it (ADR-0002)."""
        ...

    async def record_check(
        self, monitor_id: UUID, result: CheckResult, state: MonitorState, events: list[Event]
    ) -> None:
        """Stores the check, the new state and opens/resolves incidents, in one transaction."""
        ...

    async def incidents(self, monitor_id: UUID, since: datetime) -> list[Incident]:
        """Incidents that were open at any time after `since`, newest first."""
        ...

    async def latency_samples(
        self, monitor_id: UUID, since: datetime
    ) -> list[tuple[datetime, float]]:
        """(checked_at, latency_ms) of successful checks after `since`, oldest first."""
        ...

    async def checks(self, monitor_id: UUID, limit: int) -> list[CheckResult]:
        """Most recent checks first."""
        ...

    async def pauses(self, monitor_id: UUID, since: datetime) -> list[Interval]: ...

    async def first_check_at(self, monitor_id: UUID) -> datetime | None:
        """Time of the monitor's first check: observation starts there (ADR-0003)."""
        ...
