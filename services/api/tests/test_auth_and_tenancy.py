from uuid import uuid4

import fakeredis.aioredis
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.main import create_app
from app.models import AuditLog, Base


@pytest.fixture
async def app_client():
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
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, session_factory
    await redis.aclose()
    await engine.dispose()


def _sample_envelope() -> dict:
    return {
        "sent_at": "2026-12-29T10:00:00.000Z",
        "sdk": {"name": "@erris/sdk", "version": "0.1.0"},
        "events": [
            {
                "schema_version": "1.0",
                "event_id": str(uuid4()),
                "timestamp": "2026-12-29T10:00:00.000Z",
                "level": "error",
                "platform": "node",
                "environment": "production",
                "exception": {
                    "type": "Error",
                    "value": "Auth test error",
                    "mechanism": {"type": "generic", "handled": True},
                    "stacktrace": {"frames": []},
                },
                "breadcrumbs": [],
                "contexts": {},
                "tags": {},
                "extra": {},
                "sdk": {"name": "@erris/sdk", "version": "0.1.0"},
            }
        ],
    }


async def test_register_login_me_and_logout(app_client):
    client, _sf = app_client

    r1 = await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "StrongPassword123", "full_name": "Alice"},
    )
    assert r1.status_code == 201
    token = r1.json()["access_token"]

    r_dup = await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "StrongPassword123"},
    )
    assert r_dup.status_code == 409

    r_me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r_me.status_code == 200
    assert r_me.json()["user"]["email"] == "alice@example.com"

    r_logout = await client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert r_logout.status_code == 204

    # Revoked JWT must be rejected
    r_after = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r_after.status_code == 401

    # Login issues fresh token
    r_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword123"},
    )
    assert r_login.status_code == 200
    assert r_login.json()["access_token"]


async def test_org_isolation_rbac_and_key_rotation(app_client):
    client, session_factory = app_client

    # Register Alice (Org A owner) and Bob (Org B owner / Org A member)
    alice_res = await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@acme.dev", "password": "Password1234", "full_name": "Alice"},
    )
    alice_token = alice_res.json()["access_token"]

    bob_res = await client.post(
        "/api/v1/auth/register",
        json={"email": "bob@other.dev", "password": "Password1234", "full_name": "Bob"},
    )
    bob_token = bob_res.json()["access_token"]

    # Alice creates Org A and Project 1
    org_res = await client.post(
        "/api/v1/orgs",
        json={"name": "Acme Corp"},
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert org_res.status_code == 201
    org_id = org_res.json()["id"]

    proj_res = await client.post(
        f"/api/v1/orgs/{org_id}/projects",
        json={"name": "Web App", "platform": "nextjs"},
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert proj_res.status_code == 201
    proj_id = proj_res.json()["project"]["id"]
    key_id = proj_res.json()["initial_api_key"]["id"]
    raw_key = proj_res.json()["initial_api_key"]["raw_key"]

    # Bob is NOT in Org A -> cross-org access denied
    r_bob_proj = await client.get(
        f"/api/v1/orgs/{org_id}/projects",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert r_bob_proj.status_code == 403

    r_bob_issues = await client.get(
        f"/api/v1/projects/{proj_id}/issues",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert r_bob_issues.status_code == 403

    # Alice adds Bob as a regular "member"
    r_add_member = await client.post(
        f"/api/v1/orgs/{org_id}/members",
        json={"email": "bob@other.dev", "role": "member"},
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert r_add_member.status_code == 201

    # Bob can now read projects/issues, but cannot create keys or projects (RBAC)
    assert (
        await client.get(
            f"/api/v1/projects/{proj_id}/issues",
            headers={"Authorization": f"Bearer {bob_token}"},
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/projects/{proj_id}/keys",
            json={"name": "Bob Key"},
            headers={"Authorization": f"Bearer {bob_token}"},
        )
    ).status_code == 403

    # Initial API key works for ingestion
    assert (
        await client.post(
            "/api/v1/events",
            json=_sample_envelope(),
            headers={"X-Erris-Key": raw_key},
        )
    ).status_code == 202

    # Rotate key -> old key is revoked (403), new key works (202)
    rot_res = await client.post(
        f"/api/v1/projects/{proj_id}/keys/{key_id}/rotate",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert rot_res.status_code == 200
    new_raw_key = rot_res.json()["raw_key"]

    assert (
        await client.post(
            "/api/v1/events",
            json=_sample_envelope(),
            headers={"X-Erris-Key": raw_key},
        )
    ).status_code == 403

    assert (
        await client.post(
            "/api/v1/events",
            json=_sample_envelope(),
            headers={"X-Erris-Key": new_raw_key},
        )
    ).status_code == 202

    # Verify audit logs were written
    async with session_factory() as session:
        logs = (await session.scalars(select(AuditLog))).all()
        actions = {log.action for log in logs}
        assert {"org.created", "project.created", "member.added", "api_key.rotated"}.issubset(actions)
