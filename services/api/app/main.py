from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.health import router as health_router
from app.api.v1.auth import router as auth_router
from app.api.v1.events import router as events_router
from app.api.v1.integrations import router as integrations_router
from app.api.v1.issues import router as issues_router
from app.api.v1.oauth import router as oauth_router
from app.api.v1.orgs import router as orgs_router
from app.core.config import Settings, get_settings
from app.database.session import create_engine_and_sessionmaker
from app.repositories.api_key_repo import SqlAlchemyApiKeyStore
from app.security.api_key import ApiKeyStore


def create_app(
    settings: Settings | None = None,
    redis_client: Redis | None = None,
    api_key_store: ApiKeyStore | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> FastAPI:
    resolved_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owns_redis = redis_client is None
        engine = None
        app.state.settings = resolved_settings

        if session_factory is not None:
            app.state.db_session_factory = session_factory
            app.state.api_key_store = api_key_store or SqlAlchemyApiKeyStore(session_factory)
        elif api_key_store is not None:
            app.state.api_key_store = api_key_store
        else:
            engine, created_factory = create_engine_and_sessionmaker(resolved_settings.database_url)
            app.state.db_engine = engine
            app.state.db_session_factory = created_factory
            app.state.api_key_store = SqlAlchemyApiKeyStore(created_factory)

        app.state.redis = redis_client or Redis.from_url(
            resolved_settings.redis_url,
            decode_responses=True,
        )
        try:
            yield
        finally:
            if owns_redis and getattr(app.state, "redis", None) is not None:
                await app.state.redis.aclose()
            if engine is not None:
                await engine.dispose()

    is_prod = resolved_settings.erris_env.strip().lower() == "production"
    app = FastAPI(
        title="Erris API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Erris-Key", "X-Erris-SDK", "X-Erris-CSRF"],
    )
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(oauth_router)
    app.include_router(integrations_router)
    app.include_router(orgs_router)
    app.include_router(issues_router)
    app.include_router(events_router)
    return app


app = create_app()
