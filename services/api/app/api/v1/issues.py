from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.operations import Alert, Integration
from app.models.telemetry import Event, Issue, IssueActivity, Release
from app.security.auth import get_current_user, get_db, record_audit_log, require_project_access
from app.services.ai_debugger import (
    InvestigationResult,
    LLMProviderError,
    TokenBudgetExceededError,
    run_ai_investigation,
)
from app.services.github import (
    GitHubClient,
    GitHubError,
    HttpxGitHubClient,
    fetch_stacktrace_sources,
    seal_secret,
    unseal_secret,
)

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


class InvestigationRecordOut(BaseModel):
    id: UUID
    created_at: datetime
    result: InvestigationResult


class GitHubConnectRequest(BaseModel):
    repository: str = Field(min_length=3, max_length=255, pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    default_branch: str = Field(default="main", min_length=1, max_length=120)
    access_token: str = Field(default="", max_length=512)


class GitHubIntegrationOut(BaseModel):
    connected: bool
    repository: str | None = None
    default_branch: str | None = None
    has_token: bool = False


class CreateReleaseRequest(BaseModel):
    version: str = Field(min_length=1, max_length=128)
    commit_sha: str | None = Field(default=None, max_length=64)
    repository: str | None = Field(default=None, max_length=255)


class CreatePullRequestBody(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=1, max_length=4000)
    head_branch: str = Field(min_length=1, max_length=120)
    base_branch: str | None = Field(default=None, max_length=120)
    authorized: bool = False


class CreateAlertRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    rule_type: str = Field(pattern="^(new_issue|spike|regression)$")
    threshold_config: dict[str, Any] = Field(default_factory=dict)
    channels: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True


class UpdateAlertRequest(BaseModel):
    is_enabled: bool | None = None
    channels: dict[str, Any] | None = None
    threshold_config: dict[str, Any] | None = None


class AlertOut(BaseModel):
    id: UUID
    name: str
    rule_type: str
    threshold_config: dict[str, Any]
    channels: dict[str, Any]
    is_enabled: bool
    last_triggered_at: datetime | None
    created_at: datetime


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


@router.post("/issues/{issue_id}/investigate", response_model=InvestigationRecordOut)
async def investigate_issue(
    project_id: UUID,
    issue_id: UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> InvestigationRecordOut:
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
    if latest is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Issue has no captured events to investigate",
        )

    event_payload = {
        "environment": latest.environment,
        "route": latest.route,
        "exception_type": latest.exception_type,
        "exception_value": latest.exception_value,
        "stacktrace": latest.stacktrace,
        "breadcrumbs": latest.breadcrumbs,
        "contexts": latest.contexts,
        "request": latest.request,
        "tags": latest.tags,
    }

    settings = request.app.state.settings
    redis = getattr(request.app.state, "redis", None)
    provider = getattr(request.app.state, "llm_provider", None)
    github_client: GitHubClient = getattr(request.app.state, "github_client", None) or HttpxGitHubClient()

    source_code_context: dict[str, str] | None = None
    gh_integration = await db.scalar(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.provider == "github",
            Integration.is_active.is_(True),
        )
    )
    if gh_integration is not None:
        repo = str((gh_integration.config or {}).get("repository") or "")
        ref = str((gh_integration.config or {}).get("default_branch") or "main")
        if latest.release_id is not None:
            rel_sha = await db.scalar(select(Release.commit_sha).where(Release.id == latest.release_id))
            if rel_sha:
                ref = rel_sha
        token = ""
        if gh_integration.encrypted_credentials:
            token = unseal_secret(gh_integration.encrypted_credentials, settings.jwt_secret_key)
        if repo:
            frames = (latest.stacktrace or {}).get("frames") or []
            try:
                fetched = await fetch_stacktrace_sources(
                    client=github_client,
                    repo=repo,
                    ref=ref,
                    token=token,
                    frames=frames,
                )
                if fetched:
                    source_code_context = fetched
            except GitHubError:
                source_code_context = None

    try:
        result = await run_ai_investigation(
            organization_id=str(project.organization_id),
            issue_title=issue.title,
            issue_culprit=issue.culprit,
            event_payload=event_payload,
            source_code_context=source_code_context,
            settings=settings,
            redis=redis,
            provider=provider,
        )
    except TokenBudgetExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except LLMProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    activity = IssueActivity(
        issue_id=issue.id,
        actor_user_id=user.id,
        action="ai.investigation",
        metadata_=result.model_dump(mode="json"),
    )
    db.add(activity)
    await db.commit()
    await db.refresh(activity)

    return InvestigationRecordOut(
        id=activity.id,
        created_at=activity.created_at,
        result=result,
    )


