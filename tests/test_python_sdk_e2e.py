import asyncio
from uuid import uuid4

import fakeredis.aioredis
import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.main import create_app
from app.models import Base
import erris_sdk
from erris_sdk.transport import TransportResult
from worker.config import WorkerSettings
from worker.consumer import StreamConsumer
from worker.intelligence import DbEventProcessor


@pytest_asyncio.fixture
async def python_e2e_env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    api_settings = Settings(
        api_key_pepper="py-e2e-pepper",
        jwt_secret_key="py-e2e-jwt-secret-key-32-bytes-long",
        ingest_rate_limit_per_minute=1000,
    )
    app = create_app(settings=api_settings, redis_client=redis, session_factory=session_factory)

    worker_settings = WorkerSettings(
        ingest_stream_key=api_settings.ingest_stream_key,
        ingest_dlq_key=api_settings.ingest_dlq_key,
        consumer_group="py-e2e-workers",
        consumer_name="py-e2e-worker-1",
        block_ms=10,
    )
    consumer = StreamConsumer(
        redis=redis,
        settings=worker_settings,
        processor=DbEventProcessor(session_factory),
    )
    await consumer.ensure_group()

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            yield client, consumer

    await redis.aclose()
    await engine.dispose()


@pytest.mark.asyncio
async def test_python_sdk_to_dashboard_api_e2e(python_e2e_env):
    client, consumer = python_e2e_env

    # 1. Register developer, create org & Python project
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "pydev@erris.dev", "password": "Password1234"},
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    org = (await client.post("/api/v1/orgs", json={"name": "PyOrg"}, headers=auth_headers)).json()
    proj_res = (
        await client.post(
            f"/api/v1/orgs/{org['id']}/projects",
            json={"name": "FastAPI Service", "platform": "fastapi"},
            headers=auth_headers,
        )
    ).json()
    project_id = proj_res["project"]["id"]
    ingest_key = proj_res["initial_api_key"]["raw_key"]

    # 2. Initialize erris-sdk with an async-bridged HTTP sender into the real FastAPI app
    loop = asyncio.get_running_loop()

    def asgi_sender(envelope: dict) -> TransportResult:
        fut = asyncio.run_coroutine_threadsafe(
            client.post(
                "/api/v1/events",
                json=envelope,
                headers={"X-Erris-Key": ingest_key},
            ),
            loop,
        )
        res = fut.result(timeout=5.0)
        return TransportResult(ok=res.status_code == 202, status=res.status_code, retryable=False)

    erris_sdk.init(
        api_key=ingest_key,
        endpoint="http://test",
        platform="fastapi",
        environment="production",
        release="2.1.0",
        capture_global_exceptions=False,
        sender=asgi_sender,
    )

    try:
        with erris_sdk.push_scope():
            erris_sdk.set_route("/api/payments")
            erris_sdk.set_tag("service", "payments")
            erris_sdk.set_extra("password", "secret123")
            erris_sdk.add_breadcrumb(category="http", message="POST /api/payments")
            try:
                raise ValueError("Payment failed for alice@example.com")
            except ValueError as exc:
                erris_sdk.capture_exception(exc)

        await asyncio.to_thread(erris_sdk.flush, 2.0)
    finally:
        await asyncio.to_thread(erris_sdk.close, 2.0)

    # 3. Worker consumes from Redis and persists grouped Issue + Event
    handled = await consumer.run_once(block_ms=10)
    assert handled == 1

    # 4. Dashboard API returns the persisted Python issue & event
    issues = (await client.get(f"/api/v1/projects/{project_id}/issues", headers=auth_headers)).json()
    assert len(issues) == 1
    issue_id = issues[0]["id"]

    detail = (
        await client.get(f"/api/v1/projects/{project_id}/issues/{issue_id}", headers=auth_headers)
    ).json()
    assert detail["latest_event"]["exception_type"] == "ValueError"
    assert detail["latest_event"]["release_version"] == "2.1.0"
    assert detail["latest_event"]["environment"] == "production"
    assert detail["latest_event"]["route"] == "/api/payments"
    assert detail["latest_event"]["extra"]["password"] == "[REDACTED]"
    assert "[REDACTED]" in detail["latest_event"]["exception_value"]
