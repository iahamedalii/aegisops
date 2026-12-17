"""Pydantic v2 contracts for health, readiness, and runtime metadata endpoints."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class LivenessResponse(BaseModel):
    """Fast process liveness response with zero external I/O."""

    status: Literal["ok"] = "ok"
    service: str
    version: str
    timestamp: datetime


class DependencyCheck(BaseModel):
    """Health result for a single backing service."""

    status: Literal["ok", "degraded", "error"]
    latency_ms: float = Field(ge=0.0)
    detail: str


class ReadinessChecks(BaseModel):
    """Aggregated readiness checks for core AegisOps dependencies."""

    postgres: DependencyCheck
    redis: DependencyCheck
    ollama: DependencyCheck


class ReadinessResponse(BaseModel):
    """Readiness probe contract returned by GET /health/ready."""

    status: Literal["ready", "not_ready"]
    checks: ReadinessChecks


class RuntimeMetaResponse(BaseModel):
    """Non-sensitive runtime configuration exposed to the frontend and diagnostics."""

    service: str
    version: str
    environment: str
    llm_provider: str
    chat_model: str
    coding_model: str
    embed_model: str
