import asyncio
import json
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import ResponseError

from worker.config import WorkerSettings
from worker.processor import EventProcessor, normalize_stream_message


class StreamConsumer:
    def __init__(
        self,
        redis: Redis,
        settings: WorkerSettings,
        processor: EventProcessor,
    ) -> None:
        self._redis = redis
        self._settings = settings
        self._processor = processor

    async def ensure_group(self) -> None:
        try:
            await self._redis.xgroup_create(
                name=self._settings.ingest_stream_key,
                groupname=self._settings.consumer_group,
                id="0",
                mkstream=True,
            )
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    async def run_once(self, block_ms: int | None = None) -> int:
        effective_block = self._settings.block_ms if block_ms is None else block_ms
        entries = await self._redis.xreadgroup(
            groupname=self._settings.consumer_group,
            consumername=self._settings.consumer_name,
            streams={self._settings.ingest_stream_key: ">"},
            count=self._settings.batch_size,
            block=effective_block,
        )
        if not entries:
            return 0

        handled = 0
        for _stream_name, messages in entries:
            for message_id, fields in messages:
                await self._handle_message(message_id, fields)
                handled += 1
        return handled

    async def _handle_message(self, message_id: str, fields: dict[str, Any]) -> None:
        try:
            normalized = normalize_stream_message(message_id, fields)
            await self._processor.process(normalized)
            await self._redis.xack(
                self._settings.ingest_stream_key,
                self._settings.consumer_group,
                message_id,
            )
        except Exception as exc:
            attempts = int(fields.get("_retry_count", 0)) + 1
            if attempts >= self._settings.max_retries:
                await self._send_to_dlq(message_id, fields, str(exc), attempts)
                await self._redis.xack(
                    self._settings.ingest_stream_key,
                    self._settings.consumer_group,
                    message_id,
                )
            else:
                retry_fields = {str(k): str(v) for k, v in fields.items()}
                retry_fields["_retry_count"] = str(attempts)
                await self._redis.xadd(self._settings.ingest_stream_key, retry_fields)
                await self._redis.xack(
                    self._settings.ingest_stream_key,
                    self._settings.consumer_group,
                    message_id,
                )

    async def _send_to_dlq(
        self,
        message_id: str,
        fields: dict[str, Any],
        error: str,
        attempts: int,
    ) -> None:
        dlq_entry = {
            "original_stream_id": message_id,
            "attempts": str(attempts),
            "error": error[:512],
            "fields": json.dumps(fields, default=str),
        }
        await self._redis.xadd(self._settings.ingest_dlq_key, dlq_entry)

    async def run_forever(self, stop_event: asyncio.Event) -> None:
        await self.ensure_group()
        while not stop_event.is_set():
            try:
                await self._redis.set("erris:worker:heartbeat", "alive", ex=30)
            except Exception:
                pass
            await self.run_once()
