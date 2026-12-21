"""Pydantic v2 contracts for ops-mcp-server read-only and guarded write tools."""

from typing import Literal

from pydantic import BaseModel, Field


class ReadLogsResponse(BaseModel):
    """Structured output for read_logs."""

    service: str
    log_file: str
    total_lines_matched: int = Field(ge=0)
    lines: list[str]


class InspectFileResponse(BaseModel):
    """Structured output for inspect_repo_file."""

    relative_path: str
    total_lines: int = Field(ge=0)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=0)
    content: str
    numbered_content: str


class ListFilesResponse(BaseModel):
    """Structured output for list_workspace_files."""

    subdir: str
    total_files: int = Field(ge=0)
    files: list[str]


class IncidentRecord(BaseModel):
    """Structured engineering incident entry."""

    incident_id: str
    title: str
    service: str
    severity: Literal["SEV-1", "SEV-2", "SEV-3", "SEV-4"]
    status: Literal["open", "mitigated", "resolved"]
    summary: str
    root_cause: str
    remediation: str
    created_at: str


class ListIncidentsResponse(BaseModel):
    """Structured output for list_incidents."""

    total_incidents: int = Field(ge=0)
    incidents: list[IncidentRecord]


class ApplyPatchResponse(BaseModel):
    """Structured output for guarded apply_patch write tool."""

    applied: bool
    relative_path: str
    reason: str
    unified_diff: str
    detail: str


class CreateIncidentResponse(BaseModel):
    """Structured output for guarded create_incident_report write tool."""

    created: bool
    incident: IncidentRecord
    report_path: str


class CodeSearchMatch(BaseModel):
    """Single line match returned by search_code."""

    relative_path: str
    line_number: int = Field(ge=1)
    line_text: str


class SearchCodeResponse(BaseModel):
    """Structured output for repo-wide search_code."""

    query: str
    subdir: str
    file_glob: str
    files_scanned: int = Field(ge=0)
    total_matches: int = Field(ge=0)
    truncated: bool = False
    matches: list[CodeSearchMatch]
