"""Pydantic v2 contracts for RAG chunks, hybrid search results, and MCP tool responses."""

from datetime import datetime

from pydantic import BaseModel, Field


class DocumentChunkInput(BaseModel):
    """Chunk produced by the Markdown/PDF loader prior to embedding and storage."""

    chunk_index: int = Field(ge=0)
    section_header: str
    content: str
    token_estimate: int = Field(ge=0)


class StoredChunk(BaseModel):
    """Hydrated chunk record stored in PostgreSQL."""

    chunk_id: str
    document_id: str
    filename: str
    doc_type: str
    chunk_index: int
    section_header: str
    content: str
    token_estimate: int


class Citation(BaseModel):
    """Structured citation returned to agents and the frontend citation viewer."""

    chunk_id: str
    filename: str
    doc_type: str
    section_header: str
    chunk_index: int


class SearchHit(BaseModel):
    """Single hybrid-retrieval result ranked by Reciprocal Rank Fusion (RRF)."""

    chunk_id: str
    filename: str
    doc_type: str
    section_header: str
    chunk_index: int
    rrf_score: float = Field(ge=0.0)
    dense_score: float | None = None
    bm25_score: float | None = None
    dense_rank: int | None = None
    bm25_rank: int | None = None
    snippet: str
    content: str
    citation: Citation


class SearchRunbooksResponse(BaseModel):
    """Structured payload returned by the search_runbooks MCP tool."""

    query: str
    total_hits: int = Field(ge=0)
    rrf_k: int
    hits: list[SearchHit]


class NeighborChunk(BaseModel):
    """Adjacent chunk included for surrounding context."""

    chunk_id: str
    chunk_index: int
    section_header: str
    content: str


class ChunkDetailResponse(BaseModel):
    """Structured payload returned by the get_document_chunk MCP tool."""

    found: bool
    chunk_id: str
    filename: str | None = None
    doc_type: str | None = None
    section_header: str | None = None
    chunk_index: int | None = None
    content: str | None = None
    neighbors: list[NeighborChunk] = Field(default_factory=list)


class IndexedDocumentInfo(BaseModel):
    """Summary metadata for a single ingested engineering document."""

    document_id: str
    filename: str
    doc_type: str
    chunk_count: int = Field(ge=0)
    updated_at: datetime


class IndexedDocumentsResponse(BaseModel):
    """Structured payload returned by the list_indexed_documents MCP tool."""

    total_documents: int = Field(ge=0)
    total_chunks: int = Field(ge=0)
    documents: list[IndexedDocumentInfo]


class IngestDocumentResult(BaseModel):
    """Ingestion status for an individual file."""

    filename: str
    doc_type: str
    status: str
    chunk_count: int = Field(ge=0)


class IngestSummary(BaseModel):
    """Aggregate result of an ingestion run."""

    docs_dir: str
    total_files: int = Field(ge=0)
    ingested_files: int = Field(ge=0)
    skipped_files: int = Field(ge=0)
    total_chunks_written: int = Field(ge=0)
    results: list[IngestDocumentResult]
