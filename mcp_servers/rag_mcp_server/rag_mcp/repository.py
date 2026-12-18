"""PostgreSQL + pgvector persistence and hybrid retrieval repository."""

import uuid
from datetime import UTC, datetime
from typing import Protocol

from psycopg_pool import AsyncConnectionPool

from rag_mcp.schemas import (
    DocumentChunkInput,
    IndexedDocumentInfo,
    NeighborChunk,
    StoredChunk,
)

SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS rag_documents (
    id UUID PRIMARY KEY,
    filename TEXT NOT NULL UNIQUE,
    source_path TEXT NOT NULL,
    doc_type TEXT NOT NULL DEFAULT 'runbook',
    content_hash TEXT NOT NULL,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS rag_chunks (
    id UUID PRIMARY KEY,
    document_id UUID NOT NULL REFERENCES rag_documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    section_header TEXT NOT NULL DEFAULT 'Overview',
    content TEXT NOT NULL,
    token_estimate INTEGER NOT NULL DEFAULT 0,
    embedding VECTOR(768) NOT NULL,
    content_tsv TSVECTOR GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(section_header, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(content, '')), 'B')
    ) STORED,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (document_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_document_id
    ON rag_chunks (document_id);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_content_tsv
    ON rag_chunks USING GIN (content_tsv);

CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding_hnsw
    ON rag_chunks USING hnsw (embedding vector_cosine_ops);
"""


def format_pgvector(vector: list[float], expected_dim: int = 768) -> str:
    """Serialize a float vector into PostgreSQL pgvector literal format."""
    if len(vector) != expected_dim:
        raise ValueError(f"Expected vector of dimension {expected_dim}, got {len(vector)}.")
    return "[" + ",".join(f"{val:.8f}" for val in vector) + "]"


class RagRepository(Protocol):
    """Storage protocol for hybrid RAG retrieval and document inspection."""

    async def dense_search(
        self,
        query_embedding: list[float],
        limit: int = 20,
        doc_type: str | None = None,
    ) -> list[tuple[StoredChunk, float]]: ...

    async def list_chunks_for_bm25(
        self,
        doc_type: str | None = None,
    ) -> list[StoredChunk]: ...

    async def get_chunk_with_neighbors(
        self,
        chunk_id: str,
        include_neighbors: bool = True,
    ) -> tuple[StoredChunk | None, list[NeighborChunk]]: ...

    async def list_documents(self) -> list[IndexedDocumentInfo]: ...

    async def health_check(self) -> tuple[bool, str]: ...


class PostgresRagRepository:
    """Async PostgreSQL + pgvector implementation of RagRepository."""

    def __init__(
        self,
        dsn: str,
        embed_dim: int = 768,
        min_size: int = 1,
        max_size: int = 8,
    ) -> None:
        self._embed_dim = embed_dim
        self._pool = AsyncConnectionPool(
            conninfo=dsn,
            min_size=min_size,
            max_size=max_size,
            open=False,
            kwargs={"connect_timeout": 5},
        )
        self._opened = False

    async def start(self) -> None:
        """Open connection pool and ensure RAG tables/indexes exist."""
        if not self._opened:
            await self._pool.open(wait=True)
            self._opened = True
        await self.ensure_schema()

    async def close(self) -> None:
        """Close the PostgreSQL connection pool."""
        if self._opened:
            await self._pool.close()
            self._opened = False

    async def ensure_schema(self) -> None:
        """Idempotently create rag_documents and rag_chunks tables + indexes."""
        async with self._pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(SCHEMA_SQL)
            await conn.commit()

    async def get_document_hash(self, filename: str) -> str | None:
        """Return stored SHA-256 content hash for an ingested document, if present."""
        async with self._pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT content_hash FROM rag_documents WHERE filename = %s;",
                    (filename,),
                )
                row = await cur.fetchone()
                return str(row[0]) if row else None

    async def upsert_document(
        self,
        *,
        filename: str,
        source_path: str,
        doc_type: str,
        content_hash: str,
        chunks: list[DocumentChunkInput],
        embeddings: list[list[float]],
    ) -> str:
        """Atomically replace a document and all of its embedded chunks."""
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings length mismatch")

        now = datetime.now(UTC)
        async with self._pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT id FROM rag_documents WHERE filename = %s;",
                    (filename,),
                )
                existing = await cur.fetchone()
                doc_id = existing[0] if existing else uuid.uuid4()

                if existing:
                    await cur.execute(
                        "DELETE FROM rag_chunks WHERE document_id = %s;",
                        (doc_id,),
                    )
                    await cur.execute(
                        """
                        UPDATE rag_documents
                        SET source_path = %s,
                            doc_type = %s,
                            content_hash = %s,
                            chunk_count = %s,
                            updated_at = %s
                        WHERE id = %s;
                        """,
                        (source_path, doc_type, content_hash, len(chunks), now, doc_id),
                    )
                else:
                    await cur.execute(
                        """
                        INSERT INTO rag_documents (
                            id, filename, source_path, doc_type,
                            content_hash, chunk_count, updated_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s);
                        """,
                        (doc_id, filename, source_path, doc_type, content_hash, len(chunks), now),
                    )

                for chunk, vec in zip(chunks, embeddings, strict=True):
                    chunk_id = uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        f"aegisops://{filename}#{chunk.chunk_index}",
                    )
                    vec_literal = format_pgvector(vec, expected_dim=self._embed_dim)
                    await cur.execute(
                        """
                        INSERT INTO rag_chunks
                            (id, document_id, chunk_index, section_header, content,
                             token_estimate, embedding)
                        VALUES (%s, %s, %s, %s, %s, %s, %s::vector);
                        """,
                        (
                            chunk_id,
                            doc_id,
                            chunk.chunk_index,
                            chunk.section_header,
                            chunk.content,
                            chunk.token_estimate,
                            vec_literal,
                        ),
                    )
            await conn.commit()
        return str(doc_id)

    async def dense_search(
        self,
        query_embedding: list[float],
        limit: int = 20,
        doc_type: str | None = None,
    ) -> list[tuple[StoredChunk, float]]:
        """Run pgvector cosine similarity search over indexed chunks."""
        vec_literal = format_pgvector(query_embedding, expected_dim=self._embed_dim)
        sql = """
            SELECT
                c.id::text,
                c.document_id::text,
                d.filename,
                d.doc_type,
                c.chunk_index,
                c.section_header,
                c.content,
                c.token_estimate,
                1.0 - (c.embedding <=> %s::vector) AS cosine_similarity
            FROM rag_chunks c
            JOIN rag_documents d ON d.id = c.document_id
            WHERE (%s::text IS NULL OR d.doc_type = %s::text)
            ORDER BY c.embedding <=> %s::vector ASC
            LIMIT %s;
        """
        async with self._pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, (vec_literal, doc_type, doc_type, vec_literal, limit))
                rows = await cur.fetchall()

        results: list[tuple[StoredChunk, float]] = []
        for row in rows:
            chunk = StoredChunk(
                chunk_id=row[0],
                document_id=row[1],
                filename=row[2],
                doc_type=row[3],
                chunk_index=int(row[4]),
                section_header=row[5],
                content=row[6],
                token_estimate=int(row[7]),
            )
            results.append((chunk, float(row[8])))
        return results

    async def list_chunks_for_bm25(
        self,
        doc_type: str | None = None,
    ) -> list[StoredChunk]:
        """Fetch chunks for exact BM25Okapi lexical scoring."""
        sql = """
            SELECT
                c.id::text,
                c.document_id::text,
                d.filename,
                d.doc_type,
                c.chunk_index,
                c.section_header,
                c.content,
                c.token_estimate
            FROM rag_chunks c
            JOIN rag_documents d ON d.id = c.document_id
            WHERE (%s::text IS NULL OR d.doc_type = %s::text)
            ORDER BY d.filename ASC, c.chunk_index ASC;
        """
        async with self._pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, (doc_type, doc_type))
                rows = await cur.fetchall()

        return [
            StoredChunk(
                chunk_id=row[0],
                document_id=row[1],
                filename=row[2],
                doc_type=row[3],
                chunk_index=int(row[4]),
                section_header=row[5],
                content=row[6],
                token_estimate=int(row[7]),
            )
            for row in rows
        ]

    async def get_chunk_with_neighbors(
        self,
        chunk_id: str,
        include_neighbors: bool = True,
    ) -> tuple[StoredChunk | None, list[NeighborChunk]]:
        """Fetch a chunk by UUID along with optional previous and next chunks."""
        try:
            parsed_uuid = uuid.UUID(chunk_id)
        except ValueError:
            return None, []

        async with self._pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT
                        c.id::text,
                        c.document_id::text,
                        d.filename,
                        d.doc_type,
                        c.chunk_index,
                        c.section_header,
                        c.content,
                        c.token_estimate
                    FROM rag_chunks c
                    JOIN rag_documents d ON d.id = c.document_id
                    WHERE c.id = %s;
                    """,
                    (parsed_uuid,),
                )
                row = await cur.fetchone()
                if not row:
                    return None, []

                target = StoredChunk(
                    chunk_id=row[0],
                    document_id=row[1],
                    filename=row[2],
                    doc_type=row[3],
                    chunk_index=int(row[4]),
                    section_header=row[5],
                    content=row[6],
                    token_estimate=int(row[7]),
                )

                neighbors: list[NeighborChunk] = []
                if include_neighbors:
                    await cur.execute(
                        """
                        SELECT id::text, chunk_index, section_header, content
                        FROM rag_chunks
                        WHERE document_id = %s
                          AND chunk_index IN (%s, %s)
                        ORDER BY chunk_index ASC;
                        """,
                        (
                            uuid.UUID(target.document_id),
                            target.chunk_index - 1,
                            target.chunk_index + 1,
                        ),
                    )
                    for n_row in await cur.fetchall():
                        neighbors.append(
                            NeighborChunk(
                                chunk_id=n_row[0],
                                chunk_index=int(n_row[1]),
                                section_header=n_row[2],
                                content=n_row[3],
                            )
                        )
        return target, neighbors

    async def list_documents(self) -> list[IndexedDocumentInfo]:
        """List all indexed documents ordered alphabetically."""
        async with self._pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT id::text, filename, doc_type, chunk_count, updated_at
                    FROM rag_documents
                    ORDER BY filename ASC;
                    """
                )
                rows = await cur.fetchall()

        return [
            IndexedDocumentInfo(
                document_id=row[0],
                filename=row[1],
                doc_type=row[2],
                chunk_count=int(row[3]),
                updated_at=row[4],
            )
            for row in rows
        ]

    async def health_check(self) -> tuple[bool, str]:
        """Verify DB connectivity and return indexed document/chunk counts."""
        try:
            async with self._pool.connection(timeout=3.0) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT
                            (SELECT count(*) FROM rag_documents),
                            (SELECT count(*) FROM rag_chunks);
                        """
                    )
                    row = await cur.fetchone()
            doc_count = int(row[0]) if row else 0
            chunk_count = int(row[1]) if row else 0
            return True, f"documents={doc_count}, chunks={chunk_count}"
        except Exception as exc:
            return False, f"database error: {exc}"
