"""Phase H Week 5 — admin endpoints for the matter async-work queue.

Read-only visibility into the queue state for operators:

  * GET /v1/admin/async-work/queue          — current queued + claimed items
  * GET /v1/admin/async-work/dlq            — items that hit max_attempts (status='failed')
  * GET /v1/admin/async-work/decisions      — initiative decisions audit log
  * POST /v1/admin/async-work/queue/{id}/retry  — manually re-queue a failed item

Writes are limited to manual retry of DLQ items. Direct write access
to the queue / decision log is deliberately not exposed — every async
cycle should flow through the worker so the audit trail is complete.

These are tenant-scoped — every endpoint filters by ``auth.tenant_id``
so an admin only sees their own tenant's queue. Cross-tenant operator
visibility (Cyrenza staff) goes through a separate ops surface, not
this router.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, update

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import (
    AgentInitiativeDecisionRow,
    AsyncWorkQueueRow,
    MatterRow,
)
from cyrenza.routers.admin._common import require_admin_role

router = APIRouter(tags=["admin", "async-work"])


@router.get("/admin/async-work/queue")
async def list_queue_items(
    status: str | None = Query(
        None,
        description=(
            "Filter by status: queued | claimed | in_progress | done | "
            "failed | parked. Default: any status except done (recent active)."
        ),
    ),
    matter_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """List current async-work queue items for this tenant."""
    require_admin_role(auth)
    stmt = (
        select(AsyncWorkQueueRow)
        .where(AsyncWorkQueueRow.tenant_id == auth.tenant_id)
    )
    if status:
        stmt = stmt.where(AsyncWorkQueueRow.status == status)
    else:
        stmt = stmt.where(AsyncWorkQueueRow.status != "done")
    if matter_id:
        stmt = stmt.where(AsyncWorkQueueRow.matter_id == matter_id)
    stmt = stmt.order_by(AsyncWorkQueueRow.created_at.desc()).limit(limit)

    rows = (await session.execute(stmt)).scalars().all()
    return {
        "count": len(rows),
        "items": [_serialize_queue_item(r) for r in rows],
    }


@router.get("/admin/async-work/dlq")
async def list_dlq(
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Items that have hit ``max_attempts`` and need manual attention."""
    require_admin_role(auth)
    stmt = (
        select(AsyncWorkQueueRow)
        .where(AsyncWorkQueueRow.tenant_id == auth.tenant_id)
        .where(AsyncWorkQueueRow.status == "failed")
        .order_by(AsyncWorkQueueRow.completed_at.desc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return {
        "count": len(rows),
        "items": [_serialize_queue_item(r) for r in rows],
    }


@router.post("/admin/async-work/queue/{item_id}/retry")
async def retry_dlq_item(
    item_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Manually re-queue a DLQ item. Resets ``attempts=0`` so the worker
    has a fresh max_attempts budget; sets status back to 'queued'."""
    require_admin_role(auth)
    item = await session.get(AsyncWorkQueueRow, item_id)
    if item is None or item.tenant_id != auth.tenant_id:
        raise HTTPException(status_code=404, detail="Queue item not found")
    if item.status not in ("failed", "parked"):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot retry item in status {item.status!r}; only 'failed' "
                f"or 'parked' items can be retried."
            ),
        )
    await session.execute(
        update(AsyncWorkQueueRow)
        .where(AsyncWorkQueueRow.id == item_id)
        .values(
            status="queued",
            claimed_by=None,
            claimed_at=None,
            completed_at=None,
            attempts=0,
            last_error=None,
        )
    )
    await session.commit()
    return {"item_id": item_id, "status": "queued", "retried_at": datetime.now(timezone.utc).isoformat()}


@router.get("/admin/async-work/drift")
async def get_initiative_drift(
    window_hours: int = Query(168, ge=1, le=720),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase H Week 9 — drift snapshot for this tenant's initiative
    decider over a rolling window.

    Returns the decision distribution + ack metrics + per-matter
    surface counts. Rule-based alerts (over-surfacing, auto-dismiss
    spam, per-matter spam) are evaluated server-side and returned in
    the same payload. Operators read this to monitor decider behavior;
    the alerting layer reads it to fire pages.
    """
    require_admin_role(auth)
    from cyrenza.learning.surfacing_thresholds import get_tenant_thresholds
    from cyrenza.workers.drift import (
        compute_initiative_drift,
        evaluate_drift_alerts,
    )
    snapshot = await compute_initiative_drift(
        tenant_id=auth.tenant_id, db=session, window_hours=window_hours,
    )
    # Phase I (C) — read learned per-tenant ceilings; fall through to
    # hand-coded defaults when no row exists or learning hasn't kicked
    # in yet (insufficient signal).
    thresholds = await get_tenant_thresholds(
        tenant_id=auth.tenant_id, db=session,
    )
    alerts = evaluate_drift_alerts(
        snapshot,
        surface_rate_ceiling=thresholds.surface_rate_ceiling,
        auto_dismiss_ceiling=thresholds.auto_dismiss_ceiling,
        max_surfaces_per_matter_ceiling=(
            thresholds.max_surfaces_per_matter_ceiling
        ),
    )
    return {
        "snapshot": snapshot.to_dict(),
        "alerts": alerts,
        "thresholds": {
            "surface_rate_ceiling": thresholds.surface_rate_ceiling,
            "auto_dismiss_ceiling": thresholds.auto_dismiss_ceiling,
            "max_surfaces_per_matter_ceiling": (
                thresholds.max_surfaces_per_matter_ceiling
            ),
            "source": thresholds.source,
        },
    }


@router.get("/admin/async-work/cost")
async def get_async_work_cost(
    window_hours: int = Query(168, ge=1, le=720),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase H Week 10 — per-tenant async-work cost view (authoritative).

    The async loop spends up to two LLM calls per cycle: one for the
    sub-task runner, one for the initiative decider when soft rules
    don't shortcut. Hard-rule short-circuits (matter disabled, surfacing
    disabled, daily cap, quiet hours, trivial outcomes) skip the LLM
    call entirely. Real per-cycle cost ranges ~$0.003 – ~$0.015.

    This endpoint reads :class:`UsageEventRow` rows tagged
    ``source='async_work'`` (Week 10) for authoritative billing, and
    falls back to a cycle-count × baseline estimate when no tagged
    rows exist yet (e.g. a pre-Week-10 backfill window or a tenant that
    hasn't run any async cycles in the window).

    Response shape:

    .. code-block:: json

        {
          "tenant_id": "...",
          "window_hours": 168,
          "cycles": 42,
          "decisions_by_action": {"silent_update": 30, ...},
          "actual_cost_usd": 0.41,             // sum of UsageEventRow.cost_usd
          "actual_input_tokens": 110_000,
          "actual_output_tokens": 9_400,
          "actual_calls": 80,                  // 1-2 calls/cycle
          "estimated_cost_usd": 0.336,         // cycles × 0.008
          "cost_source": "billing" | "estimate",
          "cost_assumption_per_cycle_usd": 0.008
        }
    """
    require_admin_role(auth)
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import func as _func
    from sqlalchemy import select as _select

    from cyrenza.models import AgentInitiativeDecisionRow, UsageEventRow

    cutoff = datetime.now(timezone.utc) - timedelta(hours=window_hours)

    # Cycle counts (from the audit log — always accurate, no LLM dependency).
    by_action_stmt = (
        _select(AgentInitiativeDecisionRow.decision, _func_count())
        .where(AgentInitiativeDecisionRow.tenant_id == auth.tenant_id)
        .where(AgentInitiativeDecisionRow.created_at >= cutoff)
        .group_by(AgentInitiativeDecisionRow.decision)
    )
    by_action = {
        action: int(n) for action, n in
        (await session.execute(by_action_stmt)).all()
    }
    cycles = sum(by_action.values())

    # Authoritative billing — sum UsageEventRow rows tagged source='async_work'
    # in the same window.
    billing_stmt = (
        _select(
            _func.coalesce(_func.sum(UsageEventRow.cost_usd), 0.0),
            _func.coalesce(_func.sum(UsageEventRow.input_tokens), 0),
            _func.coalesce(_func.sum(UsageEventRow.output_tokens), 0),
            _func.count(UsageEventRow.id),
        )
        .where(UsageEventRow.tenant_id == auth.tenant_id)
        .where(UsageEventRow.source == "async_work")
        .where(UsageEventRow.created_at >= cutoff)
    )
    billing_row = (await session.execute(billing_stmt)).one()
    actual_cost_usd = float(billing_row[0] or 0.0)
    actual_input_tokens = int(billing_row[1] or 0)
    actual_output_tokens = int(billing_row[2] or 0)
    actual_calls = int(billing_row[3] or 0)

    estimated_cost_usd = round(cycles * 0.008, 4)
    # Use real billing whenever any tagged event exists; otherwise fall
    # back to estimate so the endpoint stays useful for quiet windows.
    cost_source = "billing" if actual_calls > 0 else "estimate"

    return {
        "tenant_id": auth.tenant_id,
        "window_hours": window_hours,
        "cycles": cycles,
        "decisions_by_action": by_action,
        "actual_cost_usd": round(actual_cost_usd, 6),
        "actual_input_tokens": actual_input_tokens,
        "actual_output_tokens": actual_output_tokens,
        "actual_calls": actual_calls,
        "estimated_cost_usd": estimated_cost_usd,
        "cost_source": cost_source,
        "cost_assumption_per_cycle_usd": 0.008,
    }


def _func_count():
    """Tiny helper to keep the cost-endpoint import surface narrow."""
    from sqlalchemy import func as _func
    return _func.count()


@router.get("/admin/async-work/decisions")
async def list_initiative_decisions(
    matter_id: str | None = Query(None),
    decision: str | None = Query(
        None,
        description=(
            "Filter by decision: surfaced_now | queued_for_brief | "
            "silent_update | escalated | parked"
        ),
    ),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Audit log of initiative-decider decisions. Lets operators see
    the full pattern of "what did the agent decide to do with each
    async cycle, and why?"."""
    require_admin_role(auth)
    stmt = (
        select(AgentInitiativeDecisionRow)
        .where(AgentInitiativeDecisionRow.tenant_id == auth.tenant_id)
    )
    if matter_id:
        stmt = stmt.where(AgentInitiativeDecisionRow.matter_id == matter_id)
    if decision:
        stmt = stmt.where(AgentInitiativeDecisionRow.decision == decision)
    stmt = stmt.order_by(
        AgentInitiativeDecisionRow.created_at.desc()
    ).limit(limit)

    rows = (await session.execute(stmt)).scalars().all()
    return {
        "count": len(rows),
        "decisions": [_serialize_decision(r) for r in rows],
    }


# =============================================================================
# Serializers
# =============================================================================


def _serialize_queue_item(r: AsyncWorkQueueRow) -> dict[str, Any]:
    return {
        "id": r.id,
        "tenant_id": r.tenant_id,
        "matter_id": r.matter_id,
        "agent_id": r.agent_id,
        "trigger_kind": r.trigger_kind,
        "trigger_payload": r.trigger_payload or {},
        "status": r.status,
        "claimed_by": r.claimed_by,
        "claimed_at": r.claimed_at.isoformat() if r.claimed_at else None,
        "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        "attempts": r.attempts,
        "max_attempts": r.max_attempts,
        "last_error": r.last_error,
        "initiative_decision_id": r.initiative_decision_id,
        "created_at": r.created_at.isoformat(),
        "updated_at": r.updated_at.isoformat(),
    }


def _serialize_decision(r: AgentInitiativeDecisionRow) -> dict[str, Any]:
    return {
        "id": r.id,
        "tenant_id": r.tenant_id,
        "matter_id": r.matter_id,
        "trigger_kind": r.trigger_kind,
        "trigger_payload": r.trigger_payload or {},
        "work_done_summary": r.work_done_summary,
        "decision": r.decision,
        "decision_reason": r.decision_reason,
        "surfaced_via": r.surfaced_via,
        "created_at": r.created_at.isoformat(),
    }
