# ADR-0003: Compute uptime from incident intervals, with thresholds against false alarms

- **Status:** accepted
- **Date:** 2026-12-01

## Context

Two questions decide whether people trust a monitor: when does a service count as down,
and how is uptime calculated? Counting failed checks makes uptime depend on the check
interval and lets a single network blip turn into a "downtime".

## Decision

1. A service is **down** only after `failure_threshold` consecutive failed checks (default 2)
   and **up** again after `recovery_threshold` consecutive successes (default 1).
2. The incident starts at the time of the **first** failed check of that run, not the one
   that crossed the threshold, so the reported duration is not shortened.
3. **Uptime** for a window is `1 − downtime / observed_time`, where downtime is the overlap
   of incidents with the window and paused time is excluded from `observed_time`.
4. Percentages are truncated, not rounded, to two decimals: 99.999% is shown as 99.99%,
   never as 100%.
5. Observation starts at the monitor's **first check**, not at its creation: before that
   nothing is known, so it is neither up nor down. A monitor never checked has no uptime (`—`).
   Added after running the system showed a monitor that was down from its first check
   reporting 84% uptime.

## Alternatives considered

| Option                       | Why not                                                     |
| ---------------------------- | ----------------------------------------------------------- |
| uptime = ok checks / checks  | Depends on interval; misses downtime between checks         |
| Alert on the first failure   | One dropped packet pages someone at 3 a.m.                   |

## Consequences

- Detection takes up to `failure_threshold` intervals (2 minutes by default); documented
  as the trade-off for no false alarms.
- Uptime numbers are comparable across monitors with different intervals.
