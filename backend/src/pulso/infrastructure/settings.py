from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration from environment variables prefixed PULSO_ (or backend/.env)."""

    model_config = SettingsConfigDict(env_prefix="PULSO_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://pulso:pulso-dev-only@localhost:5433/pulso"
    worker_batch: int = 50
    worker_concurrency: int = 20
    worker_idle_sleep_s: float = 1.0
    probe_user_agent: str = "PulsoMonitor/0.1 (+https://github.com/paulaferreyra24/pulso)"
    probe_max_body_bytes: int = 64 * 1024
    purge_every_s: float = 3600

    # Alerts (ADR-0006). A channel without configuration is skipped and its alerts fail clearly.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "Pulso <alerts@pulso.local>"
    smtp_starttls: bool = True
    telegram_bot_token: str | None = None
