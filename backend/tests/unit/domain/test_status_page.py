from datetime import UTC, datetime, timedelta

import pytest

from pulso.domain.incident import Status
from pulso.domain.latency import bucketize
from pulso.domain.status_page import Overall, overall_status

UP, DOWN, UNKNOWN = Status.UP, Status.DOWN, Status.UNKNOWN


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ([], Overall.OPERATIONAL),
        ([UP, UP], Overall.OPERATIONAL),
        ([UP, UNKNOWN], Overall.OPERATIONAL),
        ([UP, DOWN], Overall.PARTIAL_OUTAGE),
        ([DOWN, UNKNOWN], Overall.PARTIAL_OUTAGE),
        ([DOWN, DOWN], Overall.MAJOR_OUTAGE),
    ],
)
def test_overall_status_us06_ac1(statuses: list[Status], expected: Overall) -> None:
    assert overall_status(statuses) is expected


T0 = datetime(2026, 12, 1, tzinfo=UTC)
H = timedelta(hours=1)


def test_buckets_have_median_and_p95_and_keep_gaps_us07() -> None:
    samples = [(T0 + i * timedelta(minutes=1), float(100 + i)) for i in range(60)]
    samples += [(T0 + 2 * H, 500.0)]
    b = bucketize(samples, T0, T0 + 3 * H, 3)
    assert [x.start for x in b] == [T0, T0 + H, T0 + 2 * H]
    assert (b[0].p50, b[0].p95, b[0].samples) == (129, 156, 60)
    assert (b[1].p50, b[1].p95, b[1].samples) == (None, None, 0)  # a gap, not a zero
    assert b[2].p50 == 500


def test_samples_outside_the_window_are_ignored() -> None:
    b = bucketize([(T0 - H, 1.0), (T0 + 3 * H, 1.0)], T0, T0 + 3 * H, 3)
    assert sum(x.samples for x in b) == 0


def test_invalid_buckets() -> None:
    with pytest.raises(ValueError, match="bucket"):
        bucketize([], T0, T0, 3)
