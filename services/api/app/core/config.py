from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    erris_env: str = "development"
    erris_log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://erris:erris_dev_password_change_me@localhost:5432/erris"
    redis_url: str = "redis://localhost:6379/0"
    ingest_stream_key: str = "erris:ingest:events"
    ingest_dlq_key: str = "erris:ingest:dlq"

    api_key_pepper: str = "dev-pepper-change-in-production"
    jwt_secret_key: str = "dev-jwt-secret-change-in-production-32bytes"
    jwt_access_token_expire_minutes: int = 60
    cors_origins: list[str] = ["http://localhost:3000"]

    llm_provider: str = "openai"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_max_output_tokens: int = 900
    llm_daily_token_budget: int = 200_000

    ingest_max_event_bytes: int = 65_536
    ingest_max_batch_bytes: int = 524_288
    ingest_max_batch_events: int = 20
    ingest_rate_limit_per_minute: int = 600


@lru_cache
def get_settings() -> Settings:
    return Settings()
