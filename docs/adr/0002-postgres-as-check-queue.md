# ADR-0002: Use PostgreSQL as the check queue with `FOR UPDATE SKIP LOCKED`

- **Status:** accepted
- **Date:** 2026-12-01

## Context

Every monitor must be checked once per interval — not zero times, not twice — even if
the worker restarts or we run more than one worker.

## Decision

Each monitor row has `next_check_at`. A worker claims due monitors in a transaction:

```sql
SELECT … FROM monitors
WHERE paused = false AND next_check_at <= :now
ORDER BY next_check_at
LIMIT :batch
FOR UPDATE SKIP LOCKED;
```

and sets `next_check_at = :now + interval` in the same transaction before probing.
`SKIP LOCKED` lets several workers share the table without taking the same monitor.

## Alternatives considered

| Option                  | Why not                                                                |
| ----------------------- | ---------------------------------------------------------------------- |
| Celery beat + Redis     | Extra infrastructure; beat is a single point of failure without extras |
| In-process timer per monitor | Lost on restart; cannot scale to more than one worker            |
| `pg_cron`               | Not available on every managed PostgreSQL; logic would live in SQL      |

## Consequences

- One less service to deploy and monitor.
- A crashed worker loses at most one round of checks; the next one picks them up.
- At very large scale (tens of thousands of checks per second) a broker would be needed;
  far beyond 1.0.
