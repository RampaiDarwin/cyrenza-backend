"""
RAG query — semantic search with tenant isolation.
Supports hybrid search (BM25 + vector), source filtering, and reranking.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.config import get_settings
from cyrenza.rag.embeddings import async_embed_text
from cyrenza.rag.vector_store import get_vector_store

logger = structlog.get_logger(__name__)


async def semantic_search(
    query: str,
    tenant_id: str,
    top_k: int = 10,
    domain: str | None = None,
    min_score: float = 0.3,
    source_ids: list[str] | None = None,
    use_parent_expansion: bool = False,
) -> list[dict[str, Any]]:
    """
    Semantic search: embed query → hybrid search → optional rerank → return ranked results.
    Tenant-isolated. Supports filtering by source_ids for attached-file search.
    """
    settings = get_settings()

    # 1. Embed the query (optionally via HyDE for complex queries)
    embed_text = query
    if settings.rag_use_hyde:
        try:
            from cyrenza.rag.hyde import generate_hypothetical_answer
            hypothetical = await generate_hypothetical_answer(query, domain=domain)
            if hypothetical:
                embed_text = hypothetical
                logger.debug("hyde_active", original_len=len(query), hyde_len=len(hypothetical))
        # rationale: RAG query best-effort; degraded retrieval returns an empty result list
        except Exception as e:
            logger.debug("hyde_unavailable", error=str(e))

    query_vector = await async_embed_text(embed_text)

    # 2. Over-fetch for reranking
    fetch_k = top_k * settings.rag_over_fetch_multiplier if settings.rerank_enabled else top_k

    # 3. Search vector store (hybrid: BM25 + vector)
    store = await get_vector_store()

    if use_parent_expansion and settings.rag_hierarchical_chunking:
        results = await store.search_with_parent_expansion(
            query_vector=query_vector,
            tenant_id=tenant_id,
            query_text=query,
            top_k=fetch_k,
            domain=domain,
            source_ids=source_ids,
            min_score=min_score,
        )
    else:
        results = await store.search(
            query_vector=query_vector,
            tenant_id=tenant_id,
            query_text=query,
            top_k=fetch_k,
            domain=domain,
            source_ids=source_ids,
            min_score=min_score,
        )

    # 4. Rerank if enabled and we have results worth reranking
    if settings.rerank_enabled and len(results) > top_k:
        results = await _rerank(query, results, top_k)
    else:
        results = results[:top_k]

    return results


async def _rerank(
    query: str,
    results: list[dict[str, Any]],
    top_k: int,
) -> list[dict[str, Any]]:
    """Rerank results via Cohere. Falls back to original ordering if unavailable."""
    try:
        from cyrenza.rag.rerank import rerank
        return await rerank(query=query, documents=results, top_k=top_k)
    except ImportError:
        logger.debug("rerank_module_not_available")
        return results[:top_k]
    # rationale: RAG query best-effort; degraded retrieval returns an empty result list
    except Exception as e:
        logger.warning("rerank_failed_fallback", error=str(e))
        return results[:top_k]
