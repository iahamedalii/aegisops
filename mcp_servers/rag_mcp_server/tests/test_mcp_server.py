"""Direct MCP Python SDK v2 Client tests for tool discovery and hybrid search citations."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from mcp import Client

from rag_mcp.chunking import load_and_chunk_file
from rag_mcp.config import RagSettings
from rag_mcp.schemas import IndexedDocumentInfo, NeighborChunk, StoredChunk
from rag_mcp.server import create_rag_mcp_server
from rag_mcp.service import RagService


class FakeEmbedder:
    """Deterministic keyword-projection embedder for offline unit tests."""

    KEYWORDS = ("postgres", "clients", "redis", "slowlog", "502", "keep-alive", "oomkilled", "137")

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [await self.embed_query(t) for t in texts]

    async def embed_query(self, query: str) -> list[float]:
        lowered = query.lower()
        return [1.0 if kw in lowered else 0.05 for kw in self.KEYWORDS]

    async def close(self) -> None:
        return None


class InMemoryRagRepository:
    """In-memory RagRepository seeded directly from docs/runbooks/*.md."""

    def __init__(self, chunks: list[StoredChunk], vectors: dict[str, list[float]]) -> None:
        self._chunks = chunks
        self._vectors = vectors

    @staticmethod
    def _cosine(a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b, strict=True))
        na = sum(x * x for x in a) ** 0.5
        nb = sum(y * y for y in b) ** 0.5
        return dot / (na * nb) if na and nb else 0.0

    async def dense_search(
        self,
        query_embedding: list[float],
        limit: int = 20,
        doc_type: str | None = None,
    ) -> list[tuple[StoredChunk, float]]:
        filtered = [c for c in self._chunks if doc_type is None or c.doc_type == doc_type]
        scored = [
            (chunk, self._cosine(query_embedding, self._vectors[chunk.chunk_id]))
            for chunk in filtered
        ]
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:limit]

    async def list_chunks_for_bm25(self, doc_type: str | None = None) -> list[StoredChunk]:
        return [c for c in self._chunks if doc_type is None or c.doc_type == doc_type]

    async def get_chunk_with_neighbors(
        self,
        chunk_id: str,
        include_neighbors: bool = True,
    ) -> tuple[StoredChunk | None, list[NeighborChunk]]:
        target = next((c for c in self._chunks if c.chunk_id == chunk_id), None)
        if target is None:
            return None, []
        if not include_neighbors:
            return target, []
        neighbors = [
            NeighborChunk(
                chunk_id=c.chunk_id,
                chunk_index=c.chunk_index,
                section_header=c.section_header,
                content=c.content,
            )
            for c in self._chunks
            if c.document_id == target.document_id
            and c.chunk_index in {target.chunk_index - 1, target.chunk_index + 1}
        ]
        return target, neighbors

    async def list_documents(self) -> list[IndexedDocumentInfo]:
        counts: dict[str, tuple[str, str, int]] = {}
        for chunk in self._chunks:
            doc_id, doc_type, count = counts.get(
                chunk.filename,
                (chunk.document_id, chunk.doc_type, 0),
            )
            counts[chunk.filename] = (doc_id, doc_type, count + 1)
        now = datetime.now(UTC)
        return [
            IndexedDocumentInfo(
                document_id=doc_id,
                filename=fname,
                doc_type=doc_type,
                chunk_count=count,
                updated_at=now,
            )
            for fname, (doc_id, doc_type, count) in sorted(counts.items())
        ]

    async def health_check(self) -> tuple[bool, str]:
        return True, f"chunks={len(self._chunks)}"


async def _build_test_server():
    embedder = FakeEmbedder()
    stored_chunks: list[StoredChunk] = []
    vectors: dict[str, list[float]] = {}

    for doc_idx, path in enumerate(sorted(Path("docs/runbooks").glob("*.md"))):
        _, doc_type, raw_chunks = load_and_chunk_file(path)
        doc_id = f"doc-{doc_idx}"
        for chunk in raw_chunks:
            cid = f"{doc_id}-chunk-{chunk.chunk_index}"
            stored = StoredChunk(
                chunk_id=cid,
                document_id=doc_id,
                filename=path.name,
                doc_type=doc_type,
                chunk_index=chunk.chunk_index,
                section_header=chunk.section_header,
                content=chunk.content,
                token_estimate=chunk.token_estimate,
            )
            stored_chunks.append(stored)
            vectors[cid] = await embedder.embed_query(
                f"{path.name} {chunk.section_header} {chunk.content}"
            )

    repo = InMemoryRagRepository(stored_chunks, vectors)
    service = RagService(repository=repo, embedder=embedder, rrf_k=60, candidate_k=20)
    settings = RagSettings(_env_file=None)
    return create_rag_mcp_server(settings=settings, service=service)


@pytest.mark.asyncio
async def test_mcp_client_discovers_all_rag_tools_with_read_only_annotations() -> None:
    server = await _build_test_server()
    async with Client(server) as client:
        listed = await client.list_tools()
        tools_by_name = {t.name: t for t in listed.tools}

        assert set(tools_by_name.keys()) == {
            "search_runbooks",
            "get_document_chunk",
            "list_indexed_documents",
        }
        for tool in tools_by_name.values():
            assert tool.annotations is not None
            assert tool.annotations.read_only_hint is True
            assert tool.annotations.destructive_hint is False


@pytest.mark.asyncio
async def test_mcp_client_search_runbooks_returns_grounded_citations() -> None:
    server = await _build_test_server()
    async with Client(server) as client:
        result = await client.call_tool(
            "search_runbooks",
            {"query": "checkout-api HTTP 502 Bad Gateway keep-alive timeout", "top_k": 3},
        )
        assert result.is_error is False
        payload = result.structured_content
        assert payload is not None
        assert payload["total_hits"] == 3
        top_hit = payload["hits"][0]
        assert top_hit["filename"] == "checkout-api-502-postmortem.md"
        assert top_hit["doc_type"] == "postmortem"
        assert top_hit["citation"]["filename"] == "checkout-api-502-postmortem.md"

        chunk_result = await client.call_tool(
            "get_document_chunk",
            {"chunk_id": top_hit["chunk_id"], "include_neighbors": True},
        )
        assert chunk_result.is_error is False
        detail = chunk_result.structured_content
        assert detail is not None
        assert detail["found"] is True
        assert detail["filename"] == "checkout-api-502-postmortem.md"
        assert len(detail["neighbors"]) >= 1


@pytest.mark.asyncio
async def test_mcp_client_list_indexed_documents_and_doc_type_filter() -> None:
    server = await _build_test_server()
    async with Client(server) as client:
        docs_res = await client.call_tool("list_indexed_documents", {})
        assert docs_res.is_error is False
        docs_payload = docs_res.structured_content
        assert docs_payload is not None
        assert docs_payload["total_documents"] == 4
        assert docs_payload["total_chunks"] >= 8

        filtered = await client.call_tool(
            "search_runbooks",
            {"query": "latency timeout", "top_k": 5, "doc_type": "postmortem"},
        )
        assert filtered.is_error is False
        hits = (filtered.structured_content or {})["hits"]
        assert len(hits) >= 1
        assert all(hit["doc_type"] == "postmortem" for hit in hits)
