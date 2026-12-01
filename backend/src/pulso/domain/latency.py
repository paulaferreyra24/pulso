"""Response-time statistics (US-07)."""

import math
from collections.abc import Sequence
from dataclasses import dataclass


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
