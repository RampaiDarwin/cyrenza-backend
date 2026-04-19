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
from sqlalchemy import select, or_, and_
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
    """
    memories = await recall_memories(
        tenant_id=tenant_id,
        user_id=user_id,
        query=query,
        db=db,
        limit=top_n * 3,   # over-fetch so scope filtering has headroom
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
    """
    from cyrenza.config import get_settings

    # 1. Semantic search (accurate, handles paraphrasing)
    semantic_results = await _semantic_recall(query, tenant_id, user_id, limit=20)

    # 2. Keyword search (catches exact matches semantic might miss)
    keyword_results = await _keyword_recall(query, tenant_id, user_id, db, limit=20)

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

async def _semantic_recall(
    query: str,
    tenant_id: str,
    user_id: str,
    limit: int = 20,
) -> list[MemoryRow]:
    """Recall via embedding similarity in Weaviate CyrenzaMemories collection."""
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
) -> list[MemoryRow]:
    """Recall via keyword ILIKE matching in Postgres. Cross-agent (no agent_id filter)."""
    now = datetime.now(timezone.utc)

    filters = [
        MemoryRow.tenant_id == tenant_id,
        MemoryRow.user_id == user_id,
        or_(MemoryRow.expires_at.is_(None), MemoryRow.expires_at > now),
    ]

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
