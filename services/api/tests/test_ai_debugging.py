import json
from datetime import datetime, timezone
from uuid import UUID, uuid4

import fakeredis.aioredis
import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.main import create_app
from app.models import Base, Event, Issue
from app.services.ai_debugger import LLMCompletion


class StubLLMProvider:
    provider_name = "stub"
    model_name = "stub-model-v1"

    async def complete_json(self, system_prompt: str, user_prompt: str, max_tokens: int) -> LLMCompletion:
        return LLMCompletion(
            content=json.dumps(
                {
                    "summary": "Null pointer dereference in checkout handler.",
                    "root_cause": "user object was undefined when reading id.",
                    "stack_trace_evidence": ["src/checkout.ts:submitOrder:42"],
                    "diagnostic_context_summary": "Occurred in production on POST /api/checkout.",
                    "suggested_fix": "Guard against null user before accessing user.id.",
                    "suggested_regression_test": "Test submitOrder with missing user session.",
                }
            ),
            prompt_tokens=150,
            completion_tokens=100,
        )


@pytest.fixture
async def ai_env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    settings = Settings(
        api_key_pepper="test-pepper",
        jwt_secret_key="test-jwt-secret-key-32-bytes-long",
        llm_daily_token_budget=300,
    )
    app = create_app(settings=settings, redis_client=redis, session_factory=session_factory)
    app.state.llm_provider = StubLLMProvider()

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={"email": "dev@erris.dev", "password": "Password1234"},
            )
            token = reg.json()["access_token"]
            org = (
                await client.post(
                    "/api/v1/orgs",
                    json={"name": "Erris Org"},
                    headers={"Authorization": f"Bearer {token}"},
                )
            ).json()
            proj = (
                await client.post(
                    f"/api/v1/orgs/{org['id']}/projects",
                    json={"name": "Checkout"},
                    headers={"Authorization": f"Bearer {token}"},
                )
            ).json()["project"]

            issue_id = uuid4()
            now = datetime.now(timezone.utc)
            async with session_factory() as db:
                db.add(
                    Issue(
                        id=issue_id,
                        organization_id=UUID(org["id"]),
                        project_id=UUID(proj["id"]),
                        fingerprint="fp-ai-1",
                        title="TypeError: Cannot read id",
                        culprit="src/checkout.ts:submitOrder",
                        level="error",
                        status="unresolved",
                        event_count=1,
                        first_seen=now,
                        last_seen=now,
                    )
                )
                await db.flush()
                db.add(
                    Event(
                        organization_id=UUID(org["id"]),
                        project_id=UUID(proj["id"]),
                        issue_id=issue_id,
                        event_id=uuid4(),
                        timestamp=now,
                        environment="production",
                        route="/api/checkout",
                        exception_type="TypeError",
                        exception_value="Cannot read id",
                        stacktrace={"frames": [{"filename": "src/checkout.ts", "function": "submitOrder", "lineno": 42}]},
                        breadcrumbs=[],
                        contexts={},
                        request={"method": "POST", "route": "/api/checkout"},
                        tags={},
                        extra={},
                    )
                )
                await db.commit()

            yield client, token, proj["id"], str(issue_id)

    await redis.aclose()
    await engine.dispose()


async def test_ai_investigation_history_and_token_budget(ai_env):
    client, token, proj_id, issue_id = ai_env
    headers = {"Authorization": f"Bearer {token}"}

    # 1st investigation (uses 250 tokens out of 300 budget)
    r1 = await client.post(
        f"/api/v1/projects/{proj_id}/issues/{issue_id}/investigate",
        headers=headers,
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["result"]["source_code_available"] is False
    assert "diagnostic information alone" in body1["result"]["source_code_notice"]
    assert body1["result"]["total_tokens"] == 250
    assert body1["result"]["stack_trace_evidence"] == ["src/checkout.ts:submitOrder:42"]

    # History endpoint returns persisted investigation
    hist = await client.get(
        f"/api/v1/projects/{proj_id}/issues/{issue_id}/investigations",
        headers=headers,
    )
    assert hist.status_code == 200
    assert len(hist.json()) == 1

    # 2nd investigation succeeds (total becomes 500 > 300), 3rd is blocked by budget (429)
    r2 = await client.post(
        f"/api/v1/projects/{proj_id}/issues/{issue_id}/investigate",
        headers=headers,
    )
    assert r2.status_code == 200

    r3 = await client.post(
        f"/api/v1/projects/{proj_id}/issues/{issue_id}/investigate",
        headers=headers,
    )
    assert r3.status_code == 429
