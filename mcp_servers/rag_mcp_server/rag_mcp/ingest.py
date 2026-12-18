"""Idempotent ingestion pipeline: Markdown/PDF -> chunks -> Ollama embeddings -> Postgres."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from rag_mcp.chunking import SUPPORTED_EXTENSIONS, load_and_chunk_file
from rag_mcp.config import RagSettings, get_rag_settings
from rag_mcp.embeddings import OllamaEmbedder
from rag_mcp.repository import PostgresRagRepository
from rag_mcp.schemas import IngestDocumentResult, IngestSummary


def discover_documents(docs_dir: Path) -> list[Path]:
    """Return sorted supported document files inside docs_dir."""
    if not docs_dir.exists():
        raise FileNotFoundError(f"Documents directory does not exist: {docs_dir}")
    files = [
        p
        for p in sorted(docs_dir.rglob("*"))
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS and not p.name.startswith(".")
    ]
    return files


async def ingest_directory(
    docs_dir: Path,
    *,
    settings: RagSettings | None = None,
    force: bool = False,
) -> IngestSummary:
    """Ingest all Markdown/PDF files in docs_dir into PostgreSQL + pgvector."""
    cfg = settings or get_rag_settings()
    repo = PostgresRagRepository(
        dsn=cfg.database_url,
        embed_dim=cfg.rag_embed_dim,
        min_size=1,
        max_size=4,
    )
    embedder = OllamaEmbedder(
        base_url=cfg.ollama_base_url,
        model=cfg.ollama_embed_model,
        expected_dim=cfg.rag_embed_dim,
        timeout_seconds=cfg.ollama_embed_timeout_seconds,
        batch_size=cfg.rag_embed_batch_size,
    )

    await repo.start()
    try:
        doc_paths = discover_documents(docs_dir)
        results: list[IngestDocumentResult] = []
        ingested_files = 0
        skipped_files = 0
        total_chunks_written = 0

        for path in doc_paths:
            rel_name = path.relative_to(docs_dir).as_posix()
            content_hash, doc_type, chunks = load_and_chunk_file(
                path,
                chunk_size=cfg.rag_chunk_size,
                chunk_overlap=cfg.rag_chunk_overlap,
            )

            existing_hash = await repo.get_document_hash(rel_name)
            if not force and existing_hash == content_hash:
                skipped_files += 1
                results.append(
                    IngestDocumentResult(
                        filename=rel_name,
                        doc_type=doc_type,
                        status="skipped_unchanged",
                        chunk_count=len(chunks),
                    )
                )
                continue

            if not chunks:
                skipped_files += 1
                results.append(
                    IngestDocumentResult(
                        filename=rel_name,
                        doc_type=doc_type,
                        status="skipped_empty",
                        chunk_count=0,
                    )
                )
                continue

            texts_to_embed = [
                f"{rel_name} | {chunk.section_header}\n\n{chunk.content}"
                for chunk in chunks
            ]
            embeddings = await embedder.embed_texts(texts_to_embed)

            await repo.upsert_document(
                filename=rel_name,
                source_path=str(path),
                doc_type=doc_type,
                content_hash=content_hash,
                chunks=chunks,
                embeddings=embeddings,
            )

            ingested_files += 1
            total_chunks_written += len(chunks)
            results.append(
                IngestDocumentResult(
                    filename=rel_name,
                    doc_type=doc_type,
                    status="ingested",
                    chunk_count=len(chunks),
                )
            )

        return IngestSummary(
            docs_dir=str(docs_dir),
            total_files=len(doc_paths),
            ingested_files=ingested_files,
            skipped_files=skipped_files,
            total_chunks_written=total_chunks_written,
            results=results,
        )
    finally:
        await embedder.close()
        await repo.close()


def main() -> None:
    """CLI entry point: python -m rag_mcp.ingest [--docs-dir ...] [--force]."""
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    cfg = get_rag_settings()
    parser = argparse.ArgumentParser(description="Ingest engineering runbooks into AegisOps RAG.")
    parser.add_argument(
        "--docs-dir",
        type=Path,
        default=Path(cfg.rag_docs_dir),
        help="Directory containing Markdown or PDF runbooks.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-embed and overwrite documents even if SHA-256 content hash matches.",
    )
    args = parser.parse_args()

    summary = asyncio.run(ingest_directory(args.docs_dir, settings=cfg, force=args.force))
    print(json.dumps(summary.model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    main()
