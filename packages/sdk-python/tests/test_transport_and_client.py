import asyncio
import json
import time

import fakeredis.aioredis
import pytest
from app.core.config import Settings
from app.main import create_app
from app.security.api_key import ApiKeyRecord, InMemoryApiKeyStore
from fastapi.testclient import TestClient

import erris_sdk
from erris_sdk.asgi import ErrisAsgiMiddleware
from erris_sdk.config import resolve_config
from erris_sdk.transport import BatchWorker, EventQueue, TransportResult


def _sample_event(event_id: str, extra_pad: int = 0) -> dict:
    return {
        "schema_version": "1.0",
        "event_id": event_id,
        "timestamp": "2026-12-31T00:00:00+00:00",
        "level": "error",
        "platform": "python",
        "environment": "test",
        "exception": {
            "type": "RuntimeError",
            "value": f"Error {event_id}",
            "mechanism": {"type": "generic", "handled": True},
            "stacktrace": {"frames": []},
        },
        "breadcrumbs": [],
        "contexts": {},
        "tags": {},
        "extra": {"pad": "x" * extra_pad} if extra_pad else {},
        "sdk": {"name": "erris-python", "version": "0.1.0"},
    }


def test_event_queue_backpressure_and_trimming():
    q = EventQueue(max_events=3, max_bytes=100_000, max_event_bytes=1024)
    q.enqueue(_sample_event("1"))
    q.enqueue(_sample_event("2"))
    q.enqueue(_sample_event("3"))
    q.enqueue(_sample_event("4"))
    assert q.size() == 3
    assert q.dropped() == 1
    assert [e["event_id"] for e in q.drain(10)] == ["2", "3", "4"]

    # Oversized single event gets trimmed instead of crashing
    assert q.enqueue(_sample_event("big", extra_pad=2000)) is True
    drained = q.drain(1)
    assert drained[0]["extra"] == {"__erris_trimmed__": True}


def test_batch_worker_retries_429_and_503_but_not_401():
    responses = iter(
        [
            TransportResult(
                ok=False, status=429, retryable=True, retry_after_seconds=0.01
            ),
            TransportResult(ok=False, status=503, retryable=True),
            TransportResult(ok=True, status=202, retryable=False),
        ]
    )
    calls: list[dict] = []

    def sender(env: dict) -> TransportResult:
        calls.append(env)
        return next(responses)

    cfg = resolve_config(
        api_key="erris_live_test",
        endpoint="https://api.erris.local",
        flush_interval_seconds=60.0,
        retry_base_delay_seconds=0.01,
        max_retry_attempts=3,
    )
    worker = BatchWorker(cfg, sender=sender)
    worker.enqueue(_sample_event("e1"))
    worker.flush(timeout=1.0)
    time.sleep(0.05)
    worker.flush(timeout=1.0)
    time.sleep(0.05)
    worker.flush(timeout=1.0)

    stats = worker.stats()
    assert len(calls) == 3
    assert stats["sent"] == 1
    assert stats["retried"] == 2
    assert stats["failed"] == 0
    worker.shutdown(timeout=1.0)

    # Non-retryable 401
    cfg2 = resolve_config(
        api_key="erris_live_bad",
        endpoint="https://api.erris.local",
        flush_interval_seconds=60.0,
    )
    worker2 = BatchWorker(
        cfg2,
        sender=lambda _env: TransportResult(ok=False, status=401, retryable=False),
    )
    worker2.enqueue(_sample_event("e2"))
    worker2.flush(timeout=1.0)
    assert worker2.stats()["failed"] == 1
    assert worker2.stats()["retried"] == 0
    worker2.shutdown(timeout=1.0)


def test_python_sdk_end_to_end_with_fastapi_ingestion_and_asgi():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    settings = Settings(api_key_pepper="test-pepper", ingest_rate_limit_per_minute=100)
    key_store = InMemoryApiKeyStore()
    key_store.register_key(
        "erris_live_py_test",
        settings.api_key_pepper,
        ApiKeyRecord(
            key_id="k1",
            project_id="proj-py",
            organization_id="org-py",
            key_prefix="erris_live_py",
        ),
    )
    app = create_app(settings=settings, redis_client=redis, api_key_store=key_store)

    with TestClient(app) as api_client:

        def test_client_sender(envelope: dict) -> TransportResult:
            res = api_client.post(
                "/api/v1/events",
                json=envelope,
                headers={"X-Erris-Key": "erris_live_py_test"},
            )
            return TransportResult(
                ok=res.status_code == 202, status=res.status_code, retryable=False
            )

        erris_sdk.init(
            api_key="erris_live_py_test",
            endpoint="http://testserver",
            platform="python",
            environment="staging",
            release="0.1.0",
            capture_global_exceptions=False,
            sender=test_client_sender,
        )

        erris_sdk.set_tag("service", "billing")
        erris_sdk.set_route("/api/charge")
        erris_sdk.set_extra("password", "raw-secret")
        erris_sdk.add_breadcrumb(
            category="http", message="POST /charge for alice@example.com"
        )

        try:
            raise KeyError("missing_customer")
        except KeyError as exc:
            event_id = erris_sdk.capture_exception(exc)
        assert event_id is not None

        # Verify ASGI middleware captures unhandled exceptions and re-raises
        async def failing_asgi_app(scope, receive, send):
            raise RuntimeError("ASGI crash")

        wrapped = ErrisAsgiMiddleware(failing_asgi_app)
        with pytest.raises(RuntimeError, match="ASGI crash"):
            asyncio.run(
                wrapped(
                    {
                        "type": "http",
                        "method": "GET",
                        "path": "/boom",
                        "headers": [(b"authorization", b"Bearer secret")],
                    },
                    None,
                    None,
                )
            )

        erris_sdk.close(timeout=2.0)

        entries = asyncio.run(redis.xrange(settings.ingest_stream_key))
        assert len(entries) == 2
        first_payload = json.loads(entries[0][1]["payload"])
        assert first_payload["platform"] == "python"
        assert first_payload["extra"]["password"] == "[REDACTED]"
        assert (
            first_payload["breadcrumbs"][0]["message"] == "POST /charge for [REDACTED]"
        )

        second_payload = json.loads(entries[1][1]["payload"])
        assert second_payload["request"]["route"] == "/boom"
        assert second_payload["request"]["headers"]["authorization"] == "[REDACTED]"
