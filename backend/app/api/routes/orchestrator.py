"""Phase 4 Orchestrator HTTP endpoints (run, HITL approve/reject, inspect state)."""

from fastapi import APIRouter, HTTPException, Request, status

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


@router.post("/run", response_model=OrchestratorTurnResponse)
async def run_orchestrator(
    payload: OrchestratorRunRequest,
    request: Request,
) -> OrchestratorTurnResponse:
    """Execute a multi-agent engineering turn until completion or HITL approval pause."""
    orch = _get_orchestrator(request)
    return await orch.run_turn(payload.message, thread_id=payload.thread_id)


@router.post("/approve", response_model=OrchestratorTurnResponse)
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


@router.get("/state/{thread_id}", response_model=OrchestratorTurnResponse)
async def get_orchestrator_state(
    thread_id: str,
    request: Request,
) -> OrchestratorTurnResponse:
    """Inspect durable PostgreSQL-checkpointed state for a thread."""
    orch = _get_orchestrator(request)
    return await orch.get_thread_state(thread_id)
