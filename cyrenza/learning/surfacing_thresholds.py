"""Phase I (C) — learned per-tenant surfacing thresholds.

The initiative decider hand-codes three ceilings:

  * ``surface_rate_ceiling=0.30``      — fraction of cycles allowed to
                                           surface_now in a window
  * ``auto_dismiss_ceiling=0.50``      — fraction of acked surfaces
                                           dismissed under 60s allowed
  * ``max_surfaces_per_matter=10``     — single-matter cap in window

Different firms operate at different cadences. A litigation boutique
that lives on motion-deadlines has different signal than a corporate
firm with 6-month closings. This module:

  * computes observed rates from each tenant's real ack patterns
    (rolling 30-day window)
  * proposes per-tenant ceilings derived from the observed rates,
    capped to a safe range so a noisy week can't blow out the bar
  * persists them to ``TenantSurfacingThresholdsRow``

The decider then reads the per-tenant overrides at call time. NULL
columns fall through to the hand-coded defaults.

Algorithm (intentionally simple — well-understood, easy to debug):

  surface_rate_ceiling   = clip(observed_surface_rate * 1.5,
                                 lo=0.10, hi=0.50)
  auto_dismiss_ceiling   = clip(observed_auto_dismiss_rate * 1.3,
                                 lo=0.20, hi=0.70)
  max_surfaces_per_matter = clip(round(observed_max * 1.3),
                                 lo=5, hi=20)

The ×1.5 / ×1.3 multipliers give the firm headroom above their
historical baseline before the alert fires; the lo/hi clips protect
against learning from a one-off week. A tenant with no signal yet
(``ack_count_window < min_signal``) keeps the global defaults.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert as _pg_insert

from cyrenza.models import (
    AgentInitiativeDecisionRow,
    TenantSurfacingThresholdsRow,
)

logger = structlog.get_logger(__name__)


# Defaults the decider hand-codes today. Used as the fallback when no
# learned row exists for a tenant.
DEFAULT_SURFACE_RATE_CEILING = 0.30
DEFAULT_AUTO_DISMISS_CEILING = 0.50
DEFAULT_MAX_SURFACES_PER_MATTER = 10

# Safety clips. A learning algorithm should never propose ceilings
# outside these — too low and the alert is always firing; too high and
# the alert never fires.
_MIN_SURFACE_RATE = 0.10
_MAX_SURFACE_RATE = 0.50
_MIN_AUTO_DISMISS = 0.20
_MAX_AUTO_DISMISS = 0.70
_MIN_MAX_PER_MATTER = 5
_MAX_MAX_PER_MATTER = 20

# Headroom multipliers — observed value × multiplier = ceiling.
_SURFACE_RATE_HEADROOM = 1.5
_AUTO_DISMISS_HEADROOM = 1.3
_MAX_PER_MATTER_HEADROOM = 1.3

# Minimum number of acked surfaces required before learning kicks in.
# Below this, defaults still apply — too few signals to trust.
_MIN_SIGNAL_SAMPLE = 20


@dataclass
class TenantThresholds:
    """Resolved thresholds for one tenant. Decider reads this at every
    initiative-decision call (cached at request scope by callers)."""

    tenant_id: str
    surface_rate_ceiling: float
    auto_dismiss_ceiling: float
    max_surfaces_per_matter_ceiling: int
    source: str  # 'learned' | 'admin_override' | 'default'


async def get_tenant_thresholds(
    *,
    tenant_id: str,
    db: AsyncSession,
) -> TenantThresholds:
    """Resolve the active thresholds for ``tenant_id``. Falls through
    to the hand-coded defaults when no row exists or the row's columns
    are NULL.

    Cheap point-lookup — call this freely from the decider path.
    """
    stmt = select(TenantSurfacingThresholdsRow).where(
        TenantSurfacingThresholdsRow.tenant_id == tenant_id
    )
    row = (await db.execute(stmt)).scalar_one_or_none()

    if row is None:
        return TenantThresholds(
            tenant_id=tenant_id,
            surface_rate_ceiling=DEFAULT_SURFACE_RATE_CEILING,
            auto_dismiss_ceiling=DEFAULT_AUTO_DISMISS_CEILING,
            max_surfaces_per_matter_ceiling=DEFAULT_MAX_SURFACES_PER_MATTER,
            source="default",
        )

    return TenantThresholds(
        tenant_id=tenant_id,
        surface_rate_ceiling=(
            row.surface_rate_ceiling
            if row.surface_rate_ceiling is not None
            else DEFAULT_SURFACE_RATE_CEILING
        ),
        auto_dismiss_ceiling=(
            row.auto_dismiss_ceiling
            if row.auto_dismiss_ceiling is not None
            else DEFAULT_AUTO_DISMISS_CEILING
        ),
        max_surfaces_per_matter_ceiling=(
            int(row.max_surfaces_per_matter_ceiling)
            if row.max_surfaces_per_matter_ceiling is not None
            else DEFAULT_MAX_SURFACES_PER_MATTER
        ),
        source=(
            "learned" if row.last_recomputed_at is not None
            else "admin_override"
        ),
    )


@dataclass
class _ObservedRates:
    surface_rate: float
    auto_dismiss_rate: float
    max_surfaces_per_matter: int
    ack_count_window: int


async def _compute_observed_rates(
    *,
    tenant_id: str,
    db: AsyncSession,
    window_days: int = 30,
) -> _ObservedRates:
    """Compute observed surfacing rates for one tenant over the
    rolling ``window_days``. Pure read."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)

    # Total decisions
    total_stmt = (
        select(func.count())
        .select_from(AgentInitiativeDecisionRow)
        .where(AgentInitiativeDecisionRow.tenant_id == tenant_id)
        .where(AgentInitiativeDecisionRow.created_at >= cutoff)
    )
    total = int((await db.execute(total_stmt)).scalar() or 0)

    # Surfaces (decision='surfaced_now')
    surf_stmt = (
        select(func.count())
        .select_from(AgentInitiativeDecisionRow)
        .where(AgentInitiativeDecisionRow.tenant_id == tenant_id)
        .where(AgentInitiativeDecisionRow.decision == "surfaced_now")
        .where(AgentInitiativeDecisionRow.created_at >= cutoff)
    )
    surfaced = int((await db.execute(surf_stmt)).scalar() or 0)

    # Acked surfaces — full rows so we can compute auto-dismiss rate.
    ack_stmt = (
        select(
            AgentInitiativeDecisionRow.created_at,
            AgentInitiativeDecisionRow.acked_at,
        )
        .where(AgentInitiativeDecisionRow.tenant_id == tenant_id)
        .where(AgentInitiativeDecisionRow.decision == "surfaced_now")
        .where(AgentInitiativeDecisionRow.acked_at.isnot(None))
        .where(AgentInitiativeDecisionRow.created_at >= cutoff)
    )
    acked_count = 0
    auto_dismissed = 0
    for created, acked in (await db.execute(ack_stmt)).all():
        acked_count += 1
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if acked.tzinfo is None:
            acked = acked.replace(tzinfo=timezone.utc)
        if (acked - created).total_seconds() < 60:
            auto_dismissed += 1

    # Per-matter max
    per_matter_stmt = (
        select(
            AgentInitiativeDecisionRow.matter_id,
            func.count().label("n"),
        )
        .where(AgentInitiativeDecisionRow.tenant_id == tenant_id)
        .where(AgentInitiativeDecisionRow.decision == "surfaced_now")
        .where(AgentInitiativeDecisionRow.created_at >= cutoff)
        .group_by(AgentInitiativeDecisionRow.matter_id)
    )
    per_matter = (await db.execute(per_matter_stmt)).all()
    max_per_matter = max(
        (int(n) for _mid, n in per_matter),
        default=0,
    )

    return _ObservedRates(
        surface_rate=(surfaced / total) if total > 0 else 0.0,
        auto_dismiss_rate=(
            auto_dismissed / acked_count if acked_count > 0 else 0.0
        ),
        max_surfaces_per_matter=max_per_matter,
        ack_count_window=acked_count,
    )


