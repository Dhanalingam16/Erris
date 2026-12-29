from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class McpSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    erris_api_url: str = "http://localhost:8000"
    erris_api_token: str = ""
    erris_allowed_project_ids: str = ""
    request_timeout_seconds: float = 10.0

    def allowed_project_set(self) -> set[str] | None:
        raw = self.erris_allowed_project_ids.strip()
        if not raw:
            return None
        return {item.strip() for item in raw.split(",") if item.strip()}


@lru_cache
def get_mcp_settings() -> McpSettings:
    return McpSettings()
