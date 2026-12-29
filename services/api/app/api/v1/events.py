import json

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import ValidationError

from app.schemas.events import EventBatchEnvelopeSchema, IngestBatchResponse
from app.security.api_key import authenticate_project_key
from app.services.ingestion import IngestionService
from app.services.rate_limit import RedisRateLimiter

router = APIRouter(prefix="/api/v1", tags=["ingestion"])


@router.post(
    "/events",
    response_model=IngestBatchResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def ingest_events(request: Request) -> IngestBatchResponse:
    settings = request.app.state.settings
    key_store = request.app.state.api_key_store
    redis = request.app.state.redis

    project = await authenticate_project_key(
        request=request,
        store=key_store,
        pepper=settings.api_key_pepper,
    )

    # Enforce total batch byte limit before full JSON parsing
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > settings.ingest_max_batch_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail="Batch payload exceeds maximum allowed size",
                )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Content-Length header",
            )

    raw_body = await request.body()
    if len(raw_body) > settings.ingest_max_batch_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Batch payload exceeds maximum allowed size",
        )

    try:
        parsed_json = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed JSON payload",
        )

    try:
        envelope = EventBatchEnvelopeSchema.model_validate(parsed_json)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=exc.errors(),
        )

    if len(envelope.events) > settings.ingest_max_batch_events:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Batch exceeds maximum of {settings.ingest_max_batch_events} events",
        )

    limiter = RedisRateLimiter(redis, settings.ingest_rate_limit_per_minute)
    rate_result = await limiter.check(project.project_id, cost=len(envelope.events))
    if not rate_result.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Project ingestion rate limit exceeded",
            headers={"Retry-After": str(rate_result.retry_after_seconds)},
        )

    service = IngestionService(
        redis=redis,
        stream_key=settings.ingest_stream_key,
        max_event_bytes=settings.ingest_max_event_bytes,
    )
    return await service.enqueue_batch(project, envelope)
