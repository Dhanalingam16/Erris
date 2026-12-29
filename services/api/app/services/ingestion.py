import json
from datetime import datetime, timezone
from uuid import uuid4

from redis.asyncio import Redis

from app.schemas.events import EventBatchEnvelopeSchema, IngestBatchResponse
from app.security.api_key import ApiKeyRecord
from app.security.sanitizer import sanitize_event_dict


class IngestionService:
    def __init__(
        self,
        redis: Redis,
        stream_key: str,
        max_event_bytes: int,
    ) -> None:
        self._redis = redis
        self._stream_key = stream_key
        self._max_event_bytes = max_event_bytes

    async def enqueue_batch(
        self,
        project: ApiKeyRecord,
        envelope: EventBatchEnvelopeSchema,
    ) -> IngestBatchResponse:
        batch_id = str(uuid4())
        received_at = datetime.now(timezone.utc).isoformat()
        accepted = 0
        rejected = 0

        pipe = self._redis.pipeline(transaction=False)
        for event in envelope.events:
            raw_dict = event.model_dump(mode="json")
            sanitized = sanitize_event_dict(raw_dict)
            serialized = json.dumps(sanitized, separators=(",", ":"))
            if len(serialized.encode("utf-8")) > self._max_event_bytes:
                rejected += 1
                continue

            stream_payload = {
                "batch_id": batch_id,
                "organization_id": project.organization_id,
                "project_id": project.project_id,
                "received_at": received_at,
                "payload": serialized,
            }
            pipe.xadd(self._stream_key, stream_payload)
            accepted += 1

        if accepted > 0:
            await pipe.execute()

        return IngestBatchResponse(
            accepted=accepted,
            rejected=rejected,
            batch_id=batch_id,
        )
