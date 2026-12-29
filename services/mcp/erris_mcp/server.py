from typing import Any
from uuid import UUID

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field, ValidationError

from erris_mcp.client import ErrisApiClient, McpAuthError, McpPermissionError, McpRequestError
from erris_mcp.config import get_mcp_settings


class PaginationInput(BaseModel):
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class ProjectErrorsInput(BaseModel):
    project_id: UUID
    status: str | None = Field(default=None, pattern="^(unresolved|resolved|ignored)$")
    level: str | None = Field(default=None, pattern="^(fatal|error|warning|info)$")
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class IssueIdentifierInput(BaseModel):
    project_id: UUID
    issue_id: UUID


class TimelineInput(BaseModel):
    project_id: UUID
    issue_id: UUID
    limit: int = Field(default=25, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class ReleaseInput(BaseModel):
    project_id: UUID
    limit: int = Field(default=25, ge=1, le=100)


class SearchIssuesInput(BaseModel):
    project_id: UUID
    query: str = Field(min_length=1, max_length=200)
    status: str | None = Field(default=None, pattern="^(unresolved|resolved|ignored)$")
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


def create_mcp_server(client: ErrisApiClient | None = None) -> MCPServer:
    mcp = MCPServer("erris")

    def get_client() -> ErrisApiClient:
        return client or ErrisApiClient(get_mcp_settings())

    @mcp.tool()
    async def list_projects(limit: int = 20, offset: int = 0) -> dict[str, Any]:
        """List Erris projects accessible to the authenticated user."""
        params = PaginationInput(limit=limit, offset=offset)
        return await get_client().list_projects(limit=params.limit, offset=params.offset)

    @mcp.tool()
    async def get_recent_errors(
        project_id: str,
        status: str | None = None,
        level: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Get recent grouped error issues for a project."""
        params = ProjectErrorsInput(
            project_id=UUID(project_id),
            status=status,
            level=level,
            limit=limit,
            offset=offset,
        )
        return await get_client().get_recent_errors(
            project_id=str(params.project_id),
            status=params.status,
            level=params.level,
            limit=params.limit,
            offset=params.offset,
        )

    @mcp.tool()
    async def get_issue_details(project_id: str, issue_id: str) -> dict[str, Any]:
        """Get full diagnostics, stack trace, and sanitized context for an issue."""
        params = IssueIdentifierInput(project_id=UUID(project_id), issue_id=UUID(issue_id))
        return await get_client().get_issue_details(
            project_id=str(params.project_id),
            issue_id=str(params.issue_id),
        )

    @mcp.tool()
    async def get_error_timeline(
        project_id: str,
        issue_id: str,
        limit: int = 25,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Get chronological event occurrences for a specific issue."""
        params = TimelineInput(
            project_id=UUID(project_id),
            issue_id=UUID(issue_id),
            limit=limit,
            offset=offset,
        )
        return await get_client().get_error_timeline(
            project_id=str(params.project_id),
            issue_id=str(params.issue_id),
            limit=params.limit,
            offset=params.offset,
        )

    @mcp.tool()
    async def get_release_information(project_id: str, limit: int = 25) -> dict[str, Any]:
        """Get releases and associated event counts for a project."""
        params = ReleaseInput(project_id=UUID(project_id), limit=limit)
        return await get_client().get_release_information(
            project_id=str(params.project_id),
            limit=params.limit,
        )

    @mcp.tool()
    async def search_issues(
        project_id: str,
        query: str,
        status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Search issues in a project by error title or message."""
        try:
            params = SearchIssuesInput(
                project_id=UUID(project_id),
                query=query,
                status=status,
                limit=limit,
                offset=offset,
            )
            return await get_client().search_issues(
                project_id=str(params.project_id),
                query=params.query,
                status=params.status,
                limit=params.limit,
                offset=params.offset,
            )
        except (ValidationError, ValueError, McpAuthError, McpPermissionError, McpRequestError) as exc:
            raise ToolError(str(exc)) from exc

    return mcp


def main() -> None:
    server = create_mcp_server()
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
