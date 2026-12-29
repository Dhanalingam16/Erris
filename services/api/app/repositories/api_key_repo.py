from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.auth import ApiKey, Project
from app.security.api_key import ApiKeyRecord


class SqlAlchemyApiKeyStore:
    """PostgreSQL-backed project API key store."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_hash(self, key_hash: str) -> ApiKeyRecord | None:
        async with self._session_factory() as session:
            stmt = (
                select(ApiKey, Project.organization_id)
                .join(Project, ApiKey.project_id == Project.id)
                .where(ApiKey.key_hash == key_hash)
            )
            row = (await session.execute(stmt)).first()
            if row is None:
                return None

            api_key, organization_id = row
            if api_key.revoked_at is None:
                await session.execute(
                    update(ApiKey)
                    .where(ApiKey.id == api_key.id)
                    .values(last_used_at=datetime.now(timezone.utc))
                )
                await session.commit()

            return ApiKeyRecord(
                key_id=str(api_key.id),
                project_id=str(api_key.project_id),
                organization_id=str(organization_id),
                key_prefix=api_key.key_prefix,
                revoked=api_key.revoked_at is not None,
            )
