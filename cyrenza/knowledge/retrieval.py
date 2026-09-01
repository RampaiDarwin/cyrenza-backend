"""Firm-knowledge retrieval helpers (Tranche 8 Loop A).

Wraps the vector store search with firm-knowledge-aware filtering
and a configurable boost so firm-generated work product is preferred
over vault content when the query matches both.

Primary entry point :func:`firm_knowledge_search` supports internal artifact
synthesis and evidence retrieval when the tenant has Firm Intelligence enabled.
The boost is multiplicative on the hybrid score; default multiplier 1.25.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.knowledge.policies import (
    FIRM_GENERATED_SOURCE_TYPE,
    FIRM_KNOWLEDGE_BOOST_BY_CLASS,
    FIRM_WORK_CLASSES,
    FirmKnowledgeClass,
    FirmKnowledgeSettings,
    get_tenant_settings,
)

logger = structlog.get_logger(__name__)


# Default multiplicative boost for firm-generated chunks. 1.25 balances
# "preferred when relevant" with "don't drown out vault content".
FIRM_GENERATED_BOOST = 1.25


# Phase B (2026-05-15) — POV-block size cap. Limits how many approved
# firm positions are rendered into a single system prompt so a tenant
# with rich CRE POV coverage doesn't drown out the
# rest of the prompt budget for an agent in a single industry.
DEFAULT_POV_LIMIT_PER_AGENT = 8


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
    mode: str = "all_firm",
) -> list[dict[str, Any]]:
    """Hybrid search with firm-knowledge boost applied.

    Delegates the actual search to the standard vector store and then:

    1. Applies a per-class retrieval boost (FIRM_GENERATED 1.25× /
       FIRM_AUTHORED_LEGACY 1.10×) to firm-work chunks whose
       discoverability allows this caller.
    2. Re-sorts by the boosted score.

    When ``firm_only=True``, returns only firm-work hits (used by
    the admin surface to inspect what's indexed).

    Phase H (2026-05-16) — ``mode`` controls citation-source breadth:

      * ``"all_firm"`` (default) — accept BOTH firm_generated AND
        firm_authored_legacy as firm-work. The Verification-Before-
        Denial guardrail uses this so a tenant who seeded legacy
        deal memos can satisfy "have we worked on X" via either
        Cyrenza-produced output OR firm-authored pre-Cyrenza work.
      * ``"generated_only"`` — restrict to firm_generated. Citation
        callers wanting strict provenance ("only stuff Cyrenza
        actually produced") pass this.

    Pre-Phase-H chunks tagged ``source_type='firm_generated'`` are
    treated identically to chunks with
    ``firm_knowledge_class='firm_generated'`` — both register as
    firm work product so the upgrade is back-compat for already-
    indexed corpora.

    Returns the same shape as :func:`vector_store.search` so callers
    don't need to branch on whether firm-knowledge is enabled.
    """
    settings = await get_tenant_settings(tenant_id=tenant_id, db=db)
    from cyrenza.rag.vector_store import get_vector_store
    from cyrenza.vault.acl import authorized_vault_source_ids

    store = await get_vector_store()

    # Over-fetch so we have enough room after discoverability filters
    # drop some hits. The 3x is cheap — same embed, same index.
    # Phase H — resolve which class set counts as "firm work" for
    # the gate + boost. Mode ``generated_only`` restricts to the
    # FIRM_GENERATED narrow set; ``all_firm`` (default) accepts the
    # broader FIRM_WORK_CLASSES (FIRM_GENERATED + FIRM_AUTHORED_LEGACY).
    if mode == "generated_only":
        firm_class_set = frozenset({FirmKnowledgeClass.FIRM_GENERATED.value})
    else:
        firm_class_set = FIRM_WORK_CLASSES

    raw: list[dict[str, Any]] = []
    if not firm_only:
        source_ids = await authorized_vault_source_ids(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            user_id=user_id,
            db=db,
        )
        if source_ids:
            raw.extend(await store.search(
                query_vector=query_vector,
                tenant_id=tenant_id,
                query_text=query_text,
                top_k=top_k * 3,
                source_ids=source_ids,
            ))

    # The legacy artifact corpus is disabled. ``firm_only`` narrows an enabled
    # corpus; it must never bypass the explicit-publication gate.
    if settings.enabled:
        firm_hits = await store.search(
            query_vector=query_vector,
            tenant_id=tenant_id,
            query_text=query_text,
            top_k=top_k * 3,
            source_types=[FIRM_GENERATED_SOURCE_TYPE],
            firm_classes=sorted(firm_class_set),
            firm_visibility_user_id=user_id,
            firm_visibility_workspace_id=workspace_id,
        )
        raw.extend(
            hit for hit in firm_hits
            if hit.get("source_type") == FIRM_GENERATED_SOURCE_TYPE
            or (hit.get("firm_knowledge_class") or "") in firm_class_set
        )

    deduplicated: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for hit in raw:
        key = (
            str(hit.get("chunk_id") or ""),
            str(hit.get("source_id") or hit.get("content") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        deduplicated.append(hit)
    raw = deduplicated

    results: list[dict[str, Any]] = []
    boosted_count = 0
    for hit in raw:
        # Two-source firm-detection: the pre-Phase-H source_type column
        # AND the Phase-H firm_knowledge_class column. Either signal
        # is sufficient so already-indexed pre-H corpora keep working.
        legacy_firm = hit.get("source_type") == FIRM_GENERATED_SOURCE_TYPE
        new_class = hit.get("firm_knowledge_class") or ""
        is_firm_work = legacy_firm or (new_class in firm_class_set)
        if firm_only and not is_firm_work:
            continue

        if is_firm_work and not _discoverable_for(
            hit,
            settings=settings,
            caller_user_id=user_id,
            caller_workspace_id=workspace_id,
        ):
            continue

        # Apply the per-class boost. Weaviate hybrid score is 0..1;
        # multiply and clamp to keep the distribution readable.
        if is_firm_work and settings.enabled:
            # Prefer the per-class boost when the chunk carries a
            # known firm_knowledge_class; fall back to the legacy
            # FIRM_GENERATED_BOOST for pre-Phase-H tagged chunks.
            boost = FIRM_KNOWLEDGE_BOOST_BY_CLASS.get(
                new_class,
                FIRM_GENERATED_BOOST,
            )
            original = float(hit.get("score", 0.0) or 0.0)
            hit = dict(hit)  # don't mutate caller's dict
            hit["original_score"] = original
            hit["score"] = min(1.0, original * boost)
            hit["boost_applied"] = True
            hit["firm_knowledge_boost"] = boost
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
                tenant_id=tenant_id,
                boost_applied=True,
            )
        # rationale: firm-knowledge retrieval best-effort; absence of firm context falls back to general RAG
        except Exception:
            pass

    return results


def _discoverable_for(
    hit: dict[str, Any],
    *,
    settings: FirmKnowledgeSettings,
    caller_user_id: str,
    caller_workspace_id: str,
) -> bool:
    """Return True when the caller is allowed to see this firm-generated hit.

    Uses the hit's per-chunk discoverability (set at ingest time, which
    reflects the tenant's policy at THAT moment — re-indexing applies
    a new policy going forward but doesn't rewrite history).
    """
    level = (
        hit.get(
            "firm_knowledge_discoverable_by",
        )
        or settings.discoverable_by
    )
    if level == "tenant_wide":
        return True
    if level == "workspace_only":
        return hit.get("firm_knowledge_workspace_id") == caller_workspace_id
    if level == "creator_only":
        return hit.get("firm_knowledge_creator_id") == caller_user_id
    # Unknown value — fail closed.
    return False
