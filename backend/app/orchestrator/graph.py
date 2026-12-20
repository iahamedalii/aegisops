"""LangGraph StateGraph assembly, PostgreSQL checkpointing, SSE streaming, and HITL."""

import uuid
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from aegis_sandbox.runner import DockerSandboxRunner
from app.core.config import Settings
from app.core.logging import get_logger
from app.orchestrator.llm import AsyncChatModel, build_ollama_chat_model
from app.orchestrator.mcp_tools import LangChainMCPToolkit, MCPToolClient, ToolDescriptor
from app.orchestrator.nodes import AegisGraphNodes
from app.orchestrator.state import AegisState
from app.schemas.orchestrator import OrchestratorTurnResponse

logger = get_logger(__name__)


def route_from_planner(state: AegisState) -> str:
    """Conditional edge routing from Planner to one of the 3 workers or Synthesize."""
    target = state.get("next_worker", "synthesize")
    if target in {"rag_agent", "ops_agent", "coding_agent", "synthesize"}:
        return target
    return "synthesize"


def route_from_ops(state: AegisState) -> str:
    """Route to deterministic hitl_gate when a destructive tool awaits approval."""
    return "hitl_gate" if state.get("pending_approval") else "planner"


def build_aegis_graph(
    nodes: AegisGraphNodes,
    *,
    checkpointer: Any,
):
    """Compile the Supervisor + Specialized Workers LangGraph with durable checkpointing."""
    workflow = StateGraph(AegisState)

    workflow.add_node("planner", nodes.planner_node)
    workflow.add_node("rag_agent", nodes.rag_agent_node)
    workflow.add_node("ops_agent", nodes.ops_agent_node)
    workflow.add_node("hitl_gate", nodes.hitl_gate_node)
    workflow.add_node("coding_agent", nodes.coding_agent_node)
    workflow.add_node("synthesize", nodes.synthesize_node)

    workflow.add_edge(START, "planner")
    workflow.add_conditional_edges(
        "planner",
        route_from_planner,
        {
            "rag_agent": "rag_agent",
            "ops_agent": "ops_agent",
            "coding_agent": "coding_agent",
            "synthesize": "synthesize",
        },
    )
    workflow.add_edge("rag_agent", "planner")
    workflow.add_conditional_edges(
        "ops_agent",
        route_from_ops,
        {
            "hitl_gate": "hitl_gate",
            "planner": "planner",
        },
    )
    workflow.add_edge("hitl_gate", "planner")
    workflow.add_edge("coding_agent", "planner")
    workflow.add_edge("synthesize", END)

    return workflow.compile(checkpointer=checkpointer)


