"""Worker entry point: `python -m pulso.worker`. Checks due monitors in a loop (ADR-0002)."""

import asyncio
import contextlib
import logging

import httpx

from pulso.application.use_cases import run_due_checks
from pulso.infrastructure.db import make_engine
from pulso.infrastructure.prober import HttpxProber
from pulso.infrastructure.repository import SqlMonitorRepository
from pulso.infrastructure.settings import Settings
from pulso.infrastructure.system import LogNotifier, SystemClock

log = logging.getLogger("pulso.worker")


async def run_worker(settings: Settings, stop: asyncio.Event) -> None:
    engine = make_engine(settings.database_url)
    limits = httpx.Limits(max_connections=settings.worker_concurrency * 2)
    headers = {"User-Agent": settings.probe_user_agent}
    async with httpx.AsyncClient(limits=limits, headers=headers) as client:
        repo = SqlMonitorRepository(engine)
        prober = HttpxProber(client, settings.probe_max_body_bytes)
        notifier, clock = LogNotifier(), SystemClock()
        log.info("worker started")
        while not stop.is_set():
            try:
                checked = await run_due_checks(
                    repo,
                    prober,
                    notifier,
                    clock,
                    settings.worker_batch,
                    settings.worker_concurrency,
                )
            except Exception:
                # Keep running: a database hiccup must not stop monitoring for good.
                log.exception("check round failed")
                checked = 0
            if checked:
                log.info("checked %d monitor(s)", checked)
            if checked < settings.worker_batch:
                # Nothing more due right now; a full batch means there is a backlog.
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), settings.worker_idle_sleep_s)
    await engine.dispose()
    log.info("worker stopped")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    stop = asyncio.Event()
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run_worker(Settings(), stop))


if __name__ == "__main__":
    main()
