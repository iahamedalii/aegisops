"""MCP Python SDK v2 Server exposing AegisOps read-only and guarded write ops tools."""

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse

from ops_mcp.config import OpsSettings, get_ops_settings
from ops_mcp.schemas import (
    ApplyPatchResponse,
    CreateIncidentResponse,
    InspectFileResponse,
    ListFilesResponse,
    ListIncidentsResponse,
    ReadLogsResponse,
    SearchCodeResponse,
)
from ops_mcp.workspace import WorkspaceOpsService

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@dataclass
class OpsAppContext:
    """Typed lifespan context shared across ops MCP tool invocations."""

    service: WorkspaceOpsService
    settings: OpsSettings


READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

DESTRUCTIVE_WRITE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=False,
)


def create_ops_mcp_server(
    *,
    settings: OpsSettings | None = None,
    service: WorkspaceOpsService | None = None,
) -> MCPServer:
    """Build an MCP Python SDK v2 server with read-only and HITL-guarded write ops tools."""
    cfg = settings or get_ops_settings()
    active_service = service or WorkspaceOpsService(
        workspace_root=cfg.workspace_root,
        max_file_bytes=cfg.ops_max_file_bytes,
    )

    @asynccontextmanager
    async def ops_lifespan(_server: MCPServer) -> AsyncIterator[OpsAppContext]:
        yield OpsAppContext(service=active_service, settings=cfg)

    mcp = MCPServer(
        name=cfg.service_name,
        instructions=(
            "Operations MCP server for inspecting service logs, repository files, and "
            "incidents. Write tools (apply_patch, create_incident_report) are tagged "
            "with destructiveHint=True and require human approval before execution."
        ),
        lifespan=ops_lifespan,
    )

    @mcp.custom_route("/health", methods=["GET"])
    async def health_check(_request: Request) -> JSONResponse:
        ok, detail = active_service.health_check()
        return JSONResponse(
            {
                "status": "ok" if ok else "error",
                "service": cfg.service_name,
                "version": cfg.service_version,
                "detail": detail,
                "timestamp": datetime.now(UTC).isoformat(),
            },
            status_code=200 if ok else 503,
        )

    @mcp.tool(
        title="List Workspace Files",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_workspace_files(
        subdir: str = "",
        ctx: Context[OpsAppContext] | None = None,
    ) -> ListFilesResponse:
        """List files inside the managed engineering workspace (logs, services, incidents)."""
        assert ctx is not None
        return ctx.request_context.lifespan_context.service.list_workspace_files(subdir=subdir)

    @mcp.tool(
        title="Read Service Logs",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def read_logs(
        service: str,
        level: str | None = None,
        tail: int = 50,
        search: str | None = None,
        ctx: Context[OpsAppContext] | None = None,
    ) -> ReadLogsResponse:
        """Read and filter recent log lines for a service (e.g., checkout-api, orders-db)."""
        assert ctx is not None
        return ctx.request_context.lifespan_context.service.read_logs(
            service=service,
            level=level,
            tail=tail,
            search=search,
        )

    @mcp.tool(
        title="Inspect Repository File",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def inspect_repo_file(
        relative_path: str,
        start_line: int = 1,
        end_line: int | None = None,
        ctx: Context[OpsAppContext] | None = None,
    ) -> InspectFileResponse:
        """Inspect a source or config file inside the workspace with line numbers."""
        assert ctx is not None
        return ctx.request_context.lifespan_context.service.inspect_repo_file(
            relative_path=relative_path,
            start_line=start_line,
            end_line=end_line,
        )

    @mcp.tool(
        title="Search Repository Code",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def search_code(
        query: str,
        subdir: str = "",
        file_glob: str = "",
        case_sensitive: bool = False,
        max_results: int = 30,
        ctx: Context[OpsAppContext] | None = None,
    ) -> SearchCodeResponse:
        """Search across workspace source/config files for a literal symbol or text string."""
        assert ctx is not None
        return ctx.request_context.lifespan_context.service.search_code(
            query=query,
            subdir=subdir,
            file_glob=file_glob,
            case_sensitive=case_sensitive,
            max_results=max_results,
        )

    @mcp.tool(
        title="List Engineering Incidents",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_incidents(
        status: str | None = None,
        severity: str | None = None,
        ctx: Context[OpsAppContext] | None = None,
    ) -> ListIncidentsResponse:
        """List recorded incidents, optionally filtered by status or severity."""
        assert ctx is not None
        return ctx.request_context.lifespan_context.service.list_incidents(
            status=status,
            severity=severity,
        )

    @mcp.tool(
        title="Apply Verified Code/Config Patch (HITL Guarded)",
        annotations=DESTRUCTIVE_WRITE_ANNOTATIONS,
    )
    async def apply_patch(
        relative_path: str,
        original_snippet: str,
        replacement_snippet: str,
        reason: str,
        ctx: Context[OpsAppContext] | None = None,
    ) -> ApplyPatchResponse:
        """Apply a targeted snippet replacement patch to a workspace file.

        Tagged with destructiveHint=True so the orchestrator requires explicit user approval.
        """
        assert ctx is not None
        return ctx.request_context.lifespan_context.service.apply_patch(
            relative_path=relative_path,
            original_snippet=original_snippet,
            replacement_snippet=replacement_snippet,
            reason=reason,
        )

    @mcp.tool(
        title="Create Incident Report (HITL Guarded)",
        annotations=DESTRUCTIVE_WRITE_ANNOTATIONS,
    )
    async def create_incident_report(
        title: str,
        service: str,
        severity: str,
        summary: str,
        root_cause: str,
        remediation: str,
        ctx: Context[OpsAppContext] | None = None,
    ) -> CreateIncidentResponse:
        """Record a new engineering incident and generate a Markdown incident report.

        Tagged with destructiveHint=True so the orchestrator requires explicit user approval.
        """
        assert ctx is not None
        return ctx.request_context.lifespan_context.service.create_incident_report(
            title=title,
            service=service,
            severity=severity,
            summary=summary,
            root_cause=root_cause,
            remediation=remediation,
        )

    return mcp


def create_asgi_app(settings: OpsSettings | None = None):
    """Build the Starlette ASGI app serving Streamable HTTP at /mcp and GET /health."""
    cfg = settings or get_ops_settings()
    server = create_ops_mcp_server(settings=cfg)
    security = TransportSecuritySettings(
        allowed_hosts=cfg.allowed_host_list,
        allowed_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    )
    return server.streamable_http_app(transport_security=security)


app = create_asgi_app()
