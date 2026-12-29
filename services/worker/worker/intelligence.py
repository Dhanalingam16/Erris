import hashlib
import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.telemetry import Event, Issue, IssueActivity, Release
from worker.alerts import AlertEvaluator
from worker.processor import NormalizedEvent

_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_HEX_RE = re.compile(r"\b0x[0-9a-fA-F]+\b")
_NUM_RE = re.compile(r"\b\d+\b")
_WS_RE = re.compile(r"\s+")


def normalize_message_for_fingerprint(value: str) -> str:
    out = _UUID_RE.sub("<uuid>", value)
    out = _HEX_RE.sub("<hex>", out)
    out = _NUM_RE.sub("<num>", out)
    return _WS_RE.sub(" ", out).strip()


def compute_fingerprint(payload: dict[str, Any]) -> tuple[str, str, str | None]:
    exc = payload.get("exception") or {}
    exc_type = str(exc.get("type") or "Error")
    exc_value = str(exc.get("value") or "")
    frames = (exc.get("stacktrace") or {}).get("frames") or []

    in_app_frames = [f for f in frames if isinstance(f, dict) and f.get("in_app")]
    selected_frames = (in_app_frames or [f for f in frames if isinstance(f, dict)])[:3]

    frame_parts = [
        f"{f.get('filename') or '<unknown>'}:{f.get('function') or '<anonymous>'}"
        for f in selected_frames
    ]
    normalized_val = normalize_message_for_fingerprint(exc_value)
    raw_sig = "|".join([exc_type, normalized_val, *frame_parts])
    fingerprint = hashlib.sha256(raw_sig.encode("utf-8")).hexdigest()

    title = f"{exc_type}: {exc_value}".strip(": ")[:512] or exc_type[:512]
    culprit = frame_parts[0][:512] if frame_parts else None
    if culprit is None:
        route = (payload.get("request") or {}).get("route")
        if isinstance(route, str) and route:
            culprit = route[:512]

    return fingerprint, title, culprit


def _parse_timestamp(raw: Any) -> datetime:
    if isinstance(raw, str) and raw:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class DbEventProcessor:
    """Persists normalized events into PostgreSQL with deduplication and issue grouping."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        alert_evaluator: AlertEvaluator | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._alert_evaluator = alert_evaluator

    async def process(self, event: NormalizedEvent) -> None:
        payload = event.payload
        org_id = UUID(event.organization_id)
        project_id = UUID(event.project_id)
        event_uuid = UUID(str(payload["event_id"]))
        ts = _parse_timestamp(payload.get("timestamp"))

        async with self._session_factory() as session:
            # 1. Duplicate detection on (project_id, event_id)
            existing_event = await session.scalar(
                select(Event.id).where(
                    Event.project_id == project_id,
                    Event.event_id == event_uuid,
                )
            )
            if existing_event is not None:
                return

            # 2. Release resolution
            release_id: UUID | None = None
            has_new_release = False
            release_version = payload.get("release")
            if isinstance(release_version, str) and release_version.strip():
                version_str = release_version.strip()[:128]
                release_obj = await session.scalar(
                    select(Release).where(
                        Release.project_id == project_id,
                        Release.version == version_str,
                    )
                )
                if release_obj is None:
                    release_obj = Release(project_id=project_id, version=version_str)
                    session.add(release_obj)
                    await session.flush()
                    has_new_release = True
                release_id = release_obj.id

            # 3. Deterministic fingerprinting & issue grouping
            fingerprint, title, culprit = compute_fingerprint(payload)
            issue = await session.scalar(
                select(Issue).where(
                    Issue.project_id == project_id,
                    Issue.fingerprint == fingerprint,
                )
            )

            level = str(payload.get("level") or "error")[:16]
            is_new_issue = issue is None
            reopened = False
            if issue is None:
                issue = Issue(
                    organization_id=org_id,
                    project_id=project_id,
                    fingerprint=fingerprint,
                    title=title,
                    culprit=culprit,
                    level=level,
                    status="unresolved",
                    event_count=1,
                    first_seen=ts,
                    last_seen=ts,
                    first_release_id=release_id,
                    last_release_id=release_id,
                )
                session.add(issue)
                await session.flush()
                session.add(
                    IssueActivity(
                        issue_id=issue.id,
                        action="created",
                        metadata_={"event_id": str(event_uuid)},
                    )
                )
            else:
                issue.event_count += 1
                if ts > _as_utc(issue.last_seen):
                    issue.last_seen = ts
                if release_id is not None:
                    issue.last_release_id = release_id
                if issue.status == "resolved":
                    issue.status = "unresolved"
                    reopened = True
                    session.add(
                        IssueActivity(
                            issue_id=issue.id,
                            action="reopened",
                            metadata_={"event_id": str(event_uuid)},
                        )
                    )

            # 4. Persist event occurrence (preserving OpenTelemetry trace context if present)
            exc = payload.get("exception") or {}
            req = payload.get("request")
            route = req.get("route") if isinstance(req, dict) else None
            contexts = dict(payload.get("contexts") or {})
            tags = dict(payload.get("tags") or {})
            if "trace" not in contexts and ("trace_id" in tags or "span_id" in tags):
                contexts["trace"] = {
                    k: tags[k] for k in ("trace_id", "span_id") if k in tags
                }

            db_event = Event(
                organization_id=org_id,
                project_id=project_id,
                issue_id=issue.id,
                release_id=release_id,
                event_id=event_uuid,
                timestamp=ts,
                environment=str(payload.get("environment") or "production")[:64],
                route=str(route)[:512] if isinstance(route, str) and route else None,
                exception_type=str(exc.get("type") or "Error")[:256],
                exception_value=str(exc.get("value") or ""),
                stacktrace=exc.get("stacktrace") or {},
                breadcrumbs=payload.get("breadcrumbs") or [],
                contexts=contexts,
                request=req if isinstance(req, dict) else None,
                tags=tags,
                extra=payload.get("extra") or {},
            )
            session.add(db_event)
            await session.flush()

            if self._alert_evaluator is not None:
                await self._alert_evaluator.evaluate(
                    session=session,
                    project_id=project_id,
                    issue=issue,
                    is_new_issue=is_new_issue,
                    reopened=reopened,
                    has_new_release=has_new_release,
                )

            await session.commit()
