"""Phase 4 integration tests: multi-agent routing, RAG rewrite, sandbox retry, and HITL."""

import json
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver

from aegis_sandbox.schemas import SandboxExecutionResult
from app.core.config import Settings
from app.orchestrator.graph import AegisOrchestrator
from app.orchestrator.mcp_tools import ToolDescriptor


class ScriptedChatModel:
    """Deterministic async LLM stub returning queued responses for reproducible graph tests."""

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls: int = 0

    async def ainvoke(self, messages: list[Any]) -> AIMessage:
        self.calls += 1
        if not self._responses:
            return AIMessage(content='{"next_worker": "synthesize", "reasoning": "done"}')
        return AIMessage(content=self._responses.pop(0))


class FakeMCPClient:
    """In-memory MCP tool client recording invocations and honoring destructiveHint."""

    def __init__(self) -> None:
        self.invocations: list[tuple[str, dict[str, Any]]] = []
        self._search_calls = 0

    async def start(self) -> None:
        return None

    async def close(self) -> None:
        return None

    def list_descriptors(self, server: str | None = None) -> list[ToolDescriptor]:
        all_desc = [
            ToolDescriptor("search_runbooks", "rag", "Hybrid RAG search", False),
            ToolDescriptor("read_logs", "ops", "Read service logs", False),
            ToolDescriptor("inspect_repo_file", "ops", "Inspect workspace file", False),
            ToolDescriptor("apply_patch", "ops", "Apply guarded patch", True),
            ToolDescriptor("create_incident_report", "ops", "Create incident report", True),
        ]
        if server:
            return [d for d in all_desc if d.server == server]
        return all_desc

    def is_destructive(self, tool_name: str) -> bool:
        return tool_name in {"apply_patch", "create_incident_report"}

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.invocations.append((tool_name, arguments))
        if tool_name == "search_runbooks":
            self._search_calls += 1
            if self._search_calls == 1 and arguments.get("query") == "vague checkout issue":
                return {"query": arguments["query"], "total_hits": 0, "hits": []}
            return {
                "query": arguments["query"],
                "total_hits": 1,
                "hits": [
                    {
                        "chunk_id": "chunk-502-1",
                        "filename": "checkout-api-502-postmortem.md",
                        "doc_type": "postmortem",
                        "section_header": "Root Cause Analysis",
                        "rrf_score": 0.0325,
                        "snippet": "Uvicorn keep-alive mismatch and zero-delay retry storm.",
                        "citation": {
                            "chunk_id": "chunk-502-1",
                            "filename": "checkout-api-502-postmortem.md",
                            "section_header": "Root Cause Analysis",
                        },
                    }
                ],
            }
        if tool_name == "read_logs":
            return {
                "service": "checkout-api",
                "total_lines_matched": 2,
                "lines": [
                    "ERROR checkout-api upstream prematurely closed connection status=502",
                    "ERROR checkout-api retry storm detected rps=1340",
                ],
            }
        if tool_name == "apply_patch":
            return {
                "applied": True,
                "relative_path": arguments.get("relative_path"),
                "unified_diff": (
                    "-    return 0.0\n"
                    "+    return min(base_delay * (2 ** (attempt - 1)), max_delay)\n"
                ),
                "detail": "Patch applied successfully.",
            }
        return {"ok": True}


class FakeSandboxRunner:
    """Controllable sandbox stub simulating a failing first attempt and passing retry."""

    def __init__(self, results: list[SandboxExecutionResult]) -> None:
        self._results = list(results)
        self.calls: int = 0

    async def run_pytest(self, files: dict[str, str], **kwargs: Any) -> SandboxExecutionResult:
        self.calls += 1
        return self._results.pop(0)


