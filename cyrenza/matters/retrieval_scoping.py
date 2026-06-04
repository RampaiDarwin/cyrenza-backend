"""Matter-preferential retrieval — Phase H/I follow-on.

Closes a real gap in the Phase H wave: the matter primitive scoped
chat, async work, memory recall, and surfacing — but RAG, vault
search, and firm-knowledge retrieval all operate at tenant scope. A
matter-anchored chat asking "what do we know about X" pulled chunks
from across the entire firm vault, not preferentially from the
matter's own content.

This module provides one helper, :func:`resolve_matter_source_ids`,
plus a generic two-pass retrieval pattern callers use to combine:

  1. **First pass:** retrieve from the matter's vault scope only
     (high-relevance matter-internal hits at the top).
  2. **Second pass:** retrieve from the wider tenant scope to fill
     the requested top-K (broader firm context fills the tail).
  3. **Dedup + rank:** matter hits keep their order; tenant hits dedup
     against matter hits and append.

Why preferential, not exclusionary: a litigation matter on ACME might
benefit from prior firm work on a different ACME matter, or from
research artifacts that aren't matter-scoped. Strict matter-scoping
would lose that. Preferential weighting puts the matter's content at
the top while keeping wider firm knowledge accessible.

The pattern is deliberately a callable rather than a baked-in change
to ``semantic_search`` / ``hybrid_search``: legacy callers (admin
queries, batch ingestion, eval harness) keep their tenant-wide
behaviour; matter-anchored callers opt in via the helpers here.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import VaultFileRow

logger = structlog.get_logger(__name__)

T = TypeVar("T")


async def resolve_matter_source_ids(
    *,
    tenant_id: str,
    entity_type: str,
    entity_id: str,
    db: AsyncSession,
    limit: int = 500,
) -> list[str]:
    """Return the vault file IDs scoped to one matter's
    ``(entity_type, entity_id)``.

    Reads ``VaultFileRow.entity_type / entity_id`` (T-AE Phase 1 P1.1
    columns). The matter's "files" are everything tagged with the
    matter's entity scope at upload time, plus anything later tagged
    via the vault entity-tagger.

    The cap (``limit=500``) is a safety net — a matter with thousands
    of vault files is unusual; if we hit the cap, retrieval falls
    through to tenant-wide for the tail anyway, so the user still
    sees results.
    """
    if not (tenant_id and entity_type and entity_id):
        return []
    try:
        stmt = (
            select(VaultFileRow.id)
            .where(VaultFileRow.tenant_id == tenant_id)
            .where(VaultFileRow.entity_type == entity_type)
            .where(VaultFileRow.entity_id == entity_id)
            .where(VaultFileRow.deleted_at.is_(None))
            .where(VaultFileRow.status == "ready")
            .order_by(VaultFileRow.created_at.desc())
            .limit(limit)
        )
        rows = (await db.execute(stmt)).all()
        return [r[0] for r in rows]
    # rationale: matter-source-id resolution is best-effort — if the
    # query fails, fall through to tenant-wide retrieval rather than
    # 500-ing the LLM hot path
    except Exception as exc:
        logger.debug(
            "matter_source_id_resolve_failed",
            tenant_id=tenant_id, entity_type=entity_type,
            entity_id=entity_id, error=str(exc)[:200],
        )
        return []


async def matter_preferential_retrieve(
    *,
    matter_source_ids: list[str],
    top_k: int,
    matter_scoped_fetch: Callable[[list[str], int], Awaitable[list[T]]],
    tenant_wide_fetch: Callable[[int], Awaitable[list[T]]],
    dedup_key: Callable[[T], Any],
) -> tuple[list[T], dict[str, int]]:
    """Two-pass retrieval, matter-scoped first.

    Args:
      matter_source_ids: vault file IDs the matter owns. Empty list
        means "no matter context" — falls through to tenant-wide
        retrieval only.
      top_k: total results the caller wants.
      matter_scoped_fetch: async callable
        ``(source_ids, k) -> list[T]`` — caller's existing retrieval
        function constrained to the source_ids list.
      tenant_wide_fetch: async callable ``(k) -> list[T]`` — caller's
        existing retrieval function with no source filter.
      dedup_key: function ``T -> hashable`` — used to drop duplicates
        when the second pass overlaps with the first.

    Returns:
      ``(results, stats)`` where stats reports how many came from each
      pass — useful for audit + debugging ("did we get matter
      content, or fall through to tenant-wide?").
    """
    stats = {
        "matter_scoped_count": 0,
        "tenant_wide_count": 0,
        "deduped_count": 0,
    }

    # Pass 1 — matter-scoped (only when we have source IDs to scope on).
    matter_results: list[T] = []
    if matter_source_ids:
        matter_results = await matter_scoped_fetch(matter_source_ids, top_k)
        stats["matter_scoped_count"] = len(matter_results)

    if len(matter_results) >= top_k:
        return matter_results[:top_k], stats

    # Pass 2 — tenant-wide; fill remainder. Pull a margin extra to
    # cover dedup losses.
    remainder = top_k - len(matter_results)
    margin = max(remainder * 2, 5)
    tenant_results = await tenant_wide_fetch(remainder + margin)

    seen = {dedup_key(r) for r in matter_results}
    deduped: list[T] = []
    for r in tenant_results:
        key = dedup_key(r)
        if key in seen:
            stats["deduped_count"] += 1
            continue
        seen.add(key)
        deduped.append(r)
        if len(deduped) >= remainder:
            break
    stats["tenant_wide_count"] = len(deduped)

    return matter_results + deduped, stats


def matter_context_from_tool_context(ctx: Any) -> tuple[str | None, str | None]:
    """Read the matter (entity_type, entity_id) off a ToolContext, or
    ``(None, None)`` when the chat isn't matter-anchored. Used by
    every matter-aware tool so the lookup is one place."""
    et = getattr(ctx, "_phase_h_entity_type", None)
    ei = getattr(ctx, "_phase_h_entity_id", None)
    if et and ei:
        return (et.strip().lower() or None, ei.strip() or None)
    return (None, None)


__all__ = [
    "resolve_matter_source_ids",
    "matter_preferential_retrieve",
    "matter_context_from_tool_context",
]
