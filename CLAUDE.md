# CLAUDE.md — Repository rules

Short, normative summary of how work is done here. It applies to people and agents alike.
Longer explanations live in [`docs/`](docs/). Where a rule says _enforced_, a tool in CI
blocks it; everything else is a convention checked in review.

> **Language.** Code, comments, docs, commit messages and branch names are in **English**.

---

## 1. What this is

**Pulso** — uptime monitoring with public status pages. Users register URLs; a worker
checks them on a schedule, opens an incident when a service goes down, alerts the owner
and shows history on a public status page.

- Scope and non-goals: [`docs/vision.md`](docs/vision.md)
- User stories with acceptance criteria: [`docs/user-stories.md`](docs/user-stories.md)
- Milestones: [`docs/roadmap.md`](docs/roadmap.md)

## 2. Architecture

Hexagonal (ports and adapters). Full reference: [`docs/architecture.md`](docs/architecture.md).

```
backend/src/pulso/
├── domain/          # pure rules: check evaluation, incident state machine, uptime, latency
├── application/     # use cases + ports.py (interfaces the use cases need)
├── infrastructure/  # adapters: PostgreSQL repositories, HTTP prober, notifiers
├── api/             # FastAPI composition root and routers
└── worker/          # check scheduler loop (second composition root)
frontend/            # Next.js dashboard and public status pages (milestone M3)
```

| #      | Rule                                                                                  | Enforced      |
| ------ | ------------------------------------------------------------------------------------- | ------------- |
| **R1** | `domain/` imports nothing from other layers and no framework (no FastAPI, SQLAlchemy, httpx) | import-linter |
| **R2** | `application/` never imports `infrastructure/`, `api/` or `worker/`                   | import-linter |
| **R3** | `infrastructure/` never imports `api/` or `worker/`                                   | import-linter |
| **R4** | Domain functions take time as a parameter (`now`); they never read the clock          | Review + tests |
| **R5** | Every incident transition is decided in `domain/`, never in SQL or in a router        | Review        |

Why: what makes a monitor trustworthy — when a service counts as down, when it recovers,
how uptime is computed — is pure logic. Keeping it free of I/O makes every rule testable
in milliseconds.

## 3. Code standards

- Python 3.12, type hints everywhere, `mypy --strict` clean. No `Any` without a comment.
- Domain objects are frozen dataclasses; state changes return new values.
- Times are timezone-aware UTC (`datetime` with `tzinfo=UTC`). Naive datetimes are a bug.
- Thresholds and limits live in `domain/` constants or in the monitor's own settings.
- `ruff format` and `ruff check` decide style; review does not.

## 4. Tests

- Unit tests for every rule in `domain/` and every use case (with in-memory fakes of the ports).
- Integration tests for adapters run against a real PostgreSQL (Docker); they are marked
  `integration` and run in CI.
- A bug fix starts with a failing test that reproduces it.

## 5. Git workflow

- `main` = released. `develop` = integration. Short branches off `develop`:
  `feat/<area>-<what>`, `fix/<area>-<what>`, `docs/<what>`, `chore/<what>`.
- Never commit directly to `main` or `develop`; merge through a Pull Request with CI green.
- **Conventional Commits**: `type(scope): imperative summary`.
  Scopes: `domain`, `app`, `infra`, `api`, `worker`, `web`, `docs`, `ci`.

## 6. Decisions

Hard-to-reverse choices get an ADR in [`docs/adr/`](docs/adr/) from `0000-template.md`.
An accepted ADR is not reopened in review; a new ADR supersedes it.

## 7. Definition of done

- [ ] Acceptance criteria met and checked by running the system, not only the tests
- [ ] `python scripts/check.py` passes in `backend/` (format, lint, types, layer contracts, tests)
- [ ] `npm run check` passes in `frontend/` (route types, typecheck, lint, unit tests)
- [ ] Docs and ADRs updated if behaviour, architecture or a decision changed
