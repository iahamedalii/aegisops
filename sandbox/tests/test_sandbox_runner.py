"""Offline unit tests for DockerSandboxRunner safety validation, limits, and timeout kill."""

import pytest

from aegis_sandbox.config import SandboxSettings
from aegis_sandbox.runner import (
    DockerSandboxRunner,
    SandboxValidationError,
    truncate_output,
    validate_and_encode_payload,
)
from aegis_sandbox.schemas import SandboxExecutionRequest


class FakeContainer:
    """Controllable Docker container double to test lifecycle, timeout kill, and cleanup."""

    def __init__(
        self,
        *,
        status_code: int = 0,
        stdout: bytes = b"ok\n",
        stderr: bytes = b"",
        raise_on_wait: Exception | None = None,
    ) -> None:
        self._status_code = status_code
        self._stdout = stdout
        self._stderr = stderr
        self._raise_on_wait = raise_on_wait
        self.started = False
        self.killed = False
        self.removed = False

    def start(self) -> None:
        self.started = True

    def wait(self, timeout: int) -> dict[str, int]:
        if self._raise_on_wait is not None:
            raise self._raise_on_wait
        return {"StatusCode": self._status_code}

    def kill(self) -> None:
        self.killed = True

    def logs(self, stdout: bool = True, stderr: bool = False) -> bytes:
        return self._stdout if stdout and not stderr else self._stderr

    def remove(self, force: bool = False) -> None:
        self.removed = True


class FakeContainersAPI:
    def __init__(self, container: FakeContainer) -> None:
        self.container = container
        self.last_create_kwargs: dict[str, object] = {}

    def create(self, **kwargs: object) -> FakeContainer:
        self.last_create_kwargs = kwargs
        return self.container


class FakeDockerClient:
    def __init__(self, container: FakeContainer) -> None:
        self.containers = FakeContainersAPI(container)


def test_validate_payload_blocks_path_traversal_and_missing_entrypoint() -> None:
    with pytest.raises(SandboxValidationError):
        validate_and_encode_payload(
            SandboxExecutionRequest(files={"../escape.py": "print(1)"}, entrypoint="../escape.py")
        )

    with pytest.raises(SandboxValidationError):
        validate_and_encode_payload(
            SandboxExecutionRequest(files={"other.py": "print(1)"}, entrypoint="main.py")
        )


def test_truncate_output_caps_excessive_logs() -> None:
    text, truncated = truncate_output("A" * 2000, max_chars=200)
    assert truncated is True
    assert len(text) <= 200
    assert "truncated" in text


@pytest.mark.asyncio
async def test_runner_enforces_hardening_flags_and_cleans_up() -> None:
    fake_container = FakeContainer(status_code=0, stdout=b"hello sandbox\n")
    fake_client = FakeDockerClient(fake_container)
    settings = SandboxSettings(_env_file=None, sandbox_memory_limit="256m", sandbox_pids_limit=64)
    runner = DockerSandboxRunner(settings=settings, docker_client=fake_client)

    res = await runner.run_python("print('hello sandbox')")
    assert res.status == "passed"
    assert res.exit_code == 0
    assert res.stdout == "hello sandbox\n"
    assert fake_container.started is True
    assert fake_container.removed is True

    kwargs = fake_client.containers.last_create_kwargs
    assert kwargs["network_disabled"] is True
    assert kwargs["read_only"] is True
    assert kwargs["mem_limit"] == "256m"
    assert kwargs["pids_limit"] == 64
    assert kwargs["cap_drop"] == ["ALL"]


@pytest.mark.asyncio
async def test_runner_kills_and_removes_container_on_timeout() -> None:
    fake_container = FakeContainer(raise_on_wait=TimeoutError("read timed out"))
    fake_client = FakeDockerClient(fake_container)
    runner = DockerSandboxRunner(
        settings=SandboxSettings(_env_file=None),
        docker_client=fake_client,
    )

    res = await runner.run_python("while True: pass", timeout_seconds=2)
    assert res.status == "timeout"
    assert res.timed_out is True
    assert fake_container.killed is True
    assert fake_container.removed is True
