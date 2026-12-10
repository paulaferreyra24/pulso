# Pulso

Uptime monitoring with public status pages. Pulso checks your URLs on a schedule, opens an
incident only when a service is really down, alerts you, and publishes honest uptime numbers.

> **Status:** M4 done — accounts, per-workspace public status pages, uptime badges and email/Telegram alerts. Next: deploy (1.0). See the [roadmap](docs/roadmap.md).

## What makes it trustworthy

- **No false alarms.** A service is down only after _N_ consecutive failed checks, and up
  again after _M_ successes. One dropped request never pages anyone.
- **Honest uptime.** Computed from incident intervals over a stated window, excluding
  paused time, truncated — 99.999% is shown as 99.99%, never 100% ([ADR-0003](docs/adr/0003-uptime-from-incidents.md)).
- **Alerts that are never lost.** The alert is written in the same transaction as the incident
  and delivered from an outbox with retries and backoff, one row per channel, so a failing
  Telegram never resends the email ([ADR-0006](docs/adr/0006-alert-outbox.md)).
- **Accounts done carefully.** Argon2id, session tokens stored only as hashes and kept in an
  httpOnly cookie, no account enumeration, and other workspaces' monitors answer 404
  ([ADR-0005](docs/adr/0005-accounts-and-sessions.md)). Sign-in and sign-up attempts are
  limited per account and per visitor, counted in PostgreSQL so every API process agrees
  ([ADR-0007](docs/adr/0007-sign-in-throttling.md)).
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
docker compose up -d                    # PostgreSQL on :5433, Mailpit (emails) on :8025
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

## Container images

`backend/Dockerfile` builds one image for the API and the worker: by default it applies the
migrations and serves the API on :8000; `python -m pulso.worker` runs the worker. Set
`PULSO_FORWARDED_ALLOW_IPS` to the proxies whose `X-Forwarded-For` the API may believe
(ADR-0007). `frontend/Dockerfile` serves the dashboard on :3000; it needs `PULSO_API_URL` and
`PULSO_PUBLIC_API_URL`. The production setup lives in the separate `deploy` repository.

`render/Dockerfile` (built from the repository root) runs the API, the worker and the
dashboard in a single container behind Caddy, for hosts that run one container per service
(Render's free plan). It needs only `DATABASE_URL`, a `postgresql://` address that it turns
into the asyncpg one. On a host that puts idle services to sleep, nothing is checked while the
service sleeps.

## Docs

|                                      |                                                        |
| ------------------------------------ | ------------------------------------------------------ |
| [CLAUDE.md](CLAUDE.md)               | Repository rules: layers, standards, git, done         |
| [Vision](docs/vision.md)             | Problem, scope and non-goals                           |
| [User stories](docs/user-stories.md) | What it must do, with acceptance criteria              |
| [Architecture](docs/architecture.md) | Layers, a check end to end, incident state machine     |
| [Decisions](docs/adr/)               | Stack, PostgreSQL as queue, uptime rules, frontend data flow, sessions, alert outbox |

---

Made by [Paula Ferreyra](https://github.com/paulaferreyra24).
