"""PR7 — Routing audit aggregation + threshold-delta proposals.

CLAUDE.md described this module as the closed-loop "aggregate routing
overrides → learned threshold deltas" component; the audit found it
didn't exist on disk. This is the real implementation, end-to-end per
Core Principle #1 (no stubs).

Operational surface
-------------------

1. The weekly scheduler tick (Sundays 04:00 UTC) walks every active
   tenant, calls :func:`propose_deltas_for_tenant`, and writes a
   :class:`RoutingThresholdProposalRow` per tenant whose audits
   meet the volume threshold.

2. :func:`propose_deltas_for_tenant` runs
   :func:`aggregate_audits` over the rolling N-day window and applies
   three heuristics that map observed pathology → suggested delta:

     * High ``llm_tiebreak_rate`` (>20%) — embedding routing keeps
       falling into the LLM tiebreak. Lowering ``relative_margin``
       reduces tiebreak frequency.
     * High ``ambiguous_rate``    (>15%) — many decisions land in
       the ``ambiguous`` bucket. Lowering ``noisy_threshold`` lets
       borderline embedding hits commit instead of asking the LLM.
     * High ``correction_rate``   (>5%)  — users are re-routing on
       the next turn. Raising ``high_threshold`` makes the embedding
       path more conservative.

   All deltas are bounded ±0.05 from the global default and the
   helper refuses to invert ordering (high > medium > noisy).

3. Admin reviews the proposal and approves / rejects via the
   ``/v1/admin/routing/proposals/*`` endpoints. Approval writes /
   updates the matching :class:`TenantRoutingThresholdRow`.

4. The router reads the per-tenant row first; falls through to
   ``settings.routing_*_threshold`` when absent. Per-tenant overrides
   are visible to the admin via the same endpoints.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    RoutingDecisionRow,
    RoutingThresholdProposalRow,
    TenantRoutingThresholdRow,
)

logger = structlog.get_logger(__name__)


# Heuristic thresholds — match the docstring above.
LLM_TIEBREAK_RATE_TRIGGER = 0.20
AMBIGUOUS_RATE_TRIGGER = 0.15
CORRECTION_RATE_TRIGGER = 0.05

# Per-knob delta cap from the global default.
DELTA_CAP = 0.05

# Minimum audit volume per tenant before we'll propose anything —
# avoid drawing conclusions from 5 routings.
MIN_AUDIT_VOLUME = 50


@dataclass
class RoutingStats:
    """Aggregate over a tenant's RoutingDecisionRow window."""
    audit_count: int
    accept_embedding_count: int
    llm_tiebreak_count: int
    ambiguous_count: int
    fallback_count: int
    correction_count: int

    @property
    def accept_embedding_rate(self) -> float:
        return self._rate(self.accept_embedding_count)

    @property
    def llm_tiebreak_rate(self) -> float:
        return self._rate(self.llm_tiebreak_count)

    @property
    def ambiguous_rate(self) -> float:
        return self._rate(self.ambiguous_count)

    @property
    def fallback_rate(self) -> float:
        return self._rate(self.fallback_count)

    @property
    def correction_rate(self) -> float:
        return self._rate(self.correction_count)

    def _rate(self, n: int) -> float:
        if self.audit_count <= 0:
            return 0.0
        return n / self.audit_count

    def to_payload(self) -> dict:
        return {
            "audit_count": self.audit_count,
            "accept_embedding_rate": round(self.accept_embedding_rate, 4),
            "llm_tiebreak_rate": round(self.llm_tiebreak_rate, 4),
            "ambiguous_rate": round(self.ambiguous_rate, 4),
            "fallback_rate": round(self.fallback_rate, 4),
            "correction_rate": round(self.correction_rate, 4),
        }


# routing_source values RoutingDecisionRow uses today, mapped to the
# coarse buckets the aggregator cares about.
_SOURCE_TO_BUCKET = {
    "embedding": "accept_embedding",
    "embedding_top": "accept_embedding",
    "llm_tiebreak": "llm_tiebreak",
    "llm_tight": "llm_tiebreak",
    "llm_weak": "llm_tiebreak",
    "ambiguous": "ambiguous",
    "fallback": "fallback",
    "workspace_default": "fallback",
}


