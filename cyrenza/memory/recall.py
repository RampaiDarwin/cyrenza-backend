"""
Memory recall — hybrid retrieval (semantic + keyword), entity-based recall,
cross-agent visibility, type-aware decay scoring.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from typing import Any

import structlog
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import MemoryRow
from cyrenza.pipeline.context import ContextFragment, FragmentType, Provenance

logger = structlog.get_logger(__name__)

# Type-aware decay half-lives (in days)
DECAY_HALF_LIVES = {
    "entity": 365,         # Entities rarely change (company names, people)
    "numeric_fact": 180,   # Numbers stay relevant for ~6 months
    "decision": 180,       # Decisions can be revisited
    "preference": 90,      # Preferences shift
    "task_status": 30,     # Tasks complete or go stale fast
    "fact": 180,           # General facts — moderate decay
    # Phase 5 — synthesized identity of the user. Refreshed weekly by the
    # profile job; long half-life because identity-level facts are stable.
    "user_profile": 180,
}


# Transient attribute name used during a single recall to carry the
# agent-scope boost multiplier on a MemoryRow. Not a real DB column.
_AGENT_BOOST_ATTR = "_agent_boost"


async def recall_for_system_prompt(
    tenant_id: str,
    user_id: str,
    workspace_id: str,
    conversation_id: str | None,
    query: str,
    db: AsyncSession,
    top_n: int = 5,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> str:
    """Tranche 8 Loop C — pre-load top-N memories for the system prompt.

    Returns a compact markdown-ish block (or empty string when there's
    nothing to surface). Respects the Tranche 8 scope column:

      * ``conversation`` memories are only included when ``conversation_id``
        matches the recalled memory's ``conversation_id``.
      * ``workspace`` memories are included when ``workspace_id`` matches.
      * ``tenant`` memories are always included for the same tenant.

    ``user_correction`` memories get a boost so corrections surface
    before generic facts.

    T-AE Phase 1 P1.1 — ``entity_type`` + ``entity_id`` scope the
    recall to memories tied to that specific matter / deal / asset /
    etc. Unscoped memories (entity_type IS NULL on the row) remain
    visible; cross-entity memories (different entity_id) are filtered
    out. When both args are None, behaviour is unchanged.
    """
    memories = await recall_memories(
        tenant_id=tenant_id,
        user_id=user_id,
        query=query,
        db=db,
        limit=top_n * 3,   # over-fetch so scope filtering has headroom
        entity_type=entity_type,
        entity_id=entity_id,
    )
    if not memories:
        return ""

    visible: list[MemoryRow] = []
    for m in memories:
        scope = getattr(m, "scope", "workspace") or "workspace"
        if scope == "conversation":
            if m.conversation_id and m.conversation_id == conversation_id:
                visible.append(m)
        elif scope == "workspace":
            if m.workspace_id == workspace_id:
                visible.append(m)
        elif scope == "tenant":
            visible.append(m)
        else:
            visible.append(m)

    # Correction-first ordering — user corrections land at the top.
    def _priority(m: MemoryRow) -> float:
        base = float(getattr(m, "importance", 0.5) or 0.5)
        if (m.memory_type or "") == "user_correction":
            return min(1.0, base + 0.25)
        return base

    visible.sort(key=_priority, reverse=True)
    visible = visible[:top_n]
    if not visible:
        return ""

    lines: list[str] = []
    for m in visible:
        tag = (m.memory_type or "fact").replace("_", " ")
        scope = getattr(m, "scope", "workspace") or "workspace"
        note = f"- [{tag} / scope:{scope}] {m.content.strip()}"
        lines.append(note[:700])
    return "\n".join(lines)


async def recall_memories(
    tenant_id: str,
    user_id: str,
    query: str,
    db: AsyncSession,
    limit: int = 15,
    agent_scope: str | None = None,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> list[MemoryRow]:
    """
    Hybrid recall: semantic search (Weaviate) + keyword search (Postgres),
    merged and deduplicated. Cross-agent by default — does NOT filter by
    agent_id.

    Phase 5: when ``agent_scope`` is set, memories originally tagged with
    that agent_id get a boost multiplier applied to their composite score
    (see format_memories_for_context). Memories from OTHER agents are NOT
    penalized — cross-pollination of tenant-wide facts stays valuable.
    The boost lives as a transient attribute on the returned MemoryRow
    (``_agent_boost``) and is consumed by format_memories_for_context.

    T-AE Phase 1 P1.1 — when ``entity_type`` and ``entity_id`` are
    both provided, only memories that either:

      * carry the matching (entity_type, entity_id) pair, OR
      * have ``entity_type IS NULL`` (unscoped, always visible)

    are returned. Cross-entity memories (matching entity_type but
    different entity_id, or different entity_type) are filtered
    out — matter-A recall must not leak into matter-B. When both
    args are None, entity filtering is skipped entirely (legacy
    cross-entity behaviour preserved).

    T-AE Phase 1 P1.2 — when the tenant has active walls on the
    ``entity_type`` being queried, rows whose entity_id appears in
    the user's wall-exclusion set are dropped. Opt-in: tenants
    without walls configured see no behaviour change.
    """
    from cyrenza.config import get_settings

    # T-AE Phase 1 P1.2 — resolve wall exclusions for this user once
    # per recall so both the semantic and keyword paths apply the
    # same filter. Empty set when no walls / opt-out tenant.
    wall_excluded: frozenset[str] = frozenset()
    if entity_type and user_id:
        from cyrenza.security.walls import excluded_entity_ids_for_user
        wall_excluded = await excluded_entity_ids_for_user(
            user_id=user_id, tenant_id=tenant_id,
            entity_type=entity_type, db=db,
        )

    # 1. Semantic search (accurate, handles paraphrasing)
    semantic_results = await _semantic_recall(
        query, tenant_id, user_id, limit=20,
        entity_type=entity_type, entity_id=entity_id,
        wall_excluded_entity_ids=wall_excluded,
    )

    # 2. Keyword search (catches exact matches semantic might miss)
    keyword_results = await _keyword_recall(
        query, tenant_id, user_id, db, limit=20,
        entity_type=entity_type, entity_id=entity_id,
        wall_excluded_entity_ids=wall_excluded,
    )

    # 3. Merge and deduplicate by memory_id
    merged = _merge_results(semantic_results, keyword_results)

    # 4. Apply agent-scope boost annotation (transient; persisted nowhere)
    if agent_scope:
        boost = float(getattr(get_settings(), "agent_scope_boost", 1.3) or 1.3)
        for mem in merged:
            if mem.agent_id == agent_scope:
                setattr(mem, _AGENT_BOOST_ATTR, boost)
            else:
                setattr(mem, _AGENT_BOOST_ATTR, 1.0)
        # Re-rank so in-scope memories rise above same-composite out-of-scope
        # peers. Stable sort keeps equal-scoring memories in original order.
        merged.sort(
            key=lambda m: (getattr(m, _AGENT_BOOST_ATTR, 1.0), m.importance),
            reverse=True,
        )

    # 5. Return top N
    return merged[:limit]


async def recall_by_entity(
    tenant_id: str,
    user_id: str,
    entity_name: str,
    db: AsyncSession,
    limit: int = 50,
) -> list[MemoryRow]:
    """Recall all memories mentioning a specific entity. Uses GIN index on entities JSONB."""
    from cyrenza.memory.store import _normalize_entity
    normalized = _normalize_entity(entity_name)

    now = datetime.now(timezone.utc)
    stmt = (
        select(MemoryRow)
        .where(
            MemoryRow.tenant_id == tenant_id,
            MemoryRow.user_id == user_id,
            or_(MemoryRow.expires_at.is_(None), MemoryRow.expires_at > now),
            MemoryRow.entities.contains([normalized]),
        )
        .order_by(MemoryRow.importance.desc(), MemoryRow.created_at.desc())
        .limit(limit)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def recall_consultation_history(
    tenant_id: str,
    from_agent: str,
    to_agent: str,
    sub_question: str,
    db: AsyncSession,
    limit: int = 5,
) -> tuple[list[Any], list[MemoryRow]]:
    """Pair-scoped recall for build_consultation_context (PR-1 storage).

    Returns a tuple:
      * ``consultation_rows`` — the N most recent AgentConsultationRow
        entries for the pair, newest-first. These are the authoritative
        structured records used to render the ``## PRIOR CONSULTATIONS``
        block on the receiver's user message.
      * ``memory_rows`` — semantically relevant scope='consultation'
        MemoryRows for the pair. Used to enrich the context block with
        historical exchanges that the raw "last N" window missed.

    Both lists are capped at ``limit``. The consultation rows hit the
    partial index ``ix_agent_consultations_tenant_pair`` (tenant + pair
    + created_at DESC); the memory rows hit the partial index
    ``ix_memories_tenant_consultation`` (scope='consultation'
    predicate).

    Tenant-scoped — cross-tenant pairs never leak. The AgentConsultationRow
    read is additionally protected by RLS in production.
    """
    from cyrenza.models import AgentConsultationRow

    pair_key = f"{from_agent}:{to_agent}"

    # Most recent consultation rows for the pair.
    stmt = (
        select(AgentConsultationRow)
        .where(
            AgentConsultationRow.tenant_id == tenant_id,
            AgentConsultationRow.from_agent == from_agent,
            AgentConsultationRow.to_agent == to_agent,
        )
        .order_by(AgentConsultationRow.created_at.desc())
        .limit(limit)
    )
    result = await db.execute(stmt)
    consultation_rows = list(result.scalars().all())

    # Semantic recall over scope='consultation' memory rows for the
    # pair. This catches exchanges older than the "last N" window that
    # are still semantically relevant to the new sub_question.
    memory_rows: list[MemoryRow] = []
    try:
        from cyrenza.rag.embeddings import async_embed_text
        from cyrenza.rag.vector_store import get_vector_store

        query_vector = await async_embed_text(sub_question or pair_key)
        store = await get_vector_store()
        vector_hits = await store.search_memories(
            query_vector=query_vector,
            tenant_id=tenant_id,
            user_id="",  # consultation memories are cross-user at pair scope
            top_k=limit * 3,
            min_score=0.2,
        )
        memory_ids = [r["memory_id"] for r in vector_hits if r.get("memory_id")]

        if memory_ids:
            mem_stmt = (
                select(MemoryRow)
                .where(
                    MemoryRow.tenant_id == tenant_id,
                    MemoryRow.scope == "consultation",
                    MemoryRow.consultation_pair_key == pair_key,
                    MemoryRow.id.in_(memory_ids),
                )
                .limit(limit)
            )
            mem_result = await db.execute(mem_stmt)
            memory_rows = list(mem_result.scalars().all())
    # rationale: consultation recall best-effort; fall back to consultation rows alone
    except Exception as exc:
        logger.debug("consultation_memory_recall_failed", error=str(exc))

    # Fallback — if vector search failed entirely, keyword-recent the
    # pair memories so we still return *something*.
    if not memory_rows:
        try:
            fallback_stmt = (
                select(MemoryRow)
                .where(
                    MemoryRow.tenant_id == tenant_id,
                    MemoryRow.scope == "consultation",
                    MemoryRow.consultation_pair_key == pair_key,
                )
                .order_by(MemoryRow.created_at.desc())
                .limit(limit)
            )
            fallback_result = await db.execute(fallback_stmt)
            memory_rows = list(fallback_result.scalars().all())
        # rationale: consultation recall best-effort; empty list is acceptable
        except Exception as exc:
            logger.debug("consultation_memory_fallback_failed", error=str(exc))

    return consultation_rows, memory_rows


def format_memories_for_context(
    memories: list[MemoryRow],
    query: str = "",
) -> list[ContextFragment]:
    """Convert memory rows to MEMORY-type context fragments with scoring.

    Phase 5: when a memory has been annotated with a transient
    ``_agent_boost`` (by recall_memories with agent_scope set), the
    boost is folded into the importance score. ``user_profile`` memories
    route to FragmentType.USER_PROFILE so the compiler renders them under
    their own section header.
    """
    now = time.time()
    fragments = []

    for mem in memories:
        # Recency: type-aware exponential decay
        age_days = (now - mem.created_at.timestamp()) / 86400 if mem.created_at else 30
        half_life = DECAY_HALF_LIVES.get(mem.memory_type, 180)
        recency = max(0.1, 0.5 ** (age_days / half_life))

        # Relevance: keyword overlap with query
        relevance = _keyword_relevance(query, mem.content) if query else 0.5

        # Entity tags for display
        entity_tag = ""
        if mem.entities:
            entity_tag = f" [{', '.join(mem.entities)}]"

        # Phase 5 — fold agent_scope boost into importance. Default 1.0 is a no-op.
        agent_boost = float(getattr(mem, _AGENT_BOOST_ATTR, 1.0) or 1.0)
        boosted_importance = min(1.0, mem.importance * agent_boost)

        # Phase 5 — route user_profile memories to their own FragmentType so
        # the context compiler renders them under a dedicated section header.
        fragment_type = FragmentType.MEMORY
        if mem.memory_type == "user_profile":
            # FragmentType.USER_PROFILE may not exist on older deployments.
            # Fall back to MEMORY when the enum member is absent.
            fragment_type = getattr(FragmentType, "USER_PROFILE", FragmentType.MEMORY)

        fragments.append(ContextFragment(
            content=f"[{mem.memory_type}]{entity_tag} {mem.content}",
            fragment_type=fragment_type,
            provenance=Provenance(
                source_type="memory",
                source_id=mem.id,
                source_name=f"memory:{mem.memory_type}",
                confidence=boosted_importance,
            ),
            relevance_score=relevance,
            importance_score=boosted_importance,
            recency_score=recency,
        ))

    return fragments


# ---------------------------------------------------------------------------
# Internal recall strategies
# ---------------------------------------------------------------------------

def _entity_scope_filter(
    entity_type: str | None,
    entity_id: str | None,
):
    """Return a SQLAlchemy WHERE clause that enforces entity scoping.

    The filter admits:
      * rows where ``entity_type IS NULL`` (unscoped — always visible), or
      * rows matching the caller's (entity_type, entity_id) pair.

    Returns None when no filter should apply (caller passed None/None
    or an incomplete pair — validation surface lives in
    :func:`cyrenza.memory.entities.validate_entity_pair`).
    """
    if entity_type is None or entity_id is None:
        return None
    return or_(
        MemoryRow.entity_type.is_(None),
        and_(
            MemoryRow.entity_type == entity_type,
            MemoryRow.entity_id == entity_id,
        ),
    )


def _wall_exclusion_filter(
    entity_type: str | None,
    excluded_entity_ids: frozenset[str] | None,
):
    """Return a SQLAlchemy WHERE clause enforcing wall exclusions
    (T-AE Phase 1 P1.2).

    Given an exclusion set resolved by
    :func:`cyrenza.security.walls.excluded_entity_ids_for_user`,
    this filter drops every memory whose (entity_type, entity_id)
    matches the wall-excluded list. Unscoped rows (entity_type IS
    NULL) are never blocked — walls operate on scoped content only.

    Returns None when no filter should apply (empty exclusion set or
    no entity_type provided).
    """
    if not excluded_entity_ids or not entity_type:
        return None
    return or_(
        MemoryRow.entity_type.is_(None),
        MemoryRow.entity_type != entity_type,
        MemoryRow.entity_id.notin_(excluded_entity_ids),
    )


async def _semantic_recall(
    query: str,
    tenant_id: str,
    user_id: str,
    limit: int = 20,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
    wall_excluded_entity_ids: frozenset[str] | None = None,
) -> list[MemoryRow]:
    """Recall via embedding similarity in Weaviate CyrenzaMemories collection.

    When ``entity_type``+``entity_id`` are both provided, the DB-load
    step filters the Weaviate hits through :func:`_entity_scope_filter`
    so only in-scope + unscoped rows return.

    T-AE Phase 1 P1.2 — ``wall_excluded_entity_ids`` drops wall-blocked
    rows in the same DB-load step. Applied as a SQL NOT IN rather
    than a post-fetch Python filter so the index on
    (tenant_id, entity_type, entity_id) is used.
    """
    if not query:
        return []

    try:
        from cyrenza.rag.embeddings import async_embed_text
        from cyrenza.rag.vector_store import get_vector_store

        query_vector = await async_embed_text(query)
        store = await get_vector_store()
        results = await store.search_memories(
            query_vector=query_vector,
            tenant_id=tenant_id,
            user_id=user_id,
            top_k=limit,
            min_score=0.2,
        )

        if not results:
            return []

        # Load full MemoryRow objects from DB by memory_id
        memory_ids = [r["memory_id"] for r in results if r.get("memory_id")]
        if not memory_ids:
            return []

        from cyrenza.db import _session_factory
        if not _session_factory:
            return []

        async with _session_factory() as session:
            stmt = select(MemoryRow).where(MemoryRow.id.in_(memory_ids))
            # T-AE Phase 1 P1.1 — entity-scope filter applied in the
            # DB-load step so Weaviate hits that don't match get
            # dropped silently without needing Weaviate-side filtering.
            entity_filter = _entity_scope_filter(entity_type, entity_id)
            if entity_filter is not None:
                stmt = stmt.where(entity_filter)
            # T-AE Phase 1 P1.2 — wall exclusion applied alongside the
            # entity scope so a Weaviate hit pointing at a wall-excluded
            # entity_id never loads into the result set.
            wall_filter = _wall_exclusion_filter(
                entity_type, wall_excluded_entity_ids,
            )
            if wall_filter is not None:
                stmt = stmt.where(wall_filter)
            db_result = await session.execute(stmt)
            memories_by_id = {m.id: m for m in db_result.scalars().all()}

        # Preserve semantic ranking order
        ordered = []
        for r in results:
            mid = r.get("memory_id", "")
            if mid in memories_by_id:
                ordered.append(memories_by_id[mid])

        return ordered

    # rationale: memory recall best-effort; absence of memories is acceptable
    except Exception as e:
        logger.debug("semantic_recall_failed", error=str(e))
        return []


async def _keyword_recall(
    query: str,
    tenant_id: str,
    user_id: str,
    db: AsyncSession,
    limit: int = 20,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
    wall_excluded_entity_ids: frozenset[str] | None = None,
) -> list[MemoryRow]:
    """Recall via keyword ILIKE matching in Postgres. Cross-agent (no agent_id filter).

    T-AE Phase 1 P1.1 — when ``entity_type``+``entity_id`` are both
    provided, the WHERE clause adds an entity-scope filter (in-scope
    OR unscoped rows only).

    T-AE Phase 1 P1.2 — ``wall_excluded_entity_ids`` drops any row
    whose entity_id is in the caller's wall-exclusion set.
    """
    now = datetime.now(timezone.utc)

    filters = [
        MemoryRow.tenant_id == tenant_id,
        MemoryRow.user_id == user_id,
        or_(MemoryRow.expires_at.is_(None), MemoryRow.expires_at > now),
    ]

    # T-AE Phase 1 P1.1 — entity-scope filter.
    entity_filter = _entity_scope_filter(entity_type, entity_id)
    if entity_filter is not None:
        filters.append(entity_filter)

    # T-AE Phase 1 P1.2 — wall exclusion.
    wall_filter = _wall_exclusion_filter(
        entity_type, wall_excluded_entity_ids,
    )
    if wall_filter is not None:
        filters.append(wall_filter)

    # Extract meaningful keywords from query
    keywords = [w for w in re.findall(r'\b\w{3,}\b', query.lower()) if len(w) >= 3]

    if keywords:
        keyword_filters = [MemoryRow.content.ilike(f"%{kw}%") for kw in keywords[:10]]
        filters.append(or_(*keyword_filters))
    else:
        # No keywords — return recent important memories
        pass

    stmt = (
        select(MemoryRow)
        .where(and_(*filters))
        .order_by(MemoryRow.importance.desc(), MemoryRow.created_at.desc())
        .limit(limit)
    )

    result = await db.execute(stmt)
    return list(result.scalars().all())


def _merge_results(
    semantic: list[MemoryRow],
    keyword: list[MemoryRow],
) -> list[MemoryRow]:
    """
    Merge semantic and keyword results, deduplicating by memory ID.
    Semantic results come first (higher quality), keyword fills gaps.
    """
    seen_ids: set[str] = set()
    merged: list[MemoryRow] = []

    # Semantic results first (they're ranked by relevance)
    for mem in semantic:
        if mem.id not in seen_ids:
            seen_ids.add(mem.id)
            merged.append(mem)

    # Keyword results fill remaining slots
    for mem in keyword:
        if mem.id not in seen_ids:
            seen_ids.add(mem.id)
            merged.append(mem)

    return merged


def _keyword_relevance(query: str, content: str) -> float:
    """Fast keyword-based relevance scoring."""
    if not query or not content:
        return 0.3

    query_words = set(re.findall(r'\b\w{3,}\b', query.lower()))
    content_words = set(re.findall(r'\b\w{3,}\b', content.lower()[:2000]))

    if not query_words:
        return 0.3

    overlap = len(query_words & content_words)
    return max(0.1, min(1.0, overlap / max(len(query_words), 1)))
