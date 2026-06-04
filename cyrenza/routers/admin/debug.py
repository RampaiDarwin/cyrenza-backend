"""Debug / ops / metrics endpoints.

Houses the endpoints an operator reaches when a user complains:
  * ``/admin/agents/health``, ``/admin/reindex``, ``/admin/reload-agents``
    — day-to-day ops
  * ``/admin/vault/ingestion-dlq``, ``/admin/vault/ingestion-retry/{id}``
    — dead-letter queue for failed ingestions
  * ``/admin/debug/trace/{stream_id|by-request|by-message}`` — full
    end-to-end turn reconstruction
  * ``/admin/metrics/{failure-rates,cost,watchers,overview,drift}`` —
    Phase B aggregation dashboards
  * ``/admin/review-rollup/{tenant_id}`` — reviewer weekly rollup
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select

from cyrenza.agents.registry import AgentRegistry
from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_admin
from cyrenza.routers.admin._common import require_admin_role

router = APIRouter()


# ===========================================================================
# Day-to-day ops
# ===========================================================================


@router.get("/admin/agents/health")
async def admin_agent_health(
    request_obj: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    from cyrenza.models import UsageEventRow

    registry: AgentRegistry = request_obj.app.state.agent_registry

    agents = []
    for agent in registry.list_all():
        usage_count = (await session.execute(
            select(func.count(UsageEventRow.id)).where(UsageEventRow.agent_id == agent.agent_id)
        )).scalar() or 0

        agents.append({
            "agent_id": agent.agent_id,
            "name": agent.name,
            "industry": agent.industry,
            "archetype": agent.archetype,
            "total_uses": usage_count,
            "status": agent.status,
        })

    return sorted(agents, key=lambda a: a["total_uses"], reverse=True)


@router.post("/admin/reindex")
async def admin_reindex(
    workspace_id: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Re-ingest all indexed documents with current chunking strategy."""
    if auth.role not in ("admin", "super_admin"):
        raise HTTPException(403, "Admin access required")

    from cyrenza.rag.reindex import reindex_all_documents
    summary = await reindex_all_documents(
        tenant_id=auth.tenant_id,
        db=session,
        workspace_id=workspace_id,
    )
    return summary


@router.post("/admin/reload-agents")
async def admin_reload_agents(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
):
    """Reload all agent YAMLs from disk and recompute embedding matrix.

    This is the ONLY safe way to pick up agent YAML changes without a
    process restart. The reload is atomic: a brand-new registry is
    built off to the side, then swapped in all at once, so no in-flight
    request sees a torn state.

    Embeddings are recomputed against the new registry immediately
    after the swap. If the recompute fails (e.g., OpenAI quota), the
    retry loop in routing_pre_and_post takes over — routing falls
    back to deterministic while retries happen in the background.

    Requires `admin` or `super_admin` role. Returns the new agent count,
    the routing_version hash, and the embedding status.
    """
    if auth.role not in ("admin", "super_admin"):
        raise HTTPException(403, "Admin access required")

    registry: AgentRegistry = request.app.state.agent_registry

    loaded, errors = registry.reload()

    try:
        from cyrenza.agents.router import compute_agent_embeddings, get_routing_version
        from cyrenza.agents.routing_pre_and_post import is_embeddings_ready
        from cyrenza.rag.embeddings import embed_batch

        compute_agent_embeddings(registry, embed_fn=embed_batch)
        embeddings_ready = is_embeddings_ready()
        routing_version = get_routing_version()
    # rationale: admin router guard; degrade to typed error response rather than 500
    except Exception as e:  # rationale: embedding subsystem must never block the reload status response
        return {
            "status": "reloaded_with_embedding_failure",
            "loaded": loaded,
            "errors": errors,
            "embeddings_ready": False,
            "embedding_error": str(e)[:300],
        }

    return {
        "status": "reloaded",
        "loaded": loaded,
        "errors": errors,
        "embeddings_ready": embeddings_ready,
        "routing_version": routing_version[:12],
    }


# ===========================================================================
# Ingestion dead-letter queue + manual retry
# ===========================================================================


