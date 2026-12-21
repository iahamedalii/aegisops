"""Unit and in-memory MCP Python SDK v2 tests for ops-mcp-server."""

import json
from pathlib import Path

import pytest
from mcp import Client

from ops_mcp.config import OpsSettings
from ops_mcp.server import create_ops_mcp_server
from ops_mcp.workspace import WorkspaceOpsService, WorkspaceSecurityError


def _seed_temp_workspace(tmp_path: Path) -> Path:
    (tmp_path / "logs").mkdir(parents=True)
    (tmp_path / "services" / "demo").mkdir(parents=True)
    (tmp_path / "incidents").mkdir(parents=True)

    (tmp_path / "logs" / "checkout-api.log").write_text(
        "2026-12-18T14:11:00Z INFO  ok request\n"
        "2026-12-18T14:12:00Z ERROR status=502 upstream closed\n"
        "2026-12-18T14:12:05Z WARN  retry delay=0.0\n",
        encoding="utf-8",
    )
    (tmp_path / "services" / "demo" / "client.py").write_text(
        "def backoff(attempt: int) -> float:\n    return 0.0\n",
        encoding="utf-8",
    )
    (tmp_path / "incidents" / "incidents.json").write_text(
        json.dumps(
            [
                {
                    "incident_id": "INC-1",
                    "title": "Demo 502",
                    "service": "checkout-api",
                    "severity": "SEV-1",
                    "status": "open",
                    "summary": "502 spike",
                    "root_cause": "retry storm",
                    "remediation": "add backoff",
                    "created_at": "2026-12-18T14:15:00Z",
                }
            ]
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_workspace_blocks_path_traversal(tmp_path: Path) -> None:
    ws = _seed_temp_workspace(tmp_path)
    service = WorkspaceOpsService(workspace_root=ws)

    with pytest.raises(WorkspaceSecurityError):
        service.inspect_repo_file("../.env")

    with pytest.raises(WorkspaceSecurityError):
        service.read_logs("../../etc/passwd")


def test_workspace_apply_patch_and_create_incident(tmp_path: Path) -> None:
    ws = _seed_temp_workspace(tmp_path)
    service = WorkspaceOpsService(workspace_root=ws)

    patch_res = service.apply_patch(
        relative_path="services/demo/client.py",
        original_snippet="    return 0.0",
        replacement_snippet="    return min(0.2 * (2 ** (attempt - 1)), 2.0)",
        reason="Fix zero-delay retry storm",
    )
    assert patch_res.applied is True
    assert "-    return 0.0" in patch_res.unified_diff
    assert "+    return min(0.2 * (2 ** (attempt - 1)), 2.0)" in patch_res.unified_diff
    assert "min(0.2" in (ws / "services" / "demo" / "client.py").read_text(encoding="utf-8")

    inc_res = service.create_incident_report(
        title="Redis Latency Spike",
        service="redis-cache",
        severity="SEV-2",
        summary="p99 latency exceeded 300ms",
        root_cause="KEYS * command in worker",
        remediation="Replace KEYS with SCAN",
    )
    assert inc_res.created is True
    assert (ws / inc_res.report_path).exists()
    assert service.list_incidents().total_incidents == 2


@pytest.mark.asyncio
async def test_ops_mcp_tool_annotations_separate_read_and_destructive_tools(
    tmp_path: Path,
) -> None:
    ws = _seed_temp_workspace(tmp_path)
    service = WorkspaceOpsService(workspace_root=ws)
    settings = OpsSettings(_env_file=None, ops_workspace_dir=str(ws))
    server = create_ops_mcp_server(settings=settings, service=service)

    async with Client(server) as client:
        listed = await client.list_tools()
        tools = {t.name: t for t in listed.tools}

        expected_read_only = {
            "list_workspace_files",
            "read_logs",
            "inspect_repo_file",
            "search_code",
            "list_incidents",
        }
        expected_destructive = {"apply_patch", "create_incident_report"}
        assert set(tools.keys()) == expected_read_only | expected_destructive

        for name in expected_read_only:
            assert tools[name].annotations is not None
            assert tools[name].annotations.read_only_hint is True
            assert tools[name].annotations.destructive_hint is False

        for name in expected_destructive:
            assert tools[name].annotations is not None
            assert tools[name].annotations.read_only_hint is False
            assert tools[name].annotations.destructive_hint is True

        logs_res = await client.call_tool(
            "read_logs",
            {"service": "checkout-api", "level": "ERROR"},
        )
        assert logs_res.is_error is False
        assert logs_res.structured_content is not None
        assert logs_res.structured_content["total_lines_matched"] == 1
        assert "502" in logs_res.structured_content["lines"][0]


def test_search_code_finds_matches_respects_globs_and_skips_ignored_dirs(
    tmp_path: Path,
) -> None:
    ws = _seed_temp_workspace(tmp_path)
    (ws / "node_modules" / "pkg").mkdir(parents=True)
    (ws / "node_modules" / "pkg" / "index.js").write_text(
        "function backoff() { return 0.0; }\n",
        encoding="utf-8",
    )
    (ws / "services" / "demo" / "notes.txt").write_text(
        "backoff note in txt\n",
        encoding="utf-8",
    )

    service = WorkspaceOpsService(workspace_root=ws)

    py_hits = service.search_code(query="backoff", file_glob="*.py")
    assert py_hits.total_matches == 1
    assert py_hits.matches[0].relative_path == "services/demo/client.py"
    assert py_hits.matches[0].line_number == 1

    all_hits = service.search_code(query="backoff")
    paths = [m.relative_path for m in all_hits.matches]
    assert all("node_modules" not in p for p in paths)
    assert "services/demo/notes.txt" in paths

    with pytest.raises(WorkspaceSecurityError):
        service.search_code(query="backoff", subdir="../outside")
