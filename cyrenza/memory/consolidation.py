"""Per-tenant memory consolidation driver.

Phase 5: the scheduler runs this nightly. For every user in the tenant,
every entity mentioned by ≥ 10 live memories (`importance >= 0.5`) gets
merged into a single consolidated profile via
`consolidate_entity_memories`. Originals have their importance dropped to
0.3 (handled inside `consolidate_entity_memories`), so the next night's
run sees fewer than 10 "live" memories for that entity and doesn't
re-consolidate — the job is idempotent.

Metrics:
  * cyrenza_memory_consolidations_total{tenant_id}  — success counter
  * cyrenza_memory_consolidation_failures_total{tenant_id}  — failure counter
"""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import MemoryRow

logger = structlog.get_logger(__name__)


# How many live memories a single entity must accumulate before we
# consolidate. Matches the 10-memory threshold the inner
# `consolidate_entity_memories` enforces.
MIN_LIVE_MEMORIES = 10

# Minimum importance to count as "live". After consolidation the inner
# helper drops originals to 0.3; this filter ensures they no longer count
# toward a second consolidation run.
LIVE_IMPORTANCE_FLOOR = 0.5


async def run_tenant_consolidation(
    tenant_id: str,
    db: AsyncSession,
) -> dict[str, int]:
    """Walk every user in the tenant; for each (user, entity) bucket with
    ≥ MIN_LIVE_MEMORIES live memories, call
    `consolidate_entity_memories`. Returns a summary dict for logging.
    """
    from cyrenza.memory.store import consolidate_entity_memories
    from cyrenza.observability import metrics as _metrics

    summary: dict[str, int] = {
        "users_scanned": 0,
        "entities_scanned": 0,
        "consolidated": 0,
        "skipped": 0,
        "failed": 0,
    }

    # Step 1: find candidate (user_id, entity) pairs. We do this in
    # Python rather than a JSONB-unnest SQL query to stay portable across
    # Postgres + sqlite (tests use sqlite). At real-tenant scale this is
    # still cheap — MemoryRow is bounded per tenant and the scan happens
    # once a day.
    stmt = select(MemoryRow).where(
        MemoryRow.tenant_id == tenant_id,
        MemoryRow.importance >= LIVE_IMPORTANCE_FLOOR,
    )
    result = await db.execute(stmt)
    rows = list(result.scalars().all())

    if not rows:
        return summary

    # Bucket by (user_id, entity_normalized). One memory may tag multiple
    # entities — each counts independently.
    buckets: Counter[tuple[str, str]] = Counter()
    for mem in rows:
        for entity in (mem.entities or []):
            if not entity:
                continue
            buckets[(mem.user_id, entity)] += 1

    users_scanned: set[str] = set()
    entities_scanned = 0

    for (user_id, entity), count in buckets.items():
        users_scanned.add(user_id)
        entities_scanned += 1

        if count < MIN_LIVE_MEMORIES:
            summary["skipped"] += 1
            continue

        try:
            mem_id = await consolidate_entity_memories(
                tenant_id=tenant_id,
                user_id=user_id,
                entity_name=entity,
                db=db,
            )
            if mem_id:
                summary["consolidated"] += 1
                _metrics.record_memory_consolidation(tenant_id)
                logger.info(
                    "memory_entity_consolidated",
                    tenant_id=tenant_id,
                    user_id=user_id,
                    entity=entity,
                    live_count=count,
                )
            else:
                summary["skipped"] += 1
        # rationale: nightly consolidation best-effort; log + continue on individual failures
        except Exception as e:
            summary["failed"] += 1
            _metrics.record_memory_consolidation_failure(tenant_id)
            logger.warning(
                "memory_consolidation_error",
                tenant_id=tenant_id,
                user_id=user_id,
                entity=entity,
                error=str(e),
            )

    summary["users_scanned"] = len(users_scanned)
    summary["entities_scanned"] = entities_scanned
    return summary


async def run_global_consolidation(
    sessionmaker: Any,
    *,
    tenant_concurrency: int = 3,
) -> dict[str, Any]:
    """Scheduler entry point. Walks every tenant with memories, runs
    `run_tenant_consolidation` per tenant, bounded by a semaphore so a
    large deployment doesn't spike OpenAI usage all at once.

    `sessionmaker` is the SQLAlchemy async session factory (typically
    `cyrenza.db._session_factory`).
    """
    from cyrenza.config import get_settings

    settings = get_settings()
    if not getattr(settings, "memory_consolidation_enabled", True):
        logger.info("memory_consolidation_disabled")
        return {"status": "disabled"}

    # Discover tenants with memories. Kept narrow to avoid a full-table
    # scan every run.
    tenant_ids: list[str] = []
    async with sessionmaker() as session:
        stmt = select(MemoryRow.tenant_id).where(
            MemoryRow.importance >= LIVE_IMPORTANCE_FLOOR,
        ).distinct()
        result = await session.execute(stmt)
        tenant_ids = [row[0] for row in result.all() if row[0]]

    if not tenant_ids:
        return {"status": "no_tenants"}

    sem = asyncio.Semaphore(max(1, tenant_concurrency))
    totals: dict[str, int] = {
        "users_scanned": 0,
        "entities_scanned": 0,
        "consolidated": 0,
        "skipped": 0,
        "failed": 0,
    }

    async def _one(tid: str) -> None:
        async with sem:
            try:
                async with sessionmaker() as session:
                    summary = await run_tenant_consolidation(tid, session)
                    await session.commit()
                for k in totals:
                    totals[k] += summary.get(k, 0)
            # rationale: nightly consolidation best-effort; log + continue on individual failures
            except Exception as e:
                logger.error("tenant_consolidation_crashed", tenant_id=tid, error=str(e))

    await asyncio.gather(*(_one(t) for t in tenant_ids))

    logger.info(
        "global_memory_consolidation_complete",
        tenants=len(tenant_ids),
        **totals,
    )
    return {"status": "ok", "tenants": len(tenant_ids), **totals}