@pytest.mark.asyncio
async def test_end_to_end_multi_agent_rag_rewrite_sandbox_retry_and_hitl_approve() -> None:
    """Verify full trajectory: RAG rewrite -> Ops logs -> Coding sandbox retry -> HITL approve."""
    mcp = FakeMCPClient()
    sandbox = FakeSandboxRunner(
        [
            SandboxExecutionResult(
                status="failed",
                exit_code=1,
                stdout="FAILED test_backoff - AssertionError: 0.0 != 0.2",
                stderr="",
                duration_ms=120.0,
                image="aegisops-sandbox:latest",
                memory_limit="256m",
                nano_cpus=500_000_000,
            ),
            SandboxExecutionResult(
                status="passed",
                exit_code=0,
                stdout="3 passed in 0.02s",
                stderr="",
                duration_ms=140.0,
                image="aegisops-sandbox:latest",
                memory_limit="256m",
                nano_cpus=500_000_000,
            ),
        ]
    )

    fixed_line = "    return min(base_delay * (2 ** (attempt - 1)), max_delay)"
    chat_model = ScriptedChatModel(
        [
            # 1) Planner -> rag_agent (vague query triggers 1x rewrite)
            json.dumps(
                {
                    "reasoning": "Search postmortems first.",
                    "next_worker": "rag_agent",
                    "task_instruction": "vague checkout issue",
                    "plan": [
                        {
                            "step_id": "1",
                            "worker": "rag_agent",
                            "goal": "Find 502 postmortem",
                            "status": "in_progress",
                        }
                    ],
                }
            ),
            # 2) RAG grader -> low relevance, rewrite once
            json.dumps(
                {
                    "relevant": False,
                    "reason": "No hits returned for vague query",
                    "rewritten_query": "checkout-api HTTP 502 Bad Gateway retry storm",
                }
            ),
            # 3) Planner -> ops_agent (read-only logs)
            json.dumps(
                {
                    "reasoning": "Read checkout-api error logs.",
                    "next_worker": "ops_agent",
                    "task_instruction": "Read checkout-api ERROR logs",
                    "plan": [
                        {
                            "step_id": "1",
                            "worker": "rag_agent",
                            "goal": "Find 502 postmortem",
                            "status": "done",
                        },
                        {
                            "step_id": "2",
                            "worker": "ops_agent",
                            "goal": "Inspect logs",
                            "status": "in_progress",
                        },
                    ],
                }
            ),
            # 4) Ops agent -> read_logs (read-only, runs immediately)
            json.dumps(
                {
                    "tool_name": "read_logs",
                    "arguments": {"service": "checkout-api", "level": "ERROR"},
                    "reason": "Inspect 502 logs",
                }
            ),
            # 5) Planner -> coding_agent
            json.dumps(
                {
                    "reasoning": "Generate and verify backoff fix in Docker sandbox.",
                    "next_worker": "coding_agent",
                    "task_instruction": "Fix calculate_backoff_seconds in payment_client.py",
                }
            ),
            # 6) Planner -> ops_agent (guarded apply_patch -> routed to hitl_gate interrupt!)
            json.dumps(
                {
                    "reasoning": "Sandbox tests passed; apply patch with HITL approval.",
                    "next_worker": "ops_agent",
                    "task_instruction": "Apply verified patch to payment_client.py",
                }
            ),
            # 7) Ops agent -> apply_patch (destructiveHint=True -> hitl_gate)
            json.dumps(
                {
                    "tool_name": "apply_patch",
                    "arguments": {
                        "relative_path": "services/checkout_api/payment_client.py",
                        "original_snippet": "    return 0.0",
                        "replacement_snippet": fixed_line,
                        "reason": "Fix retry storm with capped exponential backoff",
                    },
                    "reason": "Apply sandbox-verified backoff fix",
                }
            ),
            # 8) After deterministic hitl_gate resume, Planner -> synthesize
            json.dumps(
                {
                    "reasoning": "Patch approved and applied; synthesize final report.",
                    "next_worker": "synthesize",
                    "task_instruction": "Summarize root cause, citations, and applied fix.",
                }
            ),
            # 9) Synthesize final answer
            (
                "Resolved INC-2026-1218 per checkout-api-502-postmortem.md "
                "(Root Cause Analysis). Verified 3 passing tests in Docker sandbox "
                "and applied patch after HITL approval."
            ),
        ]
    )

    coding_model = ScriptedChatModel(
        [
            # Attempt 1 (buggy -> fails sandbox)
            json.dumps(
                {
                    "target_path": "services/checkout_api/payment_client.py",
                    "module_filename": "payment_client.py",
                    "test_filename": "test_payment_client.py",
                    "original_snippet": "    return 0.0",
                    "replacement_snippet": "    return 0.0",
                    "full_fixed_module": (
                        "def calculate_backoff_seconds(attempt: int) -> float:\n"
                        "    return 0.0\n"
                    ),
                    "unit_test_code": (
                        "from payment_client import calculate_backoff_seconds\n"
                        "def test_b():\n"
                        "    assert calculate_backoff_seconds(1) == 0.2\n"
                    ),
                    "explanation": "Initial attempt",
                }
            ),
            # Attempt 2 (fixed -> passes sandbox)
            json.dumps(
                {
                    "target_path": "services/checkout_api/payment_client.py",
                    "module_filename": "payment_client.py",
                    "test_filename": "test_payment_client.py",
                    "original_snippet": "    return 0.0",
                    "replacement_snippet": fixed_line,
                    "full_fixed_module": (
                        "def calculate_backoff_seconds(attempt: int, base_delay: float = 0.2, "
                        "max_delay: float = 2.0) -> float:\n"
                        f"{fixed_line}\n"
                    ),
                    "unit_test_code": (
                        "from payment_client import calculate_backoff_seconds\n"
                        "def test_b():\n"
                        "    assert calculate_backoff_seconds(1) == 0.2\n"
                    ),
                    "explanation": "Implemented capped exponential backoff.",
                }
            ),
        ]
    )

    orch = AegisOrchestrator(
        settings=Settings(_env_file=None, app_env="test", orchestrator_max_steps=8),
        chat_model=chat_model,
        coding_model=coding_model,
        mcp_client=mcp,
        sandbox_runner=sandbox,  # type: ignore[arg-type]
        checkpointer=MemorySaver(),
        use_postgres_checkpointer=False,
    )

    # Phase A: Runs until destructive apply_patch pauses on HITL interrupt
    turn1 = await orch.run_turn("Triage checkout-api 502 errors and apply fix", thread_id="t-1")
    assert turn1.status == "interrupted"
    assert turn1.pending_approval is not None
    assert turn1.pending_approval["tool_name"] == "apply_patch"
    assert turn1.pending_approval["destructive"] is True
    assert len(turn1.retrieved_docs) == 1
    assert turn1.retrieved_docs[0]["filename"] == "checkout-api-502-postmortem.md"
    assert sandbox.calls == 2
    assert turn1.code_artifacts[0]["sandbox_status"] == "passed"
    assert turn1.code_artifacts[0]["attempts"] == 2
    assert all(name != "apply_patch" for name, _ in mcp.invocations)

    # Phase B: Human approves -> hitl_gate executes apply_patch with zero extra LLM replay
    turn2 = await orch.resume_approval("t-1", approved=True, comment="LGTM")
    assert turn2.status == "completed"
    assert turn2.pending_approval is None
    assert any(name == "apply_patch" for name, _ in mcp.invocations)
    assert "checkout-api-502-postmortem.md" in turn2.final_response


