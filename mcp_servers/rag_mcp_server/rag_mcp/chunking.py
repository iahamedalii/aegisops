"""Header-aware Markdown and PDF chunker preserving section citations."""

import hashlib
import re
from pathlib import Path

from pypdf import PdfReader

from rag_mcp.schemas import DocumentChunkInput

HEADER_PATTERN = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
SUPPORTED_EXTENSIONS = {".md", ".markdown", ".txt", ".pdf"}


def compute_content_hash(raw_bytes: bytes) -> str:
    """Return deterministic SHA-256 hex digest for idempotent re-ingestion."""
    return hashlib.sha256(raw_bytes).hexdigest()


def infer_doc_type(filename: str, text: str) -> str:
    """Infer lightweight document category (postmortem, architecture, runbook)."""
    lowered_name = filename.lower()
    lowered_head = text[:400].lower()
    if "postmortem" in lowered_name or "postmortem" in lowered_head or "inc-" in lowered_name:
        return "postmortem"
    if "arch" in lowered_name or "design" in lowered_name or "adr" in lowered_name:
        return "architecture"
    return "runbook"


def estimate_tokens(text: str) -> int:
    """Approximate token count (~4 characters per token for English + code)."""
    return max(1, (len(text) + 3) // 4)


def _split_long_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Split text into overlapping windows preferring paragraph and line boundaries."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    total_len = len(cleaned)
    safe_overlap = min(chunk_overlap, chunk_size // 2)

    while start < total_len:
        end = min(start + chunk_size, total_len)
        if end < total_len:
            window = cleaned[start:end]
            split_pos = window.rfind("\n\n")
            if split_pos < chunk_size // 3:
                split_pos = window.rfind("\n")
            if split_pos < chunk_size // 3:
                split_pos = window.rfind(" ")
            if split_pos > chunk_size // 4:
                end = start + split_pos

        segment = cleaned[start:end].strip()
        if segment:
            chunks.append(segment)

        if end >= total_len:
            break
        start = max(end - safe_overlap, start + 1)

    return chunks


def chunk_markdown(
    text: str,
    chunk_size: int = 900,
    chunk_overlap: int = 150,
) -> list[DocumentChunkInput]:
    """Split Markdown by headings while keeping full hierarchical section breadcrumbs."""
    lines = text.replace("\r\n", "\n").split("\n")
    sections: list[tuple[str, list[str]]] = []
    header_stack: list[tuple[int, str]] = []
    current_header = "Overview"
    current_lines: list[str] = []

    def flush_section() -> None:
        body = "\n".join(current_lines).strip()
        if body:
            sections.append((current_header, [body]))

    in_code_block = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            current_lines.append(line)
            continue

        match = None if in_code_block else HEADER_PATTERN.match(line)
        if match:
            flush_section()
            current_lines = []
            level = len(match.group(1))
            title = match.group(2).strip()
            while header_stack and header_stack[-1][0] >= level:
                header_stack.pop()
            header_stack.append((level, title))
            current_header = " > ".join(h_title for _, h_title in header_stack)
        else:
            current_lines.append(line)

    flush_section()

    if not sections and text.strip():
        sections.append(("Overview", [text.strip()]))

    results: list[DocumentChunkInput] = []
    chunk_idx = 0
    for section_header, body_parts in sections:
        section_text = "\n\n".join(body_parts).strip()
        for piece in _split_long_text(section_text, chunk_size, chunk_overlap):
            results.append(
                DocumentChunkInput(
                    chunk_index=chunk_idx,
                    section_header=section_header,
                    content=piece,
                    token_estimate=estimate_tokens(piece),
                )
            )
            chunk_idx += 1

    return results


def chunk_pdf(
    pdf_path: Path,
    chunk_size: int = 900,
    chunk_overlap: int = 150,
) -> tuple[str, list[DocumentChunkInput]]:
    """Extract text page-by-page from a PDF and produce page-cited chunks."""
    reader = PdfReader(str(pdf_path))
    all_text_parts: list[str] = []
    results: list[DocumentChunkInput] = []
    chunk_idx = 0

    for page_num, page in enumerate(reader.pages, start=1):
        page_text = (page.extract_text() or "").strip()
        if not page_text:
            continue
        all_text_parts.append(page_text)
        section_header = f"Page {page_num}"
        for piece in _split_long_text(page_text, chunk_size, chunk_overlap):
            results.append(
                DocumentChunkInput(
                    chunk_index=chunk_idx,
                    section_header=section_header,
                    content=piece,
                    token_estimate=estimate_tokens(piece),
                )
            )
            chunk_idx += 1

    return "\n\n".join(all_text_parts), results


def load_and_chunk_file(
    path: Path,
    chunk_size: int = 900,
    chunk_overlap: int = 150,
) -> tuple[str, str, list[DocumentChunkInput]]:
    """Load a Markdown, text, or PDF file and return (content_hash, doc_type, chunks)."""
    raw_bytes = path.read_bytes()
    content_hash = compute_content_hash(raw_bytes)
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        full_text, chunks = chunk_pdf(path, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    elif suffix in {".md", ".markdown", ".txt"}:
        full_text = raw_bytes.decode("utf-8", errors="replace")
        chunks = chunk_markdown(full_text, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    else:
        raise ValueError(f"Unsupported document extension: {path.suffix}")

    doc_type = infer_doc_type(path.name, full_text)
    return content_hash, doc_type, chunks
