"""Uptime from incident intervals (ADR-0003). Pure: callers pass `now`."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal


@dataclass(frozen=True, slots=True)
class Interval:
    """[start, end). `end=None` means still open; it is clipped to the window."""

    start: datetime
    end: datetime | None = None


def _overlap(i: Interval, start: datetime, end: datetime) -> timedelta:
    lo = max(i.start, start)
    hi = min(i.end or end, end)
    return max(hi - lo, timedelta(0))


def _merged_duration(intervals: Iterable[Interval], start: datetime, end: datetime) -> timedelta:
    """Total time covered by the intervals inside the window, counting overlaps once."""
    clipped = sorted(
        (max(i.start, start), min(i.end or end, end))
        for i in intervals
        if _overlap(i, start, end) > timedelta(0)
    )
    total = timedelta(0)
    cur_lo: datetime | None = None
    cur_hi: datetime | None = None
    for lo, hi in clipped:
        if cur_hi is None or lo > cur_hi:
            if cur_lo is not None and cur_hi is not None:
                total += cur_hi - cur_lo
            cur_lo, cur_hi = lo, hi
        else:
            cur_hi = max(cur_hi, hi)
    if cur_lo is not None and cur_hi is not None:
        total += cur_hi - cur_lo
    return total


def uptime_ratio(
    incidents: Iterable[Interval],
    start: datetime,
    end: datetime,
    paused: Iterable[Interval] = (),
) -> Decimal | None:
    """1 - downtime / observed time. None when nothing was observed (all paused)."""
    if end <= start:
        raise ValueError("window end must be after its start")
    paused = list(paused)
    observed = (end - start) - _merged_duration(paused, start, end)
    if observed <= timedelta(0):
        return None
    # Downtime while paused does not count (US-02 AC1): subtract the paused part of incidents.
    incidents = list(incidents)
    down = _merged_duration(incidents, start, end)
    down_while_paused = _merged_duration(
        [
            Interval(max(i.start, p.start), min(i.end or end, p.end or end))
            for i in incidents
            for p in paused
            if max(i.start, p.start) < min(i.end or end, p.end or end)
        ],
        start,
        end,
    )
    downtime = down - down_while_paused
    return Decimal(1) - Decimal(downtime.total_seconds()) / Decimal(observed.total_seconds())


def as_percent(ratio: Decimal | None) -> str:
    """Truncated, never rounded up: 0.999999 → '99.99' (ADR-0003 §4)."""
    if ratio is None:
        return "—"
    pct = (ratio * 100).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    return f"{pct:.2f}"


def daily_uptime(
    incidents: Iterable[Interval], days: int, now: datetime, paused: Iterable[Interval] = ()
) -> list[Decimal | None]:
    """Uptime per UTC day for the last `days` days, oldest first; today is partial (US-06 AC2)."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    incidents, paused = list(incidents), list(paused)
    today = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    bars: list[Decimal | None] = []
    for back in range(days - 1, -1, -1):
        day_start = today - timedelta(days=back)
        day_end = min(day_start + timedelta(days=1), now)
        bars.append(
            uptime_ratio(incidents, day_start, day_end, paused) if day_end > day_start else None
        )
    return bars
