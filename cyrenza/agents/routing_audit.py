"""
Fire-and-forget persistence of routing decisions to the audit table.

Writes never block the routing path. Errors are logged but do not fail
the request. The write is scheduled via asyncio.create_task AFTER the
RouteDecision has been returned to the caller, so audit latency never
appears in user-visible routing latency.

Call path:

  router returns RouteDecision
      ↓
  caller calls persist_routing_decision(...)
      ↓
  asyncio.create_task(_write_routing_decision(...))
      ↓
  (caller continues immediately)
      ↓
  (background) _write_routing_decision opens a new session, inserts,
  commits, logs errors. Uses its own session — does NOT share with the
  routing request's session to avoid transaction ordering issues.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class RoutingAuditRecord:
    """Everything we need to write one row of routing_decisions."""

    tenant_id: str
    stream_id: str
    # HTTP-level request id from the ASGI middleware. Optional because
    # some call sites (background jobs, eval harness) don't have one.
    request_id: str | None
    user_id: str | None
    workspace_id: str | None
    conversation_id: str | None

    message_hash: str
    message_preview: str | None
    message_length: int

    selected_agent_id: str
    routing_source: str
    routing_confidence: float
    routing_latency_ms: float
    confidence_tier: str

    workspace_industry: str | None
    attachment_industry_hint: str | None
    routing_version: str | None

    candidates: list  # top-K [{agent_id, score, industry}]
    phase_latencies_ms: dict
    thresholds_snapshot: dict


async def _write_routing_decision(record: RoutingAuditRecord) -> None:
    """Background task: insert one routing_decisions row.

    Uses a fresh session obtained via cyrenza.db.get_session(). Swallows
    all exceptions (they're audit-level; failing to write should NEVER
    fail the user request).
    """
    try:
        from cyrenza.db import get_session
        from cyrenza.models import RoutingDecisionRow

        async for session in get_session():
            try:
                row = RoutingDecisionRow(
                    tenant_id=record.tenant_id,
                    stream_id=record.stream_id,
                    request_id=record.request_id,
                    user_id=record.user_id,
                    workspace_id=record.workspace_id,
                    conversation_id=record.conversation_id,
                    message_hash=record.message_hash,
                    message_preview=record.message_preview,
                    message_length=record.message_length,
                    selected_agent_id=record.selected_agent_id,
                    routing_source=record.routing_source,
                    routing_confidence=record.routing_confidence,
                    routing_latency_ms=record.routing_latency_ms,
                    confidence_tier=record.confidence_tier,
                    workspace_industry=record.workspace_industry,
                    attachment_industry_hint=record.attachment_industry_hint,
                    routing_version=record.routing_version,
                    candidates=record.candidates,
                    phase_latencies_ms=record.phase_latencies_ms,
                    thresholds_snapshot=record.thresholds_snapshot,
                )
                session.add(row)
                await session.commit()
                return
            # rationale: routing audit is observability-only; never block the request on a write failure
            except Exception as e:
                logger.warning(
                    "routing_audit_write_failed",
                    error=str(e)[:200],
                    tenant_id=record.tenant_id,
                    agent_id=record.selected_agent_id,
                )
                try:
                    await session.rollback()
                # rationale: routing audit is observability-only; never block the request on a write failure
                except Exception:
                    pass
                return
    # rationale: routing audit is observability-only; never block the request on a write failure
    except Exception as e:
        # Session acquisition itself failed (DB down, config missing).
        # Not worth failing the request over.
        logger.debug("routing_audit_session_failed", error=str(e)[:200])


def persist_routing_decision(record: RoutingAuditRecord) -> None:
    """Schedule a fire-and-forget write of a routing decision.

    Call from the main routing pipeline AFTER the decision has been
    returned. This function MUST NOT be awaited — it creates a
    background task and returns immediately. If there's no running
    event loop (e.g., in tests), the write is silently skipped.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        # No event loop -- we're being called from sync context.
        # Audit is best-effort; just skip.
        return

    # Run under the task manager so a write failure ticks
    # cyrenza_background_task_failed_total instead of disappearing.
    from cyrenza.observability.task_manager import spawn as _spawn_task
    _spawn_task(
        f"routing_audit:{getattr(record, 'stream_id', None) or 'no-stream'}",
        _write_routing_decision(record),
    )


async def mark_decision_overridden(
    tenant_id: str,
    stream_id: str,
    previous_agent_id: str,
) -> None:
    """
    Mark a previous routing decision as overridden when the user picked
    a different agent on the next turn.

    Called when a subsequent request in the same conversation has an
    explicit `agent_id` that differs from what routing chose last time.
    Used for ground-truth feedback in the quality regression suite.
    """
    try:
        from sqlalchemy import and_, select

        from cyrenza.db import get_session
        from cyrenza.models import RoutingDecisionRow

        async for session in get_session():
            try:
                stmt = (
                    select(RoutingDecisionRow)
                    .where(
                        and_(
                            RoutingDecisionRow.tenant_id == tenant_id,
                            RoutingDecisionRow.stream_id == stream_id,
                            RoutingDecisionRow.selected_agent_id == previous_agent_id,
                        )
                    )
                    .limit(1)
                )
                row = (await session.execute(stmt)).scalar_one_or_none()
                if row:
                    row.was_overridden = True
                    await session.commit()
                return
            # rationale: routing audit is observability-only; never block the request on a write failure
            except Exception as e:
                logger.debug(
                    "routing_audit_override_mark_failed",
                    error=str(e)[:200],
                )
                try:
                    await session.rollback()
                # rationale: routing audit is observability-only; never block the request on a write failure
                except Exception:
                    pass
                return
    # rationale: routing audit is observability-only; never block the request on a write failure
    except Exception:
        pass
