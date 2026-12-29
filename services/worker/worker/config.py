from functools import lru_cache
import socket
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    erris_env: str = "development"
    database_url: str = "postgresql+asyncpg://erris:erris_dev_password_change_me@localhost:5432/erris"
    redis_url: str = "redis://localhost:6379/0"
    ingest_stream_key: str = "erris:ingest:events"
    ingest_dlq_key: str = "erris:ingest:dlq"
    consumer_group: str = "erris-workers"
    consumer_name: str = f"worker-{socket.gethostname()}"
    batch_size: int = 20
    block_ms: int = 2000
    max_retries: int = 3


@lru_cache
def get_worker_settings() -> WorkerSettings:
    return WorkerSettings()
