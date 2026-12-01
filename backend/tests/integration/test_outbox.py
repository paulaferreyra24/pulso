"""ADR-0006 on PostgreSQL: alerts are queued with the incident and delivered exactly once."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from pulso.application.use_cases import create_monitor, deliver_alerts, run_due_checks
from pulso.domain.check import Probe, ProbeError
from pulso.domain.monitor import MonitorSettings
from pulso.infrastructure.channels import EmailChannel
from pulso.infrastructure.outbox import SqlAlertOutbox
from pulso.infrastructure.repository import SqlMonitorRepository
from tests.fakes import FakeChannel, FakeClock, FakeProber
from tests.integration.conftest import WS_ID

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
URL = "https://shop.example"
MAILPIT = "http://localhost:8025"


async def _set_channels(engine: AsyncEngine, email: str | None, chat: str | None) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE workspaces SET alert_email = :e, telegram_chat_id = :c WHERE id = :id"),
            {"e": email, "c": chat, "id": WS_ID},
        )


async def _outage(engine: AsyncEngine, clock: FakeClock) -> None:
    repo, prober = SqlMonitorRepository(engine), FakeProber()
    await create_monitor(repo, clock, WS_ID, MonitorSettings(name="Shop", url=URL))
    down = Probe(latency_ms=10_000, error=ProbeError.CONNECTION)
    prober.will_return(URL, down, down, Probe(80, status_code=200))
    for _ in range(3):
        await run_due_checks(repo, prober, clock)
        clock.advance(seconds=60)


async def test_one_row_per_configured_channel_per_transition(engine: AsyncEngine) -> None:
    await _set_channels(engine, "ops@example.com", "123456")
    await _outage(engine, FakeClock(NOW))
    async with engine.connect() as conn:
        rows = (await conn.execute(text("SELECT channel, kind FROM alerts ORDER BY id"))).all()
    assert [tuple(r) for r in rows] == [
        ("email", "opened"),
        ("telegram", "opened"),
        ("email", "resolved"),
        ("telegram", "resolved"),
    ]


async def test_no_channels_no_rows(engine: AsyncEngine) -> None:
    await _set_channels(engine, None, None)
    await _outage(engine, FakeClock(NOW))
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM alerts"))).scalar_one() == 0


async def test_concurrent_senders_never_send_the_same_alert(engine: AsyncEngine) -> None:
    await _set_channels(engine, "ops@example.com", None)
    clock = FakeClock(NOW)
    await _outage(engine, clock)
    channel = FakeChannel()
    results = await asyncio.gather(
        *(deliver_alerts(SqlAlertOutbox(engine), {"email": channel}, clock) for _ in range(4))
    )
    assert sum(sent for sent, _ in results) == 2  # opened + resolved, once each
    assert len(channel.sent) == 2


async def test_a_crashed_sender_releases_its_alerts_after_the_lease(engine: AsyncEngine) -> None:
    await _set_channels(engine, "ops@example.com", None)
    clock = FakeClock(NOW)
    await _outage(engine, clock)
    outbox = SqlAlertOutbox(engine)
    taken = await outbox.claim_due(clock.now(), 10, timedelta(minutes=5))
    assert len(taken) == 2  # ...and the sender dies without marking them
    assert await outbox.claim_due(clock.now(), 10, timedelta(minutes=5)) == []
    clock.advance(minutes=5)
    assert len(await outbox.claim_due(clock.now(), 10, timedelta(minutes=5))) == 2


async def test_real_email_reaches_an_smtp_server(engine: AsyncEngine) -> None:
    """Sends through Mailpit (docker compose up -d mail) and reads it back from its API."""
    async with httpx.AsyncClient(base_url=MAILPIT) as mailpit:
        try:
            await mailpit.delete("/api/v1/messages")
        except httpx.ConnectError:
            pytest.skip("Mailpit is not running: docker compose up -d mail")
        await _set_channels(engine, "ops@example.com", None)
        clock = FakeClock(NOW)
        await _outage(engine, clock)
        email = EmailChannel("localhost", 1025, "Pulso <alerts@pulso.test>", starttls=False)
        assert await deliver_alerts(SqlAlertOutbox(engine), {"email": email}, clock) == (2, 0)
        messages = (await mailpit.get("/api/v1/messages")).json()["messages"]
    subjects = sorted(m["Subject"] for m in messages)
    assert subjects == ["✅ Shop is back up", "🔴 Shop is down"]
    assert all(m["To"][0]["Address"] == "ops@example.com" for m in messages)