@router.get("/issues/{issue_id}/investigations", response_model=list[InvestigationRecordOut])
async def list_investigations(
    project_id: UUID,
    issue_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[InvestigationRecordOut]:
    project, _ = await require_project_access(project_id, user, db)
    issue = await db.scalar(
        select(Issue.id).where(
            Issue.id == issue_id,
            Issue.organization_id == project.organization_id,
            Issue.project_id == project.id,
        )
    )
    if issue is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")

    rows = (
        await db.scalars(
            select(IssueActivity)
            .where(IssueActivity.issue_id == issue_id, IssueActivity.action == "ai.investigation")
            .order_by(IssueActivity.created_at.desc())
            .limit(20)
        )
    ).all()
    return [
        InvestigationRecordOut(
            id=row.id,
            created_at=row.created_at,
            result=InvestigationResult.model_validate(row.metadata_),
        )
        for row in rows
    ]


@router.get("/integrations/github", response_model=GitHubIntegrationOut)
async def get_github_integration(
    project_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GitHubIntegrationOut:
    project, _ = await require_project_access(project_id, user, db)
    integ = await db.scalar(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.provider == "github",
            Integration.is_active.is_(True),
        )
    )
    if integ is None:
        return GitHubIntegrationOut(connected=False)
    return GitHubIntegrationOut(
        connected=True,
        repository=(integ.config or {}).get("repository"),
        default_branch=(integ.config or {}).get("default_branch", "main"),
        has_token=bool(integ.encrypted_credentials),
    )


@router.post("/integrations/github", response_model=GitHubIntegrationOut)
async def connect_github_integration(
    project_id: UUID,
    body: GitHubConnectRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GitHubIntegrationOut:
    project, _ = await require_project_access(project_id, user, db, allowed_roles=("owner", "admin"))
    integ = await db.scalar(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.provider == "github",
        )
    )
    sealed = (
        seal_secret(body.access_token.strip(), request.app.state.settings.jwt_secret_key)
        if body.access_token.strip()
        else None
    )

    if integ is None:
        integ = Integration(
            organization_id=project.organization_id,
            project_id=project.id,
            provider="github",
            config={"repository": body.repository, "default_branch": body.default_branch},
            encrypted_credentials=sealed,
            is_active=True,
        )
        db.add(integ)
    else:
        integ.config = {"repository": body.repository, "default_branch": body.default_branch}
        if sealed is not None:
            integ.encrypted_credentials = sealed
        integ.is_active = True

    await record_audit_log(
        db=db,
        organization_id=project.organization_id,
        actor_user_id=user.id,
        action="integration.github_connected",
        resource_type="project",
        resource_id=str(project.id),
        metadata={"repository": body.repository},
    )
    await db.commit()
    return GitHubIntegrationOut(
        connected=True,
        repository=body.repository,
        default_branch=body.default_branch,
        has_token=bool(integ.encrypted_credentials),
    )


@router.post("/releases", response_model=ReleaseOut, status_code=status.HTTP_201_CREATED)
async def upsert_release(
    project_id: UUID,
    body: CreateReleaseRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ReleaseOut:
    project, _ = await require_project_access(project_id, user, db, allowed_roles=("owner", "admin"))
    rel = await db.scalar(
        select(Release).where(Release.project_id == project.id, Release.version == body.version.strip())
    )
    if rel is None:
        rel = Release(
            project_id=project.id,
            version=body.version.strip(),
            commit_sha=body.commit_sha,
            repository=body.repository,
        )
        db.add(rel)
    else:
        if body.commit_sha is not None:
            rel.commit_sha = body.commit_sha
        if body.repository is not None:
            rel.repository = body.repository

    await db.commit()
    await db.refresh(rel)
    cnt = int(
        await db.scalar(select(func.count(Event.id)).where(Event.release_id == rel.id)) or 0
    )
    return ReleaseOut(
        id=rel.id,
        version=rel.version,
        commit_sha=rel.commit_sha,
        repository=rel.repository,
        deployed_at=rel.deployed_at,
        created_at=rel.created_at,
        event_count=cnt,
    )


@router.get("/releases/{release_id}/commit")
async def get_release_commit(
    project_id: UUID,
    release_id: UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    project, _ = await require_project_access(project_id, user, db)
    rel = await db.scalar(
        select(Release).where(Release.id == release_id, Release.project_id == project.id)
    )
    if rel is None or not rel.commit_sha:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Release or correlated commit SHA not found",
        )
    integ = await db.scalar(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.provider == "github",
            Integration.is_active.is_(True),
        )
    )
    if integ is None or not (integ.config or {}).get("repository"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GitHub integration is not connected for this project",
        )

    token = (
        unseal_secret(integ.encrypted_credentials, request.app.state.settings.jwt_secret_key)
        if integ.encrypted_credentials
        else ""
    )
    gh_client: GitHubClient = getattr(request.app.state, "github_client", None) or HttpxGitHubClient()
    try:
        return await gh_client.get_commit(str(integ.config["repository"]), rel.commit_sha, token)
    except GitHubError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/issues/{issue_id}/github/pr")
async def create_github_pr_for_issue(
    project_id: UUID,
    issue_id: UUID,
    body: CreatePullRequestBody,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not body.authorized:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit developer authorization (authorized=true) is required to create a PR",
        )

    project, _ = await require_project_access(project_id, user, db, allowed_roles=("owner", "admin"))
    integ = await db.scalar(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.provider == "github",
            Integration.is_active.is_(True),
        )
    )
    if integ is None or not integ.encrypted_credentials:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GitHub integration with access token is required",
        )

    token = unseal_secret(integ.encrypted_credentials, request.app.state.settings.jwt_secret_key)
    repo = str((integ.config or {}).get("repository") or "")
    base = body.base_branch or str((integ.config or {}).get("default_branch") or "main")
    gh_client: GitHubClient = getattr(request.app.state, "github_client", None) or HttpxGitHubClient()

    try:
        pr = await gh_client.create_pull_request(
            repo=repo,
            title=body.title,
            body=body.body,
            head=body.head_branch,
            base=base,
            token=token,
        )
    except GitHubError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    db.add(
        IssueActivity(
            issue_id=issue_id,
            actor_user_id=user.id,
            action="github.pr_created",
            metadata_=pr,
        )
    )
    await record_audit_log(
        db=db,
        organization_id=project.organization_id,
        actor_user_id=user.id,
        action="github.pr_created",
        resource_type="issue",
        resource_id=str(issue_id),
        metadata=pr,
    )
    await db.commit()
    return pr


