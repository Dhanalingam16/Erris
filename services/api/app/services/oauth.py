import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import secrets
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx
import jwt


class OAuthError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class VerifiedOAuthProfile:
    provider: str
    provider_user_id: str
    email: str
    email_verified: bool
    full_name: str


def generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


class OAuthProviderClient(Protocol):
    async def exchange_google_code(
        self,
        *,
        code: str,
        code_verifier: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        expected_nonce: str,
    ) -> VerifiedOAuthProfile: ...

    async def exchange_github_code(
        self,
        *,
        code: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
    ) -> VerifiedOAuthProfile: ...


class HttpxOAuthProviderClient:
    """Real Google OIDC (JWKS RS256) and GitHub OAuth 2.0 client."""

    def __init__(self) -> None:
        self._google_jwks = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs")

    async def exchange_google_code(
        self,
        *,
        code: str,
        code_verifier: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        expected_nonce: str,
    ) -> VerifiedOAuthProfile:
        async with httpx.AsyncClient(timeout=15.0) as client:
            token_res = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "code_verifier": code_verifier,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                },
            )
        if token_res.status_code >= 400:
            raise OAuthError("Google authorization code exchange failed")

        token_data = token_res.json()
        raw_id_token = token_data.get("id_token")
        if not isinstance(raw_id_token, str) or not raw_id_token:
            raise OAuthError("Google response missing id_token")

        try:
            signing_key = self._google_jwks.get_signing_key_from_jwt(raw_id_token)
            claims = jwt.decode(
                raw_id_token,
                signing_key.key,
                algorithms=["RS256"],
                audience=client_id,
                options={"require": ["exp", "iss", "sub", "aud"]},
            )
        except jwt.PyJWTError as exc:
            raise OAuthError(f"Invalid Google ID token: {exc}") from exc

        if claims.get("iss") not in {"https://accounts.google.com", "accounts.google.com"}:
            raise OAuthError("Invalid Google ID token issuer")

        token_nonce = claims.get("nonce")
        if not isinstance(token_nonce, str) or not hmac.compare_digest(token_nonce, expected_nonce):
            raise OAuthError("Invalid Google ID token nonce")

        if claims.get("email_verified") is not True:
            raise OAuthError("Google account email is not verified")

        email = str(claims.get("email") or "").strip().lower()
        sub = str(claims.get("sub") or "").strip()
        if not email or not sub:
            raise OAuthError("Google ID token missing required identity claims")

        return VerifiedOAuthProfile(
            provider="google",
            provider_user_id=sub,
            email=email,
            email_verified=True,
            full_name=str(claims.get("name") or "").strip(),
        )

    async def exchange_github_code(
        self,
        *,
        code: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
    ) -> VerifiedOAuthProfile:
        async with httpx.AsyncClient(timeout=15.0) as client:
            token_res = await client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code": code,
                    "redirect_uri": redirect_uri,
                },
            )
            if token_res.status_code >= 400:
                raise OAuthError("GitHub authorization code exchange failed")
            token_data = token_res.json()
            access_token = token_data.get("access_token")
            if not isinstance(access_token, str) or not access_token:
                raise OAuthError("GitHub response missing access_token")

            gh_headers = {
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/vnd.github+json",
            }
            user_res = await client.get("https://api.github.com/user", headers=gh_headers)
            if user_res.status_code >= 400:
                raise OAuthError("Failed to fetch GitHub user profile")
            user_data = user_res.json()

            emails_res = await client.get("https://api.github.com/user/emails", headers=gh_headers)
            if emails_res.status_code >= 400:
                raise OAuthError("Failed to fetch GitHub verified emails")
            emails_data = emails_res.json()

        verified_emails = [
            e
            for e in (emails_data if isinstance(emails_data, list) else [])
            if isinstance(e, dict) and e.get("verified") is True and e.get("email")
        ]
        primary_verified = next((e for e in verified_emails if e.get("primary") is True), None)
        chosen = primary_verified or (verified_emails[0] if verified_emails else None)
        if chosen is None:
            raise OAuthError("GitHub account has no verified email address")

        gh_id = str(user_data.get("id") or "").strip()
        if not gh_id:
            raise OAuthError("GitHub profile missing user id")

        return VerifiedOAuthProfile(
            provider="github",
            provider_user_id=gh_id,
            email=str(chosen["email"]).strip().lower(),
            email_verified=True,
            full_name=str(user_data.get("name") or user_data.get("login") or "").strip(),
        )


def build_google_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    nonce: str,
    code_challenge: str,
) -> str:
    params = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "access_type": "online",
            "prompt": "select_account",
        }
    )
    return f"https://accounts.google.com/o/oauth2/v2/auth?{params}"


def build_github_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
) -> str:
    params = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": "read:user user:email",
            "state": state,
        }
    )
    return f"https://github.com/login/oauth/authorize?{params}"


async def store_oauth_state(redis: Any, state: str, payload: dict[str, Any], ttl: int = 600) -> None:
    await redis.setex(f"erris:oauth:state:{state}", ttl, json.dumps(payload))


async def consume_oauth_state(redis: Any, state: str) -> dict[str, Any] | None:
    if not state:
        return None
    key = f"erris:oauth:state:{state}"
    raw = await redis.getdel(key)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None
