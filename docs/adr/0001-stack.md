# ADR-0001: Python + FastAPI + PostgreSQL backend, Next.js frontend, hexagonal layers

- **Status:** accepted
- **Date:** 2026-12-01

## Context

Pulso is I/O bound: thousands of HTTP requests with timeouts, a database and a few
notification APIs. The rules that decide "down" and "recovered" must be easy to test in
isolation. It must be cheap to host.

## Decision

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async) with asyncpg,
  Alembic for migrations, httpx for probes. One codebase, two entry points: `api` and `worker`.
- **Database:** PostgreSQL 16, also used as the check queue (ADR-0002).
- **Frontend:** Next.js (milestone M3), talking to the API over HTTP only.
- **Hexagonal layers** with import-linter contracts so the dependency rule fails CI, not review.
- **Quality:** ruff (format + lint), mypy `--strict`, pytest (+ pytest-asyncio).

## Alternatives considered

| Option                         | Why not                                                                 |
| ------------------------------ | ----------------------------------------------------------------------- |
| Node/NestJS backend            | Fine, but the author's other portfolio game is already TypeScript; Python shows range and matches her production experience |
| Celery + Redis for checks      | An extra service to run and pay for; PostgreSQL can do it (ADR-0002)    |
| A single Next.js app (API routes) | Long-running worker and connection pooling fit poorly in serverless routes |

## Consequences

- Async everywhere: one worker can keep hundreds of checks in flight.
- Two composition roots (`api/`, `worker/`) share the same use cases.