@router.get("/alerts", response_model=list[AlertOut])
async def list_alerts(
    project_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AlertOut]:
    project, _ = await require_project_access(project_id, user, db)
    rows = (
        await db.scalars(
            select(Alert).where(Alert.project_id == project.id).order_by(Alert.created_at.desc())
        )
    ).all()
    return [
        AlertOut(
            id=a.id,
            name=a.name,
            rule_type=a.rule_type,
            threshold_config=a.threshold_config,
            channels=a.channels,
            is_enabled=a.is_enabled,
            last_triggered_at=a.last_triggered_at,
            created_at=a.created_at,
        )
        for a in rows
    ]


@router.post("/alerts", response_model=AlertOut, status_code=status.HTTP_201_CREATED)
async def create_alert(
    project_id: UUID,
    body: CreateAlertRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AlertOut:
    project, _ = await require_project_access(project_id, user, db, allowed_roles=("owner", "admin"))
    alert = Alert(
        project_id=project.id,
        name=body.name.strip(),
        rule_type=body.rule_type,
        threshold_config=body.threshold_config,
        channels=body.channels,
        is_enabled=body.is_enabled,
    )
    db.add(alert)
    await db.flush()
    await record_audit_log(
        db=db,
        organization_id=project.organization_id,
        actor_user_id=user.id,
        action="alert.created",
        resource_type="alert",
        resource_id=str(alert.id),
        metadata={"rule_type": body.rule_type},
    )
    await db.commit()
    await db.refresh(alert)
    return AlertOut(
        id=alert.id,
        name=alert.name,
        rule_type=alert.rule_type,
        threshold_config=alert.threshold_config,
        channels=alert.channels,
        is_enabled=alert.is_enabled,
        last_triggered_at=alert.last_triggered_at,
        created_at=alert.created_at,
    )


@router.patch("/alerts/{alert_id}", response_model=AlertOut)
async def update_alert(
    project_id: UUID,
    alert_id: UUID,
    body: UpdateAlertRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AlertOut:
    project, _ = await require_project_access(project_id, user, db, allowed_roles=("owner", "admin"))
    alert = await db.scalar(select(Alert).where(Alert.id == alert_id, Alert.project_id == project.id))
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert rule not found")

    if body.is_enabled is not None:
        alert.is_enabled = body.is_enabled
    if body.channels is not None:
        alert.channels = body.channels
    if body.threshold_config is not None:
        alert.threshold_config = body.threshold_config

    await db.commit()
    await db.refresh(alert)
    return AlertOut(
        id=alert.id,
        name=alert.name,
        rule_type=alert.rule_type,
        threshold_config=alert.threshold_config,
        channels=alert.channels,
        is_enabled=alert.is_enabled,
        last_triggered_at=alert.last_triggered_at,
        created_at=alert.created_at,
    )


@router.delete("/alerts/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert(
    project_id: UUID,
    alert_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    project, _ = await require_project_access(project_id, user, db, allowed_roles=("owner", "admin"))
    alert = await db.scalar(select(Alert).where(Alert.id == alert_id, Alert.project_id == project.id))
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert rule not found")
    await db.delete(alert)
    await db.commit()
