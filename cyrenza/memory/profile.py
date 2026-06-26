"""User profile synthesis.

Phase 5: weekly job that turns a user's `preference` + `decision` memories
into a coherent 2-4 sentence identity profile. The synthesized profile is
stored as a single `memory_type='user_profile'` row (upserted — one per
user) with `importance=0.9` so it surfaces near the top of every recall.

The profile is rendered by the context compiler under a dedicated
`## USER PROFILE` section (see `FragmentType.USER_PROFILE`).

Entry points:
  * `synthesize_user_profile(user_id, tenant_id, db)` — one user.
  * `run_global_profile_sync(sessionmaker)` — scheduler wrapper walks
    all users with ≥ 10 qualifying memories.
"""

from __future__ import annotations

import asyncio
from typing import Any

import structlog
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import MemoryRow, UserRow, WorkspaceRow

logger = structlog.get_logger(__name__)


# Minimum count of qualifying preference/decision memories before we
# bother synthesizing. Below this, the profile would be thin and
# misleading — better to skip and try again next week.
MIN_QUALIFYING_MEMORIES = 10

# Types we consider when composing the profile.
PROFILE_SOURCE_TYPES = ("preference", "decision")

# Floor on importance — ignore memories that have already been downgraded
# by consolidation or are otherwise low-signal.
SOURCE_IMPORTANCE_FLOOR = 0.4