@pytest.mark.asyncio
async def test_hitl_rejection_skips_destructive_tool_safely() -> None:
    """Verify rejecting a paused destructive call never executes the MCP write tool."""
    mcp = FakeMCPClient()
    chat_model = ScriptedChatModel(
        [
            json.dumps({"next_worker": "ops_agent", "task_instruction": "Apply patch"}),
            json.dumps(
                {
                    "tool_name": "apply_patch",
                    "arguments": {
                        "relative_path": "services/checkout_api/payment_client.py",
                        "original_snippet": "return 0.0",
                        "replacement_snippet": "return 0.2",
                        "reason": "Test patch",
                    },
                    "reason": "Propose patch",
                }
            ),
            json.dumps({"next_worker": "synthesize", "task_instruction": "Report rejection"}),
            "Patch was rejected by human reviewer; no files were modified.",
        ]
    )

    orch = AegisOrchestrator(
        settings=Settings(_env_file=None, app_env="test"),
        chat_model=chat_model,
        coding_model=chat_model,
        mcp_client=mcp,
        sandbox_runner=FakeSandboxRunner([]),  # type: ignore[arg-type]
        checkpointer=MemorySaver(),
        use_postgres_checkpointer=False,
    )

    paused = await orch.run_turn("Patch payment_client.py", thread_id="t-reject")
    assert paused.status == "interrupted"
    assert paused.pending_approval is not None

    resumed = await orch.resume_approval("t-reject", approved=False, comment="Hold off")
    assert resumed.status == "completed"
    assert all(name != "apply_patch" for name, _ in mcp.invocations)
    assert "rejected" in resumed.final_response.lower()


@pytest.mark.asyncio
async def test_planner_enforces_max_steps_loop_prevention() -> None:
    """Verify the Planner hard-stops and routes to synthesize when max_steps is exceeded."""
    mcp = FakeMCPClient()
    looping_planner = ScriptedChatModel(
        [
            json.dumps({"next_worker": "rag_agent", "task_instruction": "postgres"}),
            json.dumps({"relevant": True, "reason": "ok"}),
            json.dumps({"next_worker": "rag_agent", "task_instruction": "postgres again"}),
            json.dumps({"relevant": True, "reason": "ok"}),
            "Synthesized cleanly after reaching max_steps guardrail.",
        ]
    )

    orch = AegisOrchestrator(
        settings=Settings(_env_file=None, app_env="test", orchestrator_max_steps=2),
        chat_model=looping_planner,
        coding_model=looping_planner,
        mcp_client=mcp,
        sandbox_runner=FakeSandboxRunner([]),  # type: ignore[arg-type]
        checkpointer=MemorySaver(),
        use_postgres_checkpointer=False,
    )

    result = await orch.run_turn("Keep searching forever", thread_id="t-loop")
    assert result.status == "completed"
    assert result.step_count == 3
    assert any(ev["action"] == "max_steps_guard" for ev in result.agent_trace)
