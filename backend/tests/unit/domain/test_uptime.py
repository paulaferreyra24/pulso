"""ADR-0003: uptime from incident intervals, truncated, paused time excluded."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from pulso.domain.uptime import Interval, as_percent, daily_uptime, uptime_ratio

D0 = datetime(2026, 12, 1, tzinfo=UTC)
H = timedelta(hours=1)
DAY = timedelta(days=1)


def test_no_incidents_is_full_uptime() -> None:
    assert uptime_ratio([], D0, D0 + DAY) == 1


def test_one_hour_down_in_a_day() -> None:
    r = uptime_ratio([Interval(D0 + 2 * H, D0 + 3 * H)], D0, D0 + DAY)
    assert r == Decimal(1) - Decimal(1) / Decimal(24)
    assert as_percent(r) == "95.83"


def test_incidents_are_clipped_to_the_window() -> None:
    started_yesterday = Interval(D0 - 5 * H, D0 + H)
    assert uptime_ratio([started_yesterday], D0, D0 + DAY) == uptime_ratio(
        [Interval(D0, D0 + H)], D0, D0 + DAY
    )


def test_open_incident_counts_until_the_window_end() -> None:
    r = uptime_ratio([Interval(D0 + 23 * H)], D0, D0 + DAY)
    assert as_percent(r) == "95.83"


def test_overlapping_incidents_are_counted_once() -> None:
    a = Interval(D0, D0 + 2 * H)
    b = Interval(D0 + H, D0 + 3 * H)
    assert uptime_ratio([a, b], D0, D0 + DAY) == uptime_ratio(
        [Interval(D0, D0 + 3 * H)], D0, D0 + DAY
    )


def test_paused_time_is_not_observed_us02_ac1() -> None:
    paused = [Interval(D0, D0 + 12 * H)]
    incident = [Interval(D0 + 12 * H, D0 + 18 * H)]  # 6 h down out of 12 h observed
    assert uptime_ratio(incident, D0, D0 + DAY, paused) == Decimal("0.5")


def test_downtime_while_paused_does_not_count() -> None:
    paused = [Interval(D0, D0 + 12 * H)]
    incident = [Interval(D0 + 6 * H, D0 + 13 * H)]  # only the last hour is observed
    r = uptime_ratio(incident, D0, D0 + DAY, paused)
    assert r == Decimal(1) - Decimal(1) / Decimal(12)


def test_fully_paused_window_has_no_uptime() -> None:
    assert uptime_ratio([], D0, D0 + DAY, [Interval(D0 - DAY)]) is None
    assert as_percent(None) == "—"


def test_percent_is_truncated_never_rounded_up() -> None:
    assert as_percent(Decimal("0.999999")) == "99.99"
    assert as_percent(Decimal("0.99995")) == "99.99"
    assert as_percent(Decimal(1)) == "100.00"


def test_invalid_window() -> None:
    with pytest.raises(ValueError, match="after"):
        uptime_ratio([], D0, D0)


def test_daily_bars_oldest_first_with_a_partial_today_us06_ac2() -> None:
    now = D0 + 2 * DAY + 6 * H  # third day, 06:00
    incidents = [Interval(D0 + DAY + 12 * H, D0 + DAY + 18 * H)]  # 6 h on the second day
    bars = daily_uptime(incidents, days=3, now=now)
    assert [as_percent(b) for b in bars] == ["100.00", "75.00", "100.00"]
    assert len(daily_uptime([], days=90, now=now)) == 90
