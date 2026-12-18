"""MCP Python SDK v2 Server exposing AegisOps Hybrid RAG over Streamable HTTP."""

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse

from rag_mcp.config import RagSettings, get_rag_settings
from rag_mcp.embeddings import OllamaEmbedder
from rag_mcp.repository import PostgresRagRepository
from rag_mcp.schemas import (
    ChunkDetailResponse,
    IndexedDocumentsResponse,
    SearchRunbooksResponse,
)
from rag_mcp.service import RagService

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@dataclass
class RagAppContext:
    """Typed lifespan context shared across MCP tool invocations."""

    service: RagService
    settings: RagSettings


READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


def create_rag_mcp_server(
    *,
    settings: RagSettings | None = None,
    service: RagService | None = None,
) -> MCPServer:
    """Build an MCP Python SDK v2 server with Hybrid RAG tools and /health route."""
    cfg = settings or get_rag_settings()
    health_service_holder: dict[str, RagService | None] = {"service": service}

    @asynccontextmanager
    async def rag_lifespan(_server: MCPServer) -> AsyncIterator[RagAppContext]:
        if service is not None:
            health_service_holder["service"] = service
            yield RagAppContext(service=service, settings=cfg)
            return

        repo = PostgresRagRepository(
            dsn=cfg.database_url,
            embed_dim=cfg.rag_embed_dim,
            min_size=cfg.postgres_pool_min_size,
            max_size=cfg.postgres_pool_max_size,
        )
        embedder = OllamaEmbedder(
            base_url=cfg.ollama_base_url,
            model=cfg.ollama_embed_model,
            expected_dim=cfg.rag_embed_dim,
            timeout_seconds=cfg.ollama_embed_timeout_seconds,
            batch_size=cfg.rag_embed_batch_size,
        )
        await repo.start()
        live_service = RagService(
            repository=repo,
            embedder=embedder,
            rrf_k=cfg.rag_rrf_k,
            candidate_k=cfg.rag_candidate_k,
        )
        health_service_holder["service"] = live_service
        try:
            yield RagAppContext(service=live_service, settings=cfg)
        finally:
            health_service_holder["service"] = None
            await embedder.close()
            await repo.close()

    mcp = MCPServer(
        name=cfg.service_name,
        instructions=(
            "Internal engineering knowledge base exposing hybrid BM25 + pgvector "
            "search over runbooks, architecture docs, and incident postmortems."
        ),
        lifespan=rag_lifespan,
    )

    @mcp.custom_route("/health", methods=["GET"])
    async def health_check(_request: Request) -> JSONResponse:
        active_service = health_service_holder.get("service")
        if active_service is None:
            return JSONResponse(
                {
                    "status": "starting",
                    "service": cfg.service_name,
                    "version": cfg.service_version,
                    "timestamp": datetime.now(UTC).isoformat(),
                },
                status_code=503,
            )
        ok, detail = await active_service.health_check()
        return JSONResponse(
            {
                "status": "ok" if ok else "error",
                "service": cfg.service_name,
                "version": cfg.service_version,
                "detail": detail,
                "timestamp": datetime.now(UTC).isoformat(),
            },
            status_code=200 if ok else 503,
        )

    @mcp.tool(
        title="Search Engineering Runbooks & Postmortems",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def search_runbooks(
        query: str,
        top_k: int = 5,
        doc_type: str | None = None,
        ctx: Context[RagAppContext] | None = None,
    ) -> SearchRunbooksResponse:
        """Run hybrid BM25 + dense vector search with RRF over internal engineering docs.

        Args:
            query: Natural-language question, error message, or incident symptom.
            top_k: Maximum number of grounded chunks to return (1-20, default 5).
            doc_type: Optional filter: 'runbook', 'postmortem', or 'architecture'.
        """
        assert ctx is not None
        active_service = ctx.request_context.lifespan_context.service
        return await active_service.search_runbooks(
            query=query,
            top_k=top_k,
            doc_type=doc_type,
        )

    @mcp.tool(
        title="Get Document Chunk & Neighbor Context",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_document_chunk(
        chunk_id: str,
        include_neighbors: bool = True,
        ctx: Context[RagAppContext] | None = None,
    ) -> ChunkDetailResponse:
        """Fetch full text of a cited chunk plus optional previous/next sibling chunks.

        Args:
            chunk_id: UUID of the chunk returned by search_runbooks.
            include_neighbors: Include immediately adjacent chunks from the same document.
        """
        assert ctx is not None
        active_service = ctx.request_context.lifespan_context.service
        return await active_service.get_document_chunk(
            chunk_id=chunk_id,
            include_neighbors=include_neighbors,
        )

    @mcp.tool(
        title="List Indexed Internal Documents",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_indexed_documents(
        ctx: Context[RagAppContext] | None = None,
    ) -> IndexedDocumentsResponse:
        """List all ingested runbooks, postmortems, and architecture docs with chunk counts."""
        assert ctx is not None
        active_service = ctx.request_context.lifespan_context.service
        return await active_service.list_indexed_documents()

    return mcp


def create_asgi_app(settings: RagSettings | None = None):
    """Build the Starlette ASGI app serving Streamable HTTP at /mcp and GET /health."""
    cfg = settings or get_rag_settings()
    server = create_rag_mcp_server(settings=cfg)
    security = TransportSecuritySettings(
        allowed_hosts=cfg.allowed_host_list,
        allowed_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    )
    return server.streamable_http_app(transport_security=security)


app = create_asgi_app()
