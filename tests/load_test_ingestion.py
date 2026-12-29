import asyncio
import time
from uuid import uuid4

import fakeredis.aioredis
import httpx
from httpx import ASGITransport

from app.core.config import Settings
from app.main import create_app
from app.security.api_key import ApiKeyRecord, InMemoryApiKeyStore


async def run_load_test(batches: int = 50, events_per_batch: int = 20) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    settings = Settings(
        api_key_pepper="load-pepper",
        ingest_rate_limit_per_minute=100_000,
    )
    key_store = InMemoryApiKeyStore()
    key_store.register_key(
        "erris_load_key",
        settings.api_key_pepper,
        ApiKeyRecord(
            key_id="k-load",
            project_id="proj-load",
            organization_id="org-load",
            key_prefix="erris_load",
        ),
    )

    app = create_app(settings=settings, redis_client=redis, api_key_store=key_store)

    def make_batch() -> dict:
        return {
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
                    "exception": {
                        "type": "LoadError",
                        "value": "Simulated load event",
                        "mechanism": {"type": "generic", "handled": True},
                        "stacktrace": {"frames": []},
                    },
                    "breadcrumbs": [],
                    "contexts": {},
                    "tags": {},
                    "extra": {},
                    "sdk": {"name": "@erris/sdk", "version": "0.1.0"},
                }
                for _ in range(events_per_batch)
            ],
        }

    latencies_ms: list[float] = []
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:

            async def send_one() -> int:
                t0 = time.perf_counter()
                res = await client.post(
                    "/api/v1/events",
                    json=make_batch(),
                    headers={"X-Erris-Key": "erris_load_key"},
                )
                latencies_ms.append((time.perf_counter() - t0) * 1000)
                return res.status_code

            start = time.perf_counter()
            statuses = await asyncio.gather(*(send_one() for _ in range(batches)))
            elapsed = time.perf_counter() - start

    await redis.aclose()

    total_events = batches * events_per_batch
    assert all(s == 202 for s in statuses), f"Unexpected status codes: {set(statuses)}"
    latencies_ms.sort()
    p95 = latencies_ms[int(len(latencies_ms) * 0.95)]
    print(
        f"Load test passed: {total_events} events ({batches} batches) in {elapsed:.2f}s "
        f"({total_events / elapsed:.0f} events/s, p95={p95:.1f}ms)"
    )


if __name__ == "__main__":
    asyncio.run(run_load_test())
