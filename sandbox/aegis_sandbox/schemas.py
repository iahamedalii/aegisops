"""Pydantic v2 request and result schemas for sandboxed code execution."""

from typing import Literal

from pydantic import BaseModel, Field


class SandboxExecutionRequest(BaseModel):
    """Input bundle executed inside an ephemeral, network-isolated Docker container."""

    files: dict[str, str] = Field(min_length=1)
    mode: Literal["python", "pytest"] = "python"
    entrypoint: str = Field(default="main.py")
    timeout_seconds: int | None = Field(default=None, ge=1, le=60)


class SandboxExecutionResult(BaseModel):
    """Structured execution result returned to the Coding Assistant agent."""

    status: Literal["passed", "failed", "timeout", "error"]
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    duration_ms: float = Field(ge=0.0)
    truncated: bool = False
    image: str
    memory_limit: str
    nano_cpus: int
    network_disabled: bool = True
