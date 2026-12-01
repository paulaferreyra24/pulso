"""accounts, sessions and workspaces; monitors belong to a workspace

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01

Data migration: monitors created before accounts existed are moved to a workspace with
slug "legacy", so the NOT NULL constraint can be added without losing them.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "workspaces",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("slug", sa.String(40), nullable=False, unique=True),
        sa.Column("alert_email", sa.Text()),
        sa.Column("telegram_chat_id", sa.String(32)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "accounts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.Text(), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column(
            "account_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sessions_expires", "sessions", ["expires_at"])

    op.add_column("monitors", sa.Column("workspace_id", sa.Uuid(), nullable=True))
    conn = op.get_bind()
    orphans = conn.execute(sa.text("SELECT count(*) FROM monitors")).scalar_one()
    if orphans:
        legacy = uuid4()
        conn.execute(
            sa.text(
                "INSERT INTO workspaces (id, name, slug, created_at) "
                "VALUES (:id, 'Legacy monitors', 'legacy', :now)"
            ),
            {"id": legacy, "now": datetime.now(UTC)},
        )
        conn.execute(sa.text("UPDATE monitors SET workspace_id = :id"), {"id": legacy})
    op.alter_column("monitors", "workspace_id", nullable=False)
    op.create_foreign_key(
        "fk_monitors_workspace",
        "monitors",
        "workspaces",
        ["workspace_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_monitors_workspace", "monitors", ["workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_monitors_workspace", table_name="monitors")
    op.drop_constraint("fk_monitors_workspace", "monitors", type_="foreignkey")
    op.drop_column("monitors", "workspace_id")
    op.drop_index("ix_sessions_expires", table_name="sessions")
    op.drop_table("sessions")
    op.drop_table("accounts")
    op.drop_table("workspaces")
