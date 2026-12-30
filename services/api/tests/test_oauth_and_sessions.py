from urllib.parse import parse_qs, urlparse

import fakeredis.aioredis
import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.main import create_app
from app.models import Base
from app.services.oauth import OAuthError, VerifiedOAuthProfile


class StubOAuthClient:
    def __init__(self) -> None:
        self.google_profile = VerifiedOAuthProfile(
            provider="google",
            provider_user_id="google-sub-1",
            email="alice@acme.dev",
            email_verified=True,
            full_name="Alice Google",
        )
        self.github_profile = VerifiedOAuthProfile(
            provider="github",
            provider_user_id="gh-999",
            email="alice@acme.dev",
            email_verified=True,
            full_name="Alice GitHub",
        )
        self.fail_with: str | None = None
        self.last_code_verifier: str | None = None
        self.last_nonce: str | None = None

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
        self.last_code_verifier = code_verifier
        self.last_nonce = expected_nonce
        if self.fail_with:
            raise OAuthError(self.fail_with)
        if code == "bad-code":
            raise OAuthError("Invalid authorization code")
        return self.google_profile

    async def exchange_github_code(
        self,
        *,
        code: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
    ) -> VerifiedOAuthProfile:
        if self.fail_with:
            raise OAuthError(self.fail_with)
        return self.github_profile


@pytest.fixture
async def oauth_env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    settings = Settings(
        api_key_pepper="test-pepper",
        jwt_secret_key="test-jwt-secret-key-32-bytes-long",
        google_client_id="g-client-id",
        google_client_secret="g-client-secret",
        github_oauth_client_id="gh-client-id",
        github_oauth_client_secret="gh-client-secret",
    )
    app = create_app(settings=settings, redis_client=redis, session_factory=session_factory)
    stub = StubOAuthClient()
    app.state.oauth_client = stub

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            follow_redirects=False,
        ) as client:
            yield client, stub

    await redis.aclose()
    await engine.dispose()


async def test_google_oidc_flow_pkce_state_reuse_and_validation(oauth_env):
    client, stub = oauth_env

    # 1. Start redirect includes PKCE S256, state, and nonce
    start = await client.get("/api/v1/auth/oauth/google/start")
    assert start.status_code == 302
    loc = urlparse(start.headers["location"])
    qs = parse_qs(loc.query)
    assert qs["code_challenge_method"] == ["S256"]
    assert "state" in qs and "nonce" in qs
    state = qs["state"][0]

    # 2. Invalid state rejected
    bad_state = await client.get("/api/v1/auth/oauth/google/callback?code=ok&state=wrong-state")
    assert bad_state.status_code == 400

    # 3. Valid callback creates user, identity, and HttpOnly cookies
    cb = await client.get(f"/api/v1/auth/oauth/google/callback?code=ok&state={state}")
    assert cb.status_code == 302
    assert stub.last_code_verifier
    assert stub.last_nonce == qs["nonce"][0]
    assert "erris_session" in cb.cookies
    assert "erris_refresh" in cb.cookies
    assert "erris_csrf" in cb.cookies

    # 4. Reused state is rejected (single-use)
    reuse = await client.get(f"/api/v1/auth/oauth/google/callback?code=ok&state={state}")
    assert reuse.status_code == 400

    # 5. Unverified email rejected
    start2 = await client.get("/api/v1/auth/oauth/google/start")
    state2 = parse_qs(urlparse(start2.headers["location"]).query)["state"][0]
    stub.google_profile = VerifiedOAuthProfile(
        provider="google",
        provider_user_id="google-sub-unverified",
        email="unverified@acme.dev",
        email_verified=False,
        full_name="Unverified",
    )
    unv = await client.get(f"/api/v1/auth/oauth/google/callback?code=ok&state={state2}")
    assert unv.status_code == 400

    # 6. Cookie-authenticated CSRF protection & refresh rotation
    csrf = client.cookies.get("erris_csrf")
    assert csrf
    r_no_csrf = await client.post("/api/v1/orgs", json={"name": "No CSRF"})
    assert r_no_csrf.status_code == 403

    r_with_csrf = await client.post(
        "/api/v1/orgs",
        json={"name": "With CSRF"},
        headers={"X-Erris-CSRF": csrf},
    )
    assert r_with_csrf.status_code == 201

    # Refresh token rotation + reuse detection
    old_refresh = client.cookies.get("erris_refresh")
    ref_ok = await client.post("/api/v1/auth/refresh", headers={"X-Erris-CSRF": csrf})
    assert ref_ok.status_code == 200
    assert client.cookies.get("erris_refresh") != old_refresh

    # Replay old refresh token -> triggers revocation of all sessions
    client.cookies.set("erris_refresh", old_refresh, domain="test.local", path="/api/v1/auth")
    ref_replay = await client.post(
        "/api/v1/auth/refresh",
        headers={"X-Erris-CSRF": client.cookies.get("erris_csrf", "")},
    )
    assert ref_replay.status_code == 401


async def test_github_oauth_linking_takeover_and_unlink(oauth_env):
    client, stub = oauth_env

    # Register Alice with password
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@acme.dev", "password": "Password1234", "full_name": "Alice"},
    )
    alice_token = reg.json()["access_token"]
    alice_headers = {"Authorization": f"Bearer {alice_token}"}

    # Linking requires password confirmation
    bad_link = await client.post(
        "/api/v1/auth/oauth/github/link/start",
        json={"current_password": "wrong"},
        headers=alice_headers,
    )
    assert bad_link.status_code == 403

    ok_link = await client.post(
        "/api/v1/auth/oauth/github/link/start",
        json={"current_password": "Password1234"},
        headers=alice_headers,
    )
    assert ok_link.status_code == 200
    gh_state = parse_qs(urlparse(ok_link.json()["authorization_url"]).query)["state"][0]

    cb = await client.get(f"/api/v1/auth/oauth/github/callback?code=gh-code&state={gh_state}")
    assert cb.status_code == 302

    identities = (await client.get("/api/v1/auth/identities", headers=alice_headers)).json()
    assert len(identities) == 1
    assert identities[0]["provider"] == "github"

    # Bob tries to link Alice's GitHub account -> blocked (409 Conflict takeover prevention)
    bob_reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "bob@other.dev", "password": "Password1234"},
    )
    bob_headers = {"Authorization": f"Bearer {bob_reg.json()['access_token']}"}
    bob_link = await client.post(
        "/api/v1/auth/oauth/github/link/start",
        json={"current_password": "Password1234"},
        headers=bob_headers,
    )
    bob_state = parse_qs(urlparse(bob_link.json()["authorization_url"]).query)["state"][0]
    takeover = await client.get(f"/api/v1/auth/oauth/github/callback?code=gh-code&state={bob_state}")
    assert takeover.status_code == 409

    # Alice can unlink GitHub because she has a password
    unlink = await client.delete("/api/v1/auth/identities/github", headers=alice_headers)
    assert unlink.status_code == 204
