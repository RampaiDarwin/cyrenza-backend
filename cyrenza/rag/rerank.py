"""
Cohere reranking — cross-encoder re-ranking for RAG results.
Graceful fallback: if no API key or Cohere unavailable, returns original ordering.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


async def rerank(
    query: str,
    documents: list[dict[str, Any]],
    top_k: int = 10,
    model: str | None = None,
) -> list[dict[str, Any]]:
    """
    Rerank documents using Cohere Rerank API.
    Returns top_k documents re-scored by the cross-encoder.
    Falls back to original ordering if Cohere is unavailable.
    """
    settings = get_settings()

    if not settings.cohere_api_key:
        logger.debug("rerank_skipped_no_api_key")
        return documents[:top_k]

    if not documents:
        return []

    model = model or settings.rerank_model

    try:
        import asyncio

        import httpx

        # Extract content strings for reranking
        doc_texts = [d.get("content", "") for d in documents]

        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                "https://api.cohere.com/v2/rerank",
                headers={
                    "Authorization": f"Bearer {settings.cohere_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "query": query,
                    "documents": doc_texts,
                    "top_n": top_k,
                },
            )
            response.raise_for_status()
            data = response.json()

        # Map reranked results back to original documents
        reranked: list[dict[str, Any]] = []
        for result in data.get("results", []):
            idx = result["index"]
            if idx < len(documents):
                doc = documents[idx].copy()
                doc["score"] = result["relevance_score"]
                reranked.append(doc)

        logger.info("rerank_complete", input_count=len(documents), output_count=len(reranked))
        return reranked

    # rationale: reranker best-effort; absence of rerank falls back to original order
    except Exception as e:
        logger.warning("rerank_failed_fallback", error=str(e))
        return documents[:top_k]
