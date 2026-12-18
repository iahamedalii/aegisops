"""Hybrid RAG orchestration service combining pgvector dense search, BM25, and RRF."""

import asyncio

from rag_mcp.embeddings import EmbeddingProvider
from rag_mcp.hybrid import rank_bm25, reciprocal_rank_fusion
from rag_mcp.repository import RagRepository
from rag_mcp.schemas import (
    ChunkDetailResponse,
    IndexedDocumentsResponse,
    SearchRunbooksResponse,
)


class RagService:
    """High-level retrieval service exposed via MCP tools."""

    def __init__(
        self,
        repository: RagRepository,
        embedder: EmbeddingProvider,
        *,
        rrf_k: int = 60,
        candidate_k: int = 20,
    ) -> None:
        self._repository = repository
        self._embedder = embedder
        self._rrf_k = rrf_k
        self._candidate_k = candidate_k

    async def search_runbooks(
        self,
        query: str,
        top_k: int = 5,
        doc_type: str | None = None,
    ) -> SearchRunbooksResponse:
        """Execute hybrid Dense (pgvector) + Lexical (BM25) search with RRF fusion."""
        cleaned_query = query.strip()
        bounded_k = max(1, min(top_k, 20))
        normalized_type = doc_type.strip().lower() if doc_type else None
        if normalized_type == "":
            normalized_type = None

        if not cleaned_query:
            return SearchRunbooksResponse(
                query="",
                total_hits=0,
                rrf_k=self._rrf_k,
                hits=[],
            )

        query_vec, corpus_chunks = await asyncio.gather(
            self._embedder.embed_query(cleaned_query),
            self._repository.list_chunks_for_bm25(doc_type=normalized_type),
        )

        dense_results = await self._repository.dense_search(
            query_embedding=query_vec,
            limit=max(self._candidate_k, bounded_k),
            doc_type=normalized_type,
        )
        bm25_results = rank_bm25(
            cleaned_query,
            corpus_chunks,
            top_k=max(self._candidate_k, bounded_k),
        )

        hits = reciprocal_rank_fusion(
            dense_results,
            bm25_results,
            rrf_k=self._rrf_k,
            top_k=bounded_k,
        )

        return SearchRunbooksResponse(
            query=cleaned_query,
            total_hits=len(hits),
            rrf_k=self._rrf_k,
            hits=hits,
        )

    async def get_document_chunk(
        self,
        chunk_id: str,
        include_neighbors: bool = True,
    ) -> ChunkDetailResponse:
        """Retrieve a full chunk and optional adjacent sibling chunks."""
        chunk, neighbors = await self._repository.get_chunk_with_neighbors(
            chunk_id=chunk_id.strip(),
            include_neighbors=include_neighbors,
        )
        if chunk is None:
            return ChunkDetailResponse(found=False, chunk_id=chunk_id)

        return ChunkDetailResponse(
            found=True,
            chunk_id=chunk.chunk_id,
            filename=chunk.filename,
            doc_type=chunk.doc_type,
            section_header=chunk.section_header,
            chunk_index=chunk.chunk_index,
            content=chunk.content,
            neighbors=neighbors,
        )

    async def list_indexed_documents(self) -> IndexedDocumentsResponse:
        """Return inventory of all ingested engineering docs and chunk totals."""
        docs = await self._repository.list_documents()
        total_chunks = sum(doc.chunk_count for doc in docs)
        return IndexedDocumentsResponse(
            total_documents=len(docs),
            total_chunks=total_chunks,
            documents=docs,
        )

    async def health_check(self) -> tuple[bool, str]:
        """Check storage health for the /health HTTP endpoint."""
        return await self._repository.health_check()
