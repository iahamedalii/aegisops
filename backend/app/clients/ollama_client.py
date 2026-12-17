"""Async Ollama client for local model health and availability checks."""

import time

import httpx

from app.core.logging import get_logger
from app.schemas.health import DependencyCheck

logger = get_logger(__name__)


class OllamaClient:
    """Checks reachability of the local Ollama runtime and required models."""

    def __init__(
        self,
        base_url: str,
        required_models: list[str],
        timeout_seconds: float = 5.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        # Preserve order while deduplicating models (e.g. chat == coding model)
        self._required_models = list(dict.fromkeys(required_models))
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=timeout_seconds,
        )

    @staticmethod
    def is_model_installed(required_model: str, installed_models: set[str]) -> bool:
        """Match model tags cleanly (e.g. 'nomic-embed-text' matches ':latest')."""
        if required_model in installed_models:
            return True
        if ":" not in required_model and f"{required_model}:latest" in installed_models:
            return True
        return False

    async def close(self) -> None:
        """Close the shared httpx async client."""
        await self._client.aclose()
        logger.info("ollama_client_closed")

    async def check_health(self) -> DependencyCheck:
        """Verify Ollama API reachability and confirm required local models are pulled."""
        start = time.perf_counter()
        try:
            response = await self._client.get("/api/tags")
            response.raise_for_status()
            payload = response.json()
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)

            installed = {
                item.get("name", "")
                for item in payload.get("models", [])
                if isinstance(item, dict) and item.get("name")
            }

            missing = [
                model
                for model in self._required_models
                if not self.is_model_installed(model, installed)
            ]

            if not missing:
                available_str = ", ".join(self._required_models)
                return DependencyCheck(
                    status="ok",
                    latency_ms=elapsed_ms,
                    detail=f"models available: {available_str}",
                )

            missing_str = ", ".join(missing)
            return DependencyCheck(
                status="degraded",
                latency_ms=elapsed_ms,
                detail=f"missing models: {missing_str} (run 'ollama pull <model>')",
            )
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.error("ollama_health_check_failed", error=str(exc))
            return DependencyCheck(
                status="error",
                latency_ms=elapsed_ms,
                detail=f"unreachable at {self._base_url}: {exc}",
            )
