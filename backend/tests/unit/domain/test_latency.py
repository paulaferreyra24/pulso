import pytest

from pulso.domain.latency import percentile, summarize


def test_nearest_rank_percentiles() -> None:
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 50) == 50
    assert percentile(values, 95) == 95
    assert percentile(values, 100) == 100
    assert percentile([42.0], 95) == 42


def test_order_does_not_matter() -> None:
    assert percentile([300.0, 100.0, 200.0], 50) == 200


def test_summary_us07() -> None:
    s = summarize([100.0] * 95 + [900.0] * 5)
    assert s is not None
    assert (s.p50, s.p95, s.samples) == (100, 100, 100)
    assert summarize([]) is None


def test_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="empty"):
        percentile([], 50)
    with pytest.raises(ValueError, match="p must"):
        percentile([1.0], 0)
