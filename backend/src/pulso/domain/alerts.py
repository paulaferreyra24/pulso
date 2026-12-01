"""What an alert says (US-05). Rendering is pure; sending is an adapter's job."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from pulso.domain.check import Outcome

OUTCOME_TEXT = {
    Outcome.UP: "up",
    Outcome.TIMEOUT: "the request timed out",
    Outcome.CONNECTION_ERROR: "the connection failed",
    Outcome.DNS_ERROR: "the domain did not resolve (DNS)",
    Outcome.TLS_ERROR: "the TLS certificate or handshake failed",
    Outcome.UNEXPECTED_STATUS: "the server answered with an unexpected status code",
    Outcome.KEYWORD_MISSING: "the page did not contain the expected keyword",
}


@dataclass(frozen=True, slots=True)
class AlertMessage:
    subject: str
    text: str


def format_duration(d: timedelta) -> str:
    """45 s, 3 min 20 s, 2 h 5 min, 1 d 4 h. Two units at most, never '0 h'."""
    total = max(0, int(d.total_seconds()))
    parts: list[str] = []
    for label, size in (("d", 86400), ("h", 3600), ("min", 60), ("s", 1)):
        n, total = divmod(total, size)
        if n or (label == "s" and not parts):
            parts.append(f"{n} {label}")
        if len(parts) == 2:
            break
    return " ".join(parts)


def _utc(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%b %d, %H:%M UTC")


def render_opened(monitor: str, url: str, started_at: datetime, cause: Outcome) -> AlertMessage:
    return AlertMessage(
        subject=f"🔴 {monitor} is down",
        text=(
            f"{monitor} is down since {_utc(started_at)}: {OUTCOME_TEXT[cause]}.\n"
            f"URL: {url}\n\nYou will get one more message when it is back up."
        ),
    )


# US-05 AC3: the resolved message says how long the incident lasted.
def render_resolved(
    monitor: str, url: str, started_at: datetime, resolved_at: datetime
) -> AlertMessage:
    return AlertMessage(
        subject=f"✅ {monitor} is back up",
        text=(
            f"{monitor} is back up at {_utc(resolved_at)}. "
            f"It was down for {format_duration(resolved_at - started_at)}.\nURL: {url}"
        ),
    )


# ── Delivery retries (ADR-0006) ──────────────────────────────────────────────

MAX_ATTEMPTS = 8
_BASE_DELAY = timedelta(seconds=30)
_MAX_DELAY = timedelta(hours=1)


def retry_delay(attempts: int) -> timedelta:
    """Exponential backoff after `attempts` failed tries: 30 s, 1 min, 2 min… capped at 1 h."""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    return min(_BASE_DELAY * (1 << min(attempts - 1, 20)), _MAX_DELAY)


def should_give_up(attempts: int) -> bool:
    return attempts >= MAX_ATTEMPTS
