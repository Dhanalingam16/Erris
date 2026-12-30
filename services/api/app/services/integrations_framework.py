import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import time
from typing import Any, Protocol
from urllib.parse import urlencode

from cryptography.fernet import Fernet, InvalidToken
import httpx
import jwt


class IntegrationError(Exception):
    pass


def build_fernet(token_encryption_key: str, fallback_secret: str) -> Fernet:
    raw = token_encryption_key.strip()
    if raw:
        try:
            return Fernet(raw.encode("ascii"))
        except Exception:
            digest = hashlib.sha256(raw.encode("utf-8")).digest()
            return Fernet(base64.urlsafe_b64encode(digest))
    digest = hashlib.sha256(fallback_secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_credentials(payload: dict[str, Any], fernet: Fernet) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return fernet.encrypt(raw).decode("ascii")


def decrypt_credentials(token: str, fernet: Fernet) -> dict[str, Any]:
    try:
        decrypted = fernet.decrypt(token.encode("ascii"))
        data = json.loads(decrypted)
        return data if isinstance(data, dict) else {}
    except (InvalidToken, json.JSONDecodeError) as exc:
        raise IntegrationError("Failed to decrypt stored integration credentials") from exc


@dataclass(frozen=True, slots=True)
class GitHubAppInstallation:
    installation_id: str
    account_login: str
    access_token: str
    expires_at: str
    repositories: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class SlackWorkspaceAuth:
    team_id: str
    team_name: str
    bot_user_id: str
    access_token: str
    scope: str


class ExternalIntegrationClient(Protocol):
    async def exchange_github_installation(
        self,
        *,
        installation_id: str,
        app_id: str,
        private_key: str,
    ) -> GitHubAppInstallation: ...

    async def list_github_installation_repos(
        self,
        *,
        access_token: str,
    ) -> list[dict[str, Any]]: ...

    async def revoke_github_installation_token(self, *, access_token: str) -> None: ...

    async def exchange_slack_code(
        self,
        *,
        code: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
    ) -> SlackWorkspaceAuth: ...

    async def list_slack_channels(self, *, access_token: str) -> list[dict[str, Any]]: ...

    async def revoke_slack_token(self, *, access_token: str) -> None: ...


class HttpxIntegrationClient:
    """Real GitHub App (RS256 JWT + Installation Token) and Slack OAuth v2 client."""

    def _build_github_app_jwt(self, app_id: str, private_key: str) -> str:
        now = int(time.time())
        pem = private_key.replace("\\n", "\n")
        payload = {"iat": now - 30, "exp": now + 540, "iss": app_id}
        return jwt.encode(payload, pem, algorithm="RS256")

    async def exchange_github_installation(
        self,
        *,
        installation_id: str,
        app_id: str,
        private_key: str,
    ) -> GitHubAppInstallation:
        app_jwt = self._build_github_app_jwt(app_id, private_key)
        headers = {
            "Authorization": f"Bearer {app_jwt}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            inst_res = await client.get(
                f"https://api.github.com/app/installations/{installation_id}",
                headers=headers,
            )
            if inst_res.status_code >= 400:
                raise IntegrationError(f"GitHub installation lookup failed ({inst_res.status_code})")
            inst_data = inst_res.json()

            tok_res = await client.post(
                f"https://api.github.com/app/installations/{installation_id}/access_tokens",
                headers=headers,
            )
            if tok_res.status_code >= 400:
                raise IntegrationError(f"GitHub installation token creation failed ({tok_res.status_code})")
            tok_data = tok_res.json()

        access_token = str(tok_data.get("token") or "")
        repos = await self.list_github_installation_repos(access_token=access_token)
        account = (inst_data.get("account") or {}).get("login") or "github-app"
        return GitHubAppInstallation(
            installation_id=str(installation_id),
            account_login=str(account),
            access_token=access_token,
            expires_at=str(tok_data.get("expires_at") or datetime.now(timezone.utc).isoformat()),
            repositories=repos,
        )

    async def list_github_installation_repos(self, *, access_token: str) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.get(
                "https://api.github.com/installation/repositories",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/vnd.github+json",
                },
            )
        if res.status_code >= 400:
            raise IntegrationError(f"GitHub repository listing failed ({res.status_code})")
        repos = res.json().get("repositories") or []
        return [
            {
                "id": r.get("id"),
                "full_name": r.get("full_name"),
                "private": bool(r.get("private")),
                "default_branch": r.get("default_branch", "main"),
            }
            for r in repos
            if isinstance(r, dict)
        ]

    async def revoke_github_installation_token(self, *, access_token: str) -> None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.delete(
                "https://api.github.com/installation/token",
                headers={"Authorization": f"Bearer {access_token}"},
            )

    async def exchange_slack_code(
        self,
        *,
        code: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
    ) -> SlackWorkspaceAuth:
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.post(
                "https://slack.com/api/oauth.v2.access",
                data={
                    "code": code,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "redirect_uri": redirect_uri,
                },
            )
        data = res.json()
        if res.status_code >= 400 or not data.get("ok"):
            raise IntegrationError(f"Slack OAuth exchange failed: {data.get('error', res.status_code)}")
        team = data.get("team") or {}
        return SlackWorkspaceAuth(
            team_id=str(team.get("id") or ""),
            team_name=str(team.get("name") or "Slack Workspace"),
            bot_user_id=str(data.get("bot_user_id") or ""),
            access_token=str(data.get("access_token") or ""),
            scope=str(data.get("scope") or "chat:write,channels:read"),
        )

    async def list_slack_channels(self, *, access_token: str) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.get(
                "https://slack.com/api/conversations.list",
                params={"types": "public_channel", "exclude_archived": "true", "limit": 100},
                headers={"Authorization": f"Bearer {access_token}"},
            )
        data = res.json()
        if res.status_code >= 400 or not data.get("ok"):
            raise IntegrationError(f"Slack channel listing failed: {data.get('error', res.status_code)}")
        channels = data.get("channels") or []
        return [
            {"id": c.get("id"), "name": c.get("name")}
            for c in channels
            if isinstance(c, dict)
        ]

    async def revoke_slack_token(self, *, access_token: str) -> None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(
                "https://slack.com/api/auth.revoke",
                headers={"Authorization": f"Bearer {access_token}"},
            )


def build_github_app_install_url(app_slug: str, state: str) -> str:
    return f"https://github.com/apps/{app_slug}/installations/new?{urlencode({'state': state})}"


def build_slack_authorize_url(client_id: str, redirect_uri: str, state: str) -> str:
    params = urlencode(
        {
            "client_id": client_id,
            "scope": "chat:write,channels:read",
            "redirect_uri": redirect_uri,
            "state": state,
        }
    )
    return f"https://slack.com/oauth/v2/authorize?{params}"
