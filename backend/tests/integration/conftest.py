"""Integration tests run against a real PostgreSQL (CLAUDE.md §4).

Local: `docker compose up -d db` creates it; the suite uses the `pulso_test` database.
The guard refuses any database whose name does not end in `_test`: these tests wipe data.
"""

import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine

from pulso.infrastructure.db import make_engine
from pulso.infrastructure.repository import SqlMonitorRepository

TEST_URL = os.environ.get(
    "PULSO_TEST_DATABASE_URL",
    "postgresql+asyncpg://pulso:pulso-dev-only@localhost:5433/pulso_test",
)
BACKEND = Path(__file__).resolve().parents[2]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in str(item.path):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    name = make_url(TEST_URL).database or ""
    if not name.endswith("_test"):
        raise RuntimeError(f"Refusing to run integration tests on database {name!r}")

    async def reset_schema() -> None:
        engine = make_engine(TEST_URL)
        async with engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await engine.dispose()

    asyncio.run(reset_schema())
    os.environ["PULSO_DATABASE_URL"] = TEST_URL
    # Builds the schema through the real migrations, so they are tested too.
    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")


# Every integration test gets one workspace to own its monitors.
WS_ID = UUID("00000000-0000-4000-8000-000000000001")


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    engine = make_engine(TEST_URL)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE workspaces, accounts, sessions, auth_attempts, monitors, checks,"
                " incidents, pauses CASCADE"
            )
        )
        await conn.execute(
            text(
                "INSERT INTO workspaces (id, name, slug, created_at) "
                "VALUES (:id, 'Test', 'test-ws', now())"
            ),
            {"id": WS_ID},
        )
    yield engine
    await engine.dispose()


@pytest.fixture
def repo(engine: AsyncEngine) -> SqlMonitorRepository:
    return SqlMonitorRepository(engine)
