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
