from datetime import datetime, timezone
import json
import secrets
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User
from app.models.operations import Integration
from app.security.auth import (
    get_current_user,
    get_db,
    record_audit_log,
    require_org_membership,
    require_project_access,
)
from app.services.integrations_framework import (
    ExternalIntegrationClient,
    HttpxIntegrationClient,
    IntegrationError,
    build_fernet,
    build_github_app_install_url,
    build_slack_authorize_url,
    decrypt_credentials,
    encrypt_credentials,
)

router = APIRouter(prefix="/api/v1", tags=["integrations"])


class WorkspaceIntegrationOut(BaseModel):
    provider: str
    status: str
    account_name: str | None = None
    scopes: list[str] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime | None = None


class ConnectResponse(BaseModel):
    authorization_url: str


class SelectRepoRequest(BaseModel):
    repository: str = Field(min_length=3, max_length=255)


class SelectSlackChannelRequest(BaseModel):
    channel_id: str = Field(min_length=2, max_length=64)
    channel_name: str = Field(min_length=1, max_length=120)


def _get_client(request: Request) -> ExternalIntegrationClient:
    return getattr(request.app.state, "integration_client", None) or HttpxIntegrationClient()


def _get_fernet(request: Request):
    settings = request.app.state.settings
    return build_fernet(settings.token_encryption_key, settings.jwt_secret_key)


@router.get("/orgs/{org_id}/integrations", response_model=list[WorkspaceIntegrationOut])
async def list_workspace_integrations(
    org_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WorkspaceIntegrationOut]:
    await require_org_membership(org_id, user, db)
    rows = (
        await db.scalars(
            select(Integration).where(
                Integration.organization_id == org_id,
                Integration.project_id.is_(None),
                Integration.provider.in_(["github_app", "slack"]),
            )
        )
    ).all()
    by_provider = {r.provider: r for r in rows}

    results: list[WorkspaceIntegrationOut] = []
    for provider in ("github_app", "slack"):
        row = by_provider.get(provider)
        if row is None or not row.is_active:
            results.append(WorkspaceIntegrationOut(provider=provider, status="not_connected"))
            continue
        cfg = row.config or {}
        results.append(
            WorkspaceIntegrationOut(
                provider=provider,
                status="connected" if row.encrypted_credentials else "authorization_expired",
                account_name=cfg.get("account_name"),
                scopes=list(cfg.get("scopes") or []),
                config={k: v for k, v in cfg.items() if k not in {"scopes"}},
                updated_at=row.updated_at,
            )
        )
    return results


@router.post("/orgs/{org_id}/integrations/{provider}/connect", response_model=ConnectResponse)
async def connect_workspace_integration(
    org_id: UUID,
    provider: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConnectResponse:
    await require_org_membership(org_id, user, db, allowed_roles=("owner", "admin"))
    settings = request.app.state.settings
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="State store unavailable")

    state = secrets.token_urlsafe(32)
    if provider == "github_app":
        if not settings.github_app_slug or not settings.github_app_id:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GitHub App is not configured",
            )
        url = build_github_app_install_url(settings.github_app_slug, state)
    elif provider == "slack":
        if not settings.slack_client_id or not settings.slack_client_secret:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Slack OAuth is not configured",
            )
        url = build_slack_authorize_url(settings.slack_client_id, settings.slack_redirect_uri, state)
    else:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unsupported integration provider")

    await redis.setex(
        f"erris:integ:state:{state}",
        600,
        json.dumps({"provider": provider, "org_id": str(org_id), "user_id": str(user.id)}),
    )
    return ConnectResponse(authorization_url=url)


