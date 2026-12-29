import re
import secrets
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import ApiKey, Organization, OrganizationMember, Project, User
from app.security.api_key import hash_api_key
from app.security.auth import (
    get_current_user,
    get_db,
    record_audit_log,
    require_org_membership,
    require_project_access,
)

router = APIRouter(prefix="/api/v1", tags=["organizations"])

_SLUG_RE = re.compile(r"[^a-z0-9-]+")


def _slugify(value: str) -> str:
    slug = _SLUG_RE.sub("-", value.lower().strip()).strip("-")
    return slug or f"item-{secrets.token_hex(3)}"


def _generate_raw_api_key() -> tuple[str, str]:
    raw_key = f"erris_live_{secrets.token_urlsafe(24)}"
    return raw_key, raw_key[:16]


class CreateOrgRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str | None = Field(default=None, max_length=120)


class OrgOut(BaseModel):
    id: UUID
    name: str
    slug: str
    role: str


class AddMemberRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    role: str = Field(default="member", pattern="^(owner|admin|member)$")


class MemberOut(BaseModel):
    id: UUID
    user_id: UUID
    email: str
    full_name: str
    role: str


class UpdateMemberRoleRequest(BaseModel):
    role: str = Field(pattern="^(owner|admin|member)$")


class CreateProjectRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    platform: str = Field(default="javascript", max_length=32)


