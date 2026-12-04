from datetime import UTC, datetime, timedelta

from pulso.domain.throttle import LOGIN_PER_EMAIL, Limit, retry_after

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
THREE_PER_MINUTE = Limit(3, timedelta(minutes=1))


def ago(**kw: float) -> datetime:
    return NOW - timedelta(**kw)


def test_allows_attempts_up_to_the_limit() -> None:
    assert retry_after([], NOW, THREE_PER_MINUTE) is None
    assert retry_after([ago(seconds=10), ago(seconds=5)], NOW, THREE_PER_MINUTE) is None


def test_refuses_the_next_one_until_the_oldest_counted_attempt_leaves_the_window() -> None:
    earlier = [ago(seconds=50), ago(seconds=20), ago(seconds=5)]
    assert retry_after(earlier, NOW, THREE_PER_MINUTE) == timedelta(seconds=10)


def test_attempts_outside_the_window_do_not_count() -> None:
    earlier = [ago(minutes=5), ago(seconds=61), ago(seconds=20), ago(seconds=5)]
    assert retry_after(earlier, NOW, THREE_PER_MINUTE) is None


def test_only_the_newest_attempts_decide_the_wait() -> None:
    earlier = [ago(seconds=55), ago(seconds=40), ago(seconds=30), ago(seconds=1)]
    # Two must leave for a third to fit: the one 40 s ago leaves in 20 s.
    assert retry_after(earlier, NOW, THREE_PER_MINUTE) == timedelta(seconds=20)


def test_never_says_retry_in_zero_seconds() -> None:
    earlier = [ago(seconds=60) + timedelta(microseconds=1)] * 3
    assert retry_after(earlier, NOW, THREE_PER_MINUTE) == timedelta(seconds=1)


def test_a_person_mistyping_a_few_times_is_never_stopped() -> None:
    earlier = [ago(minutes=m) for m in range(1, LOGIN_PER_EMAIL.attempts)]
    assert retry_after(earlier, NOW, LOGIN_PER_EMAIL) is None
