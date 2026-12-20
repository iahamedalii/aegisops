"""Phase 5 tests for SSE streaming, HITL approve/stream, system overview, and rate limiting."""

import json
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver

from app.core.config import Settings
from app.main import create_app
from app.orchestrator.graph import AegisOrchestrator
from app.orchestrator.mcp_tools import ToolDescriptor
from app.schemas.health import DependencyCheck


class StubChatModel:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)

    async def ainvoke(self, messages: list[Any]) -> AIMessage:
        return AIMessage(content=self._responses.pop(0))


class StubMCP:
    def __init__(self) -> None:
        self.called: list[str] = []

    async def start(self) -> None:
        return None

    async def close(self) -> None:
        return None

    def list_descriptors(self, server: str | None = None) -> list[ToolDescriptor]:
        items = [
            ToolDescriptor("search_runbooks", "rag", "Search docs", False),
            ToolDescriptor("apply_patch", "ops", "Apply patch", True),
        ]
        return [d for d in items if d.server == server] if server else items

    def is_destructive(self, tool_name: str) -> bool:
        return tool_name == "apply_patch"

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.called.append(tool_name)
        return {"applied": True, "relative_path": arguments.get("relative_path")}


class StubHealthDep:
    async def check_health(self) -> DependencyCheck:
        return DependencyCheck(status="ok", latency_ms=1.0, detail="ok")


class FakeRedisRaw:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key: str, ttl: int) -> bool:
        return True


class StubRedisWithRateLimit(StubHealthDep):
    def __init__(self) -> None:
        self._client = FakeRedisRaw()


def _parse_sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_raw = "{}"
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line[7:].strip()
            elif line.startswith("data: "):
                data_raw = line[6:].strip()
        events.append((event_name, json.loads(data_raw)))
    return events


@pytest.mark.asyncio
async def test_sse_stream_interrupts_on_hitl_and_resumes_cleanly() -> None:
    cfg = Settings(_env_file=None, app_env="test", rate_limit_requests_per_minute=20)
    app = create_app(settings=cfg)

    mcp = StubMCP()
    model = StubChatModel(
        [
            json.dumps({"next_worker": "ops_agent", "task_instruction": "Patch payment_client"}),
            json.dumps(
                {
                    "tool_name": "apply_patch",
                    "arguments": {
                        "relative_path": "services/checkout_api/payment_client.py",
                        "original_snippet": "return 0.0",
                        "replacement_snippet": "return 0.2",
                        "reason": "Fix backoff",
                    },
                    "reason": "Apply verified backoff fix",
                }
            ),
            json.dumps({"next_worker": "synthesize", "task_instruction": "Summarize"}),
            "Patch applied cleanly after approval.",
        ]
    )
    orch = AegisOrchestrator(
        settings=cfg,
        chat_model=model,
        coding_model=model,
        mcp_client=mcp,
        checkpointer=MemorySaver(),
        use_postgres_checkpointer=False,
    )
    await orch.start()

    app.state.postgres = StubHealthDep()
    app.state.redis = StubRedisWithRateLimit()
    app.state.ollama = StubHealthDep()
    app.state.orchestrator = orch

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1) System overview returns live checks + discovered MCP tools
        ov = await client.get("/api/v1/system/overview")
        assert ov.status_code == 200
        ov_data = ov.json()
        assert len(ov_data["mcp_tools"]) == 2
        assert ov_data["checks"]["postgres"]["status"] == "ok"

        # 2) SSE stream pauses cleanly at HITL interrupt
        resp = await client.post(
            "/api/v1/orchestrator/stream",
            json={"thread_id": "sse-1", "message": "Patch payment_client.py"},
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]
        events = _parse_sse_events(resp.text)
        event_names = [name for name, _ in events]
        assert "started" in event_names
        assert "node_update" in event_names
        assert event_names[-1] == "interrupted"
        assert events[-1][1]["data"]["pending_approval"]["tool_name"] == "apply_patch"
        assert mcp.called == []

        # 3) Approve via SSE stream resumes and completes
        approve_resp = await client.post(
            "/api/v1/orchestrator/approve/stream",
            json={"thread_id": "sse-1", "approved": True, "comment": "Ship it"},
        )
        assert approve_resp.status_code == 200
        resume_events = _parse_sse_events(approve_resp.text)
        assert resume_events[-1][0] == "completed"
        assert mcp.called == ["apply_patch"]
        assert "Patch applied cleanly" in resume_events[-1][1]["data"]["final_response"]


@pytest.mark.asyncio
async def test_redis_rate_limiter_returns_429_when_limit_exceeded() -> None:
    cfg = Settings(_env_file=None, app_env="test", rate_limit_requests_per_minute=2)
    app = create_app(settings=cfg)

    model = StubChatModel(
        [
            json.dumps({"next_worker": "synthesize"}),
            "ok 1",
            json.dumps({"next_worker": "synthesize"}),
            "ok 2",
        ]
    )
    orch = AegisOrchestrator(
        settings=cfg,
        chat_model=model,
        coding_model=model,
        mcp_client=StubMCP(),
        checkpointer=MemorySaver(),
        use_postgres_checkpointer=False,
    )
    await orch.start()

    app.state.postgres = StubHealthDep()
    app.state.redis = StubRedisWithRateLimit()
    app.state.ollama = StubHealthDep()
    app.state.orchestrator = orch

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r1 = await client.post("/api/v1/orchestrator/run", json={"message": "hello 1"})
        r2 = await client.post("/api/v1/orchestrator/run", json={"message": "hello 2"})
        r3 = await client.post("/api/v1/orchestrator/run", json={"message": "hello 3"})

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429
