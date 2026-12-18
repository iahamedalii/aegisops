"""BM25 lexical scoring and Reciprocal Rank Fusion (RRF) hybrid combiner."""

import re

from rank_bm25 import BM25Okapi

from rag_mcp.schemas import Citation, SearchHit, StoredChunk

# Preserve technical ops tokens: HTTP codes, snake_case, hyphenated flags, versions.
TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*")


def tokenize_technical(text: str) -> list[str]:
    """Tokenize engineering text while keeping compound identifiers searchable."""
    lowered = text.lower()
    raw_tokens = TOKEN_PATTERN.findall(lowered)
    expanded: list[str] = []
    for token in raw_tokens:
        expanded.append(token)
        # Also index sub-parts of snake_case / hyphenated tokens (e.g. max_connections -> max)
        if any(sep in token for sep in ("_", "-", ".")):
            for part in re.split(r"[._-]+", token):
                if len(part) >= 2:
                    expanded.append(part)
    return expanded


def rank_bm25(
    query: str,
    chunks: list[StoredChunk],
    top_k: int = 20,
) -> list[tuple[StoredChunk, float]]:
    """Score chunks lexically with BM25Okapi over filename + section header + content."""
    if not chunks:
        return []

    query_tokens = tokenize_technical(query)
    if not query_tokens:
        return []

    corpus_tokens = [
        tokenize_technical(f"{chunk.filename} {chunk.section_header} {chunk.content}")
        for chunk in chunks
    ]
    bm25 = BM25Okapi(corpus_tokens)
    scores = bm25.get_scores(query_tokens)

    scored = [
        (chunk, float(score))
        for chunk, score in zip(chunks, scores, strict=True)
        if float(score) > 0.0
    ]
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[:top_k]


def make_snippet(content: str, max_chars: int = 260) -> str:
    """Create a clean single-line excerpt for concise citation display."""
    compact = " ".join(content.split())
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 3].rstrip() + "..."


def reciprocal_rank_fusion(
    dense_results: list[tuple[StoredChunk, float]],
    bm25_results: list[tuple[StoredChunk, float]],
    *,
    rrf_k: int = 60,
    top_k: int = 5,
    dense_weight: float = 1.0,
    bm25_weight: float = 1.0,
) -> list[SearchHit]:
    """Combine dense vector and BM25 rankings using Reciprocal Rank Fusion (RRF)."""
    chunks_by_id: dict[str, StoredChunk] = {}
    rrf_scores: dict[str, float] = {}
    dense_meta: dict[str, tuple[int, float]] = {}
    bm25_meta: dict[str, tuple[int, float]] = {}

    for rank, (chunk, score) in enumerate(dense_results, start=1):
        chunks_by_id[chunk.chunk_id] = chunk
        dense_meta[chunk.chunk_id] = (rank, float(score))
        rrf_scores[chunk.chunk_id] = rrf_scores.get(chunk.chunk_id, 0.0) + (
            dense_weight / (rrf_k + rank)
        )

    for rank, (chunk, score) in enumerate(bm25_results, start=1):
        chunks_by_id[chunk.chunk_id] = chunk
        bm25_meta[chunk.chunk_id] = (rank, float(score))
        rrf_scores[chunk.chunk_id] = rrf_scores.get(chunk.chunk_id, 0.0) + (
            bm25_weight / (rrf_k + rank)
        )

    ordered_ids = sorted(
        rrf_scores.keys(),
        key=lambda cid: (
            rrf_scores[cid],
            dense_meta.get(cid, (9999, -1.0))[1],
            bm25_meta.get(cid, (9999, -1.0))[1],
        ),
        reverse=True,
    )[:top_k]

    hits: list[SearchHit] = []
    for cid in ordered_ids:
        chunk = chunks_by_id[cid]
        d_rank, d_score = dense_meta.get(cid, (None, None))
        b_rank, b_score = bm25_meta.get(cid, (None, None))
        hits.append(
            SearchHit(
                chunk_id=chunk.chunk_id,
                filename=chunk.filename,
                doc_type=chunk.doc_type,
                section_header=chunk.section_header,
                chunk_index=chunk.chunk_index,
                rrf_score=round(rrf_scores[cid], 6),
                dense_score=round(d_score, 4) if d_score is not None else None,
                bm25_score=round(b_score, 4) if b_score is not None else None,
                dense_rank=d_rank,
                bm25_rank=b_rank,
                snippet=make_snippet(chunk.content),
                content=chunk.content,
                citation=Citation(
                    chunk_id=chunk.chunk_id,
                    filename=chunk.filename,
                    doc_type=chunk.doc_type,
                    section_header=chunk.section_header,
                    chunk_index=chunk.chunk_index,
                ),
            )
        )

    return hits
