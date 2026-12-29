import hashlib
import hmac
from dataclasses import dataclass
from typing import Protocol

from fastapi import HTTPException, Request, status


@dataclass(frozen=True, slots=True)
class ApiKeyRecord:
    key_id: str
    project_id: str
    organization_id: str
    key_prefix: str
    revoked: bool = False


class ApiKeyStore(Protocol):
    async def get_by_hash(self, key_hash: str) -> ApiKeyRecord | None: ...


class InMemoryApiKeyStore:
    """In-memory API key store used in Phase 2 before PostgreSQL persistence in Phase 3."""

    def __init__(self) -> None:
        self._by_hash: dict[str, ApiKeyRecord] = {}

    def register_key(self, raw_key: str, pepper: str, record: ApiKeyRecord) -> str:
        key_hash = hash_api_key(raw_key, pepper)
        self._by_hash[key_hash] = record
        return key_hash

    async def get_by_hash(self, key_hash: str) -> ApiKeyRecord | None:
        return self._by_hash.get(key_hash)


def hash_api_key(raw_key: str, pepper: str) -> str:
    return hmac.new(
        key=pepper.encode("utf-8"),
        msg=raw_key.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).hexdigest()


def extract_api_key(request: Request) -> str | None:
    direct = request.headers.get("X-Erris-Key")
    if direct and direct.strip():
        return direct.strip()

    auth = request.headers.get("Authorization")
    if auth and auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if token:
            return token

    return None


async def authenticate_project_key(
    request: Request,
    store: ApiKeyStore,
    pepper: str,
) -> ApiKeyRecord:
    raw_key = extract_api_key(request)
    if not raw_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing project API key",
        )

    key_hash = hash_api_key(raw_key, pepper)
    record = await store.get_by_hash(key_hash)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid project API key",
        )
    if record.revoked:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Project API key has been revoked",
        )
    return record
