"""Isolated Docker container runner with strict CPU, memory, PID, network, and timeout caps."""

import asyncio
import base64
import gzip
import json
import time
from pathlib import PurePosixPath
from typing import Any

import docker
from docker.errors import APIError, DockerException, ImageNotFound

from aegis_sandbox.config import SandboxSettings, get_sandbox_settings
from aegis_sandbox.schemas import SandboxExecutionRequest, SandboxExecutionResult


class SandboxValidationError(ValueError):
    """Raised when a sandbox request violates path or payload size safety rules."""


def validate_and_encode_payload(
    request: SandboxExecutionRequest,
    *,
    max_payload_bytes: int = 90_000,
) -> str:
    """Validate relative filenames and return gzip+base64 encoded JSON payload."""
    sanitized_files: dict[str, str] = {}
    for raw_name, content in request.files.items():
        norm = raw_name.strip().replace("\\", "/")
        parts = PurePosixPath(norm).parts
        if not norm or norm.startswith("/") or ".." in parts or ":" in norm:
            raise SandboxValidationError(f"Unsafe sandbox filename rejected: {raw_name!r}")
        sanitized_files[norm] = content

    if request.mode == "python" and request.entrypoint not in sanitized_files:
        raise SandboxValidationError(
            f"Entrypoint '{request.entrypoint}' was not provided in files."
        )

    payload_dict = {
        "files": sanitized_files,
        "mode": request.mode,
        "entrypoint": request.entrypoint,
    }
    compressed = gzip.compress(json.dumps(payload_dict).encode("utf-8"))
    encoded = base64.b64encode(compressed).decode("ascii")
    if len(encoded.encode("ascii")) > max_payload_bytes:
        raise SandboxValidationError(
            f"Encoded sandbox payload exceeds limit ({max_payload_bytes} bytes)."
        )
    return encoded


def truncate_output(raw: bytes | str, max_chars: int) -> tuple[str, bool]:
    """Decode container logs safely and cap length to prevent memory abuse."""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    if len(text) <= max_chars:
        return text, False
    marker = "\n...[output truncated]..."
    return text[: max_chars - len(marker)] + marker, True


