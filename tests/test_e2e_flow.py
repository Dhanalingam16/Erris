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
from erris_mcp.client import ErrisApiClient
from erris_mcp.config import McpSettings
from worker.config import WorkerSettings
from worker.consumer import StreamConsumer
from worker.intelligence import DbEventProcessor


@pytest_asyncio.fixture
async def full_stack():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    api_settings = Settings(
        api_key_pepper="e2e-pepper",
        jwt_secret_key="e2e-jwt-secret-key-32-bytes-long",
        ingest_rate_limit_per_minute=1000,
    )
    app = create_app(settings=api_settings, redis_client=redis, session_factory=session_factory)

    worker_settings = WorkerSettings(
        ingest_stream_key=api_settings.ingest_stream_key,
        ingest_dlq_key=api_settings.ingest_dlq_key,
        consumer_group="e2e-workers",
        consumer_name="e2e-worker-1",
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
async def test_full_end_to_end_event_flow(full_stack):
    client, consumer = full_stack

    # 1. Register user, create org, create project
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "e2e@erris.dev", "password": "Password1234", "full_name": "E2E Dev"},
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    org = (await client.post("/api/v1/orgs", json={"name": "E2E Org"}, headers=auth_headers)).json()
    proj_res = (
        await client.post(
            f"/api/v1/orgs/{org['id']}/projects",
            json={"name": "E2E App", "platform": "node"},
            headers=auth_headers,
        )
    ).json()
    project_id = proj_res["project"]["id"]
    ingest_key = proj_res["initial_api_key"]["raw_key"]

    # 2. Send 2 SDK events with volatile IDs and PII
    envelope = {
        "sent_at": "2026-12-29T12:00:00.000Z",
        "sdk": {"name": "@erris/sdk", "version": "0.1.0"},
        "events": [
            {
                "schema_version": "1.0",
                "event_id": str(uuid4()),
                "timestamp": "2026-12-29T12:00:00.000Z",
                "level": "error",
                "platform": "node",
                "environment": "production",
                "release": "1.0.0",
                "exception": {
                    "type": "CheckoutError",
                    "value": "Order 101 failed for alice@example.com",
                    "mechanism": {"type": "generic", "handled": False},
                    "stacktrace": {
                        "frames": [
                            {"filename": "src/checkout.ts", "function": "submit", "lineno": 22, "in_app": True}
                        ]
                    },
                },
                "request": {"method": "POST", "route": "/api/checkout"},
                "breadcrumbs": [],
                "contexts": {},
                "tags": {},
                "extra": {"password": "raw-password"},
                "sdk": {"name": "@erris/sdk", "version": "0.1.0"},
            },
            {
                "schema_version": "1.0",
                "event_id": str(uuid4()),
                "timestamp": "2026-12-29T12:00:05.000Z",
                "level": "error",
                "platform": "node",
                "environment": "production",
                "release": "1.0.0",
                "exception": {
                    "type": "CheckoutError",
                    "value": "Order 202 failed for bob@example.com",
                    "mechanism": {"type": "generic", "handled": False},
                    "stacktrace": {
                        "frames": [
                            {"filename": "src/checkout.ts", "function": "submit", "lineno": 22, "in_app": True}
                        ]
                    },
                },
                "request": {"method": "POST", "route": "/api/checkout"},
                "breadcrumbs": [],
                "contexts": {},
                "tags": {},
                "extra": {},
                "sdk": {"name": "@erris/sdk", "version": "0.1.0"},
            },
        ],
    }

    ingest_res = await client.post(
        "/api/v1/events",
        json=envelope,
        headers={"X-Erris-Key": ingest_key},
    )
    assert ingest_res.status_code == 202
    assert ingest_res.json()["accepted"] == 2

    # 3. Worker consumes and groups both events into 1 Issue
    handled = await consumer.run_once(block_ms=10)
    assert handled == 2

    # 4. Dashboard API sees 1 grouped issue with 2 events and redacted PII
    issues = (await client.get(f"/api/v1/projects/{project_id}/issues", headers=auth_headers)).json()
    assert len(issues) == 1
    assert issues[0]["event_count"] == 2
    issue_id = issues[0]["id"]

    detail = (
        await client.get(f"/api/v1/projects/{project_id}/issues/{issue_id}", headers=auth_headers)
    ).json()
    assert detail["latest_event"]["extra"].get("password") in (None, "[REDACTED]")
    assert "[REDACTED]" in detail["latest_event"]["exception_value"]

    # 5. MCP server retrieves the exact same issue diagnostics
    mcp_client = ErrisApiClient(McpSettings(erris_api_token=token), http_client=client)
    mcp_issues = await mcp_client.get_recent_errors(project_id=project_id)
    assert len(mcp_issues["issues"]) == 1
    assert mcp_issues["issues"][0]["id"] == issue_id
