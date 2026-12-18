"""Phase 1 unit tests for health probes, runtime metadata, config, and Ollama matching."""

import pytest
from httpx import AsyncClient

from app.clients.ollama_client import OllamaClient
from app.core.config import Settings
from app.schemas.health import DependencyCheck


@pytest.mark.asyncio
async def test_liveness_health_returns_200(async_client: AsyncClient) -> None:
    response = await async_client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "aegisops-backend"
    assert payload["version"] == "0.1.0"
    assert "timestamp" in payload


@pytest.mark.asyncio
async def test_readiness_returns_200_when_all_dependencies_healthy(
    async_client: AsyncClient,
) -> None:
    response = await async_client.get("/health/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["checks"]["postgres"]["status"] == "ok"
    assert payload["checks"]["redis"]["status"] == "ok"
    assert payload["checks"]["ollama"]["status"] == "ok"


@pytest.mark.asyncio
async def test_readiness_returns_503_when_redis_is_down(
    async_client: AsyncClient,
) -> None:
    async_client.app.state.redis.set_check(  # type: ignore[attr-defined]
        DependencyCheck(status="error", latency_ms=5.0, detail="connection refused")
    )

    response = await async_client.get("/health/ready")
    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "not_ready"
    assert payload["checks"]["redis"]["status"] == "error"
    assert payload["checks"]["postgres"]["status"] == "ok"


@pytest.mark.asyncio
async def test_readiness_returns_503_when_ollama_model_missing(
    async_client: AsyncClient,
) -> None:
    async_client.app.state.ollama.set_check(  # type: ignore[attr-defined]
        DependencyCheck(
            status="degraded",
            latency_ms=8.2,
            detail="missing models: qwen3:8b (run 'ollama pull <model>')",
        )
    )

    response = await async_client.get("/health/ready")
    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "not_ready"
    assert payload["checks"]["ollama"]["status"] == "degraded"


@pytest.mark.asyncio
async def test_meta_endpoint_exposes_non_sensitive_runtime_config(
    async_client: AsyncClient,
) -> None:
    response = await async_client.get("/api/v1/meta")
    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "aegisops-backend"
    assert payload["environment"] == "test"
    assert payload["llm_provider"] == "ollama"
    assert payload["chat_model"] == "qwen3:8b"
    assert payload["coding_model"] == "qwen3:8b"
    assert payload["embed_model"] == "nomic-embed-text"
    # Ensure no credentials leak
    serialized = str(payload).lower()
    assert "password" not in serialized
    assert "secret" not in serialized


def test_ollama_model_matching_handles_latest_tag() -> None:
    installed = {"qwen3:8b", "nomic-embed-text:latest"}
    assert OllamaClient.is_model_installed("qwen3:8b", installed) is True
    assert OllamaClient.is_model_installed("nomic-embed-text", installed) is True
    assert OllamaClient.is_model_installed("nomic-embed-text:latest", installed) is True
    assert OllamaClient.is_model_installed("qwen3:14b", installed) is False


def test_settings_builds_connection_urls_and_cors_list() -> None:
    settings = Settings(
        _env_file=None,
        postgres_user="aegisops",
        postgres_password="p@ss word",
        postgres_host="db.internal",
        postgres_port=5433,
        postgres_db="aegisops_db",
        redis_host="cache.internal",
        redis_port=6380,
        redis_db=1,
        cors_origins="http://localhost:5173, http://127.0.0.1:5173 ",
    )
    assert (
        settings.database_url
        == "postgresql://aegisops:p%40ss+word@db.internal:5433/aegisops_db"
    )
    assert settings.redis_url == "redis://cache.internal:6380/1"
    assert settings.cors_origin_list == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
