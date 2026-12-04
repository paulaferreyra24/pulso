"""Sign-in attempts in PostgreSQL (ADR-0007): the contract the in-memory fake follows."""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncEngine

from pulso.infrastructure.account_repository import SqlAccountRepository

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


async def test_an_attempt_sees_the_others_under_its_key_since_a_time(engine: AsyncEngine) -> None:
    accounts = SqlAccountRepository(engine)
    await accounts.note_attempt("k", NOW - timedelta(hours=1), NOW - timedelta(days=1))
    await accounts.note_attempt("k", NOW - timedelta(minutes=5), NOW - timedelta(days=1))
    await accounts.note_attempt("other", NOW, NOW - timedelta(days=1))

    _, earlier = await accounts.note_attempt("k", NOW, NOW - timedelta(minutes=15))

    assert earlier == [NOW - timedelta(minutes=5)]


async def test_concurrent_attempts_see_each_other(engine: AsyncEngine) -> None:
    accounts = SqlAccountRepository(engine)
    results = await asyncio.gather(
        *(accounts.note_attempt("k", NOW, NOW - timedelta(minutes=15)) for _ in range(8))
    )
    # Each commits before reading, so the last to read sees all seven others.
    assert max(len(earlier) for _, earlier in results) == 7


async def test_forgetting_clearing_and_purging(engine: AsyncEngine) -> None:
    accounts = SqlAccountRepository(engine)
    since = NOW - timedelta(days=1)
    first, _ = await accounts.note_attempt("k", NOW - timedelta(days=2), since)
    second, _ = await accounts.note_attempt("k", NOW, since)
    await accounts.note_attempt("other", NOW, since)

    await accounts.forget_attempt(second)
    assert (await accounts.note_attempt("k", NOW, since))[1] == []

    assert await accounts.purge_attempts(NOW - timedelta(days=1)) == 1
    await accounts.clear_attempts("k")
    assert (await accounts.note_attempt("k", NOW, since - timedelta(days=5)))[1] == []
    assert (await accounts.note_attempt("other", NOW, since))[1] == [NOW]
    assert first != second
