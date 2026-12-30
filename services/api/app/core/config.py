from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[4] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_ROOT_ENV, ".env"),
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
    session_refresh_expire_days: int = 14
    cors_origins: list[str] = ["http://localhost:3000"]
    frontend_url: str = "http://localhost:3000"

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/v1/auth/oauth/google/callback"

    github_oauth_client_id: str = ""
    github_oauth_client_secret: str = ""
    github_oauth_redirect_uri: str = "http://localhost:8000/api/v1/auth/oauth/github/callback"
    github_client_id: str = ""
    github_client_secret: str = ""
    github_redirect_uri: str = ""

    token_encryption_key: str = ""

    github_app_id: str = ""
    github_app_slug: str = ""
    github_app_private_key: str = ""
    github_app_client_id: str = ""
    github_app_client_secret: str = ""
    github_app_webhook_secret: str = ""

    slack_client_id: str = ""
    slack_client_secret: str = ""
    slack_redirect_uri: str = "http://localhost:8000/api/v1/integrations/slack/callback"
    slack_signing_secret: str = ""

    llm_provider: str = "openai"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_max_output_tokens: int = 900
    llm_daily_token_budget: int = 200_000

    @model_validator(mode="after")
    def resolve_oauth_aliases(self) -> "Settings":
        if not self.github_oauth_client_id and self.github_client_id:
            self.github_oauth_client_id = self.github_client_id
        if not self.github_oauth_client_secret and self.github_client_secret:
            self.github_oauth_client_secret = self.github_client_secret
        if self.github_redirect_uri and (
            self.github_oauth_redirect_uri
            == "http://localhost:8000/api/v1/auth/oauth/github/callback"
        ):
            self.github_oauth_redirect_uri = self.github_redirect_uri
        return self

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.erris_env.strip().lower() == "production":
            insecure_jwt = (
                not self.jwt_secret_key
                or "dev-" in self.jwt_secret_key
                or "replace_with" in self.jwt_secret_key
                or len(self.jwt_secret_key) < 32
            )
            insecure_pepper = (
                not self.api_key_pepper
                or "dev-" in self.api_key_pepper
                or "replace_with" in self.api_key_pepper
                or len(self.api_key_pepper) < 16
            )
            if insecure_jwt:
                raise ValueError("JWT_SECRET_KEY must be a >=32 char non-default secret in production")
            if insecure_pepper:
                raise ValueError("API_KEY_PEPPER must be a >=16 char non-default secret in production")
        return self

    ingest_max_event_bytes: int = 65_536
    ingest_max_batch_bytes: int = 524_288
    ingest_max_batch_events: int = 20
    ingest_rate_limit_per_minute: int = 600


@lru_cache
def get_settings() -> Settings:
    return Settings()