class AegisOrchestrator:
    """High-level lifecycle and execution facade over the compiled LangGraph orchestrator."""

    def __init__(
        self,
        *,
        settings: Settings,
        chat_model: AsyncChatModel | None = None,
        coding_model: AsyncChatModel | None = None,
        mcp_client: MCPToolClient | None = None,
        sandbox_runner: DockerSandboxRunner | None = None,
        checkpointer: Any | None = None,
        use_postgres_checkpointer: bool = True,
    ) -> None:
        self._settings = settings
        self._chat_model = chat_model or build_ollama_chat_model(
            base_url=settings.ollama_base_url,
            model=settings.ollama_chat_model,
            temperature=0.0,
            timeout_seconds=settings.ollama_inference_timeout_seconds,
        )
        self._coding_model = coding_model or build_ollama_chat_model(
            base_url=settings.ollama_base_url,
            model=settings.ollama_coding_model,
            temperature=0.0,
            timeout_seconds=settings.ollama_inference_timeout_seconds,
        )
        self._mcp_client = mcp_client or LangChainMCPToolkit(
            rag_mcp_url=settings.rag_mcp_url,
            ops_mcp_url=settings.ops_mcp_url,
        )
        self._sandbox_runner = sandbox_runner or DockerSandboxRunner()
        self._custom_checkpointer = checkpointer
        self._use_postgres = use_postgres_checkpointer and checkpointer is None

        self._pg_pool: AsyncConnectionPool | None = None
        self._checkpointer: Any = checkpointer
        self._graph: Any = None
        self._started = False

    def list_mcp_tools(self) -> list[ToolDescriptor]:
        """Return currently discovered MCP tools across rag-mcp and ops-mcp."""
        return self._mcp_client.list_descriptors()

    async def start(self) -> None:
        """Initialize Postgres checkpointer (with setup()), MCPAdapter sessions, and graph."""
        if self._started:
            return

        if self._custom_checkpointer is not None:
            self._checkpointer = self._custom_checkpointer
        elif self._use_postgres:
            self._pg_pool = AsyncConnectionPool(
                conninfo=self._settings.database_url,
                min_size=1,
                max_size=6,
                open=False,
                kwargs={
                    "autocommit": True,
                    "row_factory": dict_row,
                    "prepare_threshold": 0,
                    "connect_timeout": 5,
                },
            )
            await self._pg_pool.open(wait=True)
            saver = AsyncPostgresSaver(self._pg_pool)
            await saver.setup()
            self._checkpointer = saver
            logger.info("langgraph_postgres_checkpointer_ready")
        else:
            self._checkpointer = MemorySaver()

        await self._mcp_client.start()

        nodes = AegisGraphNodes(
            chat_model=self._chat_model,
            coding_model=self._coding_model,
            mcp_client=self._mcp_client,
            sandbox_runner=self._sandbox_runner,
            max_steps=self._settings.orchestrator_max_steps,
            max_retries=self._settings.orchestrator_max_retries,
        )
        self._graph = build_aegis_graph(nodes, checkpointer=self._checkpointer)
        self._started = True

    async def close(self) -> None:
        """Tear down MCPAdapter sessions and checkpointer DB pool cleanly."""
        await self._mcp_client.close()
        if self._pg_pool is not None:
            await self._pg_pool.close()
            self._pg_pool = None
        self._started = False

    def _extract_interrupt_payload(
        self,
        result: dict[str, Any],
        snapshot: Any,
    ) -> dict[str, Any] | None:
        """Extract any pending HITL interrupt payload from invoke result or state snapshot."""
        raw_interrupts = result.get("__interrupt__")
        if raw_interrupts:
            first = raw_interrupts[0]
            val = getattr(first, "value", first)
            return val if isinstance(val, dict) else {"detail": val}

        tasks = getattr(snapshot, "tasks", ()) if snapshot is not None else ()
        for task in tasks:
            task_interrupts = getattr(task, "interrupts", ())
            if task_interrupts:
                val = getattr(task_interrupts[0], "value", task_interrupts[0])
                return val if isinstance(val, dict) else {"detail": val}
        return None

    async def _build_turn_response(
        self,
        thread_id: str,
        invoke_result: dict[str, Any],
    ) -> OrchestratorTurnResponse:
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = await self._graph.aget_state(config)
        values = getattr(snapshot, "values", None) or invoke_result
        pending = self._extract_interrupt_payload(invoke_result, snapshot)

        return OrchestratorTurnResponse(
            thread_id=thread_id,
            status="interrupted" if pending is not None else "completed",
            final_response="" if pending is not None else str(values.get("final_response", "")),
            step_count=int(values.get("step_count", 0)),
            plan=list(values.get("plan", [])),
            retrieved_docs=list(values.get("retrieved_docs", [])),
            code_artifacts=list(values.get("code_artifacts", [])),
            pending_approval=pending,
            agent_trace=list(values.get("agent_trace", [])),
            error_log=list(values.get("error_log", [])),
        )

    async def _stream_graph_input(
        self,
        graph_input: Any,
        *,
        thread_id: str,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield structured real-time node updates and a final turn snapshot for SSE clients."""
        config = {"configurable": {"thread_id": thread_id}}
        yield {"event": "started", "thread_id": thread_id}

        interrupt_holder: dict[str, Any] = {}
        async for chunk in self._graph.astream(
            graph_input,
            config=config,
            stream_mode="updates",
        ):
            if not isinstance(chunk, dict):
                continue
            if "__interrupt__" in chunk:
                interrupt_holder["__interrupt__"] = chunk["__interrupt__"]
                continue

            for node_name, update in chunk.items():
                if not isinstance(update, dict):
                    continue
                trace_items = update.get("agent_trace") or []
                latest_trace = trace_items[-1] if trace_items else None
                yield {
                    "event": "node_update",
                    "thread_id": thread_id,
                    "node": node_name,
                    "step_count": update.get("step_count"),
                    "next_worker": update.get("next_worker"),
                    "latest_trace": latest_trace,
                    "plan": update.get("plan"),
                    "retrieved_docs": update.get("retrieved_docs"),
                    "code_artifacts": update.get("code_artifacts"),
                    "pending_approval": update.get("pending_approval"),
                }

        turn = await self._build_turn_response(thread_id, interrupt_holder)
        yield {
            "event": turn.status,
            "thread_id": thread_id,
            "data": turn.model_dump(mode="json"),
        }

    async def run_turn(
        self,
        message: str,
        *,
        thread_id: str | None = None,
    ) -> OrchestratorTurnResponse:
        """Start or continue a multi-agent engineering session until completion or HITL pause."""
        if not self._started:
            await self.start()

        tid = thread_id or str(uuid.uuid4())
        config = {"configurable": {"thread_id": tid}}
        input_state: AegisState = {
            "thread_id": tid,
            "messages": [HumanMessage(content=message)],
            "step_count": 0,
            "pending_approval": None,
            "final_response": "",
        }

        result = await self._graph.ainvoke(input_state, config=config)
        return await self._build_turn_response(tid, result)

    async def stream_turn(
        self,
        message: str,
        *,
        thread_id: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream live multi-agent step events for a new or continued user prompt."""
        if not self._started:
            await self.start()

        tid = thread_id or str(uuid.uuid4())
        input_state: AegisState = {
            "thread_id": tid,
            "messages": [HumanMessage(content=message)],
            "step_count": 0,
            "pending_approval": None,
            "final_response": "",
        }
        async for event in self._stream_graph_input(input_state, thread_id=tid):
            yield event

    async def resume_approval(
        self,
        thread_id: str,
        *,
        approved: bool,
        comment: str = "",
    ) -> OrchestratorTurnResponse:
        """Resume a paused HITL interrupt checkpoint with explicit Approve or Reject decision."""
        if not self._started:
            await self.start()

        config = {"configurable": {"thread_id": thread_id}}
        result = await self._graph.ainvoke(
            Command(resume={"approved": approved, "comment": comment}),
            config=config,
        )
        return await self._build_turn_response(thread_id, result)

    async def stream_approval(
        self,
        thread_id: str,
        *,
        approved: bool,
        comment: str = "",
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream live multi-agent step events after approving or rejecting an HITL interrupt."""
        if not self._started:
            await self.start()

        cmd = Command(resume={"approved": approved, "comment": comment})
        async for event in self._stream_graph_input(cmd, thread_id=thread_id):
            yield event

    async def get_thread_state(self, thread_id: str) -> OrchestratorTurnResponse:
        """Inspect persisted checkpoint state for a thread."""
        if not self._started:
            await self.start()

        config = {"configurable": {"thread_id": thread_id}}
        snapshot = await self._graph.aget_state(config)
        values = getattr(snapshot, "values", None) or {}
        pending = self._extract_interrupt_payload({}, snapshot)
        return OrchestratorTurnResponse(
            thread_id=thread_id,
            status="interrupted" if pending is not None else "completed",
            final_response=str(values.get("final_response", "")),
            step_count=int(values.get("step_count", 0)),
            plan=list(values.get("plan", [])),
            retrieved_docs=list(values.get("retrieved_docs", [])),
            code_artifacts=list(values.get("code_artifacts", [])),
            pending_approval=pending,
            agent_trace=list(values.get("agent_trace", [])),
            error_log=list(values.get("error_log", [])),
        )