@router.get("/admin/vault/ingestion-dlq")
async def list_ingestion_dlq(
    limit: int = 50,
    cursor: str | None = None,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List terminal-failure ingestion rows for the caller's tenant.

    Admin / owner only. Returns rows where ``status='dead_letter'``
    (exhausted max_attempts OR hit a hard failure like VaultReadError).
    Cursor is the last row's id from the previous page.
    """
    require_admin_role(auth)
    from cyrenza.models import PendingIngestionRow

    limit = max(1, min(limit, 200))
    stmt = select(PendingIngestionRow).where(
        PendingIngestionRow.tenant_id == auth.tenant_id,
        PendingIngestionRow.status == "dead_letter",
    ).order_by(PendingIngestionRow.updated_at.desc()).limit(limit + 1)
    if cursor:
        stmt = stmt.where(PendingIngestionRow.id < cursor)

    rows = list((await session.execute(stmt)).scalars().all())
    has_more = len(rows) > limit
    rows = rows[:limit]

    return {
        "count": len(rows),
        "has_more": has_more,
        "next_cursor": rows[-1].id if has_more and rows else None,
        "items": [
            {
                "pending_id": r.id,
                "file_id": r.file_id,
                "filename": r.filename,
                "document_type": r.document_type,
                "attempts": r.attempts,
                "retry_count": r.retry_count,
                "last_error": r.last_error,
                "started_at": r.started_at,
                "completed_at": r.completed_at,
                "updated_at": r.updated_at,
            }
            for r in rows
        ],
    }


@router.post("/admin/vault/ingestion-retry/{pending_id}")
async def retry_ingestion(
    pending_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Manually re-queue a dead-letter ingestion row.

    Admin / owner only. Resets ``attempts``, ``retry_count``,
    ``next_retry_at``, and flips the row back to ``status='pending'``.
    Fires the background ingestion task immediately; if the
    underlying problem persists the row will drop back to
    ``dead_letter`` after ``max_attempts``.
    """
    require_admin_role(auth)
    from cyrenza.models import PendingIngestionRow

    row = await session.get(PendingIngestionRow, pending_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Ingestion row not found")
    if row.status != "dead_letter":
        raise HTTPException(
            409,
            f"Ingestion row is in status={row.status!r}; only "
            "'dead_letter' rows can be retried from this endpoint.",
        )
    row.status = "pending"
    row.attempts = 0
    row.retry_count = 0
    row.next_retry_at = None
    row.last_error = None
    row.last_error_detail = None
    row.completed_at = None
    await session.commit()

    from cyrenza.observability.task_manager import spawn as _spawn_task
    from cyrenza.vault.ingestion_task import ingest_vault_file
    _spawn_task("admin_vault_ingest_retry", ingest_vault_file(pending_id=pending_id))

    return {"pending_id": pending_id, "status": "pending"}


# ===========================================================================
# End-to-end request trace
# ===========================================================================


_TRACE_WINDOW_SECONDS = 300


async def _assemble_trace(
    *,
    tenant_id: str,
    routing_row,
    message_ids: list[str],
    conversation_id: str | None,
    session,
) -> dict:
    """Stitch the timeline rows together into a single payload.

    ``routing_row`` is the anchor. ``message_ids`` is the set of
    MessageRow ids we attribute to the turn (pre-filtered to this
    tenant). Downstream rows are filtered by ``message_id`` where the
    column exists and by ``conversation_id`` where it does not.
    """
    from cyrenza.models import (
        ArtifactRow,
        MessageRow,
        ToolInvocationAuditRow,
        UsageEventRow,
    )

    gaps: list[str] = []

    # Messages ----------------------------------------------------------------
    messages_out: list[dict] = []
    if message_ids:
        msg_stmt = (
            select(MessageRow)
            .where(
                MessageRow.tenant_id == tenant_id,
                MessageRow.id.in_(message_ids),
            )
            .order_by(MessageRow.created_at.asc())
        )
        for m in (await session.execute(msg_stmt)).scalars().all():
            content = m.content or ""
            messages_out.append({
                "message_id": m.id,
                "conversation_id": m.conversation_id,
                "role": m.role,
                "agent_id": m.agent_id,
                "model": m.model,
                "content_preview": content[:500],
                "content_length": len(content),
                "stop_reason": m.stop_reason,
                "token_count": m.token_count,
                "thinking_tokens": m.thinking_tokens,
                "tool_call_count": len(m.tool_calls or []),
                "tool_result_count": len(m.tool_results or []),
                "sequence": m.sequence,
                "created_at": m.created_at,
            })

    # Tool invocations --------------------------------------------------------
    tool_invocations_out: list[dict] = []
    if message_ids:
        tool_stmt = (
            select(ToolInvocationAuditRow)
            .where(
                ToolInvocationAuditRow.tenant_id == tenant_id,
                ToolInvocationAuditRow.message_id.in_(message_ids),
            )
            .order_by(ToolInvocationAuditRow.created_at.asc())
        )
        for t in (await session.execute(tool_stmt)).scalars().all():
            tool_invocations_out.append({
                "tool_audit_id": t.id,
                "tool_name": t.tool_name,
                "agent_id": t.agent_id,
                "message_id": t.message_id,
                "duration_ms": t.duration_ms,
                "outcome": t.outcome,
                "error": t.error,
                "input_summary": t.input_summary or {},
                "created_at": t.created_at,
            })
    elif conversation_id is not None:
        gaps.append(
            "No message_ids resolved for this turn; tool_invocation_audit "
            "is keyed by message_id. Tool invocations not included."
        )

    # Artifacts ---------------------------------------------------------------
    artifacts_out: list[dict] = []
    if message_ids:
        art_stmt = (
            select(ArtifactRow)
            .where(
                ArtifactRow.tenant_id == tenant_id,
                ArtifactRow.message_id.in_(message_ids),
            )
            .order_by(ArtifactRow.created_at.asc())
        )
        for a in (await session.execute(art_stmt)).scalars().all():
            artifacts_out.append({
                "artifact_id": a.id,
                "title": a.title,
                "format": a.format,
                "artifact_type": a.artifact_type,
                "audience": a.audience,
                "size_bytes": a.size_bytes,
                "quality_score": a.quality_score,
                "synthesis_model": a.synthesis_model,
                "synthesis_input_tokens": a.synthesis_input_tokens,
                "synthesis_output_tokens": a.synthesis_output_tokens,
                "review_status": a.review_status,
                "review_issues": a.review_issues or [],
                "review_retry_count": a.review_retry_count,
                "reviewed_at": a.reviewed_at,
                "reviewed_by": a.reviewed_by,
                "message_id": a.message_id,
                "created_at": a.created_at,
            })

    # Usage events (LLM calls) ------------------------------------------------
    usage_events_out: list[dict] = []
    if conversation_id:
        from datetime import timedelta as _timedelta
        window_end = routing_row.created_at + _timedelta(seconds=_TRACE_WINDOW_SECONDS)
        usage_stmt = (
            select(UsageEventRow)
            .where(
                UsageEventRow.tenant_id == tenant_id,
                UsageEventRow.conversation_id == conversation_id,
                UsageEventRow.created_at >= routing_row.created_at,
                UsageEventRow.created_at <= window_end,
            )
            .order_by(UsageEventRow.created_at.asc())
        )
        for u in (await session.execute(usage_stmt)).scalars().all():
            usage_events_out.append({
                "usage_event_id": u.id,
                "event_type": u.event_type,
                "agent_id": u.agent_id,
                "model_id": u.model_id,
                "input_tokens": u.input_tokens,
                "output_tokens": u.output_tokens,
                "total_tokens": u.total_tokens,
                "cost_usd": u.cost_usd,
                "created_at": u.created_at,
            })
    else:
        gaps.append(
            "No conversation_id on routing row; usage_events not included."
        )

    # Cost summary ------------------------------------------------------------
    cost_summary = {
        "total_input_tokens": sum(u["input_tokens"] for u in usage_events_out),
        "total_output_tokens": sum(u["output_tokens"] for u in usage_events_out),
        "total_tokens": sum(u["total_tokens"] for u in usage_events_out),
        "total_cost_usd": round(
            sum(u["cost_usd"] for u in usage_events_out), 6,
        ),
        "llm_call_count": len(usage_events_out),
        "models_used": sorted({
            u["model_id"] for u in usage_events_out if u["model_id"]
        }),
    }

    # Routing summary ---------------------------------------------------------
    routing_summary = {
        "routing_audit_id": routing_row.id,
        "stream_id": routing_row.stream_id,
        "selected_agent_id": routing_row.selected_agent_id,
        "routing_source": routing_row.routing_source,
        "routing_confidence": routing_row.routing_confidence,
        "confidence_tier": routing_row.confidence_tier,
        "routing_latency_ms": routing_row.routing_latency_ms,
        "message_preview": routing_row.message_preview,
        "message_length": routing_row.message_length,
        "workspace_industry": routing_row.workspace_industry,
        "attachment_industry_hint": routing_row.attachment_industry_hint,
        "routing_version": routing_row.routing_version,
        "candidates": routing_row.candidates or [],
        "phase_latencies_ms": routing_row.phase_latencies_ms or {},
        "thresholds_snapshot": routing_row.thresholds_snapshot or {},
        "was_overridden": routing_row.was_overridden,
        "created_at": routing_row.created_at,
    }

    return {
        "stream_id": routing_row.stream_id,
        "tenant_id": routing_row.tenant_id,
        "user_id": routing_row.user_id,
        "workspace_id": routing_row.workspace_id,
        "conversation_id": conversation_id,
        "anchor_at": routing_row.created_at,
        "routing": routing_summary,
        "messages": messages_out,
        "tool_invocations": tool_invocations_out,
        "artifacts": artifacts_out,
        "usage_events": usage_events_out,
        "cost_summary": cost_summary,
        "gaps": gaps,
    }


async def _resolve_message_ids_from_conversation(
    *,
    tenant_id: str,
    conversation_id: str,
    anchor_at: datetime,
    session,
) -> list[str]:
    """Pull message_ids attributed to the same turn as the routing decision.

    Messages created between the routing decision and the end of the
    trace window (5 min) belong to this turn. In practice the user's
    message is created just before routing (so we also look back a few
    seconds) and every assistant message falls inside the window.
    """
    from datetime import timedelta as _timedelta

    from cyrenza.models import MessageRow

    lookback_start = anchor_at - _timedelta(seconds=10)
    lookback_end = anchor_at + _timedelta(seconds=_TRACE_WINDOW_SECONDS)
    stmt = (
        select(MessageRow.id)
        .where(
            MessageRow.tenant_id == tenant_id,
            MessageRow.conversation_id == conversation_id,
            MessageRow.created_at >= lookback_start,
            MessageRow.created_at <= lookback_end,
        )
        .order_by(MessageRow.created_at.asc())
    )
    return [r[0] for r in (await session.execute(stmt)).all()]


@router.get("/admin/debug/trace/{stream_id}")
async def admin_debug_trace_by_stream(
    stream_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the full end-to-end timeline for a single SSE stream.

    Entry point: the ``stream_id`` present in every SSE event payload.
    The frontend should expose this id in bug reports and error toasts.

    Tenant-scoped — admin / owner role sees traces for their own tenant
    only. Returns 404 if the stream_id does not exist in this tenant's
    routing_decisions table.
    """
    require_admin_role(auth)

    from cyrenza.models import RoutingDecisionRow

    stmt = (
        select(RoutingDecisionRow)
        .where(
            RoutingDecisionRow.stream_id == stream_id,
            RoutingDecisionRow.tenant_id == auth.tenant_id,
        )
        .order_by(RoutingDecisionRow.created_at.asc())
    )
    routing_row = (await session.execute(stmt)).scalar_one_or_none()
    if routing_row is None:
        raise HTTPException(
            404,
            f"No routing decision found for stream_id={stream_id} in this tenant",
        )

    message_ids: list[str] = []
    if routing_row.conversation_id:
        message_ids = await _resolve_message_ids_from_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=routing_row.conversation_id,
            anchor_at=routing_row.created_at,
            session=session,
        )

    return await _assemble_trace(
        tenant_id=auth.tenant_id,
        routing_row=routing_row,
        message_ids=message_ids,
        conversation_id=routing_row.conversation_id,
        session=session,
    )


@router.get("/admin/debug/trace/by-request/{request_id}")
async def admin_debug_trace_by_request(
    request_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the trace for an HTTP request_id.

    The ASGI middleware returns ``x-request-id`` in every response
    header. Users copy it from an error toast or support interaction;
    operators paste it here to reach the same timeline as the
    stream_id / message_id paths.

    Rows written before migration 031 do not have ``request_id``
    populated; looking up by request_id only resolves turns that ran
    after the column was added. In that case this returns 404 and the
    operator should fall back to the ``by-message`` or stream_id path.
    """
    require_admin_role(auth)

    from cyrenza.models import RoutingDecisionRow

    stmt = (
        select(RoutingDecisionRow)
        .where(
            RoutingDecisionRow.request_id == request_id,
            RoutingDecisionRow.tenant_id == auth.tenant_id,
        )
        .order_by(RoutingDecisionRow.created_at.asc())
    )
    routing_row = (await session.execute(stmt)).scalar_one_or_none()
    if routing_row is None:
        raise HTTPException(
            404,
            f"No routing decision found for request_id={request_id} in "
            "this tenant (pre-migration-031 rows lack request_id; try "
            "the by-message or stream_id path)",
        )

    message_ids: list[str] = []
    if routing_row.conversation_id:
        message_ids = await _resolve_message_ids_from_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=routing_row.conversation_id,
            anchor_at=routing_row.created_at,
            session=session,
        )

    return await _assemble_trace(
        tenant_id=auth.tenant_id,
        routing_row=routing_row,
        message_ids=message_ids,
        conversation_id=routing_row.conversation_id,
        session=session,
    )


@router.get("/admin/debug/trace/by-message/{message_id}")
async def admin_debug_trace_by_message(
    message_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the same trace payload keyed on a message_id instead.

    Operators usually receive a ``message_id`` from user complaints
    ("the answer to this message was wrong") without the accompanying
    stream_id. This resolves the routing decision via conversation_id +
    timestamp proximity, then assembles the same timeline as the
    stream_id path. 404 if the message does not belong to the caller's
    tenant.
    """
    require_admin_role(auth)

    from cyrenza.models import MessageRow, RoutingDecisionRow

    msg_stmt = select(MessageRow).where(
        MessageRow.id == message_id,
        MessageRow.tenant_id == auth.tenant_id,
    )
    msg = (await session.execute(msg_stmt)).scalar_one_or_none()
    if msg is None:
        raise HTTPException(
            404,
            f"No message found for message_id={message_id} in this tenant",
        )

    routing_stmt = (
        select(RoutingDecisionRow)
        .where(
            RoutingDecisionRow.tenant_id == auth.tenant_id,
            RoutingDecisionRow.conversation_id == msg.conversation_id,
            RoutingDecisionRow.created_at <= msg.created_at,
        )
        .order_by(RoutingDecisionRow.created_at.desc())
        .limit(1)
    )
    routing_row = (await session.execute(routing_stmt)).scalar_one_or_none()
    if routing_row is None:
        raise HTTPException(
            404,
            f"No routing decision precedes message_id={message_id} in "
            f"conversation {msg.conversation_id}",
        )

    message_ids = await _resolve_message_ids_from_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=msg.conversation_id,
        anchor_at=routing_row.created_at,
        session=session,
    )

    return await _assemble_trace(
        tenant_id=auth.tenant_id,
        routing_row=routing_row,
        message_ids=message_ids,
        conversation_id=msg.conversation_id,
        session=session,
    )


# ===========================================================================
# Phase B — observability dashboards
# ===========================================================================


@router.get("/admin/metrics/failure-rates")
async def admin_metrics_failure_rates(
    window: str = Query("24h", pattern="^(24h|7d)$"),
    tenant_id: str | None = Query(None),
    agent_id: str | None = Query(None),
    tool_name: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Per-(tenant, agent, tool) failure rate. Answers B1."""
    require_admin(auth)
    from dataclasses import asdict

    from cyrenza.observability.rollups import compute_failure_rates

    response = await compute_failure_rates(
        session,
        tenant_id=tenant_id,
        agent_id=agent_id,
        tool_name=tool_name,
        window=window,  # type: ignore[arg-type]
    )
    return {
        "window": response.window,
        "generated_at": response.generated_at,
        "rows": [asdict(r) for r in response.rows],
    }


@router.get("/admin/metrics/cost")
async def admin_metrics_cost(
    tenant_id: str | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Per-tenant daily cost rollup with model breakdown. Answers B2.

    Omit ``tenant_id`` for the all-tenants view.
    """
    require_admin(auth)
    from dataclasses import asdict

    from cyrenza.observability.rollups import compute_cost_rollup

    rollups = await compute_cost_rollup(
        session, tenant_id=tenant_id, days=days,
    )
    return {"days": days, "rows": [asdict(r) for r in rollups]}


@router.get("/admin/metrics/watchers")
async def admin_metrics_watchers(
    tenant_id: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Per-watcher firing audit. Flags watchers firing > 10x/7d as hot
    tuning candidates. Answers B4."""
    require_admin(auth)
    from dataclasses import asdict

    from cyrenza.observability.rollups import compute_watcher_audit

    rows = await compute_watcher_audit(session, tenant_id=tenant_id)
    return {"rows": [asdict(r) for r in rows]}


@router.get("/admin/metrics/overview")
async def admin_metrics_overview(
    tenant_id: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """One-screen tenant-health summary. Phase B exit criteria:
    **which tenants are happy, what they cost, what regressed.**"""
    require_admin(auth)
    from dataclasses import asdict

    from cyrenza.observability.rollups import compute_tenant_overview

    rows = await compute_tenant_overview(session, tenant_id=tenant_id)
    return {"rows": [asdict(r) for r in rows]}


# ===========================================================================
# Phase B3 — agent behavioural drift
# ===========================================================================


@router.get("/admin/metrics/drift")
async def admin_metrics_drift(
    active_only: bool = Query(True),
    agent_id: str | None = Query(None),
    severity: str | None = Query(None, pattern="^(warning|critical)$"),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List drift alerts. Default: only unacknowledged ones."""
    require_admin(auth)
    from cyrenza.models import AgentBehaviorDriftAlertRow

    stmt = select(AgentBehaviorDriftAlertRow).order_by(
        AgentBehaviorDriftAlertRow.detected_at.desc(),
    )
    if active_only:
        stmt = stmt.where(AgentBehaviorDriftAlertRow.acknowledged_at.is_(None))
    if agent_id:
        stmt = stmt.where(AgentBehaviorDriftAlertRow.agent_id == agent_id)
    if severity:
        stmt = stmt.where(AgentBehaviorDriftAlertRow.severity == severity)

    rows = (await session.execute(stmt)).scalars().all()
    return {
        "rows": [
            {
                "id": r.id,
                "agent_id": r.agent_id,
                "tenant_id": r.tenant_id,
                "metric_name": r.metric_name,
                "baseline_value": r.baseline_value,
                "current_value": r.current_value,
                "delta_pct": r.delta_pct,
                "severity": r.severity,
                "detected_at": r.detected_at,
                "updated_at": r.updated_at,
                "acknowledged_at": r.acknowledged_at,
                "acknowledged_by": r.acknowledged_by,
            }
            for r in rows
        ],
    }


@router.post("/admin/metrics/drift/{alert_id}/ack")
async def admin_metrics_drift_ack(
    alert_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Acknowledge a drift alert. Dashboards hide ack'd alerts by
    default (``?active_only=true`` on the list endpoint)."""
    require_admin(auth)
    from cyrenza.observability.drift import acknowledge_alert

    ok = await acknowledge_alert(session, alert_id=alert_id, user_id=auth.user_id)
    if not ok:
        raise HTTPException(404, f"No active drift alert with id={alert_id}")
    return {"ok": True, "alert_id": alert_id}


@router.get("/admin/metrics/drift/baselines")
async def admin_metrics_drift_baselines(
    agent_id: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List per-agent baselines — useful for tuning thresholds and
    for confirming the weekly recompute job ran."""
    require_admin(auth)
    from cyrenza.models import AgentBehaviorBaselineRow

    stmt = select(AgentBehaviorBaselineRow)
    if agent_id:
        stmt = stmt.where(AgentBehaviorBaselineRow.agent_id == agent_id)
    stmt = stmt.order_by(AgentBehaviorBaselineRow.agent_id)
    rows = (await session.execute(stmt)).scalars().all()
    return {
        "rows": [
            {
                "agent_id": r.agent_id,
                "tool_mix": r.tool_mix_json,
                "failure_rate_pct": r.failure_rate_pct,
                "artifact_success_rate_pct": r.artifact_success_rate_pct,
                "sample_size": r.sample_size,
                "window_days": r.window_days,
                "computed_at": r.computed_at,
            }
            for r in rows
        ],
    }


# ===========================================================================
# Circuit breaker break-glass
# ===========================================================================


@router.get("/admin/circuit-breakers")
async def admin_list_circuit_breakers(
    auth: AuthContext = Depends(get_current_user),
):
    """List every registered circuit breaker with its current state.

    Admin / owner only. Operators use this to see which providers are
    currently tripped before using the POST action endpoint to force a
    state change.
    """
    require_admin(auth)
    from cyrenza.observability.circuit_breaker import list_breakers
    return {"breakers": list_breakers()}


@router.post("/admin/circuit-breakers/{name}/{action}")
async def admin_force_circuit_breaker(
    name: str,
    action: str,
    auth: AuthContext = Depends(get_current_user),
):
    """Force a circuit breaker into a specific state.

    ``action`` ∈ ``{close, open, half-open, reset}``. Use when automated
    recovery isn't enough — e.g. force ``open`` to drain traffic from a
    known-bad provider before the failure-threshold fires, or force
    ``close`` to bypass an erroneously-opened breaker after fixing the
    upstream issue.

    Admin / owner only. Action is logged to the structured log + metric.
    """
    require_admin(auth)
    from cyrenza.observability.circuit_breaker import (
        CircuitState,
        _breakers,
    )

    breaker = _breakers.get(name)
    if breaker is None:
        raise HTTPException(
            404,
            f"No circuit breaker named {name!r}. Call GET "
            "/admin/circuit-breakers to list registered breakers.",
        )

    action_map = {
        "close": CircuitState.CLOSED,
        "open": CircuitState.OPEN,
        "half-open": CircuitState.HALF_OPEN,
    }
    if action == "reset":
        breaker.reset()
        return {"name": name, "action": "reset", "new_state": "CLOSED"}
    if action not in action_map:
        raise HTTPException(
            422,
            f"Unknown action {action!r}. Use close | open | half-open | reset.",
        )

    breaker.force_state(action_map[action])
    return {
        "name": name,
        "action": action,
        "new_state": action_map[action].name,
    }


# ===========================================================================
# T12.P6 — reviewer weekly rollup
# ===========================================================================


@router.get("/admin/review-rollup/{tenant_id}")
async def admin_review_rollup(
    tenant_id: str,
    limit: int = Query(12, ge=1, le=52),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Read the persisted weekly reviewer rollups for a tenant.

    Dashboards chart pass rate + failure-class distribution over time
    so a reviewer regression is visible immediately.

    ``limit`` caps the number of windows returned (most recent first);
    default 12 weeks ≈ one quarter.
    """
    require_admin(auth)
    from cyrenza.models import ArtifactReviewRollupRow

    stmt = (
        select(ArtifactReviewRollupRow)
        .where(ArtifactReviewRollupRow.tenant_id == tenant_id)
        .order_by(ArtifactReviewRollupRow.window_start.desc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return {
        "tenant_id": tenant_id,
        "rows": [
            {
                "id": r.id,
                "reviewer_model": r.reviewer_model,
                "window_start": r.window_start,
                "window_end": r.window_end,
                "total_reviews": r.total_reviews,
                "passed_count": r.passed_count,
                "failed_count": r.failed_count,
                "not_reviewed_count": r.not_reviewed_count,
                "blocking_issues": r.blocking_issues,
                "major_issues": r.major_issues,
                "minor_issues": r.minor_issues,
                "failure_class_distribution": (
                    r.failure_class_distribution or {}
                ),
            }
            for r in rows
        ],
    }


# ===========================================================================
# Gate 9 — chat-path reviewer admin endpoints (2026-05-11)
# ===========================================================================


@router.get("/admin/chat-reviewer/flagged-messages")
async def admin_chat_reviewer_flagged_messages(
    tenant_id: str = Query(..., min_length=1),
    limit: int = Query(50, ge=1, le=200),
    since_hours: int = Query(168, ge=1, le=720),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List recent assistant messages flagged by the chat-path reviewer.

    The chat reviewer writes its verdict to ``MessageRow.metadata_``
    under the ``chat_review`` key. This endpoint returns rows where
    that field exists and the review_status is ``failed`` (one or
    more issues found). Used by the admin dashboard to surface
    systemic issues per agent / tenant.

    Filters:
      * ``tenant_id`` — required, scopes the query.
      * ``since_hours`` — look-back window, default 7 days (168h).
      * ``limit`` — page size, default 50, max 200.

    Returns: ``{rows: [{message_id, conversation_id, agent_id,
    created_at, review_status, issues}], total}``.
    """
    require_admin(auth)
    from datetime import timedelta

    from sqlalchemy import and_

    from cyrenza.models import MessageRow

    cutoff = datetime.utcnow() - timedelta(hours=since_hours)

    stmt = (
        select(MessageRow)
        .where(
            and_(
                MessageRow.tenant_id == tenant_id,
                MessageRow.role == "assistant",
                MessageRow.created_at >= cutoff,
                # Postgres JSONB: "has key" via the ?-operator. SQLA
                # exposes it as ``.has_key`` on the comparator.
                MessageRow.metadata_["chat_review"].isnot(None),
            )
        )
        .order_by(MessageRow.created_at.desc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).scalars().all()

    out: list[dict] = []
    for r in rows:
        verdict = (r.metadata_ or {}).get("chat_review") or {}
        # Only surface rows that actually FAILED — the metadata may
        # also carry passed/not_reviewed verdicts as a side-effect of
        # the same writer, and admin dashboards focus on failures.
        if verdict.get("review_status") != "failed":
            continue
        out.append({
            "message_id": r.id,
            "conversation_id": r.conversation_id,
            "agent_id": r.agent_id,
            "created_at": r.created_at,
            "review_status": verdict.get("review_status"),
            "judge_model": verdict.get("judge_model"),
            "issues": verdict.get("issues", []),
        })

    return {
        "tenant_id": tenant_id,
        "since_hours": since_hours,
        "total": len(out),
        "rows": out,
    }


@router.get("/admin/quality-overview")
async def admin_quality_overview(
    tenant_id: str = Query(..., min_length=1),
    since_hours: int = Query(168, ge=1, le=720),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Aggregate quality signal across all discipline layers — for the
    operator dashboard that answers "is the platform getting better
    or worse this week?".

    Pulls together:
      * Chat-reviewer verdicts (per-agent pass/fail/issues from
        MessageRow.metadata_['chat_review']).
      * Artifact reviewer pass/fail rates per agent (from
        ArtifactRow.metadata_['review_status']).
      * Counts of messages per agent (denominator for ratios).
      * Top issue classes for the period.

    The endpoint is intentionally a flat read: each panel of the
    dashboard maps to a top-level key here. No nested-query magic;
    just two SELECTs and Python aggregation. Cheap to run, cheap
    to read, cheap to extend.
    """
    require_admin(auth)
    from datetime import timedelta

    from sqlalchemy import and_

    from cyrenza.models import ArtifactRow, MessageRow

    cutoff = datetime.utcnow() - timedelta(hours=since_hours)

    # --- Chat-reviewer side ---
    chat_stmt = (
        select(MessageRow.agent_id, MessageRow.metadata_)
        .where(
            and_(
                MessageRow.tenant_id == tenant_id,
                MessageRow.role == "assistant",
                MessageRow.created_at >= cutoff,
            )
        )
    )
    chat_rows = (await session.execute(chat_stmt)).all()

    chat_by_agent: dict[str, dict[str, int]] = {}
    chat_issue_classes: dict[str, int] = {}
    chat_totals = {
        "messages_total": 0,
        "reviewed": 0,
        "passed": 0,
        "failed": 0,
        "not_reviewed": 0,
    }
    for agent_id, meta in chat_rows:
        chat_totals["messages_total"] += 1
        a = agent_id or "unknown"
        if a not in chat_by_agent:
            chat_by_agent[a] = {
                "messages_total": 0, "reviewed": 0,
                "passed": 0, "failed": 0,
            }
        chat_by_agent[a]["messages_total"] += 1
        verdict = (meta or {}).get("chat_review") if isinstance(meta, dict) else None
        if not isinstance(verdict, dict):
            continue
        chat_totals["reviewed"] += 1
        chat_by_agent[a]["reviewed"] += 1
        status = verdict.get("review_status", "not_reviewed")
        if status == "passed":
            chat_totals["passed"] += 1
            chat_by_agent[a]["passed"] += 1
        elif status == "failed":
            chat_totals["failed"] += 1
            chat_by_agent[a]["failed"] += 1
        else:
            chat_totals["not_reviewed"] += 1
        for issue in verdict.get("issues") or []:
            cls = issue.get("issue_class") or "unknown"
            chat_issue_classes[cls] = chat_issue_classes.get(cls, 0) + 1

    # --- Artifact-reviewer side ---
    art_stmt = (
        select(ArtifactRow.agent_id, ArtifactRow.metadata_)
        .where(
            and_(
                ArtifactRow.tenant_id == tenant_id,
                ArtifactRow.created_at >= cutoff,
            )
        )
    )
    art_rows = (await session.execute(art_stmt)).all()

    art_by_agent: dict[str, dict[str, int]] = {}
    art_totals = {
        "artifacts_total": 0,
        "passed": 0,
        "failed": 0,
        "not_reviewed": 0,
    }
    for agent_id, meta in art_rows:
        art_totals["artifacts_total"] += 1
        a = agent_id or "unknown"
        if a not in art_by_agent:
            art_by_agent[a] = {
                "artifacts_total": 0, "passed": 0,
                "failed": 0, "not_reviewed": 0,
            }
        art_by_agent[a]["artifacts_total"] += 1
        status = (meta or {}).get("review_status") if isinstance(meta, dict) else None
        if status == "passed":
            art_totals["passed"] += 1
            art_by_agent[a]["passed"] += 1
        elif status == "failed":
            art_totals["failed"] += 1
            art_by_agent[a]["failed"] += 1
        else:
            art_totals["not_reviewed"] += 1
            art_by_agent[a]["not_reviewed"] += 1

    return {
        "tenant_id": tenant_id,
        "since_hours": since_hours,
        "chat": {
            "totals": chat_totals,
            "by_agent": chat_by_agent,
            "issue_classes": chat_issue_classes,
        },
        "artifact": {
            "totals": art_totals,
            "by_agent": art_by_agent,
        },
    }


@router.get("/admin/chat-reviewer/stats")
async def admin_chat_reviewer_stats(
    tenant_id: str = Query(..., min_length=1),
    since_hours: int = Query(168, ge=1, le=720),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Aggregate stats for the chat-path reviewer: pass/fail counts
    per agent, issue-class distribution, judge-model split.

    Aggregates across MessageRow.metadata_['chat_review'] for the
    tenant in the look-back window. Lower-cardinality complement to
    the per-message endpoint — useful for trend charts.

    The aggregation runs in Python (post-fetch) rather than as a
    SQL JSONB query because the rollup is small (≤ few thousand
    rows in a typical week) and the JSONB path-expressions cross
    too many keys for SQL to be cleaner than Python.
    """
    require_admin(auth)
    from datetime import timedelta

    from sqlalchemy import and_

    from cyrenza.models import MessageRow

    cutoff = datetime.utcnow() - timedelta(hours=since_hours)

    stmt = (
        select(MessageRow.agent_id, MessageRow.metadata_)
        .where(
            and_(
                MessageRow.tenant_id == tenant_id,
                MessageRow.role == "assistant",
                MessageRow.created_at >= cutoff,
                MessageRow.metadata_["chat_review"].isnot(None),
            )
        )
    )
    rows = (await session.execute(stmt)).all()

    by_agent: dict[str, dict[str, int]] = {}
    by_issue_class: dict[str, int] = {}
    by_severity: dict[str, int] = {0: 0, "major": 0, "minor": 0}
    judge_models: dict[str, int] = {}
    totals = {"passed": 0, "failed": 0, "not_reviewed": 0}

    for agent_id, meta in rows:
        verdict = (meta or {}).get("chat_review") or {}
        status = verdict.get("review_status", "not_reviewed")
        totals[status] = totals.get(status, 0) + 1
        judge_models[verdict.get("judge_model", "unknown")] = (
            judge_models.get(verdict.get("judge_model", "unknown"), 0) + 1
        )
        a = agent_id or "unknown"
        if a not in by_agent:
            by_agent[a] = {"passed": 0, "failed": 0, "not_reviewed": 0}
        by_agent[a][status] = by_agent[a].get(status, 0) + 1
        for issue in verdict.get("issues") or []:
            cls = issue.get("issue_class") or "unknown"
            sev = issue.get("severity") or "minor"
            by_issue_class[cls] = by_issue_class.get(cls, 0) + 1
            by_severity[sev] = by_severity.get(sev, 0) + 1

    return {
        "tenant_id": tenant_id,
        "since_hours": since_hours,
        "totals": totals,
        "by_agent": by_agent,
        "by_issue_class": by_issue_class,
        "by_severity": {
            k: v for k, v in by_severity.items()
            if isinstance(k, str)
        },
        "judge_models": judge_models,
    }
