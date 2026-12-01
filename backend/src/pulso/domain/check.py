"""Turning a raw probe into a check result (US-03)."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from pulso.domain.monitor import MonitorSettings


class Outcome(StrEnum):
    UP = "up"
    TIMEOUT = "timeout"
    CONNECTION_ERROR = "connection_error"
    DNS_ERROR = "dns_error"
    TLS_ERROR = "tls_error"
    UNEXPECTED_STATUS = "unexpected_status"
    KEYWORD_MISSING = "keyword_missing"

    @property
    def ok(self) -> bool:
        return self is Outcome.UP


class ProbeError(StrEnum):
    """Transport-level failures a prober can report. Mapped 1:1 to outcomes."""

    TIMEOUT = "timeout"
    CONNECTION = "connection"
    DNS = "dns"
    TLS = "tls"


@dataclass(frozen=True, slots=True)
class Probe:
    """What the prober observed. Either `error` is set, or `status_code` is."""

    latency_ms: float
    status_code: int | None = None
    body: str | None = None
    error: ProbeError | None = None


@dataclass(frozen=True, slots=True)
class CheckResult:
    checked_at: datetime
    outcome: Outcome
    latency_ms: float
    status_code: int | None = None

    @property
    def ok(self) -> bool:
        return self.outcome.ok


_ERROR_OUTCOME = {
    ProbeError.TIMEOUT: Outcome.TIMEOUT,
    ProbeError.CONNECTION: Outcome.CONNECTION_ERROR,
    ProbeError.DNS: Outcome.DNS_ERROR,
    ProbeError.TLS: Outcome.TLS_ERROR,
}


def evaluate(settings: MonitorSettings, probe: Probe, checked_at: datetime) -> CheckResult:
    """Classifies a probe. Order: transport error → status range (AC2) → keyword (AC3)."""
    if checked_at.tzinfo is None:
        raise ValueError("checked_at must be timezone-aware (CLAUDE.md §3)")

    def result(outcome: Outcome) -> CheckResult:
        return CheckResult(checked_at, outcome, probe.latency_ms, probe.status_code)

    if probe.error is not None:
        return result(_ERROR_OUTCOME[probe.error])
    if probe.status_code not in settings.expected_status:
        return result(Outcome.UNEXPECTED_STATUS)
    if settings.keyword is not None and settings.keyword not in (probe.body or ""):
        return result(Outcome.KEYWORD_MISSING)
    return result(Outcome.UP)
