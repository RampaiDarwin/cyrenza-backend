"""Firm-knowledge retrieval helpers (Tranche 8 Loop A).

Wraps the vector store search with firm-knowledge-aware filtering
and a configurable boost so firm-generated work product is preferred
over vault content when the query matches both.

Primary entry point :func:`firm_knowledge_search` is called by
``rag_query`` when the tenant has firm knowledge enabled. The boost
is multiplicative on the hybrid score; default multiplier 1.25.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.knowledge.policies import (
    FIRM_GENERATED_SOURCE_TYPE,
    FirmKnowledgeSettings,
    get_tenant_settings,
)

logger = structlog.get_logger(__name__)


# Default multiplicative boost for firm-generated chunks. 1.25 balances
# "preferred when relevant" with "don't drown out vault content".
FIRM_GENERATED_BOOST = 1.25


async def firm_knowledge_search(
    *,
    query_vector: list[float],
    query_text: str,
    tenant_id: str,
    user_id: str,
    workspace_id: str,
    top_k: int = 10,
    firm_only: bool = False,
    db: Any,
) -> list[dict[str, Any]]:
    """Hybrid search with firm-knowledge boost applied.

    Delegates the actual search to the standard vector store and then:

    1. Applies a 1.25x boost to chunks tagged
       ``source_type='firm_generated'`` whose discoverability allows
       this caller.
    2. Re-sorts by the boosted score.

    When ``firm_only=True``, returns only firm-generated hits (used by
    the admin surface to inspect what's indexed).

    Returns the same shape as :func:`vector_store.search` so callers
    don't need to branch on whether firm-knowledge is enabled.
    """
    settings = await get_tenant_settings(tenant_id=tenant_id, db=db)
    if not settings.enabled and not firm_only:
        # Not configured — firm-knowledge adds nothing; just run the
        # standard search so callers get identical shape regardless.
        from cyrenza.rag.vector_store import get_vector_store
        store = await get_vector_store()
        return await store.search(
            query_vector=query_vector, tenant_id=tenant_id,
            query_text=query_text, top_k=top_k,
        )

    from cyrenza.rag.vector_store import get_vector_store
    store = await get_vector_store()

    # Over-fetch so we have enough room after discoverability filters
    # drop some hits. The 3x is cheap — same embed, same index.
    raw = await store.search(
        query_vector=query_vector, tenant_id=tenant_id,
        query_text=query_text, top_k=top_k * 3,
    )

    results: list[dict[str, Any]] = []
    boosted_count = 0
    for hit in raw:
        is_firm = hit.get("source_type") == FIRM_GENERATED_SOURCE_TYPE
        if firm_only and not is_firm:
            continue

        if is_firm and not _discoverable_for(
            hit, settings=settings,
            caller_user_id=user_id, caller_workspace_id=workspace_id,
        ):
            continue

        # Apply the boost. Weaviate hybrid score is 0..1; multiply and
        # clamp to keep the distribution readable.
        if is_firm and settings.enabled:
            original = float(hit.get("score", 0.0) or 0.0)
            hit = dict(hit)  # don't mutate caller's dict
            hit["original_score"] = original
            hit["score"] = min(1.0, original * FIRM_GENERATED_BOOST)
            hit["boost_applied"] = True
            boosted_count += 1
        else:
            hit["boost_applied"] = False

        results.append(hit)

    results.sort(key=lambda r: float(r.get("score", 0.0) or 0.0), reverse=True)
    results = results[:top_k]

    # Metric — once per query call, not per-hit, to keep cardinality low.
    if boosted_count > 0:
        try:
            from cyrenza.observability.metrics import (
                record_firm_knowledge_retrieval_hit,
            )
            record_firm_knowledge_retrieval_hit(
                tenant_id=tenant_id, boost_applied=True,
            )
        # rationale: firm-knowledge retrieval best-effort; absence of firm context falls back to general RAG
        except Exception:
            pass

    return results


def _discoverable_for(
    hit: dict[str, Any], *,
    settings: FirmKnowledgeSettings,
    caller_user_id: str,
    caller_workspace_id: str,
) -> bool:
    """Return True when the caller is allowed to see this firm-generated hit.

    Uses the hit's per-chunk discoverability (set at ingest time, which
    reflects the tenant's policy at THAT moment — re-indexing applies
    a new policy going forward but doesn't rewrite history).
    """
    level = hit.get(
        "firm_knowledge_discoverable_by",
    ) or settings.discoverable_by
    if level == "tenant_wide":
        return True
    if level == "workspace_only":
        return (
            hit.get("firm_knowledge_workspace_id") == caller_workspace_id
        )
    if level == "creator_only":
        return hit.get("firm_knowledge_creator_id") == caller_user_id
    # Unknown value — fail closed.
    return False
