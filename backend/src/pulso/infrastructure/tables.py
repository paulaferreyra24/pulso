"""Database schema (SQLAlchemy Core). Migrations in backend/migrations mirror it."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    Uuid,
    text,
)

metadata = MetaData()

TS = DateTime(timezone=True)

workspaces = Table(
    "workspaces",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("name", String(80), nullable=False),
    Column("slug", String(40), nullable=False, unique=True),
    Column("alert_email", Text),
    Column("telegram_chat_id", String(32)),
    Column("created_at", TS, nullable=False),
)

accounts = Table(
    "accounts",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("email", Text, nullable=False, unique=True),
    Column("password_hash", Text, nullable=False),
    Column("workspace_id", Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("created_at", TS, nullable=False),
)

sessions = Table(
    "sessions",
    metadata,
    # SHA-256 of the token: a leaked table does not leak usable sessions (ADR-0005).
    Column("token_hash", String(64), primary_key=True),
    Column("account_id", Uuid, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
    Column("created_at", TS, nullable=False),
    Column("expires_at", TS, nullable=False),
    Index("ix_sessions_expires", "expires_at"),
)

auth_attempts = Table(
    "auth_attempts",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    # "<kind>:<SHA-256 of the email or address>": no email or address is stored (ADR-0007).
    Column("key", String(96), nullable=False),
    Column("at", TS, nullable=False),
    Index("ix_auth_attempts_key_at", "key", "at"),
    Index("ix_auth_attempts_at", "at"),
)

monitors = Table(
    "monitors",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("workspace_id", Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(80), nullable=False),
    Column("url", Text, nullable=False),
    Column("method", String(8), nullable=False),
    Column("interval_s", Integer, nullable=False),
    Column("timeout_s", Float, nullable=False),
    Column("status_low", Integer, nullable=False),
    Column("status_high", Integer, nullable=False),
    Column("keyword", Text),
    Column("failure_threshold", Integer, nullable=False),
    Column("recovery_threshold", Integer, nullable=False),
    Column("paused", Boolean, nullable=False, server_default=text("false")),
    Column("next_check_at", TS, nullable=False),
    Column("created_at", TS, nullable=False),
    Column("deleted_at", TS),
    # Incident state machine (domain.incident.MonitorState), persisted as-is.
    Column("state_status", String(16), nullable=False),
    Column("consecutive_failures", Integer, nullable=False),
    Column("consecutive_successes", Integer, nullable=False),
    Column("failing_since", TS),
    Column("failing_cause", String(32)),
    Index("ix_monitors_workspace", "workspace_id"),
    # The worker's claim query scans only active monitors by due time (ADR-0002).
    Index(
        "ix_monitors_due",
        "next_check_at",
        postgresql_where=text("NOT paused AND deleted_at IS NULL"),
    ),
)

checks = Table(
    "checks",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("monitor_id", Uuid, ForeignKey("monitors.id", ondelete="CASCADE"), nullable=False),
    Column("checked_at", TS, nullable=False),
    Column("outcome", String(32), nullable=False),
    Column("latency_ms", Float, nullable=False),
    Column("status_code", Integer),
    Index("ix_checks_monitor_time", "monitor_id", "checked_at"),
)

incidents = Table(
    "incidents",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("monitor_id", Uuid, ForeignKey("monitors.id", ondelete="CASCADE"), nullable=False),
    Column("started_at", TS, nullable=False),
    Column("resolved_at", TS),
    Column("cause", String(32), nullable=False),
    Index("ix_incidents_monitor_time", "monitor_id", "started_at"),
    # At most one open incident per monitor, guaranteed by the database (US-05 AC2).
    Index(
        "uq_incidents_one_open",
        "monitor_id",
        unique=True,
        postgresql_where=text("resolved_at IS NULL"),
    ),
)

pauses = Table(
    "pauses",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("monitor_id", Uuid, ForeignKey("monitors.id", ondelete="CASCADE"), nullable=False),
    Column("started_at", TS, nullable=False),
    Column("ended_at", TS),
    Index("ix_pauses_monitor", "monitor_id", "started_at"),
)

alerts = Table(
    "alerts",
    metadata,
    # Transactional outbox (ADR-0006): written with the incident, sent by deliver_alerts.
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("monitor_id", Uuid, ForeignKey("monitors.id", ondelete="CASCADE"), nullable=False),
    Column("channel", String(16), nullable=False),
    Column("destination", Text, nullable=False),
    Column("kind", String(16), nullable=False),
    Column("started_at", TS, nullable=False),
    Column("resolved_at", TS),
    Column("cause", String(32)),
    Column("created_at", TS, nullable=False),
    Column("attempts", Integer, nullable=False, server_default=text("0")),
    Column("next_attempt_at", TS, nullable=False),
    Column("sent_at", TS),
    Column("failed_at", TS),
    Column("last_error", Text),
    Index(
        "ix_alerts_due",
        "next_attempt_at",
        postgresql_where=text("sent_at IS NULL AND failed_at IS NULL"),
    ),
)
