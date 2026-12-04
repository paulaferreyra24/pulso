"""PostgreSQL implementation of application.ports.AccountRepository."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import RowMapping, delete, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from pulso.application.accounts import EmailTaken, SlugTaken
from pulso.application.models import Principal, Workspace
from pulso.infrastructure.tables import accounts, auth_attempts, sessions, workspaces


def _to_workspace(r: RowMapping) -> Workspace:
    return Workspace(r["id"], r["name"], r["slug"], r["alert_email"], r["telegram_chat_id"])


def _unique_violation(e: IntegrityError, constraint_hint: str) -> bool:
    return constraint_hint in str(e.orig)


class SqlAccountRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def create(
        self, account_id: UUID, email: str, password_hash: str, workspace: Workspace, now: datetime
    ) -> None:
        try:
            async with self.engine.begin() as conn:
                await conn.execute(
                    insert(workspaces).values(
                        id=workspace.id,
                        name=workspace.name,
                        slug=workspace.slug,
                        alert_email=workspace.alert_email,
                        telegram_chat_id=workspace.telegram_chat_id,
                        created_at=now,
                    )
                )
                await conn.execute(
                    insert(accounts).values(
                        id=account_id,
                        email=email,
                        password_hash=password_hash,
                        workspace_id=workspace.id,
                        created_at=now,
                    )
                )
        except IntegrityError as e:
            # Two sign-ups racing for the same email or slug: the database decides.
            if _unique_violation(e, "email"):
                raise EmailTaken() from e
            if _unique_violation(e, "slug"):
                raise SlugTaken() from e
            raise

    async def find_by_email(self, email: str) -> tuple[UUID, str] | None:
        async with self.engine.connect() as conn:
            row = (
                await conn.execute(
                    select(accounts.c.id, accounts.c.password_hash).where(accounts.c.email == email)
                )
            ).first()
        return (row.id, row.password_hash) if row else None

    async def add_session(
        self, token_hash: str, account_id: UUID, now: datetime, expires_at: datetime
    ) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                insert(sessions).values(
                    token_hash=token_hash,
                    account_id=account_id,
                    created_at=now,
                    expires_at=expires_at,
                )
            )

    async def principal_for(self, token_hash: str, now: datetime) -> Principal | None:
        async with self.engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        select(
                            accounts.c.id.label("account_id"),
                            accounts.c.email,
                            workspaces,
                        )
                        .select_from(
                            sessions.join(accounts, accounts.c.id == sessions.c.account_id).join(
                                workspaces, workspaces.c.id == accounts.c.workspace_id
                            )
                        )
                        .where(sessions.c.token_hash == token_hash, sessions.c.expires_at > now)
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return Principal(row["account_id"], row["email"], _to_workspace(row))

    async def delete_session(self, token_hash: str) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(delete(sessions).where(sessions.c.token_hash == token_hash))

    async def workspace_by_slug(self, slug: str) -> Workspace | None:
        async with self.engine.connect() as conn:
            row = (
                (await conn.execute(select(workspaces).where(workspaces.c.slug == slug)))
                .mappings()
                .first()
            )
        return _to_workspace(row) if row else None

    async def get_workspace(self, workspace_id: UUID) -> Workspace | None:
        async with self.engine.connect() as conn:
            row = (
                (await conn.execute(select(workspaces).where(workspaces.c.id == workspace_id)))
                .mappings()
                .first()
            )
        return _to_workspace(row) if row else None

    async def update_workspace(self, workspace: Workspace) -> None:
        try:
            async with self.engine.begin() as conn:
                await conn.execute(
                    update(workspaces)
                    .where(workspaces.c.id == workspace.id)
                    .values(
                        name=workspace.name,
                        slug=workspace.slug,
                        alert_email=workspace.alert_email,
                        telegram_chat_id=workspace.telegram_chat_id,
                    )
                )
        except IntegrityError as e:
            if _unique_violation(e, "slug"):
                raise SlugTaken() from e
            raise

    async def purge_expired_sessions(self, now: datetime) -> int:
        async with self.engine.begin() as conn:
            result = await conn.execute(delete(sessions).where(sessions.c.expires_at <= now))
            return result.rowcount

    async def note_attempt(
        self, key: str, now: datetime, since: datetime
    ) -> tuple[int, list[datetime]]:
        # Committed before reading, so two concurrent attempts each see the other (ADR-0007).
        async with self.engine.begin() as conn:
            attempt_id: int = (
                await conn.execute(
                    insert(auth_attempts).values(key=key, at=now).returning(auth_attempts.c.id)
                )
            ).scalar_one()
        async with self.engine.connect() as conn:
            rows = await conn.execute(
                select(auth_attempts.c.at).where(
                    auth_attempts.c.key == key,
                    auth_attempts.c.at > since,
                    auth_attempts.c.id != attempt_id,
                )
            )
            return attempt_id, list(rows.scalars())

    async def forget_attempt(self, attempt_id: int) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(delete(auth_attempts).where(auth_attempts.c.id == attempt_id))

    async def clear_attempts(self, key: str) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(delete(auth_attempts).where(auth_attempts.c.key == key))

    async def purge_attempts(self, before: datetime) -> int:
        async with self.engine.begin() as conn:
            result = await conn.execute(delete(auth_attempts).where(auth_attempts.c.at < before))
            return result.rowcount