async def synthesize_user_profile(
    user_id: str,
    tenant_id: str,
    db: AsyncSession,
) -> str | None:
    """Produce or refresh the `user_profile` memory for one user.

    Returns the profile memory_id on success, or None if synthesis was
    skipped (not enough source memories, LLM unavailable, etc).
    """
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import (
        BACKGROUND_MODEL,
        get_model,
        live_equivalent_model,
    )
    from cyrenza.memory.store import store_memory

    # --- 1. Pull qualifying source memories ----------------------------
    stmt = (
        select(MemoryRow)
        .where(
            and_(
                MemoryRow.tenant_id == tenant_id,
                MemoryRow.user_id == user_id,
                MemoryRow.memory_type.in_(PROFILE_SOURCE_TYPES),
                MemoryRow.importance >= SOURCE_IMPORTANCE_FLOOR,
            )
        )
        .order_by(MemoryRow.importance.desc(), MemoryRow.created_at.desc())
        .limit(30)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    if len(rows) < MIN_QUALIFYING_MEMORIES:
        logger.debug(
            "user_profile_skipped_insufficient_memories",
            user_id=user_id,
            tenant_id=tenant_id,
            found=len(rows),
            threshold=MIN_QUALIFYING_MEMORIES,
        )
        return None

    # --- 2. Pull identity context -------------------------------------
    user = await db.get(UserRow, user_id)
    display_name = ""
    role = ""
    if user:
        profile_dict = user.profile or {}
        display_name = (
            (profile_dict.get("display_name") if isinstance(profile_dict, dict) else None)
            or user.username
            or user.email.split("@")[0]
        )
        role = user.role or "user"

    workspace_industry = ""
    workspace_id = rows[0].workspace_id if rows else ""
    if workspace_id:
        ws = await db.get(WorkspaceRow, workspace_id)
        if ws and getattr(ws, "industry", ""):
            workspace_industry = ws.industry

    # --- 3. Compose the LLM prompt ------------------------------------
    memories_block = "\n".join(
        f"- [{m.memory_type}] {m.content}" for m in rows[:25]
    )
    identity_bits: list[str] = []
    if display_name:
        identity_bits.append(f"name={display_name}")
    if role:
        identity_bits.append(f"role={role}")
    if workspace_industry:
        identity_bits.append(f"industry={workspace_industry}")
    identity_line = ", ".join(identity_bits) or "no identity fields available"

    prompt = (
        f"Synthesize this user's working identity into a 2-4 sentence "
        f"profile that a professional AI assistant should know at the start "
        f"of every interaction. Lead with name + role + domain. Include "
        f"stable preferences and repeat-flagged concerns. Skip transient "
        f"task data.\n\n"
        f"IDENTITY: {identity_line}\n\n"
        f"MEMORIES ({len(rows)} total, showing top {len(rows[:25])} by importance):\n"
        f"{memories_block}\n\n"
        f"Return ONLY the profile paragraph — no preamble, no headings."
    )

    # --- 4. LLM call ---------------------------------------------------
    try:
        # Redirect the billing-dead model id to the live equivalent so the
        # direct provider.stream() call never hits a dead provider (the
        # all-Bedrock config maps the OpenAI BACKGROUND_MODEL to Claude on
        # Bedrock). stream_with_fallback does this for the main loop.
        model = live_equivalent_model(get_model(BACKGROUND_MODEL))
        provider = get_provider(model.provider)
        parts: list[str] = []
        event_iter = provider.stream(
            model=model,
            system_prompt=(
                "You synthesize long memory lists into concise, professional "
                "user profiles. Stick to stable identity, never transient tasks."
            ),
            messages=[{"role": "user", "content": prompt}],
            tools=None,
            temperature=0.2,
            max_tokens=400,
        )
        async for event in event_iter:
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                parts.append(event.text)
        profile_text = "".join(parts).strip()
    # rationale: profile synthesis best-effort; absence of profile is acceptable
    except Exception as e:
        logger.warning(
            "user_profile_synthesis_failed",
            user_id=user_id,
            tenant_id=tenant_id,
            error=str(e),
        )
        return None

    if not profile_text:
        return None

    # --- 5. Upsert -----------------------------------------------------
    # Prefer updating the existing row so we don't pile up ghost profiles.
    existing_stmt = (
        select(MemoryRow)
        .where(
            and_(
                MemoryRow.tenant_id == tenant_id,
                MemoryRow.user_id == user_id,
                MemoryRow.memory_type == "user_profile",
            )
        )
        .order_by(MemoryRow.created_at.desc())
        .limit(1)
    )
    existing = (await db.execute(existing_stmt)).scalar_one_or_none()

    if existing:
        existing.content = profile_text
        existing.importance = 0.9
        if display_name:
            existing.entities = [display_name]
        await db.flush()
        # Re-embed the updated content so recall stays accurate.
        try:
            from cyrenza.rag.embeddings import async_embed_text
            from cyrenza.rag.vector_store import get_vector_store
            vector = await async_embed_text(profile_text)
            store = await get_vector_store()
            await store.store_memory_vector(
                memory_id=existing.id,
                content=profile_text,
                tenant_id=tenant_id,
                user_id=user_id,
                memory_type="user_profile",
                vector=vector,
            )
        # rationale: profile synthesis best-effort; absence of profile is acceptable
        except Exception as e:
            logger.warning(
                "user_profile_reembed_failed",
                memory_id=existing.id, error=str(e),
            )
        return existing.id

    # Insert a fresh profile row using the canonical store_memory so
    # embeddings happen uniformly.
    memory_id = await store_memory(
        tenant_id=tenant_id,
        user_id=user_id,
        workspace_id=workspace_id,
        content=profile_text,
        memory_type="user_profile",
        importance=0.9,
        entities=[display_name] if display_name else [],
        db=db,
    )
    return memory_id


async def run_global_profile_sync(
    sessionmaker: Any,
    *,
    user_concurrency: int = 3,
) -> dict[str, Any]:
    """Weekly driver. For every user with ≥ MIN_QUALIFYING_MEMORIES qualifying
    memories, synthesize or refresh their `user_profile`.

    Returns a summary dict for the scheduler log.
    """
    from cyrenza.config import get_settings

    settings = get_settings()
    if not getattr(settings, "user_profile_sync_enabled", True):
        logger.info("user_profile_sync_disabled")
        return {"status": "disabled"}

    # Find (tenant_id, user_id) pairs with at least MIN qualifying memories.
    async with sessionmaker() as session:
        stmt = (
            select(MemoryRow.tenant_id, MemoryRow.user_id)
            .where(
                and_(
                    MemoryRow.memory_type.in_(PROFILE_SOURCE_TYPES),
                    MemoryRow.importance >= SOURCE_IMPORTANCE_FLOOR,
                )
            )
        )
        rows = (await session.execute(stmt)).all()

    # Tally in Python — stays portable across sqlite + postgres.
    from collections import Counter

    tally: Counter[tuple[str, str]] = Counter()
    for r in rows:
        if r[0] and r[1]:
            tally[(r[0], r[1])] += 1

    candidates = [pair for pair, n in tally.items() if n >= MIN_QUALIFYING_MEMORIES]

    if not candidates:
        return {"status": "no_candidates", "scanned": len(tally)}

    sem = asyncio.Semaphore(max(1, user_concurrency))
    synthesized = 0
    skipped = 0
    failed = 0

    async def _one(tenant_id: str, user_id: str) -> None:
        nonlocal synthesized, skipped, failed
        async with sem:
            try:
                async with sessionmaker() as session:
                    mid = await synthesize_user_profile(user_id, tenant_id, session)
                    await session.commit()
                    if mid:
                        synthesized += 1
                    else:
                        skipped += 1
            # rationale: profile synthesis best-effort; absence of profile is acceptable
            except Exception as e:
                failed += 1
                logger.warning(
                    "user_profile_sync_one_failed",
                    user_id=user_id, tenant_id=tenant_id, error=str(e),
                )

    await asyncio.gather(*(_one(t, u) for (t, u) in candidates))

    logger.info(
        "global_user_profile_sync_complete",
        candidates=len(candidates),
        synthesized=synthesized,
        skipped=skipped,
        failed=failed,
    )
    return {
        "status": "ok",
        "candidates": len(candidates),
        "synthesized": synthesized,
        "skipped": skipped,
        "failed": failed,
    }
