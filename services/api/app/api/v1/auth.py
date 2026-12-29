import time
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import Organization, OrganizationMember, User
from app.security.auth import (
    create_access_token,
    decode_access_token,
    extract_bearer_or_cookie_token,
    get_current_user,
    get_db,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=150)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: UUID
    email: str
    full_name: str


class OrgSummaryOut(BaseModel):
    id: UUID
    name: str
    slug: str
    role: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class MeResponse(BaseModel):
    user: UserOut
    organizations: list[OrgSummaryOut]


def _set_session_cookie(response: Response, token: str, max_age_seconds: int, env: str) -> None:
    response.set_cookie(
        key="erris_session",
        value=token,
        httponly=True,
        samesite="lax",
        secure=(env == "production"),
        max_age=max_age_seconds,
        path="/",
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid email address")

    existing = await db.scalar(select(User.id).where(User.email == email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        email=email,
        password_hash=hash_password(body.password),
        full_name=body.full_name.strip(),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    settings = request.app.state.settings
    token = create_access_token(
        user_id=str(user.id),
        secret=settings.jwt_secret_key,
        expires_minutes=settings.jwt_access_token_expire_minutes,
    )
    _set_session_cookie(
        response,
        token,
        settings.jwt_access_token_expire_minutes * 60,
        settings.erris_env,
    )
    return AuthResponse(
        access_token=token,
        user=UserOut(id=user.id, email=user.email, full_name=user.full_name),
    )


@router.post("/login", response_model=AuthResponse)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    email = body.email.strip().lower()
    user = await db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    settings = request.app.state.settings
    token = create_access_token(
        user_id=str(user.id),
        secret=settings.jwt_secret_key,
        expires_minutes=settings.jwt_access_token_expire_minutes,
    )
    _set_session_cookie(
        response,
        token,
        settings.jwt_access_token_expire_minutes * 60,
        settings.erris_env,
    )
    return AuthResponse(
        access_token=token,
        user=UserOut(id=user.id, email=user.email, full_name=user.full_name),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response) -> None:
    token = extract_bearer_or_cookie_token(request)
    redis = getattr(request.app.state, "redis", None)
    if token and redis is not None:
        try:
            payload = decode_access_token(token, request.app.state.settings.jwt_secret_key)
            jti = payload.get("jti")
            exp = int(payload.get("exp", 0))
            ttl = max(1, exp - int(time.time()))
            if jti:
                await redis.setex(f"erris:jwt:revoked:{jti}", ttl, "1")
        except HTTPException:
            pass
    response.delete_cookie(key="erris_session", path="/")


@router.get("/me", response_model=MeResponse)
async def me(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MeResponse:
    rows = (
        await db.execute(
            select(Organization, OrganizationMember.role)
            .join(OrganizationMember, Organization.id == OrganizationMember.organization_id)
            .where(OrganizationMember.user_id == user.id)
            .order_by(Organization.created_at.asc())
        )
    ).all()

    orgs = [
        OrgSummaryOut(id=org.id, name=org.name, slug=org.slug, role=role)
        for org, role in rows
    ]
    return MeResponse(
        user=UserOut(id=user.id, email=user.email, full_name=user.full_name),
        organizations=orgs,
    )
