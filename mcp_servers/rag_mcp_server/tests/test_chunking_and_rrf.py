"""Unit tests for Markdown chunking, technical tokenization, BM25, and RRF fusion."""

from pathlib import Path

from rag_mcp.chunking import (
    chunk_markdown,
    compute_content_hash,
    infer_doc_type,
    load_and_chunk_file,
)
from rag_mcp.hybrid import rank_bm25, reciprocal_rank_fusion, tokenize_technical
from rag_mcp.schemas import StoredChunk


def _make_chunk(
    chunk_id: str,
    filename: str,
    header: str,
    content: str,
    idx: int = 0,
    doc_type: str = "runbook",
) -> StoredChunk:
    return StoredChunk(
        chunk_id=chunk_id,
        document_id="doc-1",
        filename=filename,
        doc_type=doc_type,
        chunk_index=idx,
        section_header=header,
        content=content,
        token_estimate=max(1, len(content) // 4),
    )


def test_markdown_chunking_preserves_hierarchical_section_headers() -> None:
    md = (
        "# Runbook: Postgres\n\n"
        "Intro overview text.\n\n"
        "## Symptoms\n\n"
        "FATAL: sorry, too many clients already.\n\n"
        "### Code Fence Guard\n\n"
        "```sql\n"
        "# Not a markdown header inside SQL\n"
        "SELECT * FROM pg_stat_activity;\n"
        "```\n"
    )
    chunks = chunk_markdown(md, chunk_size=500, chunk_overlap=50)
    headers = [c.section_header for c in chunks]
    assert "Runbook: Postgres" in headers
    assert "Runbook: Postgres > Symptoms" in headers
    assert "Runbook: Postgres > Symptoms > Code Fence Guard" in headers
    assert all("Not a markdown header" not in h for h in headers)


def test_tokenize_technical_preserves_ops_identifiers() -> None:
    tokens = tokenize_technical("HTTP 502 on checkout-api with pg_stat_activity OOMKilled")
    assert "502" in tokens
    assert "checkout-api" in tokens
    assert "checkout" in tokens
    assert "pg_stat_activity" in tokens
    assert "oomkilled" in tokens


def test_bm25_and_rrf_boost_consensus_hits() -> None:
    c_pg = _make_chunk(
        "c-pg",
        "postgres-connection-exhaustion.md",
        "Symptoms",
        "FATAL: sorry, too many clients already in pg_stat_activity.",
    )
    c_redis = _make_chunk(
        "c-redis",
        "redis-latency-spike-runbook.md",
        "Diagnostics",
        "Run redis-cli SLOWLOG GET 15 to catch KEYS * stalls.",
    )
    c_502 = _make_chunk(
        "c-502",
        "checkout-api-502-postmortem.md",
        "Root Cause",
        "ALB 60s timeout vs Uvicorn 5s keep-alive caused HTTP 502 Bad Gateway.",
        doc_type="postmortem",
    )

    bm25_hits = rank_bm25("too many clients pg_stat_activity", [c_pg, c_redis, c_502], top_k=3)
    assert bm25_hits[0][0].chunk_id == "c-pg"

    # Dense puts c_redis #1 and c_pg #2; BM25 puts c_pg #1 -> consensus RRF ranks c_pg #1.
    dense_hits = [(c_redis, 0.72), (c_pg, 0.70), (c_502, 0.40)]
    fused = reciprocal_rank_fusion(dense_hits, bm25_hits, rrf_k=60, top_k=3)
    assert fused[0].chunk_id == "c-pg"
    assert fused[0].dense_rank == 2
    assert fused[0].bm25_rank == 1
    assert fused[0].citation.filename == "postgres-connection-exhaustion.md"


def test_load_and_chunk_sample_runbooks_from_repo() -> None:
    runbooks_dir = Path("docs/runbooks")
    md_files = sorted(runbooks_dir.glob("*.md"))
    assert len(md_files) >= 4
    for path in md_files:
        digest, doc_type, chunks = load_and_chunk_file(path)
        assert len(digest) == 64
        assert digest == compute_content_hash(path.read_bytes())
        assert doc_type in {"runbook", "postmortem", "architecture"}
        assert len(chunks) >= 2
    assert infer_doc_type("checkout-api-502-postmortem.md", "Incident") == "postmortem"
