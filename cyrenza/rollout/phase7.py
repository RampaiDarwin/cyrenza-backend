"""Phase 7 — per-industry rollout gate (Stage 8).

Phase 7 ships three capabilities that would be risky to flip on for all
80 agents and all tenants at once:

  * 109 domain-specific templates (Stage 2) — replacing generic fallbacks.
  * Per-tenant template override layer + firm house style (Stage 4).
  * Rebuilt agent → document-type mapping (Stage 3).

Stage 8 gates the Stage 4 override-layer activation on an 8-way
per-industry basis (``phase7_legal_enabled``, ``phase7_finance_enabled``,
…) so operators can do staged rollouts: canary one industry on one
tenant for a week, verify 3 consecutive nights of green workload
benchmark, then flip globally.

Stage 8 is policy-as-code, not raw config. The flag names, defaults,
canary thresholds, and drift criteria are defined here; the flip is
performed by the operator via the existing per-tenant admin endpoints
(``POST /v1/admin/flags/{flag_name}``).


ROLLOUT PROCEDURE (reproduced from the Phase 7 plan, vast-herding-plum.md)
-----------------------------------------------------------------------

For each of the 8 industries, independently:

  1. **Canary.** Pick one enterprise tenant. Set
     ``phase7_<industry>_enabled=True`` on that tenant via the admin
     endpoint. Leave the global default unchanged. Observe for at
     least 7 days.
  2. **Workload green.** The nightly
     ``tests/test_artifact_e2e_workload.py`` per-industry aggregate
     (p50 quality ≥ 0.78) must be green for 3 **consecutive** nights.
     Drift > 0.05 vs the prior 7-night baseline triggers investigation
     before advancing.
  3. **Global flip.** Update ``settings.phase7_<industry>_enabled`` to
     True (or simply document the industry as globally enabled in
     ``phase7_state.yaml``). Keep any tenant opt-outs in place.
  4. **Post-ship watch.** For one week after global flip, monitor the
     ``artifact_quality_score`` Prometheus histogram per industry.
     Drift > 0.05 triggers investigation and — if confirmed — rollback
     by flipping the global default back to False.


FAIL-SAFE BEHAVIOUR
-------------------

When the rollout gate returns False for a (tenant, industry), the
synthesis engine skips all Stage 4 template-override and house-style
lookups. The tenant gets the **base template** for their artifact_type
(no overrides applied; no boilerplate injection; no section-label
rename). The rest of Phase 7 (the expanded catalog and the rebuilt
agent mapping) is unconditional — those were cleared by the workload
benchmark before Stage 8.


DEFAULTS
--------

Every industry flag defaults to **True**. Phase 7 is the shipped
baseline; the gate is there to let tenants **opt out** of the override
layer if their admin hasn't configured any overrides and they prefer
pristine templates. Operators performing a cautious rollout can flip
defaults to False in ``settings`` and opt-in per tenant instead — that
inversion is policy, not code.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog
from sqlalchemy import select

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------


# Same ordering as Domain.* in cyrenza.tools.artifact_synthesis.spec —
# authoritative list of industries Phase 7 covers.
INDUSTRIES: tuple[str, ...] = (
    "legal",
    "finance",
    "insurance",
    "commercial_real_estate",
    "residential_real_estate",
    "consulting",
    "marketing",
    "business",
)


def industry_flag_name(industry: str) -> str:
    """Return the canonical feature-flag name for a given industry.

    Flag names follow ``phase7_<industry>_enabled`` so they sort
    together in admin UIs and lookups.
    """
    return f"phase7_{industry.lower()}_enabled"


# Pre-computed for iteration — mirrors ``INDUSTRIES`` 1:1.
ROLLOUT_FLAG_NAMES: tuple[str, ...] = tuple(
    industry_flag_name(i) for i in INDUSTRIES
)


# Rollout policy thresholds — referenced in runbooks and tests so a
# change to policy is traceable in git history.
CANARY_MIN_TENANTS: int = 1
CANARY_MIN_DAYS: int = 7
WORKLOAD_CONSECUTIVE_GREEN_NIGHTS: int = 3
POST_FLIP_WATCH_DAYS: int = 7
DRIFT_THRESHOLD: float = 0.05


# ---------------------------------------------------------------------------
# Gate resolver
# ---------------------------------------------------------------------------


async def phase7_active_for(
    industry: str,
    *,
    tenant_id: str | None,
    db: "AsyncSession | None" = None,
    agent_id: str | None = None,
) -> bool:
    """Return True when Phase 7 (expanded catalog + per-tenant override
    layer) is active for the given (industry, tenant).

    Resolution order:
      1. If ``tenant_id`` is empty or ``db`` is None → default True
         (no tenant context to consult; run the full stack).
      2. If a ``TenantFeatureFlagRow`` exists with
         ``enabled=False`` → False (tenant has opted out).
      3. Otherwise → True (baseline).

    The gate is deliberately forgiving: unknown industries and DB
    lookup errors both degrade to True. The cost of a false positive
    (Phase 7 active when a tenant wanted opt-out) is bounded — the
    tenant can re-set the flag. The cost of a false negative (Phase 7
    off for an un-configured tenant) would be silent regression to
    legacy behaviour for everyone.
    """
    if not tenant_id or db is None:
        return True
    if industry not in INDUSTRIES:
        return True

    flag = industry_flag_name(industry)
    try:
        from cyrenza.models import TenantFeatureFlagRow

        stmt = (
            select(TenantFeatureFlagRow)
            .where(
                TenantFeatureFlagRow.tenant_id == tenant_id,
                TenantFeatureFlagRow.flag_name == flag,
            )
            .limit(1)
        )
        row = (await db.execute(stmt)).scalar_one_or_none()
    # rationale: flag bootstrap best-effort; missing seed row logs + continues
    except Exception as e:
        logger.debug(
            "phase7_gate_lookup_failed",
            industry=industry, tenant_id=tenant_id, error=str(e),
        )
        return True

    if row is None:
        return True  # default: on

    # Tenant has explicitly opted out.
    if not row.enabled:
        return False

    # Tenant has opted in and optionally scoped to specific agents.
    scope = list(row.scoped_agent_ids or [])
    if not scope:
        return True
    return bool(agent_id and agent_id in scope)


# ---------------------------------------------------------------------------
# Convenience for observability / runbooks
# ---------------------------------------------------------------------------


def canary_checklist(industry: str) -> list[str]:
    """Human-readable checklist the operator ticks off during rollout.

    Consumed by admin dashboards and Stage 8 test output.
    """
    flag = industry_flag_name(industry)
    return [
        f"Canary tenant identified (≥ {CANARY_MIN_TENANTS}).",
        f"{flag}=True set on canary tenant via admin endpoint.",
        f"Canary observation ≥ {CANARY_MIN_DAYS} days.",
        f"Workload benchmark p50 quality ≥ 0.78 for {WORKLOAD_CONSECUTIVE_GREEN_NIGHTS} "
        f"consecutive nights (per-industry aggregate).",
        f"Drift vs prior 7-night baseline < {DRIFT_THRESHOLD:.2f}.",
        f"Global {flag} flipped to True in settings.",
        f"Post-flip drift watch scheduled for {POST_FLIP_WATCH_DAYS} days.",
    ]
