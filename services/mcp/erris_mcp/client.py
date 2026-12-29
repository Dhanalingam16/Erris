from typing import Any
import httpx

from erris_mcp.config import McpSettings


class McpAuthError(Exception):
    pass


class McpPermissionError(Exception):
    pass


class McpRequestError(Exception):
    pass


class ErrisApiClient:
    """Authenticated HTTP client for Erris API with optional project-scope restriction."""

    def __init__(
        self,
        settings: McpSettings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._allowed_projects = settings.allowed_project_set()
        self._external_client = http_client

    def _require_token(self) -> str:
        token = self._settings.erris_api_token.strip()
        if not token:
            raise McpAuthError("ERRIS_API_TOKEN is not configured")
        return token

    def check_project_scope(self, project_id: str) -> None:
        if self._allowed_projects is not None and project_id not in self._allowed_projects:
            raise McpPermissionError(
                f"Project {project_id} is outside the configured MCP project scope"
            )

    async def _request(self, method: str, path: str, params: dict[str, Any] | None = None) -> Any:
        token = self._require_token()
        headers = {"Authorization": f"Bearer {token}"}

        if self._external_client is not None:
            res = await self._external_client.request(method, path, headers=headers, params=params)
        else:
            async with httpx.AsyncClient(
                base_url=self._settings.erris_api_url.rstrip("/"),
                timeout=self._settings.request_timeout_seconds,
            ) as client:
                res = await client.request(method, path, headers=headers, params=params)

        if res.status_code == 401:
            raise McpAuthError("Authentication failed with Erris API")
        if res.status_code == 403:
            raise McpPermissionError("Access denied by Erris API")
        if res.status_code >= 400:
            raise McpRequestError(f"Erris API returned HTTP {res.status_code}: {res.text[:200]}")

        return res.json()

    async def list_projects(self, limit: int = 50, offset: int = 0) -> dict[str, Any]:
        me = await self._request("GET", "/api/v1/auth/me")
        orgs = me.get("organizations", [])
        projects: list[dict[str, Any]] = []
        for org in orgs:
            org_projects = await self._request("GET", f"/api/v1/orgs/{org['id']}/projects")
            for proj in org_projects:
                if self._allowed_projects is None or proj["id"] in self._allowed_projects:
                    projects.append({**proj, "organization_name": org["name"]})

        total = len(projects)
        page = projects[offset : offset + limit]
        return {"total": total, "limit": limit, "offset": offset, "projects": page}

    async def get_recent_errors(
        self,
        project_id: str,
        status: str | None = None,
        level: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        self.check_project_scope(project_id)
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if status:
            params["status"] = status
        if level:
            params["level"] = level
        issues = await self._request("GET", f"/api/v1/projects/{project_id}/issues", params=params)
        return {"project_id": project_id, "limit": limit, "offset": offset, "issues": issues}

    async def get_issue_details(self, project_id: str, issue_id: str) -> dict[str, Any]:
        self.check_project_scope(project_id)
        return await self._request("GET", f"/api/v1/projects/{project_id}/issues/{issue_id}")

    async def get_error_timeline(
        self,
        project_id: str,
        issue_id: str,
        limit: int = 25,
        offset: int = 0,
    ) -> dict[str, Any]:
        self.check_project_scope(project_id)
        events = await self._request(
            "GET",
            f"/api/v1/projects/{project_id}/issues/{issue_id}/events",
            params={"limit": limit, "offset": offset},
        )
        timeline = [
            {
                "event_id": e["event_id"],
                "timestamp": e["timestamp"],
                "environment": e["environment"],
                "route": e.get("route"),
                "exception_type": e["exception_type"],
                "exception_value": e["exception_value"],
            }
            for e in events
        ]
        return {
            "project_id": project_id,
            "issue_id": issue_id,
            "limit": limit,
            "offset": offset,
            "events": timeline,
        }

    async def get_release_information(
        self,
        project_id: str,
        limit: int = 25,
    ) -> dict[str, Any]:
        self.check_project_scope(project_id)
        releases = await self._request(
            "GET",
            f"/api/v1/projects/{project_id}/releases",
            params={"limit": limit},
        )
        return {"project_id": project_id, "releases": releases}

    async def search_issues(
        self,
        project_id: str,
        query: str,
        status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        self.check_project_scope(project_id)
        params: dict[str, Any] = {"q": query, "limit": limit, "offset": offset}
        if status:
            params["status"] = status
        issues = await self._request("GET", f"/api/v1/projects/{project_id}/issues", params=params)
        return {
            "project_id": project_id,
            "query": query,
            "limit": limit,
            "offset": offset,
            "issues": issues,
        }
