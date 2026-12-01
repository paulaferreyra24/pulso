# Pulso

Uptime monitoring with public status pages. Pulso checks your URLs on a schedule, opens an
incident only when a service is really down, alerts you, and publishes honest uptime numbers.

> **Status:** M3 done — dashboard, monitor detail with latency charts and a public status page, on top of the API and worker. Next: alerts and accounts (M4). See the [roadmap](docs/roadmap.md).
>
> The API has no authentication until M4: do not expose it publicly yet.

## What makes it trustworthy

- **No false alarms.** A service is down only after _N_ consecutive failed checks, and up
  again after _M_ successes. One dropped request never pages anyone.
- **Honest uptime.** Computed from incident intervals over a stated window, excluding
  paused time, truncated — 99.999% is shown as 99.99%, never 100% ([ADR-0003](docs/adr/0003-uptime-from-incidents.md)).
- **Exactly-once scheduling without a broker.** PostgreSQL is the queue
  (`FOR UPDATE SKIP LOCKED`), so several workers never check the same monitor twice
  ([ADR-0002](docs/adr/0002-postgres-as-check-queue.md)).

## Architecture

Hexagonal: a pure `domain/` (no I/O, no clock) with the rules, `application/` use cases
behind ports, and adapters for PostgreSQL, HTTP and notifications. The dependency rule is
checked by **import-linter in CI** — a wrong import fails the build. Details in
[docs/architecture.md](docs/architecture.md).

## Run it

```bash
docker compose up -d db                 # PostgreSQL on localhost:5433
cd backend
python -m venv .venv && .venv/Scripts/activate   # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
python scripts/check.py                 # format, lint, types, layer contracts, tests
alembic upgrade head                    # create the schema
uvicorn pulso.api.app:app --port 8000   # API, docs at http://localhost:8000/docs
python -m pulso.worker                  # the checker, in another terminal

cd ../frontend
npm install
npm run dev -- --port 3001              # dashboard at http://localhost:3001, status page at /status
```

## Docs

|                                      |                                                        |
| ------------------------------------ | ------------------------------------------------------ |
| [CLAUDE.md](CLAUDE.md)               | Repository rules: layers, standards, git, done         |
| [Vision](docs/vision.md)             | Problem, scope and non-goals                           |
| [User stories](docs/user-stories.md) | What it must do, with acceptance criteria              |
| [Architecture](docs/architecture.md) | Layers, a check end to end, incident state machine     |
| [Decisions](docs/adr/)               | Stack, PostgreSQL as queue, uptime rules, frontend data flow |

---

Made by [Paula Ferreyra](https://github.com/paulaferreyra24).
