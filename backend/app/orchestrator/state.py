"""Shared LangGraph State definition (TypedDict) matching the AegisOps PRD."""

from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AegisState(TypedDict, total=False):
    """Durable multi-agent state persisted across steps and HITL interrupts."""

    messages: Annotated[list[AnyMessage], add_messages]
    thread_id: str
    plan: list[dict[str, Any]]
    retrieved_docs: list[dict[str, Any]]
    code_artifacts: list[dict[str, Any]]
    pending_approval: dict[str, Any] | None
    step_count: int
    error_log: list[dict[str, Any]]
    # Internal coordination & UI trace fields
    ops_findings: list[dict[str, Any]]
    agent_trace: list[dict[str, Any]]
    next_worker: str
    current_task: str
    final_response: str
