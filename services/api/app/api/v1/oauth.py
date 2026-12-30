from datetime import datetime
import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import User, UserIdentity
from app.security.auth import (
    create_user_session,
    get_current_user,
    get_db,
    verify_password,
)
from app.services.oauth import (
    HttpxOAuthProviderClient,
    OAuthError,
    OAuthProviderClient,
    VerifiedOAuthProfile,
    build_github_authorize_url,
    build_google_authorize_url,
    consume_oauth_state,
    generate_pkce_pair,
    store_oauth_state,
)

router = APIRouter(prefix="/api/v1/auth", tags=["oauth"])


class IdentityOut(BaseModel):
    provider: str
    email: str
    email_verified: bool
    created_at: datetime


class LinkStartRequest(BaseModel):
    current_password: str | None = None


class LinkStartResponse(BaseModel):
    authorization_url: str


def _get_oauth_client(request: Request) -> OAuthProviderClient:
    return getattr(request.app.state, "oauth_client", None) or HttpxOAuthProviderClient()


async def _start_oauth_flow(
    *,
    provider: str,
    mode: str,
    user_id: str | None,
    request: Request,
) -> str:
    settings = request.app.state.settings
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OAuth state store unavailable",
        )

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(24)
    verifier, challenge = generate_pkce_pair()

    if provider == "google":
        if not settings.google_client_id or not settings.google_client_secret:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Google OAuth is not configured",
            )
        await store_oauth_state(
            redis,
            state,
            {
                "provider": "google",
                "mode": mode,
                "user_id": user_id,
                "nonce": nonce,
                "code_verifier": verifier,
            },
        )
        return build_google_authorize_url(
            client_id=settings.google_client_id,
            redirect_uri=settings.google_redirect_uri,
            state=state,
            nonce=nonce,
            code_challenge=challenge,
        )

    if provider == "github":
        if not settings.github_oauth_client_id or not settings.github_oauth_client_secret:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GitHub OAuth is not configured",
            )
        await store_oauth_state(
            redis,
            state,
            {
                "provider": "github",
                "mode": mode,
                "user_id": user_id,
            },
        )
        return build_github_authorize_url(
            client_id=settings.github_oauth_client_id,
            redirect_uri=settings.github_oauth_redirect_uri,
            state=state,
        )

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unsupported OAuth provider")


@router.get("/oauth/{provider}/start")
async def oauth_login_start(provider: str, request: Request) -> RedirectResponse:
    url = await _start_oauth_flow(provider=provider, mode="login", user_id=None, request=request)
    return RedirectResponse(url=url, status_code=status.HTTP_302_FOUND)


@router.post("/oauth/{provider}/link/start", response_model=LinkStartResponse)
async def oauth_link_start(
    provider: str,
    body: LinkStartRequest,
    request: Request,
    user: User = Depends(get_current_user),
) -> LinkStartResponse:
    if user.password_hash:
        if not body.current_password or not verify_password(body.current_password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Current password confirmation required to link a new sign-in provider",
            )
    url = await _start_oauth_flow(
        provider=provider,
        mode="link",
        user_id=str(user.id),
        request=request,
    )
    return LinkStartResponse(authorization_url=url)


async def _resolve_profile_user(
    *,
    profile: VerifiedOAuthProfile,
    mode: str,
    link_user_id: str | None,
    db: AsyncSession,
) -> User:
    if not profile.email_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provider email must be verified",
        )

    existing_identity = await db.scalar(
        select(UserIdentity).where(
            UserIdentity.provider == profile.provider,
            UserIdentity.provider_user_id == profile.provider_user_id,
        )
    )

    if mode == "link":
        if not link_user_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid link state")
        target_uid = UUID(link_user_id)
        if existing_identity is not None and existing_identity.user_id != target_uid:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This provider account is already linked to another Erris user",
            )
        user = await db.scalar(select(User).where(User.id == target_uid, User.is_active.is_(True)))
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
        if existing_identity is None:
            db.add(
                UserIdentity(
                    user_id=user.id,
                    provider=profile.provider,
                    provider_user_id=profile.provider_user_id,
                    email=profile.email,
                    email_verified=True,
                )
            )
            await db.flush()
        return user

    # Login / registration flow
    if existing_identity is not None:
        user = await db.scalar(
            select(User).where(User.id == existing_identity.user_id, User.is_active.is_(True))
        )
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is inactive")
        return user

    # Only match existing user by email when email_verified=True AND no conflicting provider sub exists
    user = await db.scalar(select(User).where(User.email == profile.email))
    if user is not None:
        if not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is inactive")
        conflict = await db.scalar(
            select(UserIdentity.id).where(
                UserIdentity.user_id == user.id,
                UserIdentity.provider == profile.provider,
            )
        )
        if conflict is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A different {profile.provider} account is already linked to this user",
            )
    else:
        user = User(
            email=profile.email,
            password_hash=None,
            full_name=profile.full_name,
        )
        db.add(user)
        await db.flush()

    db.add(
        UserIdentity(
            user_id=user.id,
            provider=profile.provider,
            provider_user_id=profile.provider_user_id,
            email=profile.email,
            email_verified=True,
        )
    )
    await db.flush()
    return user


@router.get("/oauth/{provider}/callback")
async def oauth_callback(
    provider: str,
    request: Request,
    response: Response,
    code: str = Query(default=""),
    state: str = Query(default=""),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    settings = request.app.state.settings
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="OAuth state store unavailable")

    state_data = await consume_oauth_state(redis, state)
    if state_data is None or state_data.get("provider") != provider:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OAuth state")
    if not code:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing authorization code")

    oauth_client = _get_oauth_client(request)
    try:
        if provider == "google":
            profile = await oauth_client.exchange_google_code(
                code=code,
                code_verifier=str(state_data.get("code_verifier") or ""),
                client_id=settings.google_client_id,
                client_secret=settings.google_client_secret,
                redirect_uri=settings.google_redirect_uri,
                expected_nonce=str(state_data.get("nonce") or ""),
            )
        elif provider == "github":
            profile = await oauth_client.exchange_github_code(
                code=code,
                client_id=settings.github_oauth_client_id,
                client_secret=settings.github_oauth_client_secret,
                redirect_uri=settings.github_oauth_redirect_uri,
            )
        else:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unsupported provider")
    except OAuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    user = await _resolve_profile_user(
        profile=profile,
        mode=str(state_data.get("mode") or "login"),
        link_user_id=state_data.get("user_id"),
        db=db,
    )

    redirect_target = (
        f"{settings.frontend_url.rstrip('/')}/settings/account"
        if state_data.get("mode") == "link"
        else f"{settings.frontend_url.rstrip('/')}/"
    )
    redirect = RedirectResponse(url=redirect_target, status_code=status.HTTP_302_FOUND)
    await create_user_session(db, user, request, redirect, settings)
    return redirect


@router.get("/identities", response_model=list[IdentityOut])
async def list_identities(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[IdentityOut]:
    rows = (
        await db.scalars(
            select(UserIdentity)
            .where(UserIdentity.user_id == user.id)
            .order_by(UserIdentity.created_at.asc())
        )
    ).all()
    return [
        IdentityOut(
            provider=row.provider,
            email=row.email,
            email_verified=row.email_verified,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.delete("/identities/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_identity(
    provider: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    identities = (
        await db.scalars(select(UserIdentity).where(UserIdentity.user_id == user.id))
    ).all()
    target = next((i for i in identities if i.provider == provider), None)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not linked")

    if not user.password_hash and len(identities) <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot unlink your only sign-in method without setting a password first",
        )

    await db.delete(target)
    await db.commit()