@router.get("/integrations/{provider}/callback")
async def integration_callback(
    provider: str,
    request: Request,
    state: str = Query(default=""),
    code: str = Query(default=""),
    installation_id: str = Query(default=""),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    redis = getattr(request.app.state, "redis", None)
    if redis is None or not state:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid integration state")

    raw_state = await redis.getdel(f"erris:integ:state:{state}")
    if not raw_state:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired integration state")

    state_data = json.loads(raw_state)
    if state_data.get("provider") != provider:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Integration provider mismatch")

    org_id = UUID(state_data["org_id"])
    actor_id = UUID(state_data["user_id"])
    settings = request.app.state.settings
    fernet = _get_fernet(request)
    client = _get_client(request)

    try:
        if provider == "github_app":
            if not installation_id:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing installation_id")
            inst = await client.exchange_github_installation(
                installation_id=installation_id,
                app_id=settings.github_app_id,
                private_key=settings.github_app_private_key,
            )
            config = {
                "installation_id": inst.installation_id,
                "account_name": inst.account_login,
                "expires_at": inst.expires_at,
                "scopes": ["contents:read", "metadata:read"],
            }
            sealed = encrypt_credentials({"access_token": inst.access_token}, fernet)
        elif provider == "slack":
            if not code:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing authorization code")
            slack = await client.exchange_slack_code(
                code=code,
                client_id=settings.slack_client_id,
                client_secret=settings.slack_client_secret,
                redirect_uri=settings.slack_redirect_uri,
            )
            config = {
                "team_id": slack.team_id,
                "account_name": slack.team_name,
                "bot_user_id": slack.bot_user_id,
                "scopes": slack.scope.split(","),
            }
            sealed = encrypt_credentials({"access_token": slack.access_token}, fernet)
        else:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unsupported provider")
    except IntegrationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    row = await db.scalar(
        select(Integration).where(
            Integration.organization_id == org_id,
            Integration.project_id.is_(None),
            Integration.provider == provider,
        )
    )
    if row is None:
        row = Integration(
            organization_id=org_id,
            project_id=None,
            provider=provider,
            config=config,
            encrypted_credentials=sealed,
            is_active=True,
        )
        db.add(row)
    else:
        row.config = config
        row.encrypted_credentials = sealed
        row.is_active = True

    await record_audit_log(
        db=db,
        organization_id=org_id,
        actor_user_id=actor_id,
        action=f"integration.{provider}_connected",
        resource_type="organization",
        resource_id=str(org_id),
        metadata={"account_name": config.get("account_name")},
    )
    await db.commit()
    return RedirectResponse(
        url=f"{settings.frontend_url.rstrip('/')}/integrations?connected={provider}",
        status_code=status.HTTP_302_FOUND,
    )


@router.delete("/orgs/{org_id}/integrations/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_workspace_integration(
    org_id: UUID,
    provider: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    await require_org_membership(org_id, user, db, allowed_roles=("owner", "admin"))
    row = await db.scalar(
        select(Integration).where(
            Integration.organization_id == org_id,
            Integration.project_id.is_(None),
            Integration.provider == provider,
        )
    )
    if row is None or not row.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration not connected")

    if row.encrypted_credentials:
        try:
            creds = decrypt_credentials(row.encrypted_credentials, _get_fernet(request))
            token = str(creds.get("access_token") or "")
            if token:
                client = _get_client(request)
                if provider == "github_app":
                    await client.revoke_github_installation_token(access_token=token)
                elif provider == "slack":
                    await client.revoke_slack_token(access_token=token)
        except Exception:
            pass

    row.is_active = False
    row.encrypted_credentials = None
    await record_audit_log(
        db=db,
        organization_id=org_id,
        actor_user_id=user.id,
        action=f"integration.{provider}_disconnected",
        resource_type="organization",
        resource_id=str(org_id),
    )
    await db.commit()


async def _get_active_org_integration(
    org_id: UUID,
    provider: str,
    request: Request,
    db: AsyncSession,
) -> tuple[Integration, dict[str, Any]]:
    row = await db.scalar(
        select(Integration).where(
            Integration.organization_id == org_id,
            Integration.project_id.is_(None),
            Integration.provider == provider,
            Integration.is_active.is_(True),
        )
    )
    if row is None or not row.encrypted_credentials:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{provider} integration is not connected",
        )
    creds = decrypt_credentials(row.encrypted_credentials, _get_fernet(request))

    # Refresh GitHub App installation token if expired
    if provider == "github_app":
        expires_raw = (row.config or {}).get("expires_at")
        expired = False
        if isinstance(expires_raw, str) and expires_raw:
            try:
                exp_dt = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
                expired = exp_dt <= datetime.now(timezone.utc)
            except ValueError:
                expired = False
        if expired:
            settings = request.app.state.settings
            inst = await _get_client(request).exchange_github_installation(
                installation_id=str((row.config or {}).get("installation_id") or ""),
                app_id=settings.github_app_id,
                private_key=settings.github_app_private_key,
            )
            creds = {"access_token": inst.access_token}
            row.encrypted_credentials = encrypt_credentials(creds, _get_fernet(request))
            row.config = {**(row.config or {}), "expires_at": inst.expires_at}
            await db.commit()

    return row, creds


@router.get("/orgs/{org_id}/integrations/github_app/repositories")
async def list_github_app_repositories(
    org_id: UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await require_org_membership(org_id, user, db)
    _row, creds = await _get_active_org_integration(org_id, "github_app", request, db)
    try:
        return await _get_client(request).list_github_installation_repos(
            access_token=str(creds.get("access_token") or "")
        )
    except IntegrationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/projects/{project_id}/integrations/github_app/repository")
async def bind_project_github_app_repository(
    project_id: UUID,
    body: SelectRepoRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    project, _ = await require_project_access(project_id, user, db, allowed_roles=("owner", "admin"))
    row, creds = await _get_active_org_integration(project.organization_id, "github_app", request, db)
    repos = await _get_client(request).list_github_installation_repos(
        access_token=str(creds.get("access_token") or "")
    )
    match = next((r for r in repos if r.get("full_name") == body.repository), None)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Repository is not accessible under this workspace GitHub App installation",
        )

    proj_integ = await db.scalar(
        select(Integration).where(
            Integration.project_id == project.id,
            Integration.provider == "github_app",
        )
    )
    cfg = {
        "repository": match["full_name"],
        "default_branch": match.get("default_branch", "main"),
        "installation_id": (row.config or {}).get("installation_id"),
    }
    if proj_integ is None:
        db.add(
            Integration(
                organization_id=project.organization_id,
                project_id=project.id,
                provider="github_app",
                config=cfg,
                is_active=True,
            )
        )
    else:
        proj_integ.config = cfg
        proj_integ.is_active = True

    await record_audit_log(
        db=db,
        organization_id=project.organization_id,
        actor_user_id=user.id,
        action="project.github_app_repo_bound",
        resource_type="project",
        resource_id=str(project.id),
        metadata={"repository": match["full_name"]},
    )
    await db.commit()
    return cfg


@router.get("/orgs/{org_id}/integrations/slack/channels")
async def list_slack_channels(
    org_id: UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await require_org_membership(org_id, user, db)
    _row, creds = await _get_active_org_integration(org_id, "slack", request, db)
    try:
        return await _get_client(request).list_slack_channels(
            access_token=str(creds.get("access_token") or "")
        )
    except IntegrationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/orgs/{org_id}/integrations/slack/channel")
async def select_slack_channel(
    org_id: UUID,
    body: SelectSlackChannelRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await require_org_membership(org_id, user, db, allowed_roles=("owner", "admin"))
    row = await db.scalar(
        select(Integration).where(
            Integration.organization_id == org_id,
            Integration.project_id.is_(None),
            Integration.provider == "slack",
            Integration.is_active.is_(True),
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Slack integration is not connected")

    row.config = {
        **(row.config or {}),
        "channel_id": body.channel_id,
        "channel_name": body.channel_name,
    }
    await record_audit_log(
        db=db,
        organization_id=org_id,
        actor_user_id=user.id,
        action="integration.slack_channel_selected",
        resource_type="organization",
        resource_id=str(org_id),
        metadata={"channel_id": body.channel_id, "channel_name": body.channel_name},
    )
    await db.commit()
    return {"channel_id": body.channel_id, "channel_name": body.channel_name}