class DockerSandboxRunner:
    """Executes Python scripts and pytest suites inside ephemeral, hardened Docker containers."""

    def __init__(
        self,
        settings: SandboxSettings | None = None,
        docker_client: Any | None = None,
    ) -> None:
        self._settings = settings or get_sandbox_settings()
        self._docker_client = docker_client

    def _get_client(self) -> Any:
        if self._docker_client is not None:
            return self._docker_client
        return docker.from_env()

    def execute_sync(self, request: SandboxExecutionRequest) -> SandboxExecutionResult:
        """Run code synchronously in an isolated Docker container with strict cleanup."""
        cfg = self._settings
        timeout_s = min(
            request.timeout_seconds or cfg.sandbox_default_timeout_seconds,
            cfg.sandbox_max_timeout_seconds,
        )
        encoded_payload = validate_and_encode_payload(
            request,
            max_payload_bytes=cfg.sandbox_max_payload_bytes,
        )

        client = self._get_client()
        container = None
        start = time.perf_counter()

        try:
            container = client.containers.create(
                image=cfg.sandbox_image,
                environment={"SANDBOX_PAYLOAD_B64": encoded_payload},
                network_disabled=True,
                mem_limit=cfg.sandbox_memory_limit,
                memswap_limit=cfg.sandbox_memory_limit,
                nano_cpus=cfg.sandbox_nano_cpus,
                pids_limit=cfg.sandbox_pids_limit,
                read_only=True,
                tmpfs={
                    "/workspace": "rw,nosuid,nodev,size=32m,mode=1777",
                    "/tmp": "rw,nosuid,nodev,size=16m,mode=1777",
                },
                cap_drop=["ALL"],
                security_opt=["no-new-privileges:true"],
                user="sandboxuser",
                labels={"aegisops.component": "code-sandbox"},
            )
            container.start()

            timed_out = False
            exit_code: int | None = None
            try:
                wait_result = container.wait(timeout=timeout_s)
                exit_code = int(wait_result.get("StatusCode", 1))
            except Exception:
                timed_out = True
                try:
                    container.kill()
                except Exception:
                    pass

            stdout_raw = container.logs(stdout=True, stderr=False)
            stderr_raw = container.logs(stdout=False, stderr=True)
            stdout, trunc_out = truncate_output(stdout_raw, cfg.sandbox_max_output_chars)
            stderr, trunc_err = truncate_output(stderr_raw, cfg.sandbox_max_output_chars)
            duration_ms = round((time.perf_counter() - start) * 1000, 2)

            if timed_out:
                timeout_note = (
                    f"Execution exceeded timeout ({timeout_s}s) and container was killed."
                )
                combined_err = f"{stderr}\n{timeout_note}".strip()
                return SandboxExecutionResult(
                    status="timeout",
                    exit_code=None,
                    stdout=stdout,
                    stderr=combined_err,
                    timed_out=True,
                    duration_ms=duration_ms,
                    truncated=trunc_out or trunc_err,
                    image=cfg.sandbox_image,
                    memory_limit=cfg.sandbox_memory_limit,
                    nano_cpus=cfg.sandbox_nano_cpus,
                    network_disabled=True,
                )

            return SandboxExecutionResult(
                status="passed" if exit_code == 0 else "failed",
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                timed_out=False,
                duration_ms=duration_ms,
                truncated=trunc_out or trunc_err,
                image=cfg.sandbox_image,
                memory_limit=cfg.sandbox_memory_limit,
                nano_cpus=cfg.sandbox_nano_cpus,
                network_disabled=True,
            )
        except ImageNotFound:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            return SandboxExecutionResult(
                status="error",
                exit_code=None,
                stderr=(
                    f"Sandbox image '{cfg.sandbox_image}' not found. "
                    "Build it with: docker build -t aegisops-sandbox:latest ./sandbox"
                ),
                duration_ms=duration_ms,
                image=cfg.sandbox_image,
                memory_limit=cfg.sandbox_memory_limit,
                nano_cpus=cfg.sandbox_nano_cpus,
                network_disabled=True,
            )
        except (APIError, DockerException) as exc:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            return SandboxExecutionResult(
                status="error",
                exit_code=None,
                stderr=f"Docker sandbox error: {exc}",
                duration_ms=duration_ms,
                image=cfg.sandbox_image,
                memory_limit=cfg.sandbox_memory_limit,
                nano_cpus=cfg.sandbox_nano_cpus,
                network_disabled=True,
            )
        finally:
            if container is not None:
                try:
                    container.remove(force=True)
                except Exception:
                    pass

    async def execute(self, request: SandboxExecutionRequest) -> SandboxExecutionResult:
        """Async wrapper executing the blocking Docker SDK call on a worker thread."""
        return await asyncio.to_thread(self.execute_sync, request)

    async def run_python(
        self,
        code: str,
        *,
        timeout_seconds: int | None = None,
    ) -> SandboxExecutionResult:
        """Convenience helper to run a single Python snippet."""
        return await self.execute(
            SandboxExecutionRequest(
                files={"main.py": code},
                mode="python",
                entrypoint="main.py",
                timeout_seconds=timeout_seconds,
            )
        )

    async def run_pytest(
        self,
        files: dict[str, str],
        *,
        test_target: str = "all",
        timeout_seconds: int | None = None,
    ) -> SandboxExecutionResult:
        """Convenience helper to run pytest against a set of generated source + test files."""
        return await self.execute(
            SandboxExecutionRequest(
                files=files,
                mode="pytest",
                entrypoint=test_target,
                timeout_seconds=timeout_seconds,
            )
        )
