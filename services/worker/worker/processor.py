import json
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class NormalizedEvent:
    stream_id: str
    batch_id: str
    organization_id: str
    project_id: str
    received_at: str
    payload: dict[str, Any]


class EventProcessor(Protocol):
    async def process(self, event: NormalizedEvent) -> None: ...


class NoopEventProcessor:
    """Default Phase 2 processor; replaced by PostgreSQL persistence in Phase 3."""

    def __init__(self) -> None:
        self.processed_count = 0

    async def process(self, event: NormalizedEvent) -> None:
        self.processed_count += 1


def normalize_stream_message(stream_id: str, fields: dict[str, Any]) -> NormalizedEvent:
    raw_payload = fields.get("payload")
    if not isinstance(raw_payload, str) or not raw_payload:
        raise ValueError("Missing or invalid 'payload' field in stream message")

    parsed = json.loads(raw_payload)
    if not isinstance(parsed, dict):
        raise ValueError("Stream event payload must be a JSON object")

    organization_id = str(fields.get("organization_id") or "")
    project_id = str(fields.get("project_id") or "")
    if not organization_id or not project_id:
        raise ValueError("Missing organization_id or project_id in stream message")

    return NormalizedEvent(
        stream_id=stream_id,
        batch_id=str(fields.get("batch_id") or ""),
        organization_id=organization_id,
        project_id=project_id,
        received_at=str(fields.get("received_at") or ""),
        payload=parsed,
    )
