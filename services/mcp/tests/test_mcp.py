from datetime import datetime, timezone
from uuid import uuid4

import fakeredis.aioredis
import httpx
import pytest
from httpx import ASGITransport
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.main import create_app
from app.models import Base, Event, Issue, Release
from erris_mcp.client import ErrisApiClient, McpAuthError, McpPermissionError
from erris_mcp.config import McpSettings
from erris_mcp.server import create_mcp_server


@pytest.fixture
async def mcp_env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    api_settings = Settings(
        api_key_pepper="test-pepper",
        jwt_secret_key="test-jwt-secret-key-32-bytes-long",
    )
    app = create_app(settings=api_settings, redis_client=redis, session_factory=session_factory)

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as http_client:
            # User A creates Org A and Project A
            reg_a = await http_client.post(
                "/api/v1/auth/register",
                json={"email": "alice@org-a.dev", "password": "Password1234", "full_name": "Alice"},
            )
            token_a = reg_a.json()["access_token"]
            org_a = (
                await http_client.post(
                    "/api/v1/orgs",
                    json={"name": "Org A"},
                    headers={"Authorization": f"Bearer {token_a}"},
                )
            ).json()
            proj_a = (
                await http_client.post(
                    f"/api/v1/orgs/{org_a['id']}/projects",
                    json={"name": "Project A", "platform": "node"},
                    headers={"Authorization": f"Bearer {token_a}"},
                )
            ).json()["project"]

            # User B creates Org B and Project B
            reg_b = await http_client.post(
                "/api/v1/auth/register",
                json={"email": "bob@org-b.dev", "password": "Password1234", "full_name": "Bob"},
            )
            token_b = reg_b.json()["access_token"]
            org_b = (
                await http_client.post(
                    "/api/v1/orgs",
                    json={"name": "Org B"},
                    headers={"Authorization": f"Bearer {token_b}"},
                )
            ).json()
            proj_b = (
                await http_client.post(
                    f"/api/v1/orgs/{org_b['id']}/projects",
                    json={"name": "Project B", "platform": "browser"},
                    headers={"Authorization": f"Bearer {token_b}"},
                )
            ).json()["project"]

            # Seed release, issue, and event into Project A
            now = datetime.now(timezone.utc)
            issue_id = uuid4()
            async with session_factory() as db:
                rel = Release(project_id=uuid4() if False else __import__("uuid").UUID(proj_a["id"]), version="1.2.0")
                db.add(rel)
                await db.flush()
                issue = Issue(
                    id=issue_id,
                    organization_id=__import__("uuid").UUID(org_a["id"]),
                    project_id=__import__("uuid").UUID(proj_a["id"]),
                    fingerprint="fp-123",
                    title="TypeError: Cannot read properties of null",
                    culprit="src/checkout.ts:submitOrder",
                    level="error",
                    status="unresolved",
                    event_count=3,
                    first_seen=now,
                    last_seen=now,
                    first_release_id=rel.id,
                    last_release_id=rel.id,
                )
                db.add(issue)
                await db.flush()
                db.add(
                    Event(
                        organization_id=__import__("uuid").UUID(org_a["id"]),
                        project_id=__import__("uuid").UUID(proj_a["id"]),
                        issue_id=issue_id,
                        release_id=rel.id,
                        event_id=uuid4(),
                        timestamp=now,
                        environment="production",
                        route="/api/checkout",
                        exception_type="TypeError",
                        exception_value="Cannot read properties of null",
                        stacktrace={"frames": [{"filename": "src/checkout.ts", "function": "submitOrder", "lineno": 42}]},
                        breadcrumbs=[{"timestamp": now.isoformat(), "category": "http", "type": "http", "message": "POST /pay"}],
                        contexts={"runtime": {"name": "node", "version": "25.8.1"}},
                        request={"method": "POST", "route": "/api/checkout"},
                        tags={"service": "checkout"},
                        extra={},
                    )
                )
                await db.commit()

            yield http_client, token_a, token_b, proj_a["id"], proj_b["id"], str(issue_id)

    await redis.aclose()
    await engine.dispose()


async def test_mcp_tools_end_to_end_and_isolation(mcp_env):
    http_client, token_a, token_b, proj_a_id, proj_b_id, issue_id = mcp_env

    # Alice's MCP client
    client_a = ErrisApiClient(
        McpSettings(erris_api_token=token_a),
        http_client=http_client,
    )
    mcp_a = create_mcp_server(client_a)
    tools = await mcp_a.list_tools()
    tool_names = {t.name for t in tools}
    assert tool_names == {
        "list_projects",
        "get_recent_errors",
        "get_issue_details",
        "get_error_timeline",
        "get_release_information",
        "search_issues",
    }

    # 1. list_projects
    proj_res = await client_a.list_projects()
    assert proj_res["total"] == 1
    assert proj_res["projects"][0]["id"] == proj_a_id

    # 2. get_recent_errors
    recent = await client_a.get_recent_errors(project_id=proj_a_id)
    assert len(recent["issues"]) == 1
    assert recent["issues"][0]["id"] == issue_id

    # 3. get_issue_details
    details = await client_a.get_issue_details(project_id=proj_a_id, issue_id=issue_id)
    assert details["issue"]["title"] == "TypeError: Cannot read properties of null"
    assert details["latest_event"]["release_version"] == "1.2.0"

    # 4. get_error_timeline
    timeline = await client_a.get_error_timeline(project_id=proj_a_id, issue_id=issue_id)
    assert len(timeline["events"]) == 1
    assert timeline["events"][0]["route"] == "/api/checkout"

    # 5. get_release_information
    releases = await client_a.get_release_information(project_id=proj_a_id)
    assert releases["releases"][0]["version"] == "1.2.0"
    assert releases["releases"][0]["event_count"] == 1

    # 6. search_issues
    search = await client_a.search_issues(project_id=proj_a_id, query="TypeError")
    assert len(search["issues"]) == 1

    # Cross-org isolation: Alice cannot read Project B
    with pytest.raises(McpPermissionError):
        await client_a.get_recent_errors(project_id=proj_b_id)

    # Project-scoped MCP restriction: even if User A owns Project A, restricting scope blocks it
    scoped_client = ErrisApiClient(
        McpSettings(erris_api_token=token_a, erris_allowed_project_ids=proj_b_id),
        http_client=http_client,
    )
    with pytest.raises(McpPermissionError):
        await scoped_client.get_recent_errors(project_id=proj_a_id)

    # Missing token rejected
    unauth_client = ErrisApiClient(McpSettings(erris_api_token=""), http_client=http_client)
    with pytest.raises(McpAuthError):
        await unauth_client.list_projects()

    # Bob cannot read Alice's issue
    client_b = ErrisApiClient(McpSettings(erris_api_token=token_b), http_client=http_client)
    with pytest.raises(McpPermissionError):
        await client_b.get_issue_details(project_id=proj_a_id, issue_id=issue_id)

    # Invalid input validation
    with pytest.raises(ToolError):
        await mcp_a.call_tool("search_issues", {"project_id": proj_a_id, "query": ""})
