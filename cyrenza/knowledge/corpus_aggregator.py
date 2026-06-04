"""Phase H.4 (2026-05-16) — cross-source unified retrieval.

Pre-H.4 the agent's view of the corpus was fragmented:

  * ``vault_search`` — vector + filename hits across the vault
    collection. No firm-class boosting.
  * ``firm_knowledge_search`` — same vector store, but boosted for
    chunks tagged ``firm_generated`` (and now H.1's
    ``firm_authored_legacy``).
  * ``document_graph.find_documents_mentioning`` — entity-text
    mentions across vault files; no vector signal.
  * Connector / MCP-cached content — landed in the same vault
    collection but the source-type wasn't surfaced on results.

H.4 unifies these into a single retrieval call that returns a
ranked list of hits each tagged with a source-type badge so the
caller can show "12 hits — 4 cyrenza_artifact, 3 connector_sync,
3 vault_user_upload, 2 entity_graph". The aggregator drives the
new ``firm_knowledge_corpus_search`` tool (H.4 follow-on) and the
FE's unified-search experience.

Design:

  * **One vector pass.** All chunk-shaped content (vault user
    uploads, Cyrenza artifacts, connector syncs, MCP cache) lives
    in the same Weaviate collection with provenance_source +
    firm_knowledge_class. A single boosted search via
    ``firm_knowledge_search(mode='all_firm')`` covers every chunk
    source.
  * **Source-type badges.** We compute a badge from each hit's
    ``provenance_source`` so callers can group / filter / display
    without grokking the underlying enum. Badge values:
    ``cyrenza_artifact`` | ``connector_sync`` | ``connector_realtime``
    | ``mcp_sync`` | ``vault_user_upload`` | ``entity_graph`` (the
    last surfaces from the document-graph join, not the vector
    store).
  * **Entity-graph join.** When ``include_entity_graph=True``, we
    also query ``document_graph.find_documents_mentioning`` for an
    entity extracted from the query. Entity-graph hits don't carry
    a vector score, so we merge them into the result list with a
    deterministic 0.5 score (medium-confidence). The caller can
    re-rank if needed.
  * **Optional source filter.** ``source_type_filter=[...]`` lets
    a caller restrict to specific badges (e.g. only firm-authored
    sources: ``["cyrenza_artifact", "firm_authored_legacy"]``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from collections.abc import Iterable

import structlog

from cyrenza.knowledge.policies import (
    FIRM_GENERATED_SOURCE_TYPE,
    FirmKnowledgeClass,
    ProvenanceSource,
)

logger = structlog.get_logger(__name__)


# Source-type-badge vocabulary surfaced on every hit. Mirrors the
# ``provenance_source`` enum but adds ``entity_graph`` (for hits that
# come from the document-graph join rather than the vector store) and
# ``vault_user_upload`` (the human-readable form of the
# ``user_upload`` provenance value, distinct enough from
# ``connector_sync`` that the FE can style it differently).
SOURCE_BADGES: frozenset[str] = frozenset({
    "cyrenza_artifact",
    "connector_sync",
    "connector_realtime",
    "mcp_sync",
    "vault_user_upload",
    "entity_graph",
})


@dataclass
class CorpusHit:
    """One hit from the unified corpus search.

    Carries the underlying vector-store fields PLUS a normalised
    ``source_badge`` for FE display + grouping. ``raw`` preserves
    the original vector-store hit dict so callers that need
    obscure fields (chunk_id, original_score, boost_applied) don't
    have to round-trip through a second query.
    """
    source_id: str  # file_id (vault) or artifact_id (cyrenza_artifact)
    source_name: str
    content: str
    score: float
    source_badge: str
    firm_knowledge_class: str
    chunk_id: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class CorpusSearchResult:
    """The aggregated result. ``counts_by_badge`` gives the caller
    a one-glance summary of the source mix; ``hits`` is the
    ranked list (limit ``top_k`` after merging vector + entity
    sources)."""
    hits: list[CorpusHit] = field(default_factory=list)
    counts_by_badge: dict[str, int] = field(default_factory=dict)
    total_hits: int = 0


# Score that entity-graph hits get when merged with vector hits.
# Medium-confidence — not as strong a signal as a high-similarity
# vector match but not noise either. Callers can re-rank.
_ENTITY_GRAPH_SCORE = 0.50


async def firm_knowledge_corpus_search(
    *,
    query_vector: list[float],
    query_text: str,
    tenant_id: str,
    user_id: str,
    workspace_id: str,
    top_k: int = 10,
    db: Any,
    include_entity_graph: bool = False,
    entity_text: str | None = None,
    source_type_filter: Iterable[str] | None = None,
) -> CorpusSearchResult:
    """Run one cross-source retrieval call.

    Parameters
    ----------
    query_vector / query_text
        The query embedding + raw text used for hybrid search.
    tenant_id / user_id / workspace_id
        Routing + discoverability gates.
    top_k
        Maximum hits returned AFTER merging vector + entity-graph
        sources. The vector pass over-fetches 3× to leave room
        after the badge filter.
    include_entity_graph
        When True, also queries ``document_graph.find_documents_mentioning``
        for entity-text mentions. Adds ``entity_graph``-badged
        hits to the result.
    entity_text
        Required when ``include_entity_graph=True``. Free-text
        entity name (e.g. ``"Project Atlas"``). The aggregator
        normalises before lookup.
    source_type_filter
        When provided, restricts hits to badges in this set. ``None``
        returns all badges.

    Returns
    -------
    CorpusSearchResult with ``hits`` ranked descending by score and
    ``counts_by_badge`` summarising the mix.
    """
    badge_filter: frozenset[str] | None = None
    if source_type_filter is not None:
        badge_filter = frozenset(source_type_filter)
        unknown = badge_filter - SOURCE_BADGES
        if unknown:
            raise ValueError(
                f"Unknown source-type badges: {sorted(unknown)}. "
                f"Must be a subset of {sorted(SOURCE_BADGES)}."
            )

    # ----- Vector pass via firm_knowledge_search (boosted for firm
    # work, returns ALL chunks including non-firm with no boost).
    from cyrenza.knowledge.retrieval import firm_knowledge_search

    raw_hits = await firm_knowledge_search(
        query_vector=query_vector,
        query_text=query_text,
        tenant_id=tenant_id,
        user_id=user_id,
        workspace_id=workspace_id,
        top_k=top_k * 3,
        db=db,
        mode="all_firm",
    )

    seen_ids: set[str] = set()
    hits: list[CorpusHit] = []
    for raw in raw_hits:
        badge = _badge_for_hit(raw)
        if badge_filter is not None and badge not in badge_filter:
            continue
        source_id = str(raw.get("source_id") or "")
        if not source_id:
            continue
        # Dedup at the source_id level so a 12-chunk PDF doesn't
        # crowd the top-K; we keep the highest-scoring chunk per file.
        if source_id in seen_ids:
            continue
        seen_ids.add(source_id)
        hits.append(_to_corpus_hit(raw, badge=badge))

    # ----- Optional entity-graph pass.
    if include_entity_graph and entity_text:
        try:
            from cyrenza.knowledge.document_graph import (
                find_documents_mentioning,
            )
            eg_rows = await find_documents_mentioning(
                entity=entity_text, tenant_id=tenant_id,
                db=db, limit=top_k,
            )
            for row in eg_rows:
                doc_id = str(row.get("document_id") or "")
                if not doc_id or doc_id in seen_ids:
                    continue
                if badge_filter is not None and "entity_graph" not in badge_filter:
                    continue
                seen_ids.add(doc_id)
                hits.append(CorpusHit(
                    source_id=doc_id,
                    source_name=str(row.get("filename") or ""),
                    content=(
                        f"Mentions: {row.get('entity_text_display', '')} "
                        f"({row.get('entity_type', 'entity')})"
                    ),
                    score=_ENTITY_GRAPH_SCORE,
                    source_badge="entity_graph",
                    firm_knowledge_class="",
                    chunk_id=None,
                    raw=dict(row),
                ))
        # rationale: entity-graph augmentation is additive; on
        # outage we still return the vector-only result.
        except Exception as e:
            logger.warning(
                "corpus_search_entity_graph_failed",
                tenant_id=tenant_id, error=str(e)[:200],
            )

    # ----- Rank + trim.
    hits.sort(key=lambda h: h.score, reverse=True)
    hits = hits[:top_k]

    # ----- Counts by badge.
    counts: dict[str, int] = {}
    for h in hits:
        counts[h.source_badge] = counts.get(h.source_badge, 0) + 1

    return CorpusSearchResult(
        hits=hits, counts_by_badge=counts, total_hits=len(hits),
    )


def _badge_for_hit(raw: dict[str, Any]) -> str:
    """Map a vector-store hit to a normalised source-type badge.

    Precedence:
      1. New-style ``provenance_source`` value (Phase H.1).
      2. Pre-H legacy ``source_type='firm_generated'``.
      3. Fallback ``vault_user_upload`` for chunks with no
         provenance signal (legacy vault uploads).
    """
    prov = (raw.get("provenance_source") or "").strip()
    if prov == ProvenanceSource.CYRENZA_ARTIFACT.value:
        return "cyrenza_artifact"
    if prov == ProvenanceSource.CONNECTOR_SYNC.value:
        return "connector_sync"
    if prov == ProvenanceSource.CONNECTOR_REALTIME.value:
        return "connector_realtime"
    if prov == ProvenanceSource.MCP_SYNC.value:
        return "mcp_sync"
    if prov == ProvenanceSource.USER_UPLOAD.value:
        return "vault_user_upload"
    # Pre-H back-compat: a chunk tagged with the legacy
    # source_type='firm_generated' is a Cyrenza artifact.
    if raw.get("source_type") == FIRM_GENERATED_SOURCE_TYPE:
        return "cyrenza_artifact"
    return "vault_user_upload"


def _to_corpus_hit(raw: dict[str, Any], *, badge: str) -> CorpusHit:
    return CorpusHit(
        source_id=str(raw.get("source_id") or ""),
        source_name=str(raw.get("source_name") or ""),
        content=str(raw.get("content") or ""),
        score=float(raw.get("score") or 0.0),
        source_badge=badge,
        firm_knowledge_class=str(raw.get("firm_knowledge_class") or ""),
        chunk_id=raw.get("chunk_id"),
        raw=dict(raw),
    )


__all__ = [
    "CorpusHit",
    "CorpusSearchResult",
    "SOURCE_BADGES",
    "firm_knowledge_corpus_search",
]
