from datetime import UTC, datetime, timedelta

import pytest

from pulso.domain.account import (
    InvalidAccount,
    normalize_email,
    slugify,
    validate_password,
    validate_slug,
)
from pulso.domain.alerts import format_duration, render_opened, render_resolved
from pulso.domain.check import Outcome


def test_emails_are_normalized() -> None:
    assert normalize_email("  Paula@Example.COM ") == "paula@example.com"


@pytest.mark.parametrize("bad", ["", "paula", "paula@", "@example.com", "pa ula@example.com"])
def test_invalid_emails(bad: str) -> None:
    with pytest.raises(InvalidAccount, match="valid email"):
        normalize_email(bad)


def test_password_rules_us09() -> None:
    validate_password("correct horse battery", "p@x.dev")
    with pytest.raises(InvalidAccount, match="at least 10"):
        validate_password("short", "p@x.dev")
    with pytest.raises(InvalidAccount, match="your email"):
        validate_password("paula@example.com", "Paula@example.com")


@pytest.mark.parametrize(
    ("text", "slug"),
    [
        ("Café Ñandú Labs", "cafe-nandu-labs"),
        ("  ACME -- Status!! ", "acme-status"),
        ("A", "a-status"),
        ("¡¡!!", "my-status"),
        ("x" * 60, "x" * 40),
    ],
)
def test_slugify_us10(text: str, slug: str) -> None:
    assert slugify(text) == slug
    validate_slug(slug)


@pytest.mark.parametrize("bad", ["ab", "-acme", "acme-", "ac--me", "Acme", "acme_co", "status"])
def test_invalid_slugs(bad: str) -> None:
    with pytest.raises(InvalidAccount):
        validate_slug(bad)


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(0, "0 s"), (45, "45 s"), (200, "3 min 20 s"), (7500, "2 h 5 min"), (100800, "1 d 4 h")],
)
def test_format_duration(seconds: int, text: str) -> None:
    assert format_duration(timedelta(seconds=seconds)) == text


T0 = datetime(2026, 12, 1, 14, 5, tzinfo=UTC)


def test_opened_alert_says_what_and_since_when_us05() -> None:
    m = render_opened("API", "https://api.dev", T0, Outcome.DNS_ERROR)
    assert m.subject == "🔴 API is down"
    assert "Dec 01, 14:05 UTC" in m.text
    assert "DNS" in m.text
    assert "https://api.dev" in m.text


def test_resolved_alert_includes_how_long_it_lasted_us05_ac3() -> None:
    m = render_resolved("API", "https://api.dev", T0, T0 + timedelta(minutes=12, seconds=3))
    assert m.subject == "✅ API is back up"
    assert "down for 12 min 3 s" in m.text


def test_retry_backoff_doubles_and_is_capped() -> None:
    from pulso.domain.alerts import MAX_ATTEMPTS, retry_delay, should_give_up

    assert [retry_delay(n).total_seconds() for n in (1, 2, 3, 4)] == [30, 60, 120, 240]
    assert retry_delay(20) == timedelta(hours=1)
    assert not should_give_up(MAX_ATTEMPTS - 1)
    assert should_give_up(MAX_ATTEMPTS)
    with pytest.raises(ValueError, match="at least 1"):
        retry_delay(0)
