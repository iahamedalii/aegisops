"""Shared pytest fixtures for Phase 1 unit tests."""

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.main import create_app
from app.schemas.health import DependencyCheck


class StubHealthClient:
    """Controllable async stub for backing service health checks."""

    def __init__(self, check: DependencyCheck) -> None:
        self._check = check

    def set_check(self, check: DependencyCheck) -> None:
        self._check = check

    async def check_health(self) -> DependencyCheck:
        return self._check

    async def close(self) -> None:
        return None


@pytest.fixture
def test_settings() -> Settings:
    """Isolated test settings independent of any local .env file."""
    get_settings.cache_clear()
    return Settings(
        _env_file=None,
        app_env="test",
        postgres_password="test_password",
        ollama_chat_model="qwen3:8b",
        ollama_coding_model="qwen3:8b",
        ollama_embed_model="nomic-embed-text",
    )


@pytest_asyncio.fixture
async def async_client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    """Return an httpx AsyncClient wired to a FastAPI app with mocked backing clients."""
    app = create_app(settings=test_settings)

    app.state.settings = test_settings
    app.state.postgres = StubHealthClient(
        DependencyCheck(status="ok", latency_ms=2.1, detail="pgvector enabled")
    )
    app.state.redis = StubHealthClient(
        DependencyCheck(status="ok", latency_ms=0.8, detail="PONG")
    )
    app.state.ollama = StubHealthClient(
        DependencyCheck(
            status="ok",
            latency_ms=11.4,
            detail="models available: qwen3:8b, nomic-embed-text",
        )
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        client.app = app  # type: ignore[attr-defined]
        yield client
