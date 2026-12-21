"""Safe workspace operations with strict path confinement and unified diff patching."""

import difflib
import fnmatch
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from ops_mcp.schemas import (
    ApplyPatchResponse,
    CodeSearchMatch,
    CreateIncidentResponse,
    IncidentRecord,
    InspectFileResponse,
    ListFilesResponse,
    ListIncidentsResponse,
    ReadLogsResponse,
    SearchCodeResponse,
)

SAFE_SERVICE_RE = re.compile(r"^[a-zA-Z0-9._-]+$")
ALLOWED_SEVERITIES = {"SEV-1", "SEV-2", "SEV-3", "SEV-4"}
IGNORED_DIR_NAMES = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "build",
        ".next",
    }
)


class WorkspaceSecurityError(ValueError):
    """Raised when a requested path attempts to escape the configured workspace root."""


class WorkspaceOpsService:
    """Encapsulates all read-only and guarded-write engineering operations inside workspace/."""

    def __init__(self, workspace_root: Path, max_file_bytes: int = 262_144) -> None:
        self._root = workspace_root.resolve()
        self._max_file_bytes = max_file_bytes

    @property
    def root(self) -> Path:
        return self._root

    def resolve_safe_path(self, relative_path: str) -> Path:
        """Resolve a relative path and enforce that it stays strictly inside workspace_root."""
        cleaned = relative_path.strip().replace("\\", "/")
        if not cleaned or cleaned.startswith("/"):
            raise WorkspaceSecurityError("Path must be a non-empty relative path inside workspace.")
        candidate = (self._root / cleaned).resolve()
        try:
            candidate.relative_to(self._root)
        except ValueError as exc:
            raise WorkspaceSecurityError(
                f"Path traversal blocked: '{relative_path}' escapes workspace root."
            ) from exc
        return candidate

    def _is_ignored_path(self, rel_parts: tuple[str, ...]) -> bool:
        return any(part.startswith(".") or part in IGNORED_DIR_NAMES for part in rel_parts)

    def _iter_workspace_files(self, base: Path) -> list[Path]:
        if not base.exists() or not base.is_dir():
            return []
        files: list[Path] = []
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            rel_parts = path.relative_to(self._root).parts
            if self._is_ignored_path(rel_parts):
                continue
            files.append(path)
        return files

    def list_workspace_files(self, subdir: str = "") -> ListFilesResponse:
        """List relative paths of files under workspace or an optional subdirectory."""
        base = self.resolve_safe_path(subdir) if subdir.strip() else self._root
        found = [
            p.relative_to(self._root).as_posix()
            for p in self._iter_workspace_files(base)
        ]
        return ListFilesResponse(subdir=subdir, total_files=len(found), files=found)

    def search_code(
        self,
        query: str,
        subdir: str = "",
        file_glob: str = "",
        case_sensitive: bool = False,
        max_results: int = 30,
    ) -> SearchCodeResponse:
        """Search text across repository files inside workspace with strict path confinement."""
        needle = query.strip()
        if not needle:
            raise ValueError("search_code query must be non-empty.")

        base = self.resolve_safe_path(subdir) if subdir.strip() else self._root
        bounded_limit = max(1, min(max_results, 100))
        glob_pattern = file_glob.strip()
        needle_cmp = needle if case_sensitive else needle.lower()

        matches: list[CodeSearchMatch] = []
        files_scanned = 0
        truncated = False

        for path in self._iter_workspace_files(base):
            rel_posix = path.relative_to(self._root).as_posix()
            if glob_pattern and not (
                fnmatch.fnmatch(rel_posix, glob_pattern)
                or fnmatch.fnmatch(path.name, glob_pattern)
            ):
                continue

            try:
                if path.stat().st_size > self._max_file_bytes:
                    continue
                raw_bytes = path.read_bytes()
            except OSError:
                continue

            # Skip binary files containing null bytes
            if b"\x00" in raw_bytes[:4096]:
                continue

            files_scanned += 1
            text = raw_bytes.decode("utf-8", errors="replace")
            for lineno, line in enumerate(text.splitlines(), start=1):
                haystack = line if case_sensitive else line.lower()
                if needle_cmp in haystack:
                    if len(matches) >= bounded_limit:
                        truncated = True
                        break
                    matches.append(
                        CodeSearchMatch(
                            relative_path=rel_posix,
                            line_number=lineno,
                            line_text=line.strip()[:240],
                        )
                    )
            if truncated:
                break

        return SearchCodeResponse(
            query=needle,
            subdir=subdir,
            file_glob=glob_pattern,
            files_scanned=files_scanned,
            total_matches=len(matches),
            truncated=truncated,
            matches=matches,
        )

    def read_logs(
        self,
        service: str,
        level: str | None = None,
        tail: int = 50,
        search: str | None = None,
    ) -> ReadLogsResponse:
        """Read and filter service log lines from workspace/logs/<service>.log."""
        cleaned_service = service.strip()
        if cleaned_service.endswith(".log"):
            cleaned_service = cleaned_service[:-4]
        if not SAFE_SERVICE_RE.match(cleaned_service):
            raise WorkspaceSecurityError(f"Invalid service name: '{service}'")

        bounded_tail = max(1, min(tail, 200))
        log_path = self.resolve_safe_path(f"logs/{cleaned_service}.log")
        if not log_path.exists():
            available = sorted(p.stem for p in (self._root / "logs").glob("*.log"))
            raise FileNotFoundError(
                f"Log file for service '{cleaned_service}' not found. "
                f"Available services: {available}"
            )

        raw_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        level_filter = level.strip().upper() if level and level.strip() else None
        search_filter = search.strip().lower() if search and search.strip() else None

        matched: list[str] = []
        for line in raw_lines:
            if level_filter and level_filter not in line.upper():
                continue
            if search_filter and search_filter not in line.lower():
                continue
            matched.append(line)

        sliced = matched[-bounded_tail:]
        return ReadLogsResponse(
            service=cleaned_service,
            log_file=log_path.relative_to(self._root).as_posix(),
            total_lines_matched=len(matched),
            lines=sliced,
        )

    def inspect_repo_file(
        self,
        relative_path: str,
        start_line: int = 1,
        end_line: int | None = None,
    ) -> InspectFileResponse:
        """Read a workspace source/config file with 1-based line numbers."""
        target = self.resolve_safe_path(relative_path)
        if not target.exists() or not target.is_file():
            raise FileNotFoundError(f"File not found inside workspace: '{relative_path}'")
        if target.stat().st_size > self._max_file_bytes:
            raise ValueError(
                f"File '{relative_path}' exceeds max readable size ({self._max_file_bytes} bytes)."
            )

        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        total = len(lines)
        safe_start = max(1, start_line)
        safe_end = total if end_line is None else min(total, max(safe_start, end_line))
        selected = lines[safe_start - 1 : safe_end] if total > 0 else []

        numbered = "\n".join(
            f"{idx:4d} | {text}" for idx, text in enumerate(selected, start=safe_start)
        )
        return InspectFileResponse(
            relative_path=target.relative_to(self._root).as_posix(),
            total_lines=total,
            start_line=safe_start,
            end_line=safe_end if selected else 0,
            content="\n".join(selected),
            numbered_content=numbered,
        )

    def _incidents_file(self) -> Path:
        incidents_dir = self.resolve_safe_path("incidents")
        incidents_dir.mkdir(parents=True, exist_ok=True)
        return incidents_dir / "incidents.json"

    def _load_incidents(self) -> list[IncidentRecord]:
        path = self._incidents_file()
        if not path.exists():
            return []
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [IncidentRecord.model_validate(item) for item in raw]

    def list_incidents(
        self,
        status: str | None = None,
        severity: str | None = None,
    ) -> ListIncidentsResponse:
        """Return engineering incidents optionally filtered by status or severity."""
        records = self._load_incidents()
        norm_status = status.strip().lower() if status and status.strip() else None
        norm_sev = severity.strip().upper() if severity and severity.strip() else None

        filtered = [
            inc
            for inc in records
            if (norm_status is None or inc.status == norm_status)
            and (norm_sev is None or inc.severity == norm_sev)
        ]
        return ListIncidentsResponse(total_incidents=len(filtered), incidents=filtered)

    def apply_patch(
        self,
        relative_path: str,
        original_snippet: str,
        replacement_snippet: str,
        reason: str,
    ) -> ApplyPatchResponse:
        """Apply an exact snippet replacement to a workspace file and return unified diff."""
        target = self.resolve_safe_path(relative_path)
        if not target.exists() or not target.is_file():
            return ApplyPatchResponse(
                applied=False,
                relative_path=relative_path,
                reason=reason,
                unified_diff="",
                detail=f"Target file not found: '{relative_path}'",
            )
        if not original_snippet:
            return ApplyPatchResponse(
                applied=False,
                relative_path=relative_path,
                reason=reason,
                unified_diff="",
                detail="original_snippet must be non-empty.",
            )

        current_text = target.read_text(encoding="utf-8")
        occurrences = current_text.count(original_snippet)
        if occurrences == 0:
            return ApplyPatchResponse(
                applied=False,
                relative_path=target.relative_to(self._root).as_posix(),
                reason=reason,
                unified_diff="",
                detail="original_snippet was not found in target file; no changes written.",
            )
        if occurrences > 1:
            return ApplyPatchResponse(
                applied=False,
                relative_path=target.relative_to(self._root).as_posix(),
                reason=reason,
                unified_diff="",
                detail=(
                    f"original_snippet matched {occurrences} locations; provide more "
                    "surrounding context so the patch target is unique."
                ),
            )

        updated_text = current_text.replace(original_snippet, replacement_snippet, 1)
        rel_posix = target.relative_to(self._root).as_posix()
        diff_lines = list(
            difflib.unified_diff(
                current_text.splitlines(keepends=True),
                updated_text.splitlines(keepends=True),
                fromfile=f"a/{rel_posix}",
                tofile=f"b/{rel_posix}",
            )
        )
        target.write_text(updated_text, encoding="utf-8", newline="\n")

        return ApplyPatchResponse(
            applied=True,
            relative_path=rel_posix,
            reason=reason,
            unified_diff="".join(diff_lines),
            detail="Patch applied successfully.",
        )

    def create_incident_report(
        self,
        *,
        title: str,
        service: str,
        severity: str,
        summary: str,
        root_cause: str,
        remediation: str,
    ) -> CreateIncidentResponse:
        """Persist a new incident to incidents.json and write a Markdown report file."""
        norm_sev = severity.strip().upper()
        if norm_sev not in ALLOWED_SEVERITIES:
            raise ValueError(f"severity must be one of {sorted(ALLOWED_SEVERITIES)}")

        now = datetime.now(UTC)
        records = self._load_incidents()
        seq = len(records) + 1
        incident_id = f"INC-{now.strftime('%Y-%m%d')}-{seq:03d}"

        incident = IncidentRecord(
            incident_id=incident_id,
            title=title.strip(),
            service=service.strip(),
            severity=norm_sev,  # type: ignore[arg-type]
            status="open",
            summary=summary.strip(),
            root_cause=root_cause.strip(),
            remediation=remediation.strip(),
            created_at=now.isoformat().replace("+00:00", "Z"),
        )
        records.append(incident)

        incidents_json = self._incidents_file()
        incidents_json.write_text(
            json.dumps([r.model_dump(mode="json") for r in records], indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        report_rel = f"incidents/{incident_id.lower()}.md"
        report_path = self.resolve_safe_path(report_rel)
        report_md = (
            f"# Incident Report: {incident.incident_id} — {incident.title}\n\n"
            f"- **Service:** `{incident.service}`\n"
            f"- **Severity:** {incident.severity}\n"
            f"- **Status:** {incident.status}\n"
            f"- **Created:** {incident.created_at}\n\n"
            f"## Summary\n{incident.summary}\n\n"
            f"## Root Cause\n{incident.root_cause}\n\n"
            f"## Remediation\n{incident.remediation}\n"
        )
        report_path.write_text(report_md, encoding="utf-8", newline="\n")

        return CreateIncidentResponse(
            created=True,
            incident=incident,
            report_path=report_rel,
        )

    def health_check(self) -> tuple[bool, str]:
        """Verify workspace root exists and report log/file availability."""
        if not self._root.exists() or not self._root.is_dir():
            return False, f"workspace missing at {self._root}"
        listed = self.list_workspace_files()
        return True, f"workspace_files={listed.total_files}"
