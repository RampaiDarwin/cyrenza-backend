"""
Document ingestion — chunk, embed, store in vector DB.
Supports standard flat chunking and hierarchical parent-child chunking
with contextual headers for improved retrieval.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

import structlog

from cyrenza.config import get_settings
from cyrenza.rag.embeddings import async_embed_batch
from cyrenza.rag.vector_store import get_vector_store

logger = structlog.get_logger(__name__)

# Chunking config
CHUNK_SIZE_TOKENS = 512
CHUNK_OVERLAP_TOKENS = 50
APPROX_CHARS_PER_TOKEN = 4


async def ingest_document(
    content: str,
    source_id: str,
    source_name: str,
    tenant_id: str,
    domain: str = "",
    use_hierarchical: bool | None = None,
    db: Any = None,
    *,
    provenance_source: str | None = None,
    firm_knowledge_class: str | None = None,
) -> int:
    """
    Chunk a document, embed chunks, store in vector DB.
    Returns number of chunks stored.

    When use_hierarchical=True (default from config):
    - Creates parent chunks (2048 tokens) and child chunks (256 tokens)
    - Prepends contextual headers to child chunks before embedding
    - Stores both parents and children; search matches children, expands to parents

    Phase H (2026-05-16):
        provenance_source — HOW the chunk reached the corpus (one of
            ``cyrenza.knowledge.policies.PROVENANCE_SOURCES``). Defaults
            to ``"user_upload"`` when not specified — the safest
            assumption for a caller that hasn't been updated to thread
            the kwarg yet (the vault upload path is the most common
            ingestion source).
        firm_knowledge_class — WHAT KIND of content (one of
            ``cyrenza.knowledge.policies.FIRM_KNOWLEDGE_CLASSES``).
            Defaults to ``"unclassified"`` so the auto-classifier
            (H.2) can pick it up on next pass and the firm-work
            denial check is conservative until classification runs.
    """
    settings = get_settings()
    if use_hierarchical is None:
        use_hierarchical = settings.rag_hierarchical_chunking

    # 1. Chunk the content
    if use_hierarchical:
        chunks = chunk_hierarchical(
            text=content,
            source_id=source_id,
            source_name=source_name,
            domain=domain,
            parent_size=settings.rag_parent_chunk_size,
            child_size=settings.rag_child_chunk_size,
            use_contextual_headers=settings.rag_contextual_headers,
        )
    else:
        chunks = chunk_text(
            text=content,
            source_id=source_id,
            source_name=source_name,
            domain=domain,
        )

    if not chunks:
        return 0

    # Phase H (2026-05-16) — stamp every chunk with the two-column
    # classification before embed + store. We use sensible defaults
    # for callers that haven't been updated to thread the kwargs:
    #   * user_upload — the default ingestion path is "user dragged
    #     a file into the vault". Connectors override to
    #     connector_sync; Cyrenza-artifact auto-ingest overrides to
    #     cyrenza_artifact via the knowledge/ingest.py path.
    #   * unclassified — the auto-classifier (H.2) replaces this on
    #     next pass; the firm-work denial check treats unclassified
    #     as not-firm-work so the safety property holds even when
    #     the classifier has not yet run.
    from cyrenza.knowledge.policies import (
        FIRM_KNOWLEDGE_CLASSES,
        PROVENANCE_SOURCES,
        FirmKnowledgeClass,
        ProvenanceSource,
    )
    _resolved_prov = (
        provenance_source if provenance_source in PROVENANCE_SOURCES
        else ProvenanceSource.USER_UPLOAD.value
    )
    _resolved_class = (
        firm_knowledge_class if firm_knowledge_class in FIRM_KNOWLEDGE_CLASSES
        else FirmKnowledgeClass.UNCLASSIFIED.value
    )
    for chunk in chunks:
        # Don't clobber a value the caller already set on the chunk
        # itself (the knowledge/ingest.py path sets firm_knowledge_*
        # directly so cyrenza_artifact chunks come in pre-tagged).
        chunk.setdefault("provenance_source", _resolved_prov)
        chunk.setdefault("firm_knowledge_class", _resolved_class)

    # 2. Embed all chunks
    # For children with contextual headers, embed the header+content (not stored in content field)
    embed_texts = []
    for c in chunks:
        header = c.get("context_header", "")
        content_text = c["content"]
        if header and c.get("chunk_type") == "child":
            embed_texts.append(f"{header}\n{content_text}")
        else:
            embed_texts.append(content_text)

    # Phase 7 H9: per-tenant embedding budget. Rough token estimate
    # assuming ~4 chars per token on average English text. Budget
    # check is optional (only when caller passed a db) so legacy
    # callers keep working unchanged; production callers pass ``db``
    # so spend is tracked.
    est_tokens = sum(len(t) for t in embed_texts) // 4
    if db is not None and est_tokens > 0:
        try:
            from cyrenza.rag.budget import check_and_reserve
            await check_and_reserve(tenant_id, est_tokens, db)
        # rationale: RAG ingestion best-effort; failures logged + retried via PendingIngestionRow
        except Exception as budget_err:
            # Re-raise enforcement errors so the caller (bulk reindex,
            # etc.) gets a 429. Non-budget errors (DB down) fall
            # through to the embed call — we'd rather pay for the
            # embed and skip accounting than block the user.
            from cyrenza.rag.budget import EmbeddingBudgetExceeded
            if isinstance(budget_err, EmbeddingBudgetExceeded):
                raise

    try:
        vectors = await async_embed_batch(embed_texts)
    # rationale: RAG ingestion best-effort; failures logged + retried via PendingIngestionRow
    except Exception:
        # Refund the reservation — the tenant didn't actually consume
        # these tokens since the embedding call failed.
        if db is not None and est_tokens > 0:
            try:
                from cyrenza.rag.budget import refund
                await refund(tenant_id, est_tokens, db)
            # rationale: RAG ingestion best-effort; failures logged + retried via PendingIngestionRow
            except Exception:
                pass
        raise

    # 3. Store in vector DB
    store = await get_vector_store()

    # Delete existing chunks for this source (re-ingestion)
    await store.delete_by_source(source_id, tenant_id)

    # Store new chunks
    stored = await store.store(chunks, vectors, tenant_id)
    logger.info(
        "document_ingested",
        source_name=source_name,
        tenant_id=tenant_id,
        chunks=stored,
        hierarchical=use_hierarchical,
    )

    return stored


# =============================================================================
# Contextual Headers — extract document structure for chunk enrichment
# =============================================================================

def _extract_document_context(content: str, source_name: str) -> dict[str, Any]:
    """
    Extract document-level context: title, heading hierarchy.
    Returns a dict with 'title' and a function to get section_path for any position.
    """
    lines = content.split("\n")

    # Extract title: first markdown heading, or first non-empty line (capped at 100 chars)
    title = source_name
    for line in lines[:20]:
        stripped = line.strip()
        if stripped.startswith("#"):
            title = stripped.lstrip("#").strip()[:100]
            break
        elif stripped and title == source_name:
            title = stripped[:100]

    # Build heading index: list of (char_offset, heading_text, level)
    headings: list[tuple[int, str, int]] = []
    offset = 0
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            heading_text = stripped.lstrip("#").strip()
            headings.append((offset, heading_text, level))
        offset += len(line) + 1  # +1 for newline

    return {"title": title, "headings": headings}


def _get_section_path(headings: list[tuple[int, str, int]], char_offset: int) -> str:
    """Get the heading hierarchy (section path) for a given position in the document."""
    active: dict[int, str] = {}
    for h_offset, h_text, h_level in headings:
        if h_offset > char_offset:
            break
        active[h_level] = h_text
        # Clear deeper headings when a higher-level heading is encountered
        for lvl in list(active.keys()):
            if lvl > h_level:
                del active[lvl]

    if not active:
        return ""
    return " > ".join(active[k] for k in sorted(active.keys()))


def _build_context_header(title: str, section_path: str) -> str:
    """Build a contextual header string to prepend to chunks before embedding."""
    parts = [f"Document: {title}"]
    if section_path:
        parts.append(f"Section: {section_path}")
    return " | ".join(parts)


# =============================================================================
# Hierarchical Chunking — parent/child strategy
# =============================================================================

def chunk_hierarchical(
    text: str,
    source_id: str,
    source_name: str,
    domain: str = "",
    parent_size: int = 2048,
    child_size: int = 256,
    child_overlap: int = 32,
    use_contextual_headers: bool = True,
) -> list[dict[str, Any]]:
    """
    Hierarchical chunking: create parent chunks (large, for context) and
    child chunks (small, for precise matching).

    Each child links to its parent via parent_chunk_id.
    Contextual headers (document title + section path) are stored separately
    and prepended before embedding (not in the stored content).
    """
    if not text.strip():
        return []

    # Extract document structure
    doc_ctx = _extract_document_context(text, source_name)
    title = doc_ctx["title"]
    headings = doc_ctx["headings"]

    parent_char_size = parent_size * APPROX_CHARS_PER_TOKEN
    child_char_size = child_size * APPROX_CHARS_PER_TOKEN
    child_overlap_chars = child_overlap * APPROX_CHARS_PER_TOKEN

    # Split into semantic blocks first, then group into parents
    blocks = _split_into_blocks(text)

    all_chunks: list[dict[str, Any]] = []
    parent_index = 0
    current_parent_text = ""
    current_parent_start_offset = 0
    doc_offset = 0  # Track position in original document

    block_offsets: list[tuple[str, int]] = []  # (block_text, start_offset)
    offset = 0
    for block in blocks:
        block_offsets.append((block, offset))
        offset += len(block) + 2  # +2 for \n\n separator

    accumulated_blocks: list[tuple[str, int]] = []

    for block_text, block_offset in block_offsets:
        block_text = block_text.strip()
        if not block_text:
            continue

        if len(current_parent_text) + len(block_text) + 2 > parent_char_size and current_parent_text:
            # Emit parent + children
            _emit_parent_children(
                all_chunks, current_parent_text, parent_index, source_id,
                source_name, domain, title, headings, current_parent_start_offset,
                child_char_size, child_overlap_chars, use_contextual_headers,
            )
            parent_index += 1
            current_parent_text = block_text
            current_parent_start_offset = block_offset
        else:
            if not current_parent_text:
                current_parent_start_offset = block_offset
            current_parent_text = (current_parent_text + "\n\n" + block_text).strip()

    # Flush last parent
    if current_parent_text.strip():
        _emit_parent_children(
            all_chunks, current_parent_text, parent_index, source_id,
            source_name, domain, title, headings, current_parent_start_offset,
            child_char_size, child_overlap_chars, use_contextual_headers,
        )

    return all_chunks


def _emit_parent_children(
    all_chunks: list[dict[str, Any]],
    parent_text: str,
    parent_index: int,
    source_id: str,
    source_name: str,
    domain: str,
    title: str,
    headings: list[tuple[int, str, int]],
    parent_start_offset: int,
    child_char_size: int,
    child_overlap_chars: int,
    use_contextual_headers: bool,
) -> None:
    """Create a parent chunk and its child chunks."""
    parent_chunk_id = hashlib.sha256(
        f"{source_id}:parent:{parent_index}:{parent_text[:100]}".encode()
    ).hexdigest()[:24]

    section_path = _get_section_path(headings, parent_start_offset)
    context_header = _build_context_header(title, section_path) if use_contextual_headers else ""

    # Parent chunk
    all_chunks.append({
        "chunk_id": parent_chunk_id,
        "content": parent_text,
        "chunk_index": parent_index,
        "source_id": source_id,
        "source_name": source_name,
        "domain": domain,
        "chunk_type": "parent",
        "parent_chunk_id": "",
        "context_header": context_header,
        "section_path": section_path,
    })

    # Split parent into child chunks with overlap
    child_index = 0
    start = 0
    while start < len(parent_text):
        end = start + child_char_size
        child_content = parent_text[start:end].strip()

        if child_content:
            child_id = hashlib.sha256(
                f"{source_id}:child:{parent_index}:{child_index}:{child_content[:50]}".encode()
            ).hexdigest()[:24]

            child_section = _get_section_path(headings, parent_start_offset + start)

            all_chunks.append({
                "chunk_id": child_id,
                "content": child_content,
                "chunk_index": child_index,
                "source_id": source_id,
                "source_name": source_name,
                "domain": domain,
                "chunk_type": "child",
                "parent_chunk_id": parent_chunk_id,
                "context_header": _build_context_header(title, child_section) if use_contextual_headers else "",
                "section_path": child_section,
            })
            child_index += 1

        start = end - child_overlap_chars if child_overlap_chars else end
        if start >= len(parent_text):
            break

    return


# =============================================================================
# Standard (flat) chunking — backward compatible
# =============================================================================

def chunk_text(
    text: str,
    source_id: str,
    source_name: str,
    domain: str = "",
    chunk_size: int = CHUNK_SIZE_TOKENS,
    overlap: int = CHUNK_OVERLAP_TOKENS,
) -> list[dict[str, Any]]:
    """
    Split text into overlapping chunks with structure awareness.

    Strategy:
    1. Split into semantic blocks (preserving code fences, tables, lists)
    2. Accumulate blocks until chunk_size
    3. Overlap by keeping last `overlap` tokens worth of text
    4. Oversized single blocks (e.g. large table) kept intact with warning
    """
    if not text.strip():
        return []

    char_limit = chunk_size * APPROX_CHARS_PER_TOKEN
    overlap_chars = overlap * APPROX_CHARS_PER_TOKEN

    # Split into semantic blocks first (preserves tables, code, lists)
    blocks = _split_into_blocks(text)

    chunks: list[dict[str, Any]] = []
    current_chunk = ""
    chunk_index = 0

    for block in blocks:
        block = block.strip()
        if not block:
            continue

        # Oversized single block — keep intact as its own chunk
        if len(block) > char_limit and not current_chunk:
            logger.debug(f"Oversized block ({len(block)} chars) kept as single chunk")
            chunks.append(_make_chunk(block, chunk_index, source_id, source_name, domain))
            chunk_index += 1
            continue

        if len(current_chunk) + len(block) + 2 > char_limit and current_chunk:
            chunks.append(_make_chunk(current_chunk, chunk_index, source_id, source_name, domain))
            chunk_index += 1

            if overlap_chars > 0 and len(current_chunk) > overlap_chars:
                current_chunk = current_chunk[-overlap_chars:] + "\n\n" + block
            else:
                current_chunk = block
        else:
            current_chunk = current_chunk + "\n\n" + block if current_chunk else block

    if current_chunk.strip():
        chunks.append(_make_chunk(current_chunk, chunk_index, source_id, source_name, domain))

    return chunks


def _split_into_blocks(text: str) -> list[str]:
    """
    Split text into semantic blocks, keeping structures intact:
    - Fenced code blocks (``` ... ```)
    - Markdown tables (consecutive | lines)
    - Regular paragraphs (split on double newlines)
    """
    blocks: list[str] = []
    current: list[str] = []
    in_code_fence = False
    in_table = False

    for line in text.split("\n"):
        stripped = line.strip()

        # Code fence toggle
        if stripped.startswith("```"):
            if in_code_fence:
                # End of code block
                current.append(line)
                blocks.append("\n".join(current))
                current = []
                in_code_fence = False
                continue
            else:
                # Start of code block — flush current
                if current:
                    blocks.append("\n".join(current))
                    current = []
                in_code_fence = True
                current.append(line)
                continue

        if in_code_fence:
            current.append(line)
            continue

        # Table detection
        is_table_line = stripped.startswith("|") and "|" in stripped[1:]

        if is_table_line:
            if not in_table:
                # Starting a table — flush current text
                if current:
                    blocks.append("\n".join(current))
                    current = []
                in_table = True
            current.append(line)
            continue
        elif in_table:
            # End of table
            blocks.append("\n".join(current))
            current = []
            in_table = False

        # Empty line — paragraph boundary
        if not stripped:
            if current:
                blocks.append("\n".join(current))
                current = []
            continue

        current.append(line)

    # Flush remaining
    if current:
        blocks.append("\n".join(current))

    return blocks


def _make_chunk(
    content: str,
    index: int,
    source_id: str,
    source_name: str,
    domain: str,
) -> dict[str, Any]:
    chunk_id = hashlib.sha256(f"{source_id}:{index}:{content[:100]}".encode()).hexdigest()[:24]
    return {
        "chunk_id": chunk_id,
        "content": content.strip(),
        "chunk_index": index,
        "source_id": source_id,
        "source_name": source_name,
        "domain": domain,
        "chunk_type": "standard",
        "parent_chunk_id": "",
        "context_header": "",
        "section_path": "",
    }
