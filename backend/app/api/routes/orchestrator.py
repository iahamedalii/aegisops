"""Phase 4 + Phase 5 Orchestrator HTTP & SSE Streaming endpoints."""

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from app.core.rate_limit import enforce_rate_limit
from app.schemas.orchestrator import (
    ApprovalDecisionRequest,
    OrchestratorRunRequest,
    OrchestratorTurnResponse,
)

router = APIRouter(prefix="/api/v1/orchestrator", tags=["orchestrator"])


def _get_orchestrator(request: Request):
    orch = getattr(request.app.state, "orchestrator", None)
    if orch is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Orchestrator is not initialized.",
        )
    return orch


def _format_sse(event_name: str, payload: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, default=str)}\n\n"


async def _sse_generator(stream: AsyncIterator[dict[str, Any]]) -> AsyncIterator[str]:
    try:
        async for item in stream:
            event_name = str(item.get("event", "message"))
            yield _format_sse(event_name, item)
    except Exception as exc:
        yield _format_sse("error", {"event": "error", "detail": str(exc)})


@router.post(
    "/run",
    response_model=OrchestratorTurnResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
async def run_orchestrator(
    payload: OrchestratorRunRequest,
    request: Request,
) -> OrchestratorTurnResponse:
    """Execute a multi-agent engineering turn until completion or HITL approval pause."""
    orch = _get_orchestrator(request)
    return await orch.run_turn(payload.message, thread_id=payload.thread_id)


@router.post(
    "/stream",
    dependencies=[Depends(enforce_rate_limit)],
)
async def stream_orchestrator(
    payload: OrchestratorRunRequest,
    request: Request,
) -> StreamingResponse:
    """Stream real-time LangGraph node updates via Server-Sent Events (SSE)."""
    orch = _get_orchestrator(request)
    stream = orch.stream_turn(payload.message, thread_id=payload.thread_id)
    return StreamingResponse(
        _sse_generator(stream),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/approve",
    response_model=OrchestratorTurnResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
async def approve_pending_action(
    payload: ApprovalDecisionRequest,
    request: Request,
) -> OrchestratorTurnResponse:
    """Resume a paused HITL interrupt with Approve or Reject."""
    orch = _get_orchestrator(request)
    return await orch.resume_approval(
        payload.thread_id,
        approved=payload.approved,
        comment=payload.comment,
    )


@router.post(
    "/approve/stream",
    dependencies=[Depends(enforce_rate_limit)],
)
async def stream_approval_decision(
    payload: ApprovalDecisionRequest,
    request: Request,
) -> StreamingResponse:
    """Resume a paused HITL interrupt and stream remaining execution events via SSE."""
    orch = _get_orchestrator(request)
    stream = orch.stream_approval(
        payload.thread_id,
        approved=payload.approved,
        comment=payload.comment,
    )
    return StreamingResponse(
        _sse_generator(stream),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/state/{thread_id}", response_model=OrchestratorTurnResponse)
async def get_orchestrator_state(
    thread_id: str,
    request: Request,
) -> OrchestratorTurnResponse:
    """Inspect durable PostgreSQL-checkpointed state for a thread."""
    orch = _get_orchestrator(request)
    return await orch.get_thread_state(thread_id)
