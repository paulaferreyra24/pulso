"""Response-time statistics (US-07)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime


def percentile(values: Sequence[float], p: float) -> float:
    """Nearest-rank percentile, p in (0, 100]. Simple and exact on small samples."""
    if not values:
        raise ValueError("percentile of an empty sample")
    if not 0 < p <= 100:
        raise ValueError("p must be in (0, 100]")
    ordered = sorted(values)
    rank = math.ceil(p / 100 * len(ordered))
    return ordered[rank - 1]


@dataclass(frozen=True, slots=True)
class LatencySummary:
    p50: float
    p95: float
    samples: int


def summarize(values: Sequence[float]) -> LatencySummary | None:
    if not values:
        return None
    return LatencySummary(percentile(values, 50), percentile(values, 95), len(values))


@dataclass(frozen=True, slots=True)
class LatencyBucket:
    start: datetime
    p50: float | None
    p95: float | None
    samples: int


def bucketize(
    samples: Sequence[tuple[datetime, float]], start: datetime, end: datetime, buckets: int
) -> list[LatencyBucket]:
    """Splits [start, end) into equal buckets with median and p95 each (US-07 AC1).

    Empty buckets keep their slot with None values, so a chart shows gaps honestly.
    """
    if end <= start or buckets < 1:
        raise ValueError("need end > start and at least one bucket")
    width = (end - start) / buckets
    grouped: list[list[float]] = [[] for _ in range(buckets)]
    for at, value in samples:
        if start <= at < end:
            grouped[min(int((at - start) / width), buckets - 1)].append(value)
    return [
        LatencyBucket(
            start + i * width,
            percentile(vals, 50) if vals else None,
            percentile(vals, 95) if vals else None,
            len(vals),
        )
        for i, vals in enumerate(grouped)
    ]
