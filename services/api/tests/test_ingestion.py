import json
from uuid import uuid4

import fakeredis.aioredis
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app
from app.security.api_key import ApiKeyRecord, InMemoryApiKeyStore


def make_valid_envelope(extra: dict | None = None, message: str = "Boom") -> dict:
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
                    "value": message,
                    "mechanism": {"type": "generic", "handled": True},
                    "stacktrace": {"frames": []},
                },
                "breadcrumbs": [],
                "contexts": {},
                "tags": {},
                "extra": extra or {},
                "sdk": {"name": "@erris/sdk", "version": "0.1.0"},
            }
        ],
    }


@pytest.fixture
async def api_context():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    settings = Settings(
        api_key_pepper="test-pepper",
        ingest_max_batch_bytes=524_288,
        ingest_max_event_bytes=4096,
        ingest_rate_limit_per_minute=5,
    )
    key_store = InMemoryApiKeyStore()
    key_store.register_key(
        "erris_live_valid",
        settings.api_key_pepper,
        ApiKeyRecord(
            key_id="k1",
            project_id="proj_1",
            organization_id="org_1",
            key_prefix="erris_live",
            revoked=False,
        ),
    )
    key_store.register_key(
        "erris_live_revoked",
        settings.api_key_pepper,
        ApiKeyRecord(
            key_id="k2",
            project_id="proj_1",
            organization_id="org_1",
            key_prefix="erris_live",
            revoked=True,
        ),
    )
    app = create_app(settings=settings, redis_client=redis, api_key_store=key_store)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, redis, settings
    await redis.aclose()


async def test_healthz_ok(api_context):
    client, _redis, _settings = api_context
    res = await client.get("/healthz")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "redis": "ok"}


async def test_ingest_auth_errors(api_context):
    client, _redis, _settings = api_context
    body = make_valid_envelope()

    res_missing = await client.post("/api/v1/events", json=body)
    assert res_missing.status_code == 401

    res_invalid = await client.post(
        "/api/v1/events",
        json=body,
        headers={"X-Erris-Key": "wrong_key"},
    )
    assert res_invalid.status_code == 401

    res_revoked = await client.post(
        "/api/v1/events",
        json=body,
        headers={"X-Erris-Key": "erris_live_revoked"},
    )
    assert res_revoked.status_code == 403


async def test_ingest_valid_and_scrubs_pii(api_context):
    client, redis, settings = api_context
    body = make_valid_envelope(
        extra={"password": "secret123", "note": "Reach alice@example.com"},
        message="Bearer my-secret-token-xyz",
    )

    res = await client.post(
        "/api/v1/events",
        json=body,
        headers={"Authorization": "Bearer erris_live_valid"},
    )
    assert res.status_code == 202
    data = res.json()
    assert data["accepted"] == 1
    assert data["rejected"] == 0

    entries = await redis.xrange(settings.ingest_stream_key)
    assert len(entries) == 1
    _msg_id, fields = entries[0]
    assert fields["project_id"] == "proj_1"
    assert fields["organization_id"] == "org_1"
    stored = json.loads(fields["payload"])
    assert stored["extra"]["password"] == "[REDACTED]"
    assert stored["extra"]["note"] == "Reach [REDACTED]"
    assert stored["exception"]["value"] == "Bearer [REDACTED]"


async def test_ingest_malformed_and_oversized_batch(api_context):
    client, _redis, _settings = api_context

    res_bad_json = await client.post(
        "/api/v1/events",
        content="{not-json",
        headers={"X-Erris-Key": "erris_live_valid", "Content-Type": "application/json"},
    )
    assert res_bad_json.status_code == 400

    res_bad_schema = await client.post(
        "/api/v1/events",
        json={"events": []},
        headers={"X-Erris-Key": "erris_live_valid"},
    )
    assert res_bad_schema.status_code == 400

    huge_payload = "x" * 600_000
    res_too_large = await client.post(
        "/api/v1/events",
        content=huge_payload,
        headers={"X-Erris-Key": "erris_live_valid", "Content-Type": "application/json"},
    )
    assert res_too_large.status_code == 413


async def test_ingest_oversized_single_event_rejected_and_rate_limit(api_context):
    client, _redis, _settings = api_context
    # Single event > 4096 bytes -> rejected inside 202 response
    oversized = make_valid_envelope(extra={"blob": "a" * 5000})
    res = await client.post(
        "/api/v1/events",
        json=oversized,
        headers={"X-Erris-Key": "erris_live_valid"},
    )
    assert res.status_code == 202
    assert res.json()["accepted"] == 0
    assert res.json()["rejected"] == 1

    # Rate limit is 5/min; 4 more succeed, 5th triggers 429
    small = make_valid_envelope()
    for _ in range(4):
        r = await client.post("/api/v1/events", json=small, headers={"X-Erris-Key": "erris_live_valid"})
        assert r.status_code == 202

    r_limited = await client.post("/api/v1/events", json=small, headers={"X-Erris-Key": "erris_live_valid"})
    assert r_limited.status_code == 429
    assert int(r_limited.headers["Retry-After"]) >= 1
