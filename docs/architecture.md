# Architecture

## Context

```
   Owner ──▶ Web (Next.js) ──▶ API (FastAPI) ──┐
 Visitor ──▶ Status page ─────▶                │
                                               ▼
                                         PostgreSQL ◀── Worker ──▶ monitored URLs
                                                          │
                                                          └──▶ Email / Telegram
```

Two processes share one database: the **API** serves the dashboard, the status pages and
the public API; the **worker** runs the checks and the alerts. There is no message broker:
PostgreSQL is the queue ([ADR-0002](adr/0002-postgres-as-check-queue.md)).

## Layers (backend)

```
          api/  worker/            composition roots: wire adapters into use cases
              │    │
              ▼    ▼
        infrastructure/            PostgreSQL repositories, HTTP prober, notifiers
              │
              ▼
         application/              use cases + ports (Protocols)
              │
              ▼
           domain/                 pure rules, no I/O, no clock
```

Rules R1–R5 in [`CLAUDE.md`](../CLAUDE.md). R1–R3 are contracts in `backend/pyproject.toml`
checked by import-linter in CI.

| Layer            | Owns                                                                 |
| ---------------- | -------------------------------------------------------------------- |
| `domain/`        | `Monitor` settings, `evaluate` (probe → check result), `MonitorState` and `transition` (incident state machine), `uptime`, latency percentiles, scheduling |
| `application/`   | `RunDueChecks`, `CreateMonitor`, `GetStatusPage`, …; ports: `MonitorRepository`, `Prober`, `Notifier`, `Clock` |
| `infrastructure/`| SQLAlchemy models and repositories, `HttpxProber`, email and Telegram notifiers |
| `api/`, `worker/`| FastAPI routers and dependency wiring; the worker loop                |

## A check, end to end

```
worker loop
  └─ RunDueChecks(now)
       ├─ repo.claim_due(now, limit)        SELECT … FOR UPDATE SKIP LOCKED
       ├─ prober.probe(monitor)             HTTP request with timeout → raw Probe
       ├─ evaluate(monitor, probe)          domain: Probe → CheckResult (outcome)
       ├─ transition(state, result, now)    domain: new MonitorState + events
       ├─ repo.save(result, state, events)  one transaction; schedules next_check_at
       └─ notifier.send(events)             IncidentOpened / IncidentResolved
```

## Incident state machine (domain)

```
              failures ≥ failure_threshold
   UP ───────────────────────────────────────▶ DOWN   (emits IncidentOpened)
    ▲                                             │
    └───────── successes ≥ recovery_threshold ────┘   (emits IncidentResolved)

 UNKNOWN (new monitor): first success → UP; failures count towards DOWN as from UP.
```

Counters reset on every change of direction, so a single failure between successes
never opens an incident (US-04 AC3).

## Uptime

`uptime(window) = 1 − downtime_in_window / (window − paused_time_in_window)`, where downtime is
the overlap of each incident with the window. Computed from incidents, not by counting
checks, so it does not depend on the check interval ([ADR-0003](adr/0003-uptime-from-incidents.md)).
