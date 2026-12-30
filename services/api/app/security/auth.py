import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import OrganizationMember, Project, User, UserSession
from app.models.operations import AuditLog


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    if not stored_hash:
        return False
    try:
        scheme, salt_hex, hash_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
        return hmac.compare_digest(derived, expected)
    except (ValueError, TypeError):
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_access_token_with_jti(
    user_id: str,
    secret: str,
    expires_minutes: int = 60,
) -> tuple[str, str]:
    now = int(time.time())
    jti = secrets.token_hex(16)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "iat": now,
        "exp": now + max(1, expires_minutes) * 60,
        "jti": jti,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}", jti


def create_access_token(
    user_id: str,
    secret: str,
    expires_minutes: int = 60,
) -> str:
    token, _ = create_access_token_with_jti(user_id, secret, expires_minutes)
    return token


def hash_refresh_token(raw_token: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), raw_token.encode("utf-8"), hashlib.sha256).hexdigest()


def issue_session_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
    access_max_age: int,
    refresh_max_age: int,
    env: str,
) -> None:
    is_prod = env == "production"
    response.set_cookie(
        key="erris_session",
        value=access_token,
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=access_max_age,
        path="/",
    )
    response.set_cookie(
        key="erris_refresh",
        value=refresh_token,
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=refresh_max_age,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key="erris_csrf",
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=is_prod,
        max_age=refresh_max_age,
        path="/",
    )


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(key="erris_session", path="/")
    response.delete_cookie(key="erris_refresh", path="/api/v1/auth")
    response.delete_cookie(key="erris_csrf", path="/")


async def create_user_session(
    db: AsyncSession,
    user: User,
    request: Request,
    response: Response,
    settings: Any,
) -> str:
    access_token, jti = create_access_token_with_jti(
        user_id=str(user.id),
        secret=settings.jwt_secret_key,
        expires_minutes=settings.jwt_access_token_expire_minutes,
    )
    raw_refresh = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    refresh_days = getattr(settings, "session_refresh_expire_days", 14)

    session_row = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_refresh_token(raw_refresh, settings.jwt_secret_key),
        access_jti=jti,
        user_agent=(request.headers.get("user-agent") or "")[:255] or None,
        ip_address=request.client.host if request.client else None,
        expires_at=datetime.now(timezone.utc) + timedelta(days=refresh_days),
    )
    db.add(session_row)
    await db.commit()

    issue_session_cookies(
        response=response,
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
        access_max_age=settings.jwt_access_token_expire_minutes * 60,
        refresh_max_age=refresh_days * 86_400,
        env=settings.erris_env,
    )
    return access_token


async def revoke_all_user_sessions(
    db: AsyncSession,
    redis: Any,
    user_id: UUID,
    ttl_seconds: int = 3600,
) -> None:
    now = datetime.now(timezone.utc)
    active_sessions = (
        await db.scalars(
            select(UserSession).where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
            )
        )
    ).all()
    for sess in active_sessions:
        sess.revoked_at = now
        if redis is not None and sess.access_jti:
            await redis.setex(f"erris:jwt:revoked:{sess.access_jti}", ttl_seconds, "1")
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def decode_access_token(token: str, secret: str) -> dict[str, Any]:
    try:
        header_b64, payload_b64, sig_b64 = token.split(".", 2)
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise ValueError("Invalid signature")
        payload = json.loads(_b64url_decode(payload_b64))
        if not isinstance(payload, dict) or int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expired")
        return payload
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    session_factory = getattr(request.app.state, "db_session_factory", None)
    if session_factory is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not configured",
        )
    async with session_factory() as session:
        yield session


def extract_bearer_or_cookie_token(request: Request) -> str | None:
    auth = request.headers.get("Authorization")
    if auth and auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get("erris_session")
    if cookie_token:
        return cookie_token
    return None


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    auth_header = request.headers.get("Authorization")
    has_bearer = bool(auth_header and auth_header.lower().startswith("bearer "))
    token = extract_bearer_or_cookie_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    # Enforce double-submit CSRF protection for cookie-authenticated state-changing requests
    if not has_bearer and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        csrf_cookie = request.cookies.get("erris_csrf")
        csrf_header = request.headers.get("X-Erris-CSRF")
        if csrf_cookie and (not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF token missing or invalid",
            )

    settings = request.app.state.settings
    payload = decode_access_token(token, settings.jwt_secret_key)

    redis = getattr(request.app.state, "redis", None)
    jti = payload.get("jti")
    if redis is not None and jti:
        revoked = await redis.get(f"erris:jwt:revoked:{jti}")
        if revoked:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session has been logged out",
            )

    try:
        user_id = UUID(str(payload.get("sub")))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
        ) from exc

    user = await db.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )
    return user


async def require_org_membership(
    org_id: UUID,
    user: User,
    db: AsyncSession,
    allowed_roles: tuple[str, ...] | None = None,
) -> OrganizationMember:
    membership = await db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == user.id,
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not a member of this organization",
        )
    if allowed_roles is not None and membership.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient organization permissions",
        )
    return membership


async def require_project_access(
    project_id: UUID,
    user: User,
    db: AsyncSession,
    allowed_roles: tuple[str, ...] | None = None,
) -> tuple[Project, OrganizationMember]:
    project = await db.scalar(select(Project).where(Project.id == project_id))
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    membership = await require_org_membership(
        org_id=project.organization_id,
        user=user,
        db=db,
        allowed_roles=allowed_roles,
    )
    return project, membership


async def record_audit_log(
    db: AsyncSession,
    organization_id: UUID,
    actor_user_id: UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    ip_address: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            metadata_=metadata or {},
        )
    )
