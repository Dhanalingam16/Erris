from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.telemetry import Event, Issue, IssueActivity, Release
from app.security.auth import get_current_user, get_db, require_project_access

router = APIRouter(prefix="/api/v1/projects/{project_id}", tags=["issues"])


class IssueOut(BaseModel):
    id: UUID
    project_id: UUID
    fingerprint: str
    title: str
    culprit: str | None
    level: str
    status: str
    event_count: int
    first_seen: datetime
    last_seen: datetime


class EventOut(BaseModel):
    id: UUID
    event_id: UUID
    timestamp: datetime
    environment: str
    route: str | None
    exception_type: str
    exception_value: str
    stacktrace: dict[str, Any]
    breadcrumbs: list[dict[str, Any]]
    contexts: dict[str, Any]
    request: dict[str, Any] | None
    tags: dict[str, Any]
    extra: dict[str, Any]
    release_version: str | None = None


class IssueDetailOut(BaseModel):
    issue: IssueOut
    latest_event: EventOut | None


class UpdateIssueRequest(BaseModel):
    status: str | None = Field(default=None, pattern="^(unresolved|resolved|ignored)$")
    assigned_to: UUID | None = None


class ReleaseOut(BaseModel):
    id: UUID
    version: str
    commit_sha: str | None
    repository: str | None
    deployed_at: datetime | None
    created_at: datetime
    event_count: int


@router.get("/issues", response_model=list[IssueOut])
async def list_issues(
    project_id: UUID,
    status_filter: str | None = Query(default=None, alias="status"),
    level: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[IssueOut]:
    project, _ = await require_project_access(project_id, user, db)
    stmt = select(Issue).where(
        Issue.organization_id == project.organization_id,
        Issue.project_id == project.id,
    )
    if status_filter:
        stmt = stmt.where(Issue.status == status_filter)
    if level:
        stmt = stmt.where(Issue.level == level)
    if q:
        stmt = stmt.where(Issue.title.ilike(f"%{q.strip()}%"))

    rows = (
        await db.scalars(stmt.order_by(Issue.last_seen.desc()).offset(offset).limit(limit))
    ).all()
    return [
        IssueOut(
            id=i.id,
            project_id=i.project_id,
            fingerprint=i.fingerprint,
            title=i.title,
            culprit=i.culprit,
            level=i.level,
            status=i.status,
            event_count=i.event_count,
            first_seen=i.first_seen,
            last_seen=i.last_seen,
        )
        for i in rows
    ]


@router.get("/issues/{issue_id}", response_model=IssueDetailOut)
async def get_issue_detail(
    project_id: UUID,
    issue_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> IssueDetailOut:
    project, _ = await require_project_access(project_id, user, db)
    issue = await db.scalar(
        select(Issue).where(
            Issue.id == issue_id,
            Issue.organization_id == project.organization_id,
            Issue.project_id == project.id,
        )
    )
    if issue is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")

    latest = await db.scalar(
        select(Event)
        .where(Event.issue_id == issue.id, Event.project_id == project.id)
        .order_by(Event.timestamp.desc())
        .limit(1)
    )
    release_version: str | None = None
    if latest is not None and latest.release_id is not None:
        release_version = await db.scalar(
            select(Release.version).where(Release.id == latest.release_id)
        )

    return IssueDetailOut(
        issue=IssueOut(
            id=issue.id,
            project_id=issue.project_id,
            fingerprint=issue.fingerprint,
            title=issue.title,
            culprit=issue.culprit,
            level=issue.level,
            status=issue.status,
            event_count=issue.event_count,
            first_seen=issue.first_seen,
            last_seen=issue.last_seen,
        ),
        latest_event=(
            EventOut(
                id=latest.id,
                event_id=latest.event_id,
                timestamp=latest.timestamp,
                environment=latest.environment,
                route=latest.route,
                exception_type=latest.exception_type,
                exception_value=latest.exception_value,
                stacktrace=latest.stacktrace,
                breadcrumbs=latest.breadcrumbs,
                contexts=latest.contexts,
                request=latest.request,
                tags=latest.tags,
                extra=latest.extra,
                release_version=release_version,
            )
            if latest is not None
            else None
        ),
    )


@router.patch("/issues/{issue_id}", response_model=IssueOut)
async def update_issue(
    project_id: UUID,
    issue_id: UUID,
    body: UpdateIssueRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> IssueOut:
    project, _ = await require_project_access(project_id, user, db)
    issue = await db.scalar(
        select(Issue).where(
            Issue.id == issue_id,
            Issue.organization_id == project.organization_id,
            Issue.project_id == project.id,
        )
    )
    if issue is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")

    if body.status is not None and body.status != issue.status:
        old_status = issue.status
        issue.status = body.status
        db.add(
            IssueActivity(
                issue_id=issue.id,
                actor_user_id=user.id,
                action=f"status.{body.status}",
                metadata_={"from": old_status, "to": body.status},
            )
        )
    if body.assigned_to is not None:
        issue.assigned_to = body.assigned_to

    await db.commit()
    await db.refresh(issue)
    return IssueOut(
        id=issue.id,
        project_id=issue.project_id,
        fingerprint=issue.fingerprint,
        title=issue.title,
        culprit=issue.culprit,
        level=issue.level,
        status=issue.status,
        event_count=issue.event_count,
        first_seen=issue.first_seen,
        last_seen=issue.last_seen,
    )


@router.get("/issues/{issue_id}/events", response_model=list[EventOut])
async def list_issue_events(
    project_id: UUID,
    issue_id: UUID,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[EventOut]:
    project, _ = await require_project_access(project_id, user, db)
    rows = (
        await db.scalars(
            select(Event)
            .where(
                Event.issue_id == issue_id,
                Event.organization_id == project.organization_id,
                Event.project_id == project.id,
            )
            .order_by(Event.timestamp.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [
        EventOut(
            id=e.id,
            event_id=e.event_id,
            timestamp=e.timestamp,
            environment=e.environment,
            route=e.route,
            exception_type=e.exception_type,
            exception_value=e.exception_value,
            stacktrace=e.stacktrace,
            breadcrumbs=e.breadcrumbs,
            contexts=e.contexts,
            request=e.request,
            tags=e.tags,
            extra=e.extra,
        )
        for e in rows
    ]


@router.get("/releases", response_model=list[ReleaseOut])
async def list_releases(
    project_id: UUID,
    limit: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ReleaseOut]:
    project, _ = await require_project_access(project_id, user, db)
    rows = (
        await db.execute(
            select(Release, func.count(Event.id))
            .outerjoin(Event, Event.release_id == Release.id)
            .where(Release.project_id == project.id)
            .group_by(Release.id)
            .order_by(Release.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [
        ReleaseOut(
            id=rel.id,
            version=rel.version,
            commit_sha=rel.commit_sha,
            repository=rel.repository,
            deployed_at=rel.deployed_at,
            created_at=rel.created_at,
            event_count=int(cnt),
        )
        for rel, cnt in rows
    ]
