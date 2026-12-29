from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.models import ApiKey, Base, Organization, Project
from app.repositories.api_key_repo import SqlAlchemyApiKeyStore
from app.security.api_key import hash_api_key


@pytest.fixture
async def db_session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    yield factory
    await engine.dispose()


async def test_all_twelve_tables_registered():
    expected = {
        "users",
        "organizations",
        "organization_members",
        "projects",
        "api_keys",
        "releases",
        "issues",
        "events",
        "issue_activity",
        "alerts",
        "integrations",
        "audit_logs",
    }
    assert expected.issubset(set(Base.metadata.tables.keys()))


async def test_sqlalchemy_api_key_store_lookup_and_revocation(db_session_factory):
    pepper = "test-pepper"
    raw_active = "erris_live_active_123"
    raw_revoked = "erris_live_revoked_456"

    async with db_session_factory() as session:
        org = Organization(id=uuid4(), name="Acme", slug="acme")
        session.add(org)
        await session.flush()

        proj = Project(id=uuid4(), organization_id=org.id, name="Web", slug="web", platform="nextjs")
        session.add(proj)
        await session.flush()

        session.add_all(
            [
                ApiKey(
                    project_id=proj.id,
                    name="Active",
                    key_prefix="erris_live",
                    key_hash=hash_api_key(raw_active, pepper),
                ),
                ApiKey(
                    project_id=proj.id,
                    name="Revoked",
                    key_prefix="erris_live",
                    key_hash=hash_api_key(raw_revoked, pepper),
                    revoked_at=datetime.now(timezone.utc),
                ),
            ]
        )
        await session.commit()

    store = SqlAlchemyApiKeyStore(db_session_factory)
    active_rec = await store.get_by_hash(hash_api_key(raw_active, pepper))
    assert active_rec is not None
    assert active_rec.revoked is False
    assert active_rec.project_id == str(proj.id)
    assert active_rec.organization_id == str(org.id)

    revoked_rec = await store.get_by_hash(hash_api_key(raw_revoked, pepper))
    assert revoked_rec is not None
    assert revoked_rec.revoked is True

    missing_rec = await store.get_by_hash(hash_api_key("unknown", pepper))
    assert missing_rec is None


def test_production_settings_rejects_default_secrets():
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(erris_env="production", jwt_secret_key="dev-jwt-secret", api_key_pepper="x" * 20)
    with pytest.raises(ValueError, match="API_KEY_PEPPER"):
        Settings(erris_env="production", jwt_secret_key="a" * 40, api_key_pepper="short")
    ok = Settings(erris_env="production", jwt_secret_key="a" * 40, api_key_pepper="b" * 24)
    assert ok.erris_env == "production"
