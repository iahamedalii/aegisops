"""Liveness (/health) and Readiness (/health/ready) endpoints."""

import asyncio
from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response, status

from app.core.config import Settings, get_settings
from app.schemas.health import (
    LivenessResponse,
    ReadinessChecks,
    ReadinessResponse,
)

router = APIRouter(tags=["health"])


@router.get("/health", response_model=LivenessResponse)
async def liveness_health(request: Request) -> LivenessResponse:
    """Return immediate process liveness without external I/O."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return LivenessResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        timestamp=datetime.now(UTC),
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def readiness_health(request: Request, response: Response) -> ReadinessResponse:
    """Verify PostgreSQL (with pgvector), Redis, and Ollama availability concurrently."""
    postgres_check, redis_check, ollama_check = await asyncio.gather(
        request.app.state.postgres.check_health(),
        request.app.state.redis.check_health(),
        request.app.state.ollama.check_health(),
    )

    checks = ReadinessChecks(
        postgres=postgres_check,
        redis=redis_check,
        ollama=ollama_check,
    )

    all_ok = all(
        check.status == "ok" for check in (postgres_check, redis_check, ollama_check)
    )

    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status="not_ready", checks=checks)

    return ReadinessResponse(status="ready", checks=checks)
