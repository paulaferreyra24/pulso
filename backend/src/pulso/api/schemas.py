"""HTTP request and response bodies. Validation of meaning stays in the domain."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from pulso.application.models import (
    Incident,
    Monitor,
    Overview,
    Principal,
    StatusPage,
    Workspace,
)
from pulso.domain.check import CheckResult
from pulso.domain.latency import LatencyBucket
from pulso.domain.monitor import (
    DEFAULT_FAILURE_THRESHOLD,
    DEFAULT_INTERVAL_S,
    DEFAULT_RECOVERY_THRESHOLD,
    DEFAULT_TIMEOUT_S,
    MonitorSettings,
    StatusRange,
)


class MonitorIn(BaseModel):
    name: str = Field(examples=["Portfolio"])
    url: str = Field(examples=["https://paula.dev"])
    method: str = "GET"
    interval_s: int = DEFAULT_INTERVAL_S
    timeout_s: float = DEFAULT_TIMEOUT_S
    expected_status_low: int = 200
    expected_status_high: int = 399
    keyword: str | None = Field(
        default=None,
        description="Text that must appear in the response. Only the first 64 KB are read.",
    )
    failure_threshold: int = DEFAULT_FAILURE_THRESHOLD
    recovery_threshold: int = DEFAULT_RECOVERY_THRESHOLD

    def to_settings(self) -> MonitorSettings:
        """Raises domain.monitor.InvalidMonitor; the app maps it to 422."""
        return MonitorSettings(
            name=self.name,
            url=self.url,
            method=self.method.upper(),
            interval_s=self.interval_s,
            timeout_s=self.timeout_s,
            expected_status=StatusRange(self.expected_status_low, self.expected_status_high),
            keyword=self.keyword,
            failure_threshold=self.failure_threshold,
            recovery_threshold=self.recovery_threshold,
        )


class MonitorOut(BaseModel):
    id: UUID
    name: str
    url: str
    method: str
    interval_s: int
    timeout_s: float
    expected_status_low: int
    expected_status_high: int
    keyword: str | None
    failure_threshold: int
    recovery_threshold: int
    paused: bool
    status: str
    next_check_at: datetime
    created_at: datetime

    @classmethod
    def of(cls, m: Monitor) -> "MonitorOut":
        s = m.settings
        return cls(
            id=m.id,
            name=s.name,
            url=s.url,
            method=s.method,
            interval_s=s.interval_s,
            timeout_s=s.timeout_s,
            expected_status_low=s.expected_status.low,
            expected_status_high=s.expected_status.high,
            keyword=s.keyword,
            failure_threshold=s.failure_threshold,
            recovery_threshold=s.recovery_threshold,
            paused=m.paused,
            status="paused" if m.paused else m.state.status.value,
            next_check_at=m.next_check_at,
            created_at=m.created_at,
        )


class CheckOut(BaseModel):
    checked_at: datetime
    outcome: str
    ok: bool
    latency_ms: float
    status_code: int | None

    @classmethod
    def of(cls, c: CheckResult) -> "CheckOut":
        return cls(
            checked_at=c.checked_at,
            outcome=c.outcome.value,
            ok=c.ok,
            latency_ms=c.latency_ms,
            status_code=c.status_code,
        )


class IncidentOut(BaseModel):
    id: UUID
    started_at: datetime
    resolved_at: datetime | None
    duration_s: float | None
    cause: str

    @classmethod
    def of(cls, i: Incident) -> "IncidentOut":
        duration = (i.resolved_at - i.started_at).total_seconds() if i.resolved_at else None
        return cls(
            id=i.id,
            started_at=i.started_at,
            resolved_at=i.resolved_at,
            duration_s=duration,
            cause=i.cause.value,
        )


class LatencyOut(BaseModel):
    p50_ms: float
    p95_ms: float
    samples: int


class OverviewOut(BaseModel):
    monitor: MonitorOut
    uptime: dict[str, str]
    daily_uptime: list[str | None]
    latency_24h: LatencyOut | None
    recent_incidents: list[IncidentOut]

    @classmethod
    def of(cls, o: Overview) -> "OverviewOut":
        lat = o.latency_24h
        return cls(
            monitor=MonitorOut.of(o.monitor),
            uptime={"24h": o.uptime_24h, "7d": o.uptime_7d, "90d": o.uptime_90d},
            daily_uptime=o.daily,
            latency_24h=LatencyOut(p50_ms=lat.p50, p95_ms=lat.p95, samples=lat.samples)
            if lat
            else None,
            recent_incidents=[IncidentOut.of(i) for i in o.recent_incidents],
        )


class LatencyBucketOut(BaseModel):
    start: datetime
    p50_ms: float | None
    p95_ms: float | None
    samples: int

    @classmethod
    def of(cls, b: LatencyBucket) -> "LatencyBucketOut":
        return cls(start=b.start, p50_ms=b.p50, p95_ms=b.p95, samples=b.samples)


class PublicMonitorOut(BaseModel):
    """What a visitor sees: no URL, no settings (a status page must not leak internals)."""

    id: UUID
    name: str
    status: str
    uptime_24h: str
    uptime_90d: str
    daily_uptime: list[str | None]


class PublicIncidentOut(IncidentOut):
    monitor_name: str


class StatusPageOut(BaseModel):
    workspace_name: str
    overall: str
    monitors: list[PublicMonitorOut]
    incidents: list[PublicIncidentOut]

    @classmethod
    def of(cls, page: StatusPage, workspace_name: str) -> "StatusPageOut":
        return cls(
            workspace_name=workspace_name,
            overall=page.overall.value,
            monitors=[
                PublicMonitorOut(
                    id=o.monitor.id,
                    name=o.monitor.settings.name,
                    status=o.monitor.state.status.value,
                    uptime_24h=o.uptime_24h,
                    uptime_90d=o.uptime_90d,
                    daily_uptime=o.daily,
                )
                for o in page.monitors
            ],
            incidents=[
                PublicIncidentOut(
                    monitor_name=p.monitor_name, **IncidentOut.of(p.incident).model_dump()
                )
                for p in page.incidents
            ],
        )


# ── Accounts (US-09, US-10) ──────────────────────────────────────────────────


class SignUpIn(BaseModel):
    email: str
    password: str
    workspace_name: str = Field(examples=["Acme"])


class LoginIn(BaseModel):
    email: str
    password: str


class WorkspaceOut(BaseModel):
    id: UUID
    name: str
    slug: str
    alert_email: str | None
    telegram_chat_id: str | None

    @classmethod
    def of(cls, w: Workspace) -> "WorkspaceOut":
        return cls(
            id=w.id,
            name=w.name,
            slug=w.slug,
            alert_email=w.alert_email,
            telegram_chat_id=w.telegram_chat_id,
        )


class WorkspaceIn(BaseModel):
    name: str
    slug: str
    alert_email: str | None = None
    telegram_chat_id: str | None = None


class SessionOut(BaseModel):
    token: str
    expires_at: datetime


class MeOut(BaseModel):
    email: str
    workspace: WorkspaceOut

    @classmethod
    def of(cls, p: Principal) -> "MeOut":
        return cls(email=p.email, workspace=WorkspaceOut.of(p.workspace))
