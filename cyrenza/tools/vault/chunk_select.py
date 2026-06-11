"""Query-scoped chunk selection (Tranche 6).

Given a file_id and a query, return the top-K semantically most
relevant chunks inside that file — not all chunks. Used by:

* ``vault_fetch(file_id=X, query=Y)`` to give an agent a targeted
  slice of a large PDF without dumping 50 KB into the context.
* ``hybrid_search`` to generate the snippet preview on each hit.

Reuses Weaviate's ``source_id`` + semantic-search path already in
``cyrenza.rag.vector_store`` — no new index needed.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.rag.embeddings import async_embed_text

logger = structlog.get_logger(__name__)


async def top_chunks_for_query(
    *,
    file_id: str,
    query: str,
    tenant_id: str,
    k: int = 5,
    min_score: float = 0.0,
) -> list[dict[str, Any]]:
    """Return the top-K chunks from ``file_id`` most relevant to
    ``query``, sorted by score descending.

    Each chunk entry: ``{"text": str, "score": float, "chunk_index": int}``.
    Empty list if the file isn't indexed (caller decides fallback).
    """
    if not query or not query.strip():
        return []

    try:
        from cyrenza.rag.vector_store import get_vector_store
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        logger.warning("chunk_select_vector_store_unavailable", error=str(e))
        return []

    try:
        query_vector = await async_embed_text(query)
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        logger.warning("chunk_select_embed_failed", error=str(e))
        return []

    try:
        store = await get_vector_store()
        results = await store.search(
            query_vector=query_vector,
            tenant_id=tenant_id,
            query_text=query,
            top_k=k,
            source_ids=[file_id],
            min_score=min_score,
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        logger.warning(
            "chunk_select_search_failed", file_id=file_id, error=str(e),
        )
        return []

    return [
        {
            "text": r.get("content", ""),
            "score": round(float(r.get("score", 0.0)), 4),
            "chunk_index": int(r.get("chunk_index", 0) or 0),
            "chunk_id": r.get("chunk_id"),
            "chunk_type": r.get("chunk_type", "standard"),
            # 2026-06-11 — web-tool parity: the exact copyable token, so
            # the model never reconstructs markers from parts.
            "citation_marker": (
                f"[PROV:{r.get('chunk_id')}:{file_id}:"
                f"{int(r.get('page') or 0)}]"
                if r.get("chunk_id") else ""
            ),
        }
        for r in results
    ]


async def top_snippet_for_query(
    *,
    file_id: str,
    query: str,
    tenant_id: str,
    max_chars: int = 300,
) -> str | None:
    """Return the single most-relevant chunk trimmed to ``max_chars`` —
    the snippet shape used in vault_search results. Returns ``None``
    when no indexed content is available."""
    chunks = await top_chunks_for_query(
        file_id=file_id, query=query, tenant_id=tenant_id, k=1,
    )
    if not chunks:
        return None
    text = chunks[0].get("text") or ""
    text = text.strip().replace("\n", " ")
    if len(text) > max_chars:
        text = text[:max_chars - 1].rstrip() + "…"
    return text or None
