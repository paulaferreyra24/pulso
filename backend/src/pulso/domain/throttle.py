"""How many sign-in and sign-up attempts are allowed (ADR-0007).

Pure: the caller passes the attempts it has seen and the time.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Limit:
    attempts: int
    window: timedelta


# Guessing one account's password: 10 tries per 15 minutes. Low enough that a 10-character
# minimum password cannot be guessed, high enough that a person mistyping is never stopped
# for long, and that locking someone out on purpose costs only 15 minutes.
LOGIN_PER_EMAIL = Limit(10, timedelta(minutes=15))
# Trying many accounts from one address.
LOGIN_PER_ADDRESS = Limit(30, timedelta(minutes=15))
# Creating accounts, each of which costs an Argon2 hash.
SIGNUP_PER_ADDRESS = Limit(10, timedelta(hours=1))
# Attempts are kept a little longer than the longest window, then purged.
ATTEMPTS_KEPT = timedelta(days=1)


def retry_after(earlier: Sequence[datetime], now: datetime, limit: Limit) -> timedelta | None:
    """None if one more attempt at `now` is allowed, given the `earlier` allowed attempts;
    otherwise how long until it would be. Refused attempts are not counted, so trying while
    refused does not extend the wait."""
    recent = sorted((at for at in earlier if at > now - limit.window), reverse=True)
    if len(recent) < limit.attempts:
        return None
    # Allowed again once the oldest of the `attempts` newest leaves the window.
    wait = recent[limit.attempts - 1] + limit.window - now
    return max(wait, timedelta(seconds=1))