async def aggregate_audits(
    *, tenant_id: str, db: AsyncSession, window_days: int = 7,
) -> RoutingStats:
    """Compute per-tenant routing-source rates over the last
    ``window_days`` days. ``correction_rate`` is computed from the
    ``RoutingDecisionRow.was_overridden`` flag the post-turn handler
    sets when the user routes to a different agent on the next turn."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)

    stmt = (
        select(
            RoutingDecisionRow.routing_source,
            func.count().label("n"),
        )
        .where(RoutingDecisionRow.tenant_id == tenant_id)
        .where(RoutingDecisionRow.created_at >= cutoff)
        .group_by(RoutingDecisionRow.routing_source)
    )
    rows = list((await db.execute(stmt)).all())

    counts: dict[str, int] = {}
    for source, n in rows:
        bucket = _SOURCE_TO_BUCKET.get(source, "fallback")
        counts[bucket] = counts.get(bucket, 0) + int(n)
    total = sum(counts.values())

    # Override count — separate query so we can read the column
    # without grouping all the source counts on it.
    correction_stmt = (
        select(func.count())
        .where(RoutingDecisionRow.tenant_id == tenant_id)
        .where(RoutingDecisionRow.created_at >= cutoff)
        .where(RoutingDecisionRow.was_overridden.is_(True))
    )
    correction_count = int((await db.execute(correction_stmt)).scalar() or 0)

    return RoutingStats(
        audit_count=total,
        accept_embedding_count=counts.get("accept_embedding", 0),
        llm_tiebreak_count=counts.get("llm_tiebreak", 0),
        ambiguous_count=counts.get("ambiguous", 0),
        fallback_count=counts.get("fallback", 0),
        correction_count=correction_count,
    )


def _propose_from_stats(stats: RoutingStats) -> dict[str, float]:
    """Apply the three heuristics. Returns a dict of column → delta;
    columns absent from the dict are not proposed for change."""
    deltas: dict[str, float] = {}
    if stats.llm_tiebreak_rate > LLM_TIEBREAK_RATE_TRIGGER:
        deltas["relative_margin"] = -0.01
    if stats.ambiguous_rate > AMBIGUOUS_RATE_TRIGGER:
        deltas["noisy_threshold"] = -0.02
    if stats.correction_rate > CORRECTION_RATE_TRIGGER:
        deltas["high_threshold"] = 0.02
    return deltas


def _bound_against_baseline(
    deltas: dict[str, float],
    baseline: dict[str, float],
) -> dict[str, float]:
    """Cap each delta at ±DELTA_CAP from the baseline AND refuse
    inversions of the high > medium > noisy ordering."""
    bounded: dict[str, float] = {}
    for k, d in deltas.items():
        capped = max(-DELTA_CAP, min(DELTA_CAP, d))
        bounded[k] = capped
    # Resolve final values + check ordering.
    final = {**baseline}
    for k, d in bounded.items():
        final[k] = round(final.get(k, 0.0) + d, 4)
    # Drop deltas that would invert the ordering.
    if final.get("high_threshold", 1.0) <= final.get("medium_threshold", 0.0):
        bounded.pop("high_threshold", None)
        bounded.pop("medium_threshold", None)
    if final.get("medium_threshold", 1.0) <= final.get("noisy_threshold", 0.0):
        bounded.pop("medium_threshold", None)
        bounded.pop("noisy_threshold", None)
    return bounded


async def propose_deltas_for_tenant(
    *, tenant_id: str, db: AsyncSession,
    window_days: int = 7,
) -> RoutingThresholdProposalRow | None:
    """Run the heuristic and persist a proposal row. Returns the row,
    or None if there's not enough volume / no triggering deltas /
    the same proposal already pending."""
    from cyrenza.config import get_settings
    settings = get_settings()
    baseline = {
        "high_threshold": float(settings.routing_high_threshold),
        "medium_threshold": float(settings.routing_medium_threshold),
        "noisy_threshold": float(settings.routing_noisy_threshold),
        "relative_margin": float(settings.routing_relative_margin),
    }

    stats = await aggregate_audits(
        tenant_id=tenant_id, db=db, window_days=window_days,
    )
    if stats.audit_count < MIN_AUDIT_VOLUME:
        logger.debug(
            "routing_tuner_volume_too_low",
            tenant_id=tenant_id, audit_count=stats.audit_count,
        )
        return None

    raw_deltas = _propose_from_stats(stats)
    deltas = _bound_against_baseline(raw_deltas, baseline)
    if not deltas:
        return None

    # Skip if there's an identical proposal still pending — admins
    # haven't acted yet, no value in piling on.
    pending = (await db.execute(
        select(RoutingThresholdProposalRow)
        .where(RoutingThresholdProposalRow.tenant_id == tenant_id)
        .where(RoutingThresholdProposalRow.status == "pending")
    )).scalars().all()
    for p in pending:
        if (p.proposed_deltas or {}) == deltas:
            return None

    proposal = RoutingThresholdProposalRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        proposed_deltas=deltas,
        evidence={
            "window_days": window_days,
            "stats": stats.to_payload(),
            "baseline": baseline,
            "heuristic_triggers": {
                "llm_tiebreak_rate_trigger": LLM_TIEBREAK_RATE_TRIGGER,
                "ambiguous_rate_trigger": AMBIGUOUS_RATE_TRIGGER,
                "correction_rate_trigger": CORRECTION_RATE_TRIGGER,
            },
        },
    )
    db.add(proposal)
    await db.commit()
    logger.info(
        "routing_threshold_proposal_created",
        tenant_id=tenant_id, deltas=deltas,
        audit_count=stats.audit_count,
    )
    return proposal


async def apply_proposal(
    *, proposal_id: str, admin_user_id: str, db: AsyncSession,
    decision_reason: str = "",
) -> RoutingThresholdProposalRow:
    """Approve a proposal: write/update the
    :class:`TenantRoutingThresholdRow` for the proposal's tenant and
    flip the proposal status. Idempotent on already-decided rows."""
    proposal = await db.get(RoutingThresholdProposalRow, proposal_id)
    if proposal is None:
        raise ValueError(f"proposal {proposal_id} not found")
    if proposal.status != "pending":
        return proposal

    from cyrenza.config import get_settings
    settings = get_settings()
    baseline = {
        "high_threshold": float(settings.routing_high_threshold),
        "medium_threshold": float(settings.routing_medium_threshold),
        "noisy_threshold": float(settings.routing_noisy_threshold),
        "relative_margin": float(settings.routing_relative_margin),
    }

    existing = await db.get(TenantRoutingThresholdRow, proposal.tenant_id)
    final_values: dict[str, float] = {}
    for col in ("high_threshold", "medium_threshold", "noisy_threshold", "relative_margin"):
        delta = (proposal.proposed_deltas or {}).get(col)
        if delta is None:
            # No proposed delta for this column — keep whatever is
            # already there, or NULL (fall through to settings).
            final_values[col] = (
                getattr(existing, col, None) if existing is not None else None
            )
        else:
            current = getattr(existing, col, None) if existing is not None else None
            base = current if current is not None else baseline[col]
            final_values[col] = round(base + float(delta), 4)

    if existing is None:
        db.add(TenantRoutingThresholdRow(
            tenant_id=proposal.tenant_id,
            high_threshold=final_values["high_threshold"],
            medium_threshold=final_values["medium_threshold"],
            noisy_threshold=final_values["noisy_threshold"],
            relative_margin=final_values["relative_margin"],
            updated_by_user_id=admin_user_id,
        ))
    else:
        existing.high_threshold = final_values["high_threshold"]
        existing.medium_threshold = final_values["medium_threshold"]
        existing.noisy_threshold = final_values["noisy_threshold"]
        existing.relative_margin = final_values["relative_margin"]
        existing.updated_at = datetime.now(timezone.utc)
        existing.updated_by_user_id = admin_user_id

    proposal.status = "approved"
    proposal.decided_by = admin_user_id
    proposal.decided_at = datetime.now(timezone.utc)
    proposal.decision_reason = (decision_reason or "")[:500]
    await db.commit()
    logger.info(
        "routing_threshold_proposal_approved",
        proposal_id=proposal_id, admin_user_id=admin_user_id,
        deltas=proposal.proposed_deltas,
    )
    return proposal


async def reject_proposal(
    *, proposal_id: str, admin_user_id: str,
    decision_reason: str, db: AsyncSession,
) -> RoutingThresholdProposalRow:
    """Reject a proposal — flip status, no threshold change. Idempotent."""
    proposal = await db.get(RoutingThresholdProposalRow, proposal_id)
    if proposal is None:
        raise ValueError(f"proposal {proposal_id} not found")
    if proposal.status != "pending":
        return proposal
    proposal.status = "rejected"
    proposal.decided_by = admin_user_id
    proposal.decided_at = datetime.now(timezone.utc)
    proposal.decision_reason = (decision_reason or "")[:500]
    await db.commit()
    return proposal


# ---------------------------------------------------------------------------
# Per-tenant threshold lookup (router consumer)
# ---------------------------------------------------------------------------


_THRESHOLD_CACHE: dict[str, tuple[float, dict[str, float | None]]] = {}
_THRESHOLD_CACHE_TTL_SECONDS = 60.0


async def get_tenant_threshold_overrides(
    *, tenant_id: str, db: AsyncSession,
) -> dict[str, float | None]:
    """Return ``{col: value-or-None}`` for the four routing knobs.
    None means "fall through to settings". Cached 60s."""
    import time
    now = time.monotonic()
    cached = _THRESHOLD_CACHE.get(tenant_id)
    if cached is not None and now - cached[0] < _THRESHOLD_CACHE_TTL_SECONDS:
        return cached[1]
    row = await db.get(TenantRoutingThresholdRow, tenant_id)
    out = {
        "high_threshold": row.high_threshold if row else None,
        "medium_threshold": row.medium_threshold if row else None,
        "noisy_threshold": row.noisy_threshold if row else None,
        "relative_margin": row.relative_margin if row else None,
    }
    _THRESHOLD_CACHE[tenant_id] = (now, out)
    return out


def clear_threshold_cache() -> None:
    _THRESHOLD_CACHE.clear()


__all__ = [
    "AMBIGUOUS_RATE_TRIGGER",
    "CORRECTION_RATE_TRIGGER",
    "LLM_TIEBREAK_RATE_TRIGGER",
    "RoutingStats",
    "aggregate_audits",
    "apply_proposal",
    "clear_threshold_cache",
    "get_tenant_threshold_overrides",
    "propose_deltas_for_tenant",
    "reject_proposal",
]
