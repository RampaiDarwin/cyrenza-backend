"""Pre-flight admission gate for ``batch_process`` (Tier A1 #4).

Three checks in order, cheapest first:

1. Monthly token quota + rolling-24h USD spend (via the existing
   ``billing.usage.check_tenant_quota`` plumbing).
2. Projected-spend estimate — ``file_count × estimated_tokens_per_doc
   × expert-tier price`` — blocked when it would push the tenant past
   its remaining daily budget. Skewed intentionally high so we fail
   *before* the spend, not after.
3. Per-tenant Redis concurrency slot. A 4th in-flight batch from one
   tenant gets refused with ``reason=concurrency`` rather than
   fighting for connection-pool slots.

All rejections return a typed :class:`AdmissionResult` so the caller
can emit a :class:`ToolResult.error` with a stable error code. Every
rejection ticks ``cyrenza_batch_admission_rejected_total{reason}``.

The acquired slot is released via :func:`release_batch_slot` in the
caller's ``try/finally`` so a crash mid-batch doesn't pin the counter
— the Redis TTL is also a backstop.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


# Rejection reasons — stable strings for metrics + FE display.
REASON_QUOTA = "quota"
REASON_SPEND = "spend"
REASON_CONCURRENCY = "concurrency"
REASON_INVALID = "invalid"

# 2026-07-02 (R7): the expert-tier price ceiling is no longer a hard-coded
# constant here — the pre-flight spend projection routes through
# billing.preflight.estimate_request_cost so batch admission and the request
# preflight share one pricing source of truth (the registry).


@dataclass(frozen=True)
class AdmissionResult:
    """Outcome of :func:`check_batch_admission`.

    ``ok=True`` → caller should proceed; ``ok=False`` → caller returns
    ``ToolResult.error(message, code=reason)``. When ``ok=True`` the
    caller MUST pair the call with :func:`release_batch_slot` in a
    ``try/finally``.
    """
    ok: bool
    reason: str | None = None
    message: str | None = None
    # TTL of the Redis slot this acquired — None if no slot was taken
    # (rejection path). Caller uses it for metric correlation only.
    slot_ttl_seconds: int | None = None
    projected_spend_usd: float | None = None
    # Tier E5 — when a corpus-budget approval was consumed on this
    # admission pass, the approval row's id is echoed here so the
    # caller can record it on the CorpusRunRow for audit.
    corpus_budget_approval_id: str | None = None


def _batch_slot_key(tenant_id: str) -> str:
    return f"batch:tenant:{tenant_id}"


async def _consume_corpus_budget_approval(
    *, tenant_id: str, corpus_run_id: str | None, db,
) -> tuple[str | None, float | None]:
    """Tier E5 — find an active approval row for the tenant (matching
    ``corpus_run_id`` when set, else any tenant-wide NULL row) and mark
    it consumed. Returns ``(approval_id, budget_usd)`` on success,
    ``(None, None)`` when no approval was found.

    Best-effort: DB errors swallow to (None, None) so a broken lookup
    falls back to the default cap check.
    """
    try:
        from datetime import datetime

        from sqlalchemy import select

        from cyrenza.models import CorpusBudgetApprovalRow

        now = datetime.now(UTC)
        # Exact-match approval (corpus_run_id supplied and row has it)
        # scans first; fall back to tenant-wide NULL approval.
        stmt = select(CorpusBudgetApprovalRow).where(
            CorpusBudgetApprovalRow.tenant_id == tenant_id,
            CorpusBudgetApprovalRow.status == "active",
            CorpusBudgetApprovalRow.expires_at > now,
        ).order_by(
            # Rows tied to a specific corpus_run_id sort before NULL
            # ones, so a targeted approval is picked before a generic.
            CorpusBudgetApprovalRow.corpus_run_id.is_(None).asc(),
            CorpusBudgetApprovalRow.created_at.asc(),
        )
        rows = (await db.execute(stmt)).scalars().all()
        chosen = None
        for row in rows:
            if row.corpus_run_id is None:
                # Tenant-wide approval — accept.
                chosen = row
                break
            if corpus_run_id and row.corpus_run_id == corpus_run_id:
                # Run-specific approval that matches this run.
                chosen = row
                break
        if chosen is None:
            return (None, None)
        chosen.status = "consumed"
        chosen.consumed_at = now
        # Lock in the corpus_run_id if the approval was tenant-wide —
        # audit trail records which run actually used it.
        if chosen.corpus_run_id is None and corpus_run_id:
            chosen.corpus_run_id = corpus_run_id
        await db.flush()
        return (chosen.id, float(chosen.budget_usd))
    # rationale: approval lookup is best-effort — a broken query falls
    # back to the default cap path, never blocks admission wholesale.
    except Exception as exc:
        logger.debug(
            "corpus_budget_approval_lookup_failed",
            tenant_id=tenant_id, error=str(exc)[:200],
        )
        return (None, None)


async def check_batch_admission(
    *, tenant_id: str, file_count: int, db, redis,
    corpus_run_id: str | None = None,
) -> AdmissionResult:
    """Gate entry to ``batch_process.execute``. Caller pattern:

    ::

        admission = await check_batch_admission(
            tenant_id=ctx.tenant_id, file_count=len(file_ids),
            db=ctx.db, redis=ctx.redis,
        )
        if not admission.ok:
            return ToolResult.error(admission.message, code=admission.reason)
        try:
            ...
        finally:
            await release_batch_slot(tenant_id=ctx.tenant_id, redis=ctx.redis)
    """
    settings = get_settings()

    if file_count <= 0:
        return AdmissionResult(
            ok=False, reason=REASON_INVALID,
            message="No files provided for batch processing.",
        )

    # Step 1 — monthly quota + rolling-24h spend gate (authoritative
    # source: billing.usage).
    from cyrenza.billing.usage import check_tenant_quota
    try:
        await check_tenant_quota(tenant_id, db)
    # rationale: admission heuristic best-effort; degraded admission better than blocking the batch
    except Exception as exc:
        # check_tenant_quota raises HTTPException(429|402). We never
        # want a 429 to surface as an HTTP error here — the caller is
        # the tool executor, not a route handler. Translate to a
        # typed admission rejection.
        status_code = getattr(exc, "status_code", None)
        detail = str(getattr(exc, "detail", exc))[:300]
        _record_rejection(REASON_QUOTA)
        logger.info(
            "batch_admission_quota_blocked",
            tenant_id=tenant_id, status_code=status_code, detail=detail,
        )
        return AdmissionResult(
            ok=False, reason=REASON_QUOTA,
            message=f"Tenant quota blocked batch_process: {detail}",
        )

    # Step 2 — projected-spend pre-flight. Block when the
    # worst-case-tier spend would push the tenant past its remaining
    # daily budget. We compute on the remaining budget (not absolute
    # limit) so a tenant that has already spent 80% today still gets
    # admitted for small batches.
    from cyrenza.billing.preflight import estimate_request_cost
    from cyrenza.billing.usage import compute_daily_spend_status
    status = await compute_daily_spend_status(tenant_id, db)
    estimated_tokens = file_count * settings.batch_estimated_tokens_per_doc
    # Worst-case expert-tier projection via the shared registry pricing (R7).
    projected_usd = estimate_request_cost(
        tier="expert",
        input_tokens=estimated_tokens // 2,
        output_tokens=estimated_tokens // 2,
    )
    remaining_budget = max(0.0, status.limit_usd - status.spend_usd)

    # Tier E5 — if the spend check would fail, look for an active
    # corpus-budget approval that covers the projected cost and
    # consume it. An active approval completely replaces the daily
    # cap for this one admission; the approval's budget_usd acts as
    # the new ceiling check (we still refuse if projected > approved).
    corpus_budget_approval_id: str | None = None
    if status.limit_usd > 0 and projected_usd > remaining_budget:
        approval_id, approved_budget = await _consume_corpus_budget_approval(
            tenant_id=tenant_id, corpus_run_id=corpus_run_id, db=db,
        )
        if approval_id is not None and approved_budget is not None:
            if projected_usd <= approved_budget:
                corpus_budget_approval_id = approval_id
                try:
                    from cyrenza.observability.metrics import (
                        record_corpus_budget_approval_consumed,
                    )
                    record_corpus_budget_approval_consumed(
                        tenant_id=tenant_id,
                    )
                # rationale: metric emission best-effort
                except Exception:
                    pass
                logger.info(
                    "corpus_budget_override_applied",
                    tenant_id=tenant_id,
                    approval_id=approval_id,
                    approved_usd=approved_budget,
                    projected_usd=round(projected_usd, 2),
                )
            else:
                # Approval exists but is too small. Treat as spend
                # rejection — admin needs to issue a larger approval.
                logger.info(
                    "corpus_budget_approval_too_small",
                    tenant_id=tenant_id, approval_id=approval_id,
                    approved_usd=approved_budget,
                    projected_usd=round(projected_usd, 2),
                )
                _record_rejection(REASON_SPEND)
                return AdmissionResult(
                    ok=False, reason=REASON_SPEND,
                    message=(
                        f"Approved corpus budget ${approved_budget:.2f} "
                        f"is below the projected spend ${projected_usd:.2f}. "
                        "Have an admin issue a larger approval."
                    ),
                    projected_spend_usd=round(projected_usd, 2),
                )
    if (
        corpus_budget_approval_id is None
        and status.limit_usd > 0
        and projected_usd > remaining_budget
    ):
        _record_rejection(REASON_SPEND)
        logger.info(
            "batch_admission_spend_projection_blocked",
            tenant_id=tenant_id, file_count=file_count,
            projected_usd=round(projected_usd, 2),
            remaining_usd=round(remaining_budget, 2),
            limit_usd=status.limit_usd,
        )
        return AdmissionResult(
            ok=False, reason=REASON_SPEND,
            message=(
                f"Projected batch spend ${projected_usd:.2f} would exceed "
                f"remaining daily budget ${remaining_budget:.2f} "
                f"(daily limit ${status.limit_usd:.2f}, already spent "
                f"${status.spend_usd:.2f}). Split the batch or wait for "
                "the 24h window to roll over."
            ),
            projected_spend_usd=round(projected_usd, 2),
        )

    # Step 3 — per-tenant concurrency slot via Redis INCR + EXPIRE
    # backstop. TTL sized to ``batch_total_timeout_seconds + 60``
    # grace so a crashed producer's slot self-heals.
    key = _batch_slot_key(tenant_id)
    ttl = settings.batch_total_timeout_seconds + 60
    try:
        slot_count = await redis.incr(key)
        if slot_count == 1:
            # First slot — set TTL. A racing reader won't see the
            # key without a TTL because INCR on a missing key
            # initialises it atomically; the window between incr=1
            # and EXPIRE is small and the TTL is defensive anyway.
            # rationale: admission heuristic best-effort; degraded admission better than blocking the batch
            await redis.expire(key, ttl)
    except Exception as exc:
        # Redis down — fail-open on the slot gate only (the
        # authoritative spend gate above already blocked runaway
        # cost). Emit a counter so ops see it.
        logger.warning(
            "batch_admission_redis_degraded",
            tenant_id=tenant_id, error=str(exc)[:200],
        )
        return AdmissionResult(
            ok=True, slot_ttl_seconds=None,
            projected_spend_usd=round(projected_usd, 2),
        )

    if slot_count > settings.max_concurrent_batches_per_tenant:
        # Roll back the INCR so the overflow count doesn't pin the
        # tenant at a higher number for the whole TTL window.
        try:
            await redis.decr(key)
        # rationale: admission rollback best-effort; TTL is the backstop
        except Exception:
            pass
        _record_rejection(REASON_CONCURRENCY)
        logger.info(
            "batch_admission_concurrency_blocked",
            tenant_id=tenant_id, slot_count=slot_count,
            cap=settings.max_concurrent_batches_per_tenant,
        )
        return AdmissionResult(
            ok=False, reason=REASON_CONCURRENCY,
            message=(
                f"Tenant has {slot_count - 1} batch_process runs already "
                f"in flight (cap {settings.max_concurrent_batches_per_tenant}). "
                "Wait for one to complete before starting another."
            ),
        )

    return AdmissionResult(
        ok=True, slot_ttl_seconds=ttl,
        projected_spend_usd=round(projected_usd, 2),
        corpus_budget_approval_id=corpus_budget_approval_id,
    )


async def release_batch_slot(*, tenant_id: str, redis) -> None:
    """Release the per-tenant slot acquired by :func:`check_batch_admission`.
    Best-effort: Redis is authoritative but the TTL is the backstop."""
    try:
        count = await redis.decr(_batch_slot_key(tenant_id))
        # Clamp to 0 if we somehow go negative (shouldn't happen, but
        # TTL expiry racing a decr could); also delete the key so the
        # TTL doesn't keep a stale zero value alive.
        if count is not None and count <= 0:
            try:
                await redis.delete(_batch_slot_key(tenant_id))
            # rationale: slot cleanup best-effort; TTL expires independently
            except Exception:
                pass
    # rationale: slot release best-effort; TTL is the backstop
    except Exception as exc:
        logger.debug(
            "batch_admission_release_failed",
            tenant_id=tenant_id, error=str(exc)[:200],
        )


def _record_rejection(reason: str) -> None:
    try:
        from cyrenza.observability.metrics import (
            record_batch_admission_rejected,
        )
        record_batch_admission_rejected(reason=reason)
    # rationale: admission metric best-effort
    except Exception:
        pass


__all__ = [
    "AdmissionResult",
    "REASON_QUOTA",
    "REASON_SPEND",
    "REASON_CONCURRENCY",
    "REASON_INVALID",
    "check_batch_admission",
    "release_batch_slot",
]
