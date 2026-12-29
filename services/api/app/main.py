from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from redis.asyncio import Redis

from app.api.health import router as health_router
from app.api.v1.events import router as events_router
from app.core.config import Settings, get_settings
from app.security.api_key import ApiKeyStore, InMemoryApiKeyStore


def create_app(
    settings: Settings | None = None,
    redis_client: Redis | None = None,
    api_key_store: ApiKeyStore | None = None,
) -> FastAPI:
    resolved_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owns_redis = redis_client is None
        app.state.settings = resolved_settings
        app.state.api_key_store = api_key_store or InMemoryApiKeyStore()
        app.state.redis = redis_client or Redis.from_url(
            resolved_settings.redis_url,
            decode_responses=True,
        )
        try:
            yield
        finally:
            if owns_redis and getattr(app.state, "redis", None) is not None:
                await app.state.redis.aclose()

    app = FastAPI(
        title="Erris API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(health_router)
    app.include_router(events_router)
    return app


app = create_app()
