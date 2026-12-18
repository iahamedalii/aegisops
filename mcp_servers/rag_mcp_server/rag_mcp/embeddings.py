"""Async Ollama embeddings client using /api/embed (zero external API keys)."""

from typing import Protocol

import httpx


class EmbeddingProvider(Protocol):
    """Minimal async embedding interface for easy unit testing and provider swapping."""

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Return dense float vectors for a batch of texts."""
        ...

    async def embed_query(self, query: str) -> list[float]:
        """Return a single dense float vector for a search query."""
        ...

    async def close(self) -> None:
        """Release underlying network resources."""
        ...


class OllamaEmbedder:
    """Calls local Ollama /api/embed for nomic-embed-text embeddings."""

    def __init__(
        self,
        base_url: str,
        model: str = "nomic-embed-text",
        expected_dim: int = 768,
        timeout_seconds: float = 30.0,
        batch_size: int = 16,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._expected_dim = expected_dim
        self._batch_size = batch_size
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=timeout_seconds,
        )

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed texts in bounded batches to keep container memory usage low."""
        if not texts:
            return []

        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            response = await self._client.post(
                "/api/embed",
                json={"model": self._model, "input": batch},
            )
            response.raise_for_status()
            payload = response.json()
            batch_embeddings = payload.get("embeddings")
            if not isinstance(batch_embeddings, list) or len(batch_embeddings) != len(batch):
                raise ValueError(
                    f"Unexpected Ollama /api/embed response length for model '{self._model}'."
                )

            for vec in batch_embeddings:
                if len(vec) != self._expected_dim:
                    raise ValueError(
                        f"Embedding dimension mismatch: expected {self._expected_dim}, "
                        f"got {len(vec)} from model '{self._model}'."
                    )
                vectors.append([float(v) for v in vec])

        return vectors

    async def embed_query(self, query: str) -> list[float]:
        """Embed a single search query."""
        vectors = await self.embed_texts([query])
        return vectors[0]

    async def close(self) -> None:
        """Close the shared httpx client."""
        await self._client.aclose()
