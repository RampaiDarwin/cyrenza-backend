"""Capability 5 — daily-brief orchestrator + scheduler entry point.

Glue layer over :mod:`cyrenza.scheduler.brief_composer` +
:mod:`cyrenza.scheduler.brief_delivery`. One pass per run:

    for tenant in active tenants:
        for user in opted-in users:
            brief = compose_for_user(...)
            if brief is None: continue  # suppressed
            row = persist(brief)
            delivery_status = deliver(brief, channels, email, db)
            row.delivery_status = delivery_status
            apply_suppression_on_delivery(...)

Admin bypass is set on the outer session because the scan is
cross-tenant by design; every DB row we emit is tagged with the
correct tenant_id + user_id so downstream RLS sees the usual
scoping once an admin-less request reads it back.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import DailyBriefRow, TenantRow, UserRow
from cyrenza.scheduler.brief_composer import (
    ComposedBrief,
    apply_suppression_on_delivery,
    compose_for_user,
)
from cyrenza.scheduler.brief_delivery import deliver

logger = structlog.get_logger(__name__)


async def _persist_brief(
    session: AsyncSession,
    brief: ComposedBrief,
) -> DailyBriefRow:
    row = DailyBriefRow(
        id=str(uuid.uuid4()),
        tenant_id=brief.tenant_id,
        user_id=brief.user_id,
        workspace_id=brief.workspace_id,
        headline=brief.headline,
        items=[
            {
                "kind": it.kind,
                "title": it.title,
                "summary": it.summary,
                "source_id": it.source_id,
                "delta": it.delta,
                "citation": it.citation,
                "extra": it.extra,
            }
            for it in brief.items
        ],
        delivery_status={},
        generated_at=datetime.now(UTC),
    )
    session.add(row)
    await session.flush()
    return row


async def run_for_user(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    user_email: str | None,
    workspace_id: str | None,
    channels: list[str],
) -> DailyBriefRow | None:
    """End-to-end for one user. Returns the persisted row or None if
    the brief was suppressed (opt-out / snoozed / below materiality)."""
    brief = await compose_for_user(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        workspace_id=workspace_id,
    )
    if brief is None:
        return None
    row = await _persist_brief(session, brief)
    try:
        status_map = await deliver(
            brief,
            channels=channels,
            to_email=user_email,
            db=session,
        )
        row.delivery_status = status_map
    # rationale: brief delivery best-effort; persist the row with what we have so ops can retry
    except Exception as e:
        logger.warning(
            "daily_brief_delivery_failed",
            tenant_id=tenant_id,
            user_id=user_id,
            error=str(e)[:200],
        )
        row.delivery_status = {"error": "dispatch_exception"}
    await apply_suppression_on_delivery(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        brief_was_delivered=True,
    )
    return row


async def run_global_daily_brief(session: AsyncSession) -> dict:
    """Scheduler entry point. Walks active tenants + active users,
    attempts a brief per user, and returns a per-tenant summary for
    the structured log."""
    from cyrenza.scheduler.brief_composer import _get_or_create_preferences

    tenant_ids = list((await session.execute(select(TenantRow.id).where(TenantRow.status == "active"))).scalars().all())
    totals = {
        "users_scanned": 0,
        "briefs_sent": 0,
        "suppressed": 0,
    }
    for tid in tenant_ids:
        user_rows = list(
            (
                await session.execute(
                    select(UserRow).where(
                        UserRow.tenant_id == tid,
                        UserRow.status == "active",
                    )
                )
            )
            .scalars()
            .all()
        )
        for user in user_rows:
            totals["users_scanned"] += 1
            try:
                prefs = await _get_or_create_preferences(
                    session,
                    tenant_id=tid,
                    user_id=user.id,
                )
                channels = list(prefs.channels or ["email"])
                row = await run_for_user(
                    session,
                    tenant_id=tid,
                    user_id=user.id,
                    user_email=user.email,
                    workspace_id=None,
                    channels=channels,
                )
                if row is None:
                    totals["suppressed"] += 1
                else:
                    totals["briefs_sent"] += 1
            # rationale: daily-brief sweep best-effort; per-user error never halts the global run
            except Exception as e:
                logger.warning(
                    "daily_brief_user_failed",
                    tenant_id=tid,
                    user_id=user.id,
                    error=str(e)[:200],
                )
    await session.commit()
    logger.info("daily_brief_sweep_complete", **totals)
    return totals
