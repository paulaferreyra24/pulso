"""Monitor settings and their validation (US-01)."""

from dataclasses import dataclass, field
from urllib.parse import urlparse

MIN_INTERVAL_S = 30
MAX_INTERVAL_S = 24 * 60 * 60
DEFAULT_INTERVAL_S = 60
DEFAULT_TIMEOUT_S = 10.0
MAX_TIMEOUT_S = 30.0
DEFAULT_FAILURE_THRESHOLD = 2
DEFAULT_RECOVERY_THRESHOLD = 1
ALLOWED_METHODS = frozenset({"GET", "HEAD", "POST"})


class InvalidMonitor(ValueError):
    """A monitor setting is not acceptable. The message is safe to show to the user."""


@dataclass(frozen=True, slots=True)
class StatusRange:
    """Inclusive range of HTTP status codes that count as success."""

    low: int = 200
    high: int = 399

    def __contains__(self, code: object) -> bool:
        return isinstance(code, int) and self.low <= code <= self.high


@dataclass(frozen=True, slots=True)
class MonitorSettings:
    name: str
    url: str
    method: str = "GET"
    interval_s: int = DEFAULT_INTERVAL_S
    timeout_s: float = DEFAULT_TIMEOUT_S
    expected_status: StatusRange = field(default_factory=StatusRange)
    keyword: str | None = None
    failure_threshold: int = DEFAULT_FAILURE_THRESHOLD
    recovery_threshold: int = DEFAULT_RECOVERY_THRESHOLD

    def __post_init__(self) -> None:
        validate(self)


def validate(s: MonitorSettings) -> None:
    """Raises InvalidMonitor with a user-facing message (US-01 AC2)."""
    if not s.name.strip():
        raise InvalidMonitor("Give the monitor a name.")
    if len(s.name) > 80:
        raise InvalidMonitor("The name can have at most 80 characters.")
    parsed = urlparse(s.url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise InvalidMonitor("The URL must start with http:// or https:// and include a host.")
    if s.method not in ALLOWED_METHODS:
        raise InvalidMonitor(f"Method must be one of {', '.join(sorted(ALLOWED_METHODS))}.")
    if not MIN_INTERVAL_S <= s.interval_s <= MAX_INTERVAL_S:
        raise InvalidMonitor(f"The interval must be between {MIN_INTERVAL_S} s and 24 h.")
    if not 0 < s.timeout_s <= MAX_TIMEOUT_S:
        raise InvalidMonitor(f"The timeout must be between 0 and {MAX_TIMEOUT_S:g} s.")
    if s.timeout_s >= s.interval_s:
        raise InvalidMonitor("The timeout must be shorter than the interval.")
    r = s.expected_status
    if not 100 <= r.low <= r.high <= 599:
        raise InvalidMonitor("Expected status must be a range within 100-599.")
    if s.keyword is not None and not s.keyword.strip():
        raise InvalidMonitor("The keyword cannot be blank; leave it out instead.")
    if not 1 <= s.failure_threshold <= 10 or not 1 <= s.recovery_threshold <= 10:
        raise InvalidMonitor("Thresholds must be between 1 and 10 checks.")
