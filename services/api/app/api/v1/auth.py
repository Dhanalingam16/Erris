import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import Organization, OrganizationMember, User, UserSession
from app.security.auth import (
    clear_session_cookies,
    create_access_token_with_jti,
    create_user_session,
    decode_access_token,
    extract_bearer_or_cookie_token,
    get_current_user,
    get_db,
    hash_password,
    hash_refresh_token,
    issue_session_cookies,
    revoke_all_user_sessions,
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
    has_password: bool = True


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


class SessionOut(BaseModel):
    id: UUID
    user_agent: str | None
    ip_address: str | None
    expires_at: datetime
    created_at: datetime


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
    await db.flush()

    settings = request.app.state.settings
    token = await create_user_session(db, user, request, response, settings)
    return AuthResponse(
        access_token=token,
        user=UserOut(id=user.id, email=user.email, full_name=user.full_name, has_password=True),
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
    token = await create_user_session(db, user, request, response, settings)
    return AuthResponse(
        access_token=token,
        user=UserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            has_password=bool(user.password_hash),
        ),
    )


@router.post("/refresh", response_model=AuthResponse)
async def refresh_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    raw_refresh = request.cookies.get("erris_refresh")
    if not raw_refresh:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing refresh token")

    csrf_cookie = request.cookies.get("erris_csrf")
    csrf_header = request.headers.get("X-Erris-CSRF")
    if csrf_cookie and (not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF token missing or invalid")

    settings = request.app.state.settings
    redis = getattr(request.app.state, "redis", None)
    token_hash = hash_refresh_token(raw_refresh, settings.jwt_secret_key)
    session_row = await db.scalar(select(UserSession).where(UserSession.refresh_token_hash == token_hash))
    if session_row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    now = datetime.now(timezone.utc)
    expires_at = (
        session_row.expires_at
        if session_row.expires_at.tzinfo
        else session_row.expires_at.replace(tzinfo=timezone.utc)
    )
    if session_row.revoked_at is not None or expires_at <= now:
        # Refresh token reuse detected -> revoke all active sessions for this user
        await revoke_all_user_sessions(db, redis, session_row.user_id)
        await db.commit()
        clear_session_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token revoked or expired",
        )

    user = await db.scalar(
        select(User).where(User.id == session_row.user_id, User.is_active.is_(True))
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    if redis is not None and session_row.access_jti:
        await redis.setex(
            f"erris:jwt:revoked:{session_row.access_jti}",
            settings.jwt_access_token_expire_minutes * 60,
            "1",
        )

    new_access, new_jti = create_access_token_with_jti(
        user_id=str(user.id),
        secret=settings.jwt_secret_key,
        expires_minutes=settings.jwt_access_token_expire_minutes,
    )
    new_refresh = secrets.token_urlsafe(32)
    new_csrf = secrets.token_urlsafe(24)
    refresh_days = getattr(settings, "session_refresh_expire_days", 14)

    session_row.refresh_token_hash = hash_refresh_token(new_refresh, settings.jwt_secret_key)
    session_row.access_jti = new_jti
    session_row.expires_at = now + timedelta(days=refresh_days)
    await db.commit()

    issue_session_cookies(
        response=response,
        access_token=new_access,
        refresh_token=new_refresh,
        csrf_token=new_csrf,
        access_max_age=settings.jwt_access_token_expire_minutes * 60,
        refresh_max_age=refresh_days * 86_400,
        env=settings.erris_env,
    )
    return AuthResponse(
        access_token=new_access,
        user=UserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            has_password=bool(user.password_hash),
        ),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> None:
    token = extract_bearer_or_cookie_token(request)
    redis = getattr(request.app.state, "redis", None)
    settings = request.app.state.settings
    if token and redis is not None:
        try:
            payload = decode_access_token(token, settings.jwt_secret_key)
            jti = payload.get("jti")
            exp = int(payload.get("exp", 0))
            ttl = max(1, exp - int(time.time()))
            if jti:
                await redis.setex(f"erris:jwt:revoked:{jti}", ttl, "1")
        except HTTPException:
            pass

    raw_refresh = request.cookies.get("erris_refresh")
    if raw_refresh:
        token_hash = hash_refresh_token(raw_refresh, settings.jwt_secret_key)
        sess = await db.scalar(select(UserSession).where(UserSession.refresh_token_hash == token_hash))
        if sess is not None and sess.revoked_at is None:
            sess.revoked_at = datetime.now(timezone.utc)
            await db.commit()

    clear_session_cookies(response)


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
        user=UserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            has_password=bool(user.password_hash),
        ),
        organizations=orgs,
    )


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SessionOut]:
    now = datetime.now(timezone.utc)
    rows = (
        await db.scalars(
            select(UserSession)
            .where(
                UserSession.user_id == user.id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .order_by(UserSession.created_at.desc())
        )
    ).all()
    return [
        SessionOut(
            id=s.id,
            user_agent=s.user_agent,
            ip_address=s.ip_address,
            expires_at=s.expires_at,
            created_at=s.created_at,
        )
        for s in rows
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_session(
    session_id: UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    sess = await db.scalar(
        select(UserSession).where(UserSession.id == session_id, UserSession.user_id == user.id)
    )
    if sess is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    sess.revoked_at = datetime.now(timezone.utc)
    redis = getattr(request.app.state, "redis", None)
    if redis is not None and sess.access_jti:
        await redis.setex(
            f"erris:jwt:revoked:{sess.access_jti}",
            request.app.state.settings.jwt_access_token_expire_minutes * 60,
            "1",
        )
    await db.commit()
