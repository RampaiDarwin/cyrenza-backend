"""Tool-invocation audit writer (Tranche 6).

Writes one :class:`~cyrenza.models.ToolInvocationAuditRow` per call to
the high-risk tools. Fire-and-forget from the caller's perspective —
audit failures are never allowed to cascade into tool failures.

Usage (from inside a tool's ``execute``):

::

    from time import perf_counter
    from cyrenza.tools.tool_audit import record_invocation

    start = perf_counter()
    try:
        result = await do_real_work(...)
        await record_invocation(
            ctx=ctx, tool_name="vault_search",
            input_summary={"query": args.get("query", "")[:120], ...},
            duration_ms=int((perf_counter() - start) * 1000),
            outcome="ok",
        )
        return result
    # rationale: tool audit is observability-only; never block on a write failure
    except Exception as e:
        await record_invocation(
            ctx=ctx, tool_name="vault_search",
            input_summary={"query": args.get("query", "")[:120]},
            duration_ms=int((perf_counter() - start) * 1000),
            outcome="hard_fail", error=str(e)[:2000],
        )
        raise

The helper is resilient: if the audit write itself errors (DB flaky,
schema not yet migrated in tests), the caller is not affected.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import delete as sql_delete
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


# Outcome label vocabulary (kept here as the canonical set so callers
# don't drift). New outcomes are fine but should be added here.
OUTCOME_OK = "ok"
OUTCOME_SOFT_FAIL = "soft_fail"            # recoverable (e.g. empty result but tool ran)
OUTCOME_HARD_FAIL = "hard_fail"            # exception / tool could not complete
OUTCOME_REDIRECTED = "redirected_to_batch" # Phase C routing guard fired
OUTCOME_DELEGATION_DEPTH_EXCEEDED = "delegation_depth_exceeded"  # Tranche 7 — delegate_to_agent ceiling hit


async def record_invocation(
    *,
    ctx: Any,
    tool_name: str,
    input_summary: dict,
    duration_ms: int,
    outcome: str,
    error: str | None = None,
    db: AsyncSession | None = None,
) -> None:
    """Write one audit row. Never raises.

    ``ctx`` is the tool-call context — any object with ``.tenant_id``,
    ``.user_id``, and optional ``.conversation_id``, ``.message_id``,
    ``.agent_id`` attributes. We fall back gracefully when fields
    are missing (e.g. background jobs).

    ``db`` override is used by tests that have their own session; the
    default path opens a one-off session against the configured
    engine so audit writes don't compete with the caller's txn.
    """
    try:
        # Lazy import so models.py isn't pulled in during non-DB tests.
        from cyrenza.models import ToolInvocationAuditRow

        tenant_id = _attr(ctx, "tenant_id") or "unknown"
        user_id = _attr(ctx, "user_id") or "unknown"
        conversation_id = _attr(ctx, "conversation_id")
        message_id = _attr(ctx, "message_id")
        agent_id = _attr(ctx, "agent_id")

        row = ToolInvocationAuditRow(
            id=str(uuid.uuid4()),
            tenant_id=str(tenant_id),
            user_id=str(user_id),
            conversation_id=str(conversation_id) if conversation_id else None,
            message_id=str(message_id) if message_id else None,
            agent_id=str(agent_id) if agent_id else None,
            tool_name=tool_name[:64],
            input_summary=_sanitise_input_summary(input_summary),
            duration_ms=max(0, int(duration_ms)),
            outcome=outcome[:20],
            error=error[:2000] if error else None,
        )

        if db is not None:
            db.add(row)
            await db.commit()
        else:
            # Default: open a short-lived session via the configured factory.
            from cyrenza.db import get_session_factory
            factory = get_session_factory()
            async with factory() as session:
                session.add(row)
                await session.commit()

        # Tranche 6: fire the Prometheus recorders from the same hook
        # so metrics and audit rows never drift. Best-effort — metrics
        # failure must not cascade into tool failure.
        try:
            from cyrenza.observability.metrics import (
                record_tool_invocation,
            )
            record_tool_invocation(
                tool_name=tool_name,
                tenant_id=str(tenant_id),
                outcome=outcome,
                duration_seconds=max(0, int(duration_ms)) / 1000.0,
            )
        # rationale: tool audit is observability-only; never block on a write failure
        except Exception:
            pass
    except Exception as e:  # pragma: no cover — audit must never cascade
        logger.warning(
            "tool_audit_write_failed",
            tool_name=tool_name, outcome=outcome, error=str(e)[:200],
        )


def _attr(obj: Any, name: str) -> Any:
    """Safely read an attribute or dict key."""
    if obj is None:
        return None
    if hasattr(obj, name):
        return getattr(obj, name)
    if isinstance(obj, dict):
        return obj.get(name)
    return None


def _sanitise_input_summary(summary: Any) -> dict:
    """Trim oversized strings + reject non-JSON-serialisable values so
    one bad caller can't poison the column. Caps: 64-char keys,
    500-char strings, 50-entry lists, 20-key sub-dicts, 32 top-level
    keys. Inline for tightness — see Tranche 7 cleanup plan."""
    if not isinstance(summary, dict):
        return {"_summary_repr": str(summary)[:500]}
    out: dict = {}
    for k, v in list(summary.items())[:32]:
        key = str(k)[:64]
        if isinstance(v, str):
            out[key] = v[:500]
        elif isinstance(v, (int, float, bool)) or v is None:
            out[key] = v
        elif isinstance(v, (list, tuple)):
            out[key] = [str(x)[:200] for x in list(v)[:50]]
        elif isinstance(v, dict):
            out[key] = {str(dk)[:64]: (dv if isinstance(dv, (int, float, bool, type(None))) else str(dv)[:200])
                        for dk, dv in list(v.items())[:20]}
        else:
            out[key] = str(v)[:500]
    return out


async def sweep_old_audit_rows(db: AsyncSession, *, max_age_hours: int = 48) -> int:
    """Called by the scheduler. Hard-deletes rows older than the
    threshold. Observability data, not business data — no retention
    obligation.
    """
    from cyrenza.models import ToolInvocationAuditRow
    cutoff = datetime.now(UTC) - timedelta(hours=max_age_hours)
    # ``synchronize_session=False`` avoids the ORM evaluator's
    # naive/aware datetime comparison, which tripped on SQLite in
    # tests. PG doesn't care either way — this is faster everywhere.
    result = await db.execute(
        sql_delete(ToolInvocationAuditRow)
        .where(ToolInvocationAuditRow.created_at < cutoff)
        .execution_options(synchronize_session=False)
    )
    await db.commit()
    from cyrenza.db_typing import affected_rows
    count = affected_rows(result)
    if count:
        logger.info("tool_audit_sweep", deleted=count)
    return count
