"""Pydantic v2 contracts for Phase 4 multi-agent orchestration and HITL approvals."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class PlanSubtask(BaseModel):
    """Single subtask tracked by the Supervisor/Planner agent."""

    step_id: str
    worker: Literal["rag_agent", "ops_agent", "coding_agent"]
    goal: str
    status: Literal["pending", "in_progress", "done", "failed"] = "pending"
    result_summary: str = ""


class PendingApprovalPayload(BaseModel):
    """Structured HITL approval payload surfaced when a destructive MCP tool is paused."""

    tool_name: str
    server: str = "ops"
    arguments: dict[str, Any] = Field(default_factory=dict)
    reason: str
    destructive: bool = True
    target_path: str | None = None
    unified_diff_preview: str | None = None


class AgentTraceEvent(BaseModel):
    """Observability event captured per agent/tool step for the UI trace viewer."""

    step: int
    agent: str
    action: str
    status: Literal["ok", "interrupted", "skipped", "error"] = "ok"
    duration_ms: float = Field(default=0.0, ge=0.0)
    detail: str = ""


class OrchestratorRunRequest(BaseModel):
    """Request body for POST /api/v1/orchestrator/run."""

    thread_id: str | None = Field(default=None, min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=8000)


class ApprovalDecisionRequest(BaseModel):
    """Request body for POST /api/v1/orchestrator/approve."""

    thread_id: str = Field(min_length=1, max_length=128)
    approved: bool
    comment: str = Field(default="", max_length=1000)


class OrchestratorTurnResponse(BaseModel):
    """Complete result returned after an orchestrator run or HITL approval resume."""

    thread_id: str
    status: Literal["completed", "interrupted"]
    final_response: str = ""
    step_count: int = Field(default=0, ge=0)
    plan: list[dict[str, Any]] = Field(default_factory=list)
    retrieved_docs: list[dict[str, Any]] = Field(default_factory=list)
    code_artifacts: list[dict[str, Any]] = Field(default_factory=list)
    pending_approval: dict[str, Any] | None = None
    agent_trace: list[dict[str, Any]] = Field(default_factory=list)
    error_log: list[dict[str, Any]] = Field(default_factory=list)
