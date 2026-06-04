"""Phase H Week 3 — matter API endpoints.

Read-only endpoints powering the matter dashboard. Two surfaces:

  * ``GET /v1/matters``                   — list matters for the tenant
                                              (filtered by status, agent, etc.)
  * ``GET /v1/matters/{id}``              — full matter view (matter row +
                                              workplan + recent conversations,
                                              artifacts, vault files, memories,
                                              delegated work in flight)
  * ``GET /v1/matters/{id}/workplan``     — just the workplan (lighter payload
                                              for high-frequency polling)
  * ``GET /v1/matters/{id}/conversations`` — conversations linked to this matter
                                              (uses MatterConversationLinkRow)

Writes go through the chat pipeline (the agent's update_matter_workplan
tool) — there is deliberately no PATCH /v1/matters/{id}/workplan endpoint
in v1. Direct write APIs would create a second write path with no audit
trail. If admin needs to override workplan state, that's a separate
admin endpoint with explicit audit logging — not in this router.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.matters import (
    load_matter_view,
    load_workplan,
    suggest_matter_reassignment,
)
from cyrenza.models import (
    AgentInitiativeDecisionRow,
    ConversationRow,
    MatterConversationLinkRow,
    MatterRow,
    MatterWorkplanRow,
)


class MatterReassignRequest(BaseModel):
    """Phase H.5 — request body for ``PATCH /v1/matters/{id}``.

    Today the only mutation exposed is reassignment of the matter's
    primary agent. Other matter fields (status, priority, async-work
    knobs) get their own PATCH bodies as we add them; the request schema
    is intentionally narrow so admins / users can't accidentally clobber
    fields by sending a stale payload.
    """

    assigned_agent_id: str = Field(
        ...,
        min_length=1,
        max_length=64,
        description=(
            "The agent_id of the specialist who will own this matter "
            "going forward. Must be a tenant-allowed agent. The change "
            "applies to every subsequent chat turn and async cycle on "
            "the matter."
        ),
    )
    reason: str | None = Field(
        None,
        max_length=500,
        description=(
            "Optional human-written reason for the reassignment. Goes "
            "into the audit log so the change is traceable later."
        ),
    )


router = APIRouter(tags=["matters"])


@router.get("/matters")
async def list_matters(
    status: str | None = Query(
        None,
        description="Filter by lifecycle status: active | paused | closed | archived",
    ),
    assigned_agent_id: str | None = Query(None),
    entity_type: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """List matters for the tenant. Filters: status, assigned_agent_id,
    entity_type. Sorted by ``last_user_touch_at`` desc (most recently
    touched first), with most-recently-created tiebreaker."""
    stmt = select(MatterRow).where(MatterRow.tenant_id == auth.tenant_id)
    if status:
        stmt = stmt.where(MatterRow.status == status)
    if assigned_agent_id:
        stmt = stmt.where(MatterRow.assigned_agent_id == assigned_agent_id)
    if entity_type:
        stmt = stmt.where(MatterRow.entity_type == entity_type)
    stmt = stmt.order_by(
        MatterRow.last_user_touch_at.desc().nulls_last(),
        MatterRow.created_at.desc(),
    ).limit(limit)

    rows = (await session.execute(stmt)).scalars().all()
    return {
        "count": len(rows),
        "matters": [_serialize_matter(r) for r in rows],
    }


@router.get("/matters/{matter_id}")
async def get_matter(
    matter_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Full matter view: matter row + workplan + recent activity. The
    canonical SSoT read for the matter dashboard."""
    matter = await _load_matter_or_404(matter_id, auth, session)
    view = await load_matter_view(matter=matter, db=session)
    suggestion = await suggest_matter_reassignment(
        matter=matter, db=session,
    )
    return {
        "matter": _serialize_matter(matter),
        "workplan": _serialize_workplan(view.workplan),
        "reassignment_suggestion": (
            suggestion.to_dict() if suggestion else None
        ),
        "recent_conversations": [
            {
                "conversation_id": c.conversation_id,
                "title": c.title,
                "last_touched_at": c.last_touched_at.isoformat()
                    if c.last_touched_at else None,
                "touch_count": c.touch_count,
            }
            for c in view.recent_conversations
        ],
        "recent_artifacts": [
            {
                "artifact_id": a.artifact_id,
                "title": a.title,
                "format": a.format,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in view.recent_artifacts
        ],
        "recent_vault_files": [
            {
                "file_id": f.file_id,
                "filename": f.filename,
                "document_type": f.document_type,
                "size_bytes": f.size_bytes,
                "created_at": f.created_at.isoformat() if f.created_at else None,
            }
            for f in view.recent_vault_files
        ],
        "delegated_work_in_flight": view.delegated_work_in_flight,
        "top_memories_count": len(view.top_memories),
    }


@router.get("/matters/{matter_id}/workplan")
async def get_matter_workplan(
    matter_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Just the workplan — lighter payload for high-frequency polling
    (e.g. live FE updates while a chat turn is in flight). When the
    workplan doesn't exist yet, returns a 200 with ``workplan: null`` so
    the FE can render an empty state cleanly."""
    await _load_matter_or_404(matter_id, auth, session)
    workplan = await load_workplan(matter_id, db=session)
    return {
        "matter_id": matter_id,
        "workplan": _serialize_workplan(workplan),
    }


class MatterOwnerRequest(BaseModel):
    """Phase I (D) — request body for owner add / role change."""
    agent_id: str = Field(..., min_length=1, max_length=64)
    role: str = Field(
        ...,
        description="primary | co_owner | observer",
    )


@router.get("/matters/{matter_id}/owners")
async def list_owners(
    matter_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase I (D) — every owner on this matter (primary + co_owners +
    observers). Used by the conversation inspector to show "this
    engagement is co-owned by {agent_a} (primary) and {agent_b}
    (co-owner)."""
    from cyrenza.matters import list_matter_owners
    matter = await _load_matter_or_404(matter_id, auth, session)
    owners = await list_matter_owners(matter_id=matter.id, db=session)
    return {
        "matter_id": matter.id,
        "owners": [{"agent_id": o.agent_id, "role": o.role} for o in owners],
    }


@router.post("/matters/{matter_id}/owners")
async def add_owner(
    matter_id: str,
    request: Request,
    body: MatterOwnerRequest = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase I (D) — add a co-owner or observer to a matter.

    Co-owners run their own async cycles. Observers read but don't act.
    Primary is changed via PATCH /v1/matters/{id} (which also keeps
    MatterRow.assigned_agent_id in sync); using this endpoint to set
    role=primary works for the bookkeeping but PATCH is preferred for
    primary changes."""
    from cyrenza.matters import add_matter_owner
    matter = await _load_matter_or_404(matter_id, auth, session)

    # Validate the agent exists + tenant-allowed (same path as PATCH).
    registry = request.app.state.agent_registry
    if registry.get(body.agent_id) is None:
        raise HTTPException(
            400, f"Agent '{body.agent_id}' not found in registry",
        )
    from cyrenza.models import TenantRow
    tenant = (await session.execute(
        select(TenantRow).where(TenantRow.id == auth.tenant_id)
    )).scalar_one_or_none()
    enabled_industries = list(getattr(tenant, "enabled_industries", []) or [])
    disabled_agents = list(
        ((tenant.settings if tenant else {}) or {}).get("disabled_agents", [])
        or []
    )
    allowed = {
        a.agent_id for a in registry.get_for_tenant(
            enabled_industries=enabled_industries,
            disabled_agents=disabled_agents,
        )
    }
    if body.agent_id not in allowed:
        raise HTTPException(
            400, f"Agent '{body.agent_id}' is not enabled for your tenant",
        )

    try:
        owner = await add_matter_owner(
            matter=matter, agent_id=body.agent_id, role=body.role,
            db=session,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    await session.commit()
    return {
        "matter_id": matter.id,
        "agent_id": owner.agent_id,
        "role": owner.role,
    }


@router.delete("/matters/{matter_id}/owners/{agent_id}")
async def remove_owner(
    matter_id: str,
    agent_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase I (D) — remove a co-owner or observer. Cannot remove the
    primary owner via this endpoint — use PATCH /v1/matters/{id}
    to reassign + sync first."""
    from cyrenza.matters import remove_matter_owner
    matter = await _load_matter_or_404(matter_id, auth, session)
    removed = await remove_matter_owner(
        matter_id=matter.id, agent_id=agent_id, db=session,
    )
    await session.commit()
    if not removed:
        raise HTTPException(
            400,
            "Owner not found, or removing primary requires PATCH /v1/matters/{id}",
        )
    return {"matter_id": matter.id, "agent_id": agent_id, "removed": True}


@router.get("/users/me/cross-matter-findings")
async def get_user_cross_matter_findings(
    window_days: int = Query(180, ge=7, le=365),
    min_recurrence: int = Query(3, ge=2, le=10),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase I extension — cross-workspace pattern findings for THIS
    user.

    Walks every workspace the user can see (their personal +
    shared they're a member of), applies the user's ethical-wall
    exclusions on each matter, and runs the cross-matter analyser
    on the surviving matter set.

    Privacy contract:
      * Workspace-membership boundary — user only sees matters in
        workspaces they own / are members of.
      * Ethical walls — matters whose entity_id is in the user's
        wall exclusion set are dropped before analysis. A walled
        matter never contributes to a pattern surfaced to this user,
        even when other patterns from the same workspace appear.
      * Single-workspace patterns label with that workspace_id;
        multi-workspace patterns label with ``"cross_workspace"``
        and carry ``evidence.workspaces_involved`` listing each
        contributing workspace.

    Uses semantic clustering for decision-recurrence (paraphrases
    cluster); falls back to exact-text-hash matching when embeddings
    are unavailable (no API key, network failure).
    """
    from cyrenza.matters import analyse_user_cross_workspace
    findings = await analyse_user_cross_workspace(
        user_id=auth.user_id,
        tenant_id=auth.tenant_id,
        db=session,
        window_days=window_days,
        min_recurrence=min_recurrence,
    )
    return {
        "user_id": auth.user_id,
        "window_days": window_days,
        "min_recurrence": min_recurrence,
        "count": len(findings),
        "findings": [f.to_dict() for f in findings],
    }


@router.get("/workspaces/{workspace_id}/cross-matter-findings")
async def get_cross_matter_findings(
    workspace_id: str,
    window_days: int = Query(180, ge=7, le=365),
    min_recurrence: int = Query(3, ge=2, le=10),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase I (E) — cross-matter pattern findings for a workspace.

    Walks recent matters in the workspace, identifies decision
    recurrence, deadline clustering, and blocker recurrence patterns.
    Read-only; no writes. The same analyser also runs nightly via the
    scheduler and persists findings as workspace-scoped memories so
    they surface in matter-anchored chats automatically.

    The user must be a member of the workspace.
    """
    from cyrenza.app_utils import require_workspace_member
    from cyrenza.matters import analyse_workspace
    await require_workspace_member(
        workspace_id, auth, session, min_role="viewer",
    )
    findings = await analyse_workspace(
        workspace_id=workspace_id,
        tenant_id=auth.tenant_id,
        db=session,
        window_days=window_days,
        min_recurrence=min_recurrence,
    )
    return {
        "workspace_id": workspace_id,
        "window_days": window_days,
        "count": len(findings),
        "findings": [f.to_dict() for f in findings],
    }


@router.get("/matters/{matter_id}/kpis")
async def get_matter_kpis(
    matter_id: str,
    window_days: int = Query(30, ge=1, le=365),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase I (A) — engagement-level KPIs for one matter over a
    rolling window.

    Returns activity volume (cycles, surfaces, ack metrics), commitment-
    keeping (follow-on delivery rate), cost (chat + async-work, real
    billing), collaboration (delegations), and error counts. All read
    from the audit log + billing surface; no LLM call.

    The matter must be visible to the requesting user (their personal
    workspace or a shared workspace they're a member of).
    """
    from datetime import datetime, timedelta, timezone

    from cyrenza.matters import compute_matter_kpis

    matter = await _load_matter_or_404(matter_id, auth, session)
    period_start = (
        datetime.now(timezone.utc) - timedelta(days=window_days)
    )
    kpis = await compute_matter_kpis(
        matter=matter, db=session, period_start=period_start,
    )
    return kpis.to_dict()


@router.patch("/matters/{matter_id}")
async def reassign_matter(
    matter_id: str,
    request: Request,
    body: MatterReassignRequest = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase H.5 — reassign the matter's primary owning agent.

    The new ``assigned_agent_id`` becomes the agent who answers every
    chat turn on this matter and runs every async cycle. Validates that
    the target agent exists in the registry and is enabled for the
    tenant; rejects 400 otherwise. The reassignment is immediate —
    every subsequent turn picks up the new owner via the matter-pinned
    routing override in ``cyrenza/pipeline/stream.py::_resolve_agent``.

    Audit: an ``ActivityLogRow`` is written with the change reason so
    "who reassigned this matter, when, and why?" stays answerable.
    """
    matter = await _load_matter_or_404(matter_id, auth, session)

    # Validate the target agent exists and is enabled for this tenant.
    from cyrenza.models import TenantRow
    registry = request.app.state.agent_registry
    target = registry.get(body.assigned_agent_id)
    if target is None:
        raise HTTPException(
            status_code=400,
            detail=f"Agent '{body.assigned_agent_id}' not found in registry",
        )
    tenant = (await session.execute(
        select(TenantRow).where(TenantRow.id == auth.tenant_id)
    )).scalar_one_or_none()
    enabled_industries = list(getattr(tenant, "enabled_industries", []) or [])
    # disabled_agents lives in tenant.settings.disabled_agents (JSON), not as
    # a top-level column. Mirrors how the agents router resolves the allowlist.
    disabled_agents = list(
        ((tenant.settings if tenant else {}) or {}).get("disabled_agents", [])
        or []
    )
    allowed = {
        a.agent_id for a in registry.get_for_tenant(
            enabled_industries=enabled_industries,
            disabled_agents=disabled_agents,
        )
    }
    if body.assigned_agent_id not in allowed:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Agent '{body.assigned_agent_id}' is not enabled for "
                "your tenant"
            ),
        )

    prior_agent = matter.assigned_agent_id
    matter.assigned_agent_id = body.assigned_agent_id
    await session.flush()

    # Audit log — captures who, what, and why.
    try:
        from cyrenza.app_utils import log_activity
        await log_activity(
            auth=auth,
            action="matter_reassigned",
            resource_type="matter",
            resource_id=matter_id,
            details={
                "prior_agent": prior_agent,
                "new_agent": body.assigned_agent_id,
                "reason": body.reason,
            },
            db=session,
        )
    # rationale: audit log best-effort; never block reassignment on a
    # log-write hiccup since the change is recoverable from the row itself
    except Exception:
        pass
    await session.commit()

    return {
        "matter_id": matter_id,
        "prior_agent": prior_agent,
        "assigned_agent_id": body.assigned_agent_id,
        "reason": body.reason,
    }


@router.get("/matters/{matter_id}/conversations")
async def get_matter_conversations(
    matter_id: str,
    limit: int = Query(20, ge=1, le=100),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Conversations linked to this matter, sorted by last-touched
    descending. Powers the cross-conversation matter view in the FE."""
    await _load_matter_or_404(matter_id, auth, session)

    stmt = (
        select(
            MatterConversationLinkRow.conversation_id,
            MatterConversationLinkRow.first_touched_at,
            MatterConversationLinkRow.last_touched_at,
            MatterConversationLinkRow.touch_count,
            ConversationRow.title,
        )
        .join(
            ConversationRow,
            ConversationRow.id == MatterConversationLinkRow.conversation_id,
        )
        .where(MatterConversationLinkRow.matter_id == matter_id)
        .where(MatterConversationLinkRow.tenant_id == auth.tenant_id)
        .order_by(MatterConversationLinkRow.last_touched_at.desc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).all()
    return {
        "matter_id": matter_id,
        "count": len(rows),
        "conversations": [
            {
                "conversation_id": r[0],
                "title": r[4] or "(untitled)",
                "first_touched_at": r[1].isoformat() if r[1] else None,
                "last_touched_at": r[2].isoformat() if r[2] else None,
                "touch_count": r[3] or 0,
            }
            for r in rows
        ],
    }


@router.get("/users/me/proactive-messages")
async def list_user_proactive_messages(
    only_unread: bool = Query(
        True,
        description=(
            "When True (default), return only messages the user hasn't "
            "dismissed. When False, returns the full audit window so "
            "the FE can render a 'recently surfaced' history view."
        ),
    ),
    days: int = Query(
        7, ge=1, le=30,
        description="Lookback window in days. Default 7.",
    ),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase H Week 7+8 — the user's inbox of agent-initiated proactive
    surfaces. Returns ``decision='surfaced_now'`` rows from
    ``agent_initiative_decisions`` for the user's tenant, joined with
    matter metadata so the FE can render each as "Update from your
    agent on <matter name>: <message>".

    The audit row IS the inbox — there is no separate notifications
    table. ``proactive_message_text`` carries the user-facing prose;
    ``decision_reason`` carries the agent's one-sentence rationale;
    ``work_done_summary`` carries the audit-grade summary.

    Week 8: ``acked_at`` filtering — when ``only_unread=true`` (default),
    rows the user has already dismissed via the ack endpoint are
    excluded so the inbox stays clean.
    """
    from datetime import datetime, timedelta, timezone

    from cyrenza.app_utils import list_user_visible_workspace_ids
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Phase H — restrict to workspaces this user can see (their personal
    # workspace + any shared workspaces they're a member of). Without
    # this filter, every user in the tenant would see every other user's
    # personal-workspace matter notifications.
    visible_ws = await list_user_visible_workspace_ids(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        session=session,
    )
    if not visible_ws:
        return {"count": 0, "messages": []}

    stmt = (
        select(
            AgentInitiativeDecisionRow,
            MatterRow.name,
            MatterRow.entity_type,
            MatterRow.entity_id,
        )
        .join(
            MatterRow,
            MatterRow.id == AgentInitiativeDecisionRow.matter_id,
        )
        .where(AgentInitiativeDecisionRow.tenant_id == auth.tenant_id)
        .where(MatterRow.workspace_id.in_(visible_ws))
        .where(AgentInitiativeDecisionRow.decision == "surfaced_now")
        .where(AgentInitiativeDecisionRow.created_at >= cutoff)
    )
    if only_unread:
        stmt = stmt.where(AgentInitiativeDecisionRow.acked_at.is_(None))
    stmt = stmt.order_by(
        AgentInitiativeDecisionRow.created_at.desc()
    ).limit(limit)

    rows = (await session.execute(stmt)).all()
    return {
        "count": len(rows),
        "messages": [
            {
                "decision_id": r[0].id,
                "matter_id": r[0].matter_id,
                "matter_name": r[1],
                "entity_type": r[2],
                "entity_id": r[3],
                "trigger_kind": r[0].trigger_kind,
                "message": r[0].proactive_message_text,
                "summary": r[0].work_done_summary,
                "reason": r[0].decision_reason,
                "channel": r[0].surfaced_via,
                "created_at": r[0].created_at.isoformat(),
                "acked_at": (
                    r[0].acked_at.isoformat() if r[0].acked_at else None
                ),
            }
            for r in rows
        ],
    }


@router.post("/users/me/proactive-messages/{decision_id}/ack")
async def ack_proactive_message(
    decision_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase H Week 8 — dismiss a proactive message from the inbox.

    Updates ``acked_at`` + ``acked_by`` on the audit row. Idempotent —
    re-acking a dismissed message returns 200 with the original ack
    timestamp preserved (we don't overwrite). Returns 404 if the row
    doesn't exist or belongs to a different tenant.
    """
    from datetime import datetime, timezone

    from sqlalchemy import update as sa_update

    row = await session.get(AgentInitiativeDecisionRow, decision_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(status_code=404, detail="Message not found")

    if row.acked_at is None:
        now = datetime.now(timezone.utc)
        await session.execute(
            sa_update(AgentInitiativeDecisionRow)
            .where(AgentInitiativeDecisionRow.id == decision_id)
            .where(AgentInitiativeDecisionRow.acked_at.is_(None))
            .values(acked_at=now, acked_by=auth.user_id)
        )
        await session.commit()
        return {"decision_id": decision_id, "acked_at": now.isoformat()}

    # Coerce naive timestamps to UTC for stable serialization. SQLite
    # round-trips strip tzinfo on some driver paths; Postgres preserves
    # it. Treat the column as UTC by contract.
    acked_at = row.acked_at
    if acked_at is not None and acked_at.tzinfo is None:
        from datetime import timezone as _tz
        acked_at = acked_at.replace(tzinfo=_tz.utc)
    return {
        "decision_id": decision_id,
        "acked_at": acked_at.isoformat(),
        "already_acked": True,
    }


# =============================================================================
# Internal helpers
# =============================================================================


async def _load_matter_or_404(
    matter_id: str, auth: AuthContext, session,
) -> MatterRow:
    stmt = (
        select(MatterRow)
        .where(MatterRow.id == matter_id)
        .where(MatterRow.tenant_id == auth.tenant_id)
    )
    matter = (await session.execute(stmt)).scalar_one_or_none()
    if matter is None:
        raise HTTPException(status_code=404, detail="Matter not found")
    return matter


def _serialize_matter(m: MatterRow) -> dict[str, Any]:
    return {
        "id": m.id,
        "tenant_id": m.tenant_id,
        "workspace_id": m.workspace_id,
        "entity_type": m.entity_type,
        "entity_id": m.entity_id,
        "name": m.name,
        "assigned_agent_id": m.assigned_agent_id,
        "status": m.status,
        "priority": m.priority,
        "closed_at": m.closed_at.isoformat() if m.closed_at else None,
        "async_work_enabled": m.async_work_enabled,
        "proactive_surfacing_enabled": m.proactive_surfacing_enabled,
        "quiet_hours_start_utc": m.quiet_hours_start_utc,
        "quiet_hours_end_utc": m.quiet_hours_end_utc,
        "max_proactive_messages_per_day": m.max_proactive_messages_per_day,
        "last_user_touch_at": m.last_user_touch_at.isoformat()
            if m.last_user_touch_at else None,
        "last_agent_touch_at": m.last_agent_touch_at.isoformat()
            if m.last_agent_touch_at else None,
        "last_proactive_message_at": m.last_proactive_message_at.isoformat()
            if m.last_proactive_message_at else None,
        "created_at": m.created_at.isoformat(),
        "updated_at": m.updated_at.isoformat(),
    }


def _serialize_workplan(w: MatterWorkplanRow | None) -> dict[str, Any] | None:
    if w is None:
        return None
    return {
        "matter_id": w.matter_id,
        "summary": w.summary,
        "next_planned_move": w.next_planned_move,
        "open_items": w.open_items or [],
        "blockers": w.blockers or [],
        "decisions": w.decisions or [],
        "upcoming_deadlines": w.upcoming_deadlines or [],
        "artifacts_produced": w.artifacts_produced or [],
        "delegated_work": w.delegated_work or [],
        "revision": w.revision,
        "created_at": w.created_at.isoformat(),
        "updated_at": w.updated_at.isoformat(),
    }
