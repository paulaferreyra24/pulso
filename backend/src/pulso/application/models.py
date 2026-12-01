"""Records the use cases read and write. Plain data; persistence is an adapter's job."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pulso.domain.check import CheckResult, Outcome
from pulso.domain.incident import MonitorState
from pulso.domain.latency import LatencySummary
from pulso.domain.monitor import MonitorSettings
from pulso.domain.status_page import Overall


@dataclass(frozen=True, slots=True)
class Workspace:
    id: UUID
    name: str
    slug: str
    alert_email: str | None
    telegram_chat_id: str | None


@dataclass(frozen=True, slots=True)
class Principal:
    """Who is calling: resolved from a session token on every authenticated request."""

    account_id: UUID
    email: str
    workspace: Workspace


@dataclass(frozen=True, slots=True)
class SessionToken:
    token: str  # shown once to the caller; only its SHA-256 is stored (ADR-0005)
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class Monitor:
    id: UUID
    workspace_id: UUID
    settings: MonitorSettings
    state: MonitorState
    paused: bool
    next_check_at: datetime
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PendingAlert:
    """One outbox row: one incident transition for one channel (ADR-0006)."""

    id: int
    channel: str  # "email" | "telegram"
    destination: str
    monitor_name: str
    url: str
    kind: str  # "opened" | "resolved"
    started_at: datetime
    resolved_at: datetime | None
    cause: Outcome | None
    attempts: int


@dataclass(frozen=True, slots=True)
class Incident:
    id: UUID
    monitor_id: UUID
    started_at: datetime
    resolved_at: datetime | None
    cause: Outcome


@dataclass(frozen=True, slots=True)
class StoredCheck:
    monitor_id: UUID
    result: CheckResult


@dataclass(frozen=True, slots=True)
class PublicIncident:
    """An incident as shown on a public page: the monitor's name, never its URL."""

    monitor_name: str
    incident: Incident


@dataclass(frozen=True, slots=True)
class StatusPage:
    overall: Overall
    monitors: list["Overview"]
    incidents: list[PublicIncident]


@dataclass(frozen=True, slots=True)
class Overview:
    """What a dashboard or status page shows for one monitor (US-06, US-07)."""

    monitor: Monitor
    uptime_24h: str
    uptime_7d: str
    uptime_90d: str
    daily: list[str | None]  # 90 bars, oldest first; percent string or None (no data)
    latency_24h: LatencySummary | None
    recent_incidents: list[Incident]