class ProjectOut(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    slug: str
    platform: str


class CreateApiKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class ApiKeyOut(BaseModel):
    id: UUID
    name: str
    key_prefix: str
    revoked_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime


class CreatedApiKeyOut(ApiKeyOut):
    raw_key: str


class CreateProjectResponse(BaseModel):
    project: ProjectOut
    initial_api_key: CreatedApiKeyOut


@router.post("/orgs", response_model=OrgOut, status_code=status.HTTP_201_CREATED)
async def create_org(
    body: CreateOrgRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrgOut:
    slug = _slugify(body.slug or body.name)
    existing = await db.scalar(select(Organization.id).where(Organization.slug == slug))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Organization slug already exists")

    org = Organization(name=body.name.strip(), slug=slug)
    db.add(org)
    await db.flush()

    db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="owner"))
    await record_audit_log(
        db=db,
        organization_id=org.id,
        actor_user_id=user.id,
        action="org.created",
        resource_type="organization",
        resource_id=str(org.id),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return OrgOut(id=org.id, name=org.name, slug=org.slug, role="owner")


@router.get("/orgs", response_model=list[OrgOut])
async def list_orgs(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[OrgOut]:
    rows = (
        await db.execute(
            select(Organization, OrganizationMember.role)
            .join(OrganizationMember, Organization.id == OrganizationMember.organization_id)
            .where(OrganizationMember.user_id == user.id)
            .order_by(Organization.created_at.asc())
        )
    ).all()
    return [OrgOut(id=o.id, name=o.name, slug=o.slug, role=role) for o, role in rows]


@router.get("/orgs/{org_id}/members", response_model=list[MemberOut])
async def list_org_members(
    org_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MemberOut]:
    await require_org_membership(org_id, user, db)
    rows = (
        await db.execute(
            select(OrganizationMember, User)
            .join(User, OrganizationMember.user_id == User.id)
            .where(OrganizationMember.organization_id == org_id)
            .order_by(OrganizationMember.created_at.asc())
        )
    ).all()
    return [
        MemberOut(
            id=m.id,
            user_id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=m.role,
        )
        for m, u in rows
    ]


@router.post("/orgs/{org_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
async def add_org_member(
    org_id: UUID,
    body: AddMemberRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemberOut:
    await require_org_membership(org_id, user, db, allowed_roles=("owner", "admin"))
    target_user = await db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if target_user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User with that email not found")

    existing = await db.scalar(
        select(OrganizationMember.id).where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == target_user.id,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User is already a member")

    member = OrganizationMember(organization_id=org_id, user_id=target_user.id, role=body.role)
    db.add(member)
    await db.flush()
    await record_audit_log(
        db=db,
        organization_id=org_id,
        actor_user_id=user.id,
        action="member.added",
        resource_type="organization_member",
        resource_id=str(member.id),
        ip_address=request.client.host if request.client else None,
        metadata={"role": body.role},
    )
    await db.commit()
    return MemberOut(
        id=member.id,
        user_id=target_user.id,
        email=target_user.email,
        full_name=target_user.full_name,
        role=member.role,
    )


@router.patch("/orgs/{org_id}/members/{member_id}", response_model=MemberOut)
async def update_member_role(
    org_id: UUID,
    member_id: UUID,
    body: UpdateMemberRoleRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemberOut:
    await require_org_membership(org_id, user, db, allowed_roles=("owner", "admin"))
    row = (
        await db.execute(
            select(OrganizationMember, User)
            .join(User, OrganizationMember.user_id == User.id)
            .where(OrganizationMember.id == member_id, OrganizationMember.organization_id == org_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
    member, target_user = row
    member.role = body.role
    await record_audit_log(
        db=db,
        organization_id=org_id,
        actor_user_id=user.id,
        action="member.role_updated",
        resource_type="organization_member",
        resource_id=str(member.id),
        metadata={"role": body.role},
    )
    await db.commit()
    return MemberOut(
        id=member.id,
        user_id=target_user.id,
        email=target_user.email,
        full_name=target_user.full_name,
        role=member.role,
    )


@router.post(
    "/orgs/{org_id}/projects",
    response_model=CreateProjectResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_project(
    org_id: UUID,
    body: CreateProjectRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CreateProjectResponse:
    await require_org_membership(org_id, user, db, allowed_roles=("owner", "admin"))
    slug = _slugify(body.name)
    existing = await db.scalar(
        select(Project.id).where(Project.organization_id == org_id, Project.slug == slug)
    )
    if existing is not None:
        slug = f"{slug}-{secrets.token_hex(2)}"

    project = Project(
        organization_id=org_id,
        name=body.name.strip(),
        slug=slug,
        platform=body.platform.strip(),
    )
    db.add(project)
    await db.flush()

    raw_key, key_prefix = _generate_raw_api_key()
    pepper = request.app.state.settings.api_key_pepper
    api_key = ApiKey(
        project_id=project.id,
        name="Default Key",
        key_prefix=key_prefix,
        key_hash=hash_api_key(raw_key, pepper),
        created_by=user.id,
    )
    db.add(api_key)
    await db.flush()

    await record_audit_log(
        db=db,
        organization_id=org_id,
        actor_user_id=user.id,
        action="project.created",
        resource_type="project",
        resource_id=str(project.id),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await db.refresh(api_key)

    return CreateProjectResponse(
        project=ProjectOut(
            id=project.id,
            organization_id=project.organization_id,
            name=project.name,
            slug=project.slug,
            platform=project.platform,
        ),
        initial_api_key=CreatedApiKeyOut(
            id=api_key.id,
            name=api_key.name,
            key_prefix=api_key.key_prefix,
            revoked_at=api_key.revoked_at,
            last_used_at=api_key.last_used_at,
            created_at=api_key.created_at,
            raw_key=raw_key,
        ),
    )


@router.get("/orgs/{org_id}/projects", response_model=list[ProjectOut])
async def list_org_projects(
    org_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProjectOut]:
    await require_org_membership(org_id, user, db)
    projects = (
        await db.scalars(
            select(Project).where(Project.organization_id == org_id).order_by(Project.created_at.asc())
        )
    ).all()
    return [
        ProjectOut(
            id=p.id,
            organization_id=p.organization_id,
            name=p.name,
            slug=p.slug,
            platform=p.platform,
        )
        for p in projects
    ]


@router.get("/projects/{project_id}/keys", response_model=list[ApiKeyOut])
async def list_project_keys(
    project_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ApiKeyOut]:
    await require_project_access(project_id, user, db)
    keys = (
        await db.scalars(
            select(ApiKey).where(ApiKey.project_id == project_id).order_by(ApiKey.created_at.desc())
        )
    ).all()
    return [
        ApiKeyOut(
            id=k.id,
            name=k.name,
            key_prefix=k.key_prefix,
            revoked_at=k.revoked_at,
            last_used_at=k.last_used_at,
            created_at=k.created_at,
        )
        for k in keys
    ]


@router.post("/projects/{project_id}/keys", response_model=CreatedApiKeyOut, status_code=status.HTTP_201_CREATED)
async def create_project_key(
    project_id: UUID,
    body: CreateApiKeyRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CreatedApiKeyOut:
    project, _ = await require_project_access(project_id, user, db, allowed_roles=("owner", "admin"))
    raw_key, key_prefix = _generate_raw_api_key()
    pepper = request.app.state.settings.api_key_pepper
    api_key = ApiKey(
        project_id=project.id,
        name=body.name.strip(),
        key_prefix=key_prefix,
        key_hash=hash_api_key(raw_key, pepper),
        created_by=user.id,
    )
    db.add(api_key)
    await db.flush()
    await record_audit_log(
        db=db,
        organization_id=project.organization_id,
        actor_user_id=user.id,
        action="api_key.created",
        resource_type="api_key",
        resource_id=str(api_key.id),
    )
    await db.commit()
    await db.refresh(api_key)
    return CreatedApiKeyOut(
        id=api_key.id,
        name=api_key.name,
        key_prefix=api_key.key_prefix,
        revoked_at=api_key.revoked_at,
        last_used_at=api_key.last_used_at,
        created_at=api_key.created_at,
        raw_key=raw_key,
    )


@router.post("/projects/{project_id}/keys/{key_id}/rotate", response_model=CreatedApiKeyOut)
async def rotate_project_key(
    project_id: UUID,
    key_id: UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CreatedApiKeyOut:
    project, _ = await require_project_access(project_id, user, db, allowed_roles=("owner", "admin"))
    old_key = await db.scalar(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.project_id == project.id)
    )
    if old_key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")

    old_key.revoked_at = datetime.now(timezone.utc)
    raw_key, key_prefix = _generate_raw_api_key()
    pepper = request.app.state.settings.api_key_pepper
    new_key = ApiKey(
        project_id=project.id,
        name=old_key.name,
        key_prefix=key_prefix,
        key_hash=hash_api_key(raw_key, pepper),
        created_by=user.id,
    )
    db.add(new_key)
    await db.flush()
    await record_audit_log(
        db=db,
        organization_id=project.organization_id,
        actor_user_id=user.id,
        action="api_key.rotated",
        resource_type="api_key",
        resource_id=str(new_key.id),
        metadata={"revoked_key_id": str(old_key.id)},
    )
    await db.commit()
    await db.refresh(new_key)
    return CreatedApiKeyOut(
        id=new_key.id,
        name=new_key.name,
        key_prefix=new_key.key_prefix,
        revoked_at=new_key.revoked_at,
        last_used_at=new_key.last_used_at,
        created_at=new_key.created_at,
        raw_key=raw_key,
    )


@router.delete("/projects/{project_id}/keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_project_key(
    project_id: UUID,
    key_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    project, _ = await require_project_access(project_id, user, db, allowed_roles=("owner", "admin"))
    api_key = await db.scalar(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.project_id == project.id)
    )
    if api_key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")

    api_key.revoked_at = datetime.now(timezone.utc)
    await record_audit_log(
        db=db,
        organization_id=project.organization_id,
        actor_user_id=user.id,
        action="api_key.revoked",
        resource_type="api_key",
        resource_id=str(api_key.id),
    )
    await db.commit()
