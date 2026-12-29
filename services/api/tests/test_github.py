import json
from datetime import datetime, timezone
from typing import Any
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
from app.services.github import seal_secret, unseal_secret


class StubLLMWithSource:
    provider_name = "stub"
    model_name = "stub-v1"

    def __init__(self) -> None:
        self.last_prompt = ""

    async def complete_json(self, system_prompt: str, user_prompt: str, max_tokens: int) -> LLMCompletion:
        self.last_prompt = user_prompt
        return LLMCompletion(
            content=json.dumps(
                {
                    "summary": "Fixed with source context",
                    "root_cause": "Missing null guard on order.user",
                    "stack_trace_evidence": ["src/orders.ts:createOrder:14"],
                    "diagnostic_context_summary": "Production POST /orders",
                    "suggested_fix": "Check if (!order.user) throw new BadRequestError()",
                    "suggested_regression_test": "Test createOrder with null user",
                }
            ),
            prompt_tokens=100,
            completion_tokens=50,
        )


class StubGitHubClient:
    async def get_file_content(self, repo: str, path: str, ref: str, token: str) -> str | None:
        if path == "src/orders.ts":
            return "export function createOrder(order: any) { return order.user.id; }"
        return None

    async def get_commit(self, repo: str, sha: str, token: str) -> dict[str, Any]:
        return {
            "sha": sha,
            "message": "fix: order creation",
            "author": "Alice",
            "date": "2026-12-29T09:00:00Z",
            "html_url": f"https://github.com/{repo}/commit/{sha}",
        }

    async def create_pull_request(
        self,
        repo: str,
        title: str,
        body: str,
        head: str,
        base: str,
        token: str,
    ) -> dict[str, Any]:
        return {"number": 42, "html_url": f"https://github.com/{repo}/pull/42", "state": "open"}


def test_secret_sealing_roundtrip():
    sealed = seal_secret("ghp_super_secret_token", "master-key-123")
    assert "ghp_super_secret_token" not in sealed
    assert unseal_secret(sealed, "master-key-123") == "ghp_super_secret_token"
    with pytest.raises(ValueError):
        unseal_secret(sealed, "wrong-key")


@pytest.fixture
async def gh_env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    settings = Settings(
        api_key_pepper="test-pepper",
        jwt_secret_key="test-jwt-secret-key-32-bytes-long",
    )
    app = create_app(settings=settings, redis_client=redis, session_factory=session_factory)
    llm_stub = StubLLMWithSource()
    app.state.llm_provider = llm_stub
    app.state.github_client = StubGitHubClient()

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={"email": "alice@gh.dev", "password": "Password1234"},
            )
            token = reg.json()["access_token"]
            org = (
                await client.post(
                    "/api/v1/orgs",
                    json={"name": "GH Org"},
                    headers={"Authorization": f"Bearer {token}"},
                )
            ).json()
            proj = (
                await client.post(
                    f"/api/v1/orgs/{org['id']}/projects",
                    json={"name": "Orders"},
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
                        fingerprint="fp-gh-1",
                        title="TypeError: Cannot read id",
                        culprit="src/orders.ts:createOrder",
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
                        route="/api/orders",
                        exception_type="TypeError",
                        exception_value="Cannot read id",
                        stacktrace={
                            "frames": [
                                {
                                    "filename": "/app/src/orders.ts",
                                    "function": "createOrder",
                                    "lineno": 14,
                                    "in_app": True,
                                }
                            ]
                        },
                        breadcrumbs=[],
                        contexts={},
                        request={"method": "POST", "route": "/api/orders"},
                        tags={},
                        extra={},
                    )
                )
                await db.commit()

            yield client, token, proj["id"], str(issue_id), llm_stub

    await redis.aclose()
    await engine.dispose()


async def test_github_connection_source_investigation_and_pr_auth(gh_env):
    client, token, proj_id, issue_id, llm_stub = gh_env
    headers = {"Authorization": f"Bearer {token}"}

    # Connect GitHub repo
    conn_res = await client.post(
        f"/api/v1/projects/{proj_id}/integrations/github",
        json={"repository": "acme/orders", "default_branch": "main", "access_token": "ghp_secret_123"},
        headers=headers,
    )
    assert conn_res.status_code == 200
    assert conn_res.json()["connected"] is True
    assert conn_res.json()["has_token"] is True
    assert "ghp_secret_123" not in conn_res.text

    # Correlate release with commit SHA
    rel_res = await client.post(
        f"/api/v1/projects/{proj_id}/releases",
        json={"version": "2.0.0", "commit_sha": "abc1234"},
        headers=headers,
    )
    assert rel_res.status_code == 201
    rel_id = rel_res.json()["id"]

    commit_res = await client.get(
        f"/api/v1/projects/{proj_id}/releases/{rel_id}/commit",
        headers=headers,
    )
    assert commit_res.status_code == 200
    assert commit_res.json()["sha"] == "abc1234"

    # AI investigation now includes retrieved source file
    inv_res = await client.post(
        f"/api/v1/projects/{proj_id}/issues/{issue_id}/investigate",
        headers=headers,
    )
    assert inv_res.status_code == 200
    assert inv_res.json()["result"]["source_code_available"] is True
    assert "createOrder" in llm_stub.last_prompt

    # PR creation blocked unless authorized=true
    pr_denied = await client.post(
        f"/api/v1/projects/{proj_id}/issues/{issue_id}/github/pr",
        json={"title": "Fix null user", "body": "Adds guard", "head_branch": "fix/null-user", "authorized": False},
        headers=headers,
    )
    assert pr_denied.status_code == 400

    pr_ok = await client.post(
        f"/api/v1/projects/{proj_id}/issues/{issue_id}/github/pr",
        json={"title": "Fix null user", "body": "Adds guard", "head_branch": "fix/null-user", "authorized": True},
        headers=headers,
    )
    assert pr_ok.status_code == 200
    assert pr_ok.json()["number"] == 42
