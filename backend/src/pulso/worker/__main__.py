"""Worker entry point: `python -m pulso.worker`.

Each round: check due monitors (ADR-0002), deliver queued alerts (ADR-0006), and once an hour
purge deleted monitors and expired sessions.
"""

import asyncio
import contextlib
import logging
import time

import httpx

from pulso.application.ports import AlertChannel
from pulso.application.use_cases import deliver_alerts, purge, run_due_checks
from pulso.infrastructure.account_repository import SqlAccountRepository
from pulso.infrastructure.channels import EmailChannel, TelegramChannel
from pulso.infrastructure.db import make_engine
from pulso.infrastructure.outbox import SqlAlertOutbox
from pulso.infrastructure.prober import HttpxProber
from pulso.infrastructure.repository import SqlMonitorRepository
from pulso.infrastructure.settings import Settings
from pulso.infrastructure.system import SystemClock

log = logging.getLogger("pulso.worker")


def build_channels(settings: Settings, client: httpx.AsyncClient) -> dict[str, AlertChannel]:
    channels: dict[str, AlertChannel] = {}
    if settings.smtp_host:
        channels["email"] = EmailChannel(
            settings.smtp_host,
            settings.smtp_port,
            settings.smtp_from,
            settings.smtp_username,
            settings.smtp_password,
            settings.smtp_starttls,
        )
    if settings.telegram_bot_token:
        channels["telegram"] = TelegramChannel(client, settings.telegram_bot_token)
    return channels


async def run_worker(settings: Settings, stop: asyncio.Event) -> None:
    engine = make_engine(settings.database_url)
    limits = httpx.Limits(max_connections=settings.worker_concurrency * 2)
    headers = {"User-Agent": settings.probe_user_agent}
    async with (
        httpx.AsyncClient(limits=limits, headers=headers) as probe_client,
        httpx.AsyncClient() as api_client,
    ):
        repo = SqlMonitorRepository(engine)
        accounts = SqlAccountRepository(engine)
        outbox = SqlAlertOutbox(engine)
        prober = HttpxProber(probe_client, settings.probe_max_body_bytes)
        channels = build_channels(settings, api_client)
        clock = SystemClock()
        log.info("worker started; alert channels: %s", ", ".join(channels) or "none")
        last_purge = 0.0
        while not stop.is_set():
            checked = 0
            try:
                checked = await run_due_checks(
                    repo, prober, clock, settings.worker_batch, settings.worker_concurrency
                )
                sent, failed = await deliver_alerts(outbox, channels, clock)
                if checked or sent or failed:
                    log.info("checked %d, alerts sent %d, failed %d", checked, sent, failed)
                if time.monotonic() - last_purge >= settings.purge_every_s:
                    removed = await purge(repo, accounts, clock)
                    last_purge = time.monotonic()
                    if removed:
                        log.info("purged %d deleted monitor(s)", removed)
            except Exception:
                # Keep running: a database hiccup must not stop monitoring for good.
                log.exception("worker round failed")
            if checked < settings.worker_batch:
                # Nothing more due right now; a full batch means there is a backlog.
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), settings.worker_idle_sleep_s)
    await engine.dispose()
    log.info("worker stopped")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # never log URLs with bot tokens
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run_worker(Settings(), asyncio.Event()))


if __name__ == "__main__":
    main()
