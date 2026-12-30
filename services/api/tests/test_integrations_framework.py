from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import fakeredis.aioredis
import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.main import create_app
from app.models import Base
from app.services.integrations_framework import (
    GitHubAppInstallation,
    IntegrationError,
    SlackWorkspaceAuth,
    build_fernet,
    decrypt_credentials,
    encrypt_credentials,
)


class StubExternalIntegrationClient:
    def __init__(self) -> None:
        self.revoked_tokens: list[str] = []
        self.repos = [
            {"id": 1, "full_name": "acme/api", "private": True, "default_branch": "main"}
        ]
        self.channels = [{"id": "C001", "name": "alerts-prod"}]

    async def exchange_github_installation(
        self,
        *,
        installation_id: str,
        app_id: str,
        private_key: str,
    ) -> GitHubAppInstallation:
        return GitHubAppInstallation(
            installation_id=installation_id,
            account_login="acme-org",
            access_token="ghs_install_secret_token",
            expires_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            repositories=self.repos,
        )

    async def list_github_installation_repos(self, *, access_token: str):
        return self.repos

    async def revoke_github_installation_token(self, *, access_token: str) -> None:
        self.revoked_tokens.append(access_token)

    async def exchange_slack_code(
        self,
        *,
        code: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
    ) -> SlackWorkspaceAuth:
        return SlackWorkspaceAuth(
            team_id="T123",
            team_name="Acme Slack",
            bot_user_id="B123",
            access_token="xoxb-slack-secret-token",
            scope="chat:write,channels:read",
        )

    async def list_slack_channels(self, *, access_token: str):
        return self.channels

    async def revoke_slack_token(self, *, access_token: str) -> None:
        self.revoked_tokens.append(access_token)


def test_fernet_credential_encryption_roundtrip():
    f1 = build_fernet("", "master-secret-1")
    f2 = build_fernet("", "master-secret-2")
    sealed = encrypt_credentials({"access_token": "xoxb-secret"}, f1)
    assert "xoxb-secret" not in sealed
    assert decrypt_credentials(sealed, f1)["access_token"] == "xoxb-secret"
    with pytest.raises(IntegrationError):
        decrypt_credentials(sealed, f2)


@pytest.fixture
async def integ_env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    settings = Settings(
        api_key_pepper="test-pepper",
        jwt_secret_key="test-jwt-secret-key-32-bytes-long",
        github_app_id="12345",
        github_app_slug="erris-dev",
        github_app_private_key="unused-in-stub",
        slack_client_id="sl-client",
        slack_client_secret="sl-secret",
    )
    app = create_app(settings=settings, redis_client=redis, session_factory=session_factory)
    stub = StubExternalIntegrationClient()
    app.state.integration_client = stub

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            follow_redirects=False,
        ) as client:
            yield client, stub

    await redis.aclose()
    await engine.dispose()


async def test_github_app_and_slack_lifecycle_with_isolation(integ_env):
    client, stub = integ_env

    # Register Alice (Org A owner) & Bob (Org B owner)
    alice_tok = (
        await client.post("/api/v1/auth/register", json={"email": "a@acme.dev", "password": "Password1234"})
    ).json()["access_token"]
    alice_h = {"Authorization": f"Bearer {alice_tok}"}
    org_a = (await client.post("/api/v1/orgs", json={"name": "Acme"}, headers=alice_h)).json()["id"]
    proj_a = (
        await client.post(f"/api/v1/orgs/{org_a}/projects", json={"name": "API"}, headers=alice_h)
    ).json()["project"]["id"]

    bob_tok = (
        await client.post("/api/v1/auth/register", json={"email": "b@other.dev", "password": "Password1234"})
    ).json()["access_token"]
    bob_h = {"Authorization": f"Bearer {bob_tok}"}

    # 1. Connect GitHub App
    gh_conn = await client.post(f"/api/v1/orgs/{org_a}/integrations/github_app/connect", headers=alice_h)
    assert gh_conn.status_code == 200
    gh_state = parse_qs(urlparse(gh_conn.json()["authorization_url"]).query)["state"][0]

    gh_cb = await client.get(f"/api/v1/integrations/github_app/callback?state={gh_state}&installation_id=777")
    assert gh_cb.status_code == 302

    # Reused state rejected
    gh_reuse = await client.get(f"/api/v1/integrations/github_app/callback?state={gh_state}&installation_id=777")
    assert gh_reuse.status_code == 400

    # List repos & bind allowed repo; unauthorized repo blocked (403)
    repos = (await client.get(f"/api/v1/orgs/{org_a}/integrations/github_app/repositories", headers=alice_h)).json()
    assert repos[0]["full_name"] == "acme/api"

    bind_ok = await client.post(
        f"/api/v1/projects/{proj_a}/integrations/github_app/repository",
        json={"repository": "acme/api"},
        headers=alice_h,
    )
    assert bind_ok.status_code == 200

    bind_denied = await client.post(
        f"/api/v1/projects/{proj_a}/integrations/github_app/repository",
        json={"repository": "other/private"},
        headers=alice_h,
    )
    assert bind_denied.status_code == 403

    # Bob cannot access Org A integrations (403)
    assert (await client.get(f"/api/v1/orgs/{org_a}/integrations", headers=bob_h)).status_code == 403

    # 2. Connect Slack OAuth v2 & select channel
    sl_conn = await client.post(f"/api/v1/orgs/{org_a}/integrations/slack/connect", headers=alice_h)
    assert sl_conn.status_code == 200
    sl_state = parse_qs(urlparse(sl_conn.json()["authorization_url"]).query)["state"][0]

    sl_cb = await client.get(f"/api/v1/integrations/slack/callback?state={sl_state}&code=sl-code")
    assert sl_cb.status_code == 302

    channels = (await client.get(f"/api/v1/orgs/{org_a}/integrations/slack/channels", headers=alice_h)).json()
    assert channels == [{"id": "C001", "name": "alerts-prod"}]

    sel = await client.post(
        f"/api/v1/orgs/{org_a}/integrations/slack/channel",
        json={"channel_id": "C001", "channel_name": "alerts-prod"},
        headers=alice_h,
    )
    assert sel.status_code == 200

    # List integrations never exposes tokens
    listed = await client.get(f"/api/v1/orgs/{org_a}/integrations", headers=alice_h)
    assert listed.status_code == 200
    assert "ghs_install_secret_token" not in listed.text
    assert "xoxb-slack-secret-token" not in listed.text

    # 3. Disconnect revokes tokens
    assert (await client.delete(f"/api/v1/orgs/{org_a}/integrations/slack", headers=alice_h)).status_code == 204
    assert "xoxb-slack-secret-token" in stub.revoked_tokens
