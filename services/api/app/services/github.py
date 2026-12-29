import base64
import hashlib
import hmac
import secrets
from typing import Any, Protocol

import httpx


def _derive_keys(master_secret: str, salt: bytes) -> tuple[bytes, bytes]:
    enc_key = hashlib.sha256(b"enc:" + salt + master_secret.encode("utf-8")).digest()
    mac_key = hashlib.sha256(b"mac:" + salt + master_secret.encode("utf-8")).digest()
    return enc_key, mac_key


def _ctr_keystream(enc_key: bytes, length: int) -> bytes:
    chunks: list[bytes] = []
    counter = 0
    while sum(len(c) for c in chunks) < length:
        chunks.append(
            hmac.new(enc_key, counter.to_bytes(4, "big"), hashlib.sha256).digest()
        )
        counter += 1
    return b"".join(chunks)[:length]


def seal_secret(plaintext: str, master_secret: str) -> str:
    salt = secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(master_secret, salt)
    data = plaintext.encode("utf-8")
    stream = _ctr_keystream(enc_key, len(data))
    ciphertext = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(mac_key, salt + ciphertext, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(salt + tag + ciphertext).decode("ascii")


def unseal_secret(sealed: str, master_secret: str) -> str:
    raw = base64.urlsafe_b64decode(sealed.encode("ascii"))
    if len(raw) < 48:
        raise ValueError("Invalid sealed secret")
    salt, tag, ciphertext = raw[:16], raw[16:48], raw[48:]
    enc_key, mac_key = _derive_keys(master_secret, salt)
    expected_tag = hmac.new(mac_key, salt + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Secret authentication failed")
    stream = _ctr_keystream(enc_key, len(ciphertext))
    plaintext = bytes(a ^ b for a, b in zip(ciphertext, stream))
    return plaintext.decode("utf-8")


class GitHubError(Exception):
    pass


class GitHubClient(Protocol):
    async def get_file_content(self, repo: str, path: str, ref: str, token: str) -> str | None: ...

    async def get_commit(self, repo: str, sha: str, token: str) -> dict[str, Any]: ...

    async def create_pull_request(
        self,
        repo: str,
        title: str,
        body: str,
        head: str,
        base: str,
        token: str,
    ) -> dict[str, Any]: ...


class HttpxGitHubClient:
    def __init__(self, base_url: str = "https://api.github.com") -> None:
        self._base_url = base_url.rstrip("/")

    def _headers(self, token: str) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def get_file_content(self, repo: str, path: str, ref: str, token: str) -> str | None:
        clean_path = path.lstrip("/")
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.get(
                f"{self._base_url}/repos/{repo}/contents/{clean_path}",
                params={"ref": ref},
                headers=self._headers(token),
            )
        if res.status_code == 404:
            return None
        if res.status_code >= 400:
            raise GitHubError(f"GitHub contents API returned HTTP {res.status_code}")
        data = res.json()
        if isinstance(data, dict) and data.get("encoding") == "base64" and data.get("content"):
            decoded = base64.b64decode(data["content"]).decode("utf-8", errors="replace")
            return decoded[:8192]
        return None

    async def get_commit(self, repo: str, sha: str, token: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.get(
                f"{self._base_url}/repos/{repo}/commits/{sha}",
                headers=self._headers(token),
            )
        if res.status_code >= 400:
            raise GitHubError(f"GitHub commits API returned HTTP {res.status_code}")
        data = res.json()
        commit = data.get("commit") or {}
        return {
            "sha": data.get("sha"),
            "message": commit.get("message"),
            "author": (commit.get("author") or {}).get("name"),
            "date": (commit.get("author") or {}).get("date"),
            "html_url": data.get("html_url"),
        }

    async def create_pull_request(
        self,
        repo: str,
        title: str,
        body: str,
        head: str,
        base: str,
        token: str,
    ) -> dict[str, Any]:
        if not token:
            raise GitHubError("GitHub access token is required to create a pull request")
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.post(
                f"{self._base_url}/repos/{repo}/pulls",
                headers=self._headers(token),
                json={"title": title, "body": body, "head": head, "base": base},
            )
        if res.status_code >= 400:
            raise GitHubError(f"GitHub PR creation failed with HTTP {res.status_code}")
        data = res.json()
        return {"number": data.get("number"), "html_url": data.get("html_url"), "state": data.get("state")}


def normalize_repo_path(filename: str) -> str:
    cleaned = filename.replace("\\", "/").lstrip("/")
    for prefix in ("app/", "workspace/", "var/task/", "usr/src/app/"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned


async def fetch_stacktrace_sources(
    client: GitHubClient,
    repo: str,
    ref: str,
    token: str,
    frames: list[dict[str, Any]],
    max_files: int = 3,
) -> dict[str, str]:
    sources: dict[str, str] = {}
    seen_paths: set[str] = set()

    in_app = [f for f in frames if isinstance(f, dict) and f.get("in_app")]
    candidates = in_app or [f for f in frames if isinstance(f, dict)]

    for frame in candidates:
        if len(sources) >= max_files:
            break
        raw_filename = frame.get("filename")
        if not isinstance(raw_filename, str) or not raw_filename:
            continue
        repo_path = normalize_repo_path(raw_filename)
        if not repo_path or repo_path in seen_paths:
            continue
        seen_paths.add(repo_path)

        content = await client.get_file_content(repo=repo, path=repo_path, ref=ref, token=token)
        if content is not None:
            sources[repo_path] = content

    return sources
