"""API entry point: `uvicorn pulso.api.app:app`.

Authentication (ADR-0005): `Authorization: Bearer <session token>` on every route except
sign-up, login, health, the public status page and the badge.
"""

import math
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, Query, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncEngine

from pulso.api.badge import uptime_badge
from pulso.api.schemas import (
    CheckOut,
    LatencyBucketOut,
    LoginIn,
    MeOut,
    MonitorIn,
    MonitorOut,
    OverviewOut,
    SessionOut,
    SignUpIn,
    StatusPageOut,
    WorkspaceIn,
    WorkspaceOut,
)
from pulso.application import accounts as acc
from pulso.application import use_cases as uc
from pulso.application.models import Principal
from pulso.application.ports import AccountRepository, Clock, MonitorRepository, PasswordHasher
from pulso.domain.account import InvalidAccount
from pulso.domain.monitor import InvalidMonitor
from pulso.infrastructure.account_repository import SqlAccountRepository
from pulso.infrastructure.db import make_engine
from pulso.infrastructure.hasher import Argon2Hasher
from pulso.infrastructure.repository import SqlMonitorRepository
from pulso.infrastructure.settings import Settings
from pulso.infrastructure.system import SystemClock


def create_app(
    engine: AsyncEngine | None = None,
    clock: Clock | None = None,
    hasher: PasswordHasher | None = None,
) -> FastAPI:
    owns_engine = engine is None
    db = engine or make_engine(Settings().database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if owns_engine:
            await db.dispose()

    app = FastAPI(
        title="Pulso",
        version="0.2.0",
        summary="Uptime monitoring with public status pages",
        lifespan=lifespan,
    )
    app.state.repo = SqlMonitorRepository(db)
    app.state.accounts = SqlAccountRepository(db)
    app.state.clock = clock or SystemClock()
    app.state.hasher = hasher or Argon2Hasher()

    @app.exception_handler(InvalidMonitor)
    @app.exception_handler(InvalidAccount)
    async def invalid_input(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(uc.MonitorNotFound)
    async def not_found(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Not found."})

    @app.exception_handler(acc.NotAuthenticated)
    async def unauthenticated(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=401,
            content={"detail": "Sign in to continue."},
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(acc.TooManyAttempts)
    async def too_many(_: Request, exc: Exception) -> JSONResponse:
        wait = exc.wait if isinstance(exc, acc.TooManyAttempts) else timedelta(minutes=1)
        seconds = max(1, math.ceil(wait.total_seconds()))
        minutes = math.ceil(seconds / 60)
        when = "in a minute" if minutes == 1 else f"in {minutes} minutes"
        return JSONResponse(
            status_code=429,
            content={"detail": f"Too many attempts. Try again {when}."},
            headers={"Retry-After": str(seconds)},
        )

    @app.exception_handler(acc.InvalidCredentials)
    async def bad_credentials(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse(status_code=401, content={"detail": "Wrong email or password."})

    _routes(app)
    return app


# ── Dependencies ─────────────────────────────────────────────────────────────


def _repo(request: Request) -> MonitorRepository:
    repo: MonitorRepository = request.app.state.repo
    return repo


def _accounts(request: Request) -> AccountRepository:
    accounts: AccountRepository = request.app.state.accounts
    return accounts


def _clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


def _hasher(request: Request) -> PasswordHasher:
    hasher: PasswordHasher = request.app.state.hasher
    return hasher


def _client_address(request: Request) -> str | None:
    """The caller's address. Behind the web server and the reverse proxy it comes from
    `X-Forwarded-For`, which uvicorn honours only from `--forwarded-allow-ips` (ADR-0007)."""
    return request.client.host if request.client else None


def _bearer(authorization: Annotated[str | None, Header()] = None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


Repo = Annotated[MonitorRepository, Depends(_repo)]
Accounts = Annotated[AccountRepository, Depends(_accounts)]
Clk = Annotated[Clock, Depends(_clock)]
Hasher = Annotated[PasswordHasher, Depends(_hasher)]
Token = Annotated[str | None, Depends(_bearer)]
Address = Annotated[str | None, Depends(_client_address)]


async def _principal(accounts: Accounts, clock: Clk, token: Token) -> Principal:
    return await acc.authenticate(accounts, clock, token)


Me = Annotated[Principal, Depends(_principal)]


def _routes(app: FastAPI) -> None:
    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    # ── Accounts ────────────────────────────────────────────────────────────
    @app.post("/auth/signup", status_code=status.HTTP_201_CREATED, tags=["auth"])
    async def signup(
        body: SignUpIn, accounts: Accounts, hasher: Hasher, clock: Clk, address: Address
    ) -> SessionOut:
        s = await acc.sign_up(
            accounts, hasher, clock, body.email, body.password, body.workspace_name, address
        )
        return SessionOut(token=s.token, expires_at=s.expires_at)

    @app.post("/auth/login", tags=["auth"])
    async def login(
        body: LoginIn, accounts: Accounts, hasher: Hasher, clock: Clk, address: Address
    ) -> SessionOut:
        s = await acc.sign_in(accounts, hasher, clock, body.email, body.password, address)
        return SessionOut(token=s.token, expires_at=s.expires_at)

    @app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT, tags=["auth"])
    async def logout(me: Me, accounts: Accounts, token: Token) -> None:
        await acc.sign_out(accounts, token or "")

    @app.get("/me", tags=["auth"])
    async def whoami(me: Me) -> MeOut:
        return MeOut.of(me)

    @app.put("/workspace", tags=["auth"])
    async def update_workspace(body: WorkspaceIn, me: Me, accounts: Accounts) -> WorkspaceOut:
        ws = await acc.update_workspace(
            accounts, me, body.name, body.slug, body.alert_email, body.telegram_chat_id
        )
        return WorkspaceOut.of(ws)

    # ── Monitors (always scoped to the caller's workspace) ─────────────────
    @app.post("/monitors", status_code=status.HTTP_201_CREATED, tags=["monitors"])
    async def create(body: MonitorIn, me: Me, repo: Repo, clock: Clk) -> MonitorOut:
        m = await uc.create_monitor(repo, clock, me.workspace.id, body.to_settings())
        return MonitorOut.of(m)

    @app.get("/monitors", tags=["monitors"])
    async def list_monitors(me: Me, repo: Repo) -> list[MonitorOut]:
        return [MonitorOut.of(m) for m in await repo.list_all(me.workspace.id)]

    @app.get("/monitors/{monitor_id}", tags=["monitors"])
    async def get(monitor_id: UUID, me: Me, repo: Repo) -> MonitorOut:
        return MonitorOut.of(await uc.get_monitor(repo, me.workspace.id, monitor_id))

    @app.put("/monitors/{monitor_id}", tags=["monitors"])
    async def replace(
        monitor_id: UUID, body: MonitorIn, me: Me, repo: Repo, clock: Clk
    ) -> MonitorOut:
        m = await uc.update_monitor(repo, clock, me.workspace.id, monitor_id, body.to_settings())
        return MonitorOut.of(m)

    @app.post("/monitors/{monitor_id}/pause", tags=["monitors"])
    async def pause(monitor_id: UUID, me: Me, repo: Repo, clock: Clk) -> MonitorOut:
        return MonitorOut.of(await uc.set_paused(repo, clock, me.workspace.id, monitor_id, True))

    @app.post("/monitors/{monitor_id}/resume", tags=["monitors"])
    async def resume(monitor_id: UUID, me: Me, repo: Repo, clock: Clk) -> MonitorOut:
        return MonitorOut.of(await uc.set_paused(repo, clock, me.workspace.id, monitor_id, False))

    @app.delete("/monitors/{monitor_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["monitors"])
    async def delete(monitor_id: UUID, me: Me, repo: Repo, clock: Clk) -> None:
        await uc.delete_monitor(repo, clock, me.workspace.id, monitor_id)

    @app.get("/monitors/{monitor_id}/checks", tags=["history"])
    async def checks(
        monitor_id: UUID, me: Me, repo: Repo, limit: Annotated[int, Query(ge=1, le=500)] = 50
    ) -> list[CheckOut]:
        results = await uc.recent_checks(repo, me.workspace.id, monitor_id, limit)
        return [CheckOut.of(c) for c in results]

    @app.get("/monitors/{monitor_id}/overview", tags=["history"])
    async def overview(monitor_id: UUID, me: Me, repo: Repo, clock: Clk) -> OverviewOut:
        return OverviewOut.of(await uc.monitor_overview(repo, clock, me.workspace.id, monitor_id))

    @app.get("/monitors/{monitor_id}/latency", tags=["history"])
    async def latency(
        monitor_id: UUID,
        me: Me,
        repo: Repo,
        clock: Clk,
        window: Literal["24h", "7d"] = "24h",
    ) -> list[LatencyBucketOut]:
        series = await uc.latency_series(repo, clock, me.workspace.id, monitor_id, window)
        return [LatencyBucketOut.of(b) for b in series]

    # ── Public ──────────────────────────────────────────────────────────────
    @app.get("/status/{slug}", tags=["public"])
    async def public_status(slug: str, accounts: Accounts, repo: Repo, clock: Clk) -> StatusPageOut:
        """Public status page (US-06). Contains no monitor URLs or settings."""
        ws = await accounts.workspace_by_slug(slug.lower())
        if ws is None:
            raise uc.MonitorNotFound(slug)
        return StatusPageOut.of(await uc.status_page(repo, clock, ws.id), ws.name)

    @app.get("/badge/{monitor_id}.svg", tags=["public"], response_class=Response)
    async def badge(monitor_id: UUID, repo: Repo, clock: Clk) -> Response:
        """Uptime badge for READMEs (US-08). Cached for five minutes."""
        value = await uc.badge_uptime(repo, clock, monitor_id)
        return Response(
            uptime_badge(value),
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=300"},
        )


app = create_app()
