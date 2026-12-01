"""API entry point: `uvicorn pulso.api.app:app`.

No authentication yet: accounts arrive in milestone M4 (US-09). Do not expose publicly before that.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncEngine

from pulso.api.schemas import (
    CheckOut,
    LatencyBucketOut,
    MonitorIn,
    MonitorOut,
    OverviewOut,
    StatusPageOut,
)
from pulso.application import use_cases as uc
from pulso.application.ports import Clock, MonitorRepository
from pulso.domain.monitor import InvalidMonitor
from pulso.infrastructure.db import make_engine
from pulso.infrastructure.repository import SqlMonitorRepository
from pulso.infrastructure.settings import Settings
from pulso.infrastructure.system import SystemClock


def create_app(engine: AsyncEngine | None = None, clock: Clock | None = None) -> FastAPI:
    owns_engine = engine is None
    db = engine or make_engine(Settings().database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if owns_engine:
            await db.dispose()

    app = FastAPI(
        title="Pulso",
        version="0.1.0",
        summary="Uptime monitoring with public status pages",
        lifespan=lifespan,
    )
    app.state.repo = SqlMonitorRepository(db)
    app.state.clock = clock or SystemClock()

    @app.exception_handler(InvalidMonitor)
    async def invalid_monitor(_: Request, exc: InvalidMonitor) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(uc.MonitorNotFound)
    async def not_found(_: Request, __: uc.MonitorNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Monitor not found."})

    _routes(app)
    return app


def _repo(request: Request) -> MonitorRepository:
    repo: MonitorRepository = request.app.state.repo
    return repo


def _clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


Repo = Annotated[MonitorRepository, Depends(_repo)]
Clk = Annotated[Clock, Depends(_clock)]


def _routes(app: FastAPI) -> None:
    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/monitors", status_code=status.HTTP_201_CREATED, tags=["monitors"])
    async def create(body: MonitorIn, repo: Repo, clock: Clk) -> MonitorOut:
        return MonitorOut.of(await uc.create_monitor(repo, clock, body.to_settings()))

    @app.get("/monitors", tags=["monitors"])
    async def list_monitors(repo: Repo) -> list[MonitorOut]:
        return [MonitorOut.of(m) for m in await repo.list_all()]

    @app.get("/monitors/{monitor_id}", tags=["monitors"])
    async def get(monitor_id: UUID, repo: Repo) -> MonitorOut:
        monitor = await repo.get(monitor_id)
        if monitor is None:
            raise uc.MonitorNotFound(monitor_id)
        return MonitorOut.of(monitor)

    @app.put("/monitors/{monitor_id}", tags=["monitors"])
    async def replace(monitor_id: UUID, body: MonitorIn, repo: Repo, clock: Clk) -> MonitorOut:
        return MonitorOut.of(await uc.update_monitor(repo, clock, monitor_id, body.to_settings()))

    @app.post("/monitors/{monitor_id}/pause", tags=["monitors"])
    async def pause(monitor_id: UUID, repo: Repo, clock: Clk) -> MonitorOut:
        return MonitorOut.of(await uc.set_paused(repo, clock, monitor_id, True))

    @app.post("/monitors/{monitor_id}/resume", tags=["monitors"])
    async def resume(monitor_id: UUID, repo: Repo, clock: Clk) -> MonitorOut:
        return MonitorOut.of(await uc.set_paused(repo, clock, monitor_id, False))

    @app.delete("/monitors/{monitor_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["monitors"])
    async def delete(monitor_id: UUID, repo: Repo) -> None:
        await uc.delete_monitor(repo, monitor_id)

    @app.get("/monitors/{monitor_id}/checks", tags=["history"])
    async def checks(
        monitor_id: UUID, repo: Repo, limit: Annotated[int, Query(ge=1, le=500)] = 50
    ) -> list[CheckOut]:
        if await repo.get(monitor_id) is None:
            raise uc.MonitorNotFound(monitor_id)
        return [CheckOut.of(c) for c in await repo.checks(monitor_id, limit)]

    @app.get("/monitors/{monitor_id}/overview", tags=["history"])
    async def overview(monitor_id: UUID, repo: Repo, clock: Clk) -> OverviewOut:
        return OverviewOut.of(await uc.monitor_overview(repo, clock, monitor_id))

    @app.get("/monitors/{monitor_id}/latency", tags=["history"])
    async def latency(
        monitor_id: UUID, repo: Repo, clock: Clk, window: Literal["24h", "7d"] = "24h"
    ) -> list[LatencyBucketOut]:
        series = await uc.latency_series(repo, clock, monitor_id, window)
        return [LatencyBucketOut.of(b) for b in series]

    @app.get("/status", tags=["public"])
    async def public_status(repo: Repo, clock: Clk) -> StatusPageOut:
        """Public status page data (US-06). Contains no monitor URLs or settings."""
        return StatusPageOut.of(await uc.status_page(repo, clock))


app = create_app()
