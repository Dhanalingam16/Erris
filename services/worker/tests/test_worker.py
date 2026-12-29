import json

import fakeredis.aioredis
import pytest

from worker.config import WorkerSettings
from worker.consumer import StreamConsumer
from worker.processor import NoopEventProcessor, NormalizedEvent


class FailingProcessor:
    def __init__(self, fail_times: int) -> None:
        self.fail_times = fail_times
        self.calls = 0
        self.succeeded: list[NormalizedEvent] = []

    async def process(self, event: NormalizedEvent) -> None:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("Transient DB error")
        self.succeeded.append(event)


@pytest.fixture
async def worker_redis():
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    yield redis
    await redis.aclose()


async def test_worker_processes_and_acks_event(worker_redis):
    settings = WorkerSettings(
        ingest_stream_key="erris:test:events",
        ingest_dlq_key="erris:test:dlq",
        consumer_group="test-group",
        consumer_name="worker-1",
        block_ms=10,
        max_retries=3,
    )
    processor = NoopEventProcessor()
    consumer = StreamConsumer(worker_redis, settings, processor)
    await consumer.ensure_group()

    await worker_redis.xadd(
        settings.ingest_stream_key,
        {
            "batch_id": "b1",
            "organization_id": "org_1",
            "project_id": "proj_1",
            "received_at": "2026-12-29T10:00:00Z",
            "payload": json.dumps({"event_id": "e1", "exception": {"type": "Error", "value": "x"}}),
        },
    )

    handled = await consumer.run_once(block_ms=10)
    assert handled == 1
    assert processor.processed_count == 1
    pending = await worker_redis.xpending(settings.ingest_stream_key, settings.consumer_group)
    assert pending["pending"] == 0


async def test_worker_retries_and_routes_to_dlq(worker_redis):
    settings = WorkerSettings(
        ingest_stream_key="erris:test:events",
        ingest_dlq_key="erris:test:dlq",
        consumer_group="test-group",
        consumer_name="worker-1",
        block_ms=10,
        max_retries=3,
    )
    processor = FailingProcessor(fail_times=10)
    consumer = StreamConsumer(worker_redis, settings, processor)
    await consumer.ensure_group()

    await worker_redis.xadd(
        settings.ingest_stream_key,
        {
            "batch_id": "b2",
            "organization_id": "org_1",
            "project_id": "proj_1",
            "received_at": "2026-12-29T10:00:00Z",
            "payload": json.dumps({"event_id": "e2"}),
        },
    )

    # 3 attempts -> 3rd attempt routes to DLQ
    for _ in range(3):
        await consumer.run_once(block_ms=10)

    assert processor.calls == 3
    dlq_entries = await worker_redis.xrange(settings.ingest_dlq_key)
    assert len(dlq_entries) == 1
    _dlq_id, dlq_fields = dlq_entries[0]
    assert dlq_fields["attempts"] == "3"
    assert "Transient DB error" in dlq_fields["error"]