def _propose_thresholds(
    observed: _ObservedRates,
) -> tuple[float | None, float | None, int | None]:
    """Map observed rates to proposed ceilings. Returns NULLs when
    there's not enough signal to trust the proposal — caller writes
    NULL into the row, decider falls back to defaults."""
    if observed.ack_count_window < _MIN_SIGNAL_SAMPLE:
        return None, None, None

    surface_rate_ceiling = max(
        _MIN_SURFACE_RATE,
        min(_MAX_SURFACE_RATE,
            observed.surface_rate * _SURFACE_RATE_HEADROOM),
    )
    auto_dismiss_ceiling = max(
        _MIN_AUTO_DISMISS,
        min(_MAX_AUTO_DISMISS,
            observed.auto_dismiss_rate * _AUTO_DISMISS_HEADROOM),
    )
    max_per_matter_ceiling = max(
        _MIN_MAX_PER_MATTER,
        min(_MAX_MAX_PER_MATTER,
            int(round(observed.max_surfaces_per_matter
                       * _MAX_PER_MATTER_HEADROOM))),
    )
    return (
        round(surface_rate_ceiling, 4),
        round(auto_dismiss_ceiling, 4),
        max_per_matter_ceiling,
    )


async def recompute_tenant_thresholds(
    *,
    tenant_id: str,
    db: AsyncSession,
    window_days: int = 30,
) -> TenantThresholds:
    """Recompute + persist learned thresholds for one tenant. Idempotent.

    Returns the resolved thresholds (post-write). When there's not
    enough signal to learn, persists the observed-rate snapshot but
    leaves the ceiling columns NULL so the decider keeps using
    defaults.
    """
    observed = await _compute_observed_rates(
        tenant_id=tenant_id, db=db, window_days=window_days,
    )
    sr_ceil, ad_ceil, mp_ceil = _propose_thresholds(observed)

    now = datetime.now(timezone.utc)
    # Upsert. We can't rely on Postgres-only ON CONFLICT in the SQLite
    # test env, so do a read-modify-write.
    stmt = select(TenantSurfacingThresholdsRow).where(
        TenantSurfacingThresholdsRow.tenant_id == tenant_id
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing is None:
        row = TenantSurfacingThresholdsRow(
            tenant_id=tenant_id,
            surface_rate_ceiling=sr_ceil,
            auto_dismiss_ceiling=ad_ceil,
            max_surfaces_per_matter_ceiling=mp_ceil,
            observed_surface_rate=round(observed.surface_rate, 4),
            observed_auto_dismiss_rate=round(observed.auto_dismiss_rate, 4),
            observed_max_surfaces_per_matter=observed.max_surfaces_per_matter,
            ack_count_window=observed.ack_count_window,
            last_recomputed_at=now,
        )
        db.add(row)
    else:
        existing.surface_rate_ceiling = sr_ceil
        existing.auto_dismiss_ceiling = ad_ceil
        existing.max_surfaces_per_matter_ceiling = mp_ceil
        existing.observed_surface_rate = round(observed.surface_rate, 4)
        existing.observed_auto_dismiss_rate = round(
            observed.auto_dismiss_rate, 4,
        )
        existing.observed_max_surfaces_per_matter = (
            observed.max_surfaces_per_matter
        )
        existing.ack_count_window = observed.ack_count_window
        existing.last_recomputed_at = now
    await db.flush()

    return await get_tenant_thresholds(tenant_id=tenant_id, db=db)


__all__ = [
    "TenantThresholds",
    "DEFAULT_SURFACE_RATE_CEILING",
    "DEFAULT_AUTO_DISMISS_CEILING",
    "DEFAULT_MAX_SURFACES_PER_MATTER",
    "get_tenant_thresholds",
    "recompute_tenant_thresholds",
]
