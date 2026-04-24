"""Eval leaderboard + regression assembly (Tranche 9 9A).

Reads :class:`AgentEvalRunRow` rows and composes the JSON payload
the admin leaderboard endpoint returns. Pure read-path; no writes.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.eval.judges import JUDGE_DIMENSIONS
from cyrenza.models import AgentEvalRunRow

logger = structlog.get_logger(__name__)


@dataclass
class AgentLeaderboardEntry:
    agent_id: str
    industry: str
    dataset_version: str
    n_runs: int
    window_days: int
    composite_mean: float
    composite_p50: float
    composite_trend: float   # slope across window (positive = improving)
    dimension_means: dict[str, float] = field(default_factory=dict)
    regression_count: int = 0
    latest_run_at: datetime | None = None


def _industry_of(agent_id: str) -> str:
    """Resolve industry for an agent_id.

    Strategy:
      1. Look up the agent in the live registry (best — the YAML has
         an explicit ``industry`` field).
      2. Fallback: parse the legacy ``cy-<industry>-<name>`` pattern.
      3. Else "unknown".
    """
    if not agent_id:
        return "unknown"
    try:
        from cyrenza.agents.registry import get_registry
        agent = get_registry().get(agent_id)
        if agent is not None and getattr(agent, "industry", ""):
            return agent.industry
    # rationale: report assembly best-effort; partial report better than no report
    except Exception:
        pass
    if agent_id.startswith("cy-"):
        stripped = agent_id.removeprefix("cy-")
        return stripped.split("-", 1)[0] if "-" in stripped else stripped
    return "unknown"


def _trend(values: list[float]) -> float:
    """Simple slope via two-point endpoint estimate. Positive = agent
    improving across the window; negative = regressing. We don't do
    full linear regression because the leaderboard is a rough
    directional indicator, not a research result."""
    if len(values) < 2:
        return 0.0
    first = statistics.mean(values[: max(1, len(values) // 4)])
    last = statistics.mean(values[-max(1, len(values) // 4):])
    return round(last - first, 3)


async def build_leaderboard(
    *, db: AsyncSession,
    industry: str | None = None,
    window_days: int = 30,
    tenant_id: str | None = None,
) -> list[AgentLeaderboardEntry]:
    """Assemble the leaderboard across every agent with rows in the
    window. Sorted by ``composite_mean`` descending."""
    cutoff = datetime.now(timezone.utc) - timedelta(
        days=max(1, int(window_days)),
    )

    stmt = select(AgentEvalRunRow).where(
        AgentEvalRunRow.run_at >= cutoff,
    )
    if tenant_id:
        stmt = stmt.where(
            (AgentEvalRunRow.tenant_id == tenant_id)
            | (AgentEvalRunRow.tenant_id.is_(None))
        )

    rows = list((await db.execute(stmt)).scalars().all())
    if not rows:
        return []

    by_agent: dict[str, list[AgentEvalRunRow]] = defaultdict(list)
    for r in rows:
        by_agent[r.agent_id].append(r)

    entries: list[AgentLeaderboardEntry] = []
    for agent_id, agent_rows in by_agent.items():
        ind = _industry_of(agent_id)
        if industry and ind != industry:
            continue
        agent_rows.sort(key=lambda r: r.run_at)

        composites = [float(r.composite_score) for r in agent_rows]
        dim_accum: dict[str, list[float]] = {d: [] for d in JUDGE_DIMENSIONS}
        for r in agent_rows:
            for d in JUDGE_DIMENSIONS:
                v = (r.scores or {}).get(d)
                if v is not None:
                    try:
                        dim_accum[d].append(float(v))
                    except (TypeError, ValueError):
                        continue
        dim_means = {
            d: round(statistics.mean(vals), 3) if vals else 0.0
            for d, vals in dim_accum.items()
        }

        regression_count = sum(1 for r in agent_rows if r.regression_flag)

        entries.append(AgentLeaderboardEntry(
            agent_id=agent_id,
            industry=ind,
            dataset_version=agent_rows[-1].dataset_version,
            n_runs=len(agent_rows),
            window_days=window_days,
            composite_mean=round(statistics.mean(composites), 3),
            composite_p50=round(statistics.median(composites), 3),
            composite_trend=_trend(composites),
            dimension_means=dim_means,
            regression_count=regression_count,
            latest_run_at=agent_rows[-1].run_at,
        ))

    entries.sort(key=lambda e: e.composite_mean, reverse=True)
    return entries


async def recent_regressions(
    *, db: AsyncSession, window_days: int = 7,
    tenant_id: str | None = None,
    expand_judges: bool = False,
) -> list[dict[str, Any]]:
    """List every flagged regression in the window. Used by the
    ops alert surface.

    Plan-3 Item #5 — when ``expand_judges=True``, the response payload
    includes a ``judge_models`` list (per-judge breakdown from the
    cross-family ensemble). Default ``False`` keeps the legacy shape.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)
    stmt = (
        select(AgentEvalRunRow)
        .where(and_(
            AgentEvalRunRow.regression_flag.is_(True),
            AgentEvalRunRow.run_at >= cutoff,
        ))
        .order_by(AgentEvalRunRow.run_at.desc())
        .limit(100)
    )
    if tenant_id:
        stmt = stmt.where(
            (AgentEvalRunRow.tenant_id == tenant_id)
            | (AgentEvalRunRow.tenant_id.is_(None))
        )
    rows = (await db.execute(stmt)).scalars().all()
    out: list[dict[str, Any]] = []
    for r in rows:
        entry: dict[str, Any] = {
            "id": r.id,
            "agent_id": r.agent_id,
            "prompt_hash": r.prompt_hash,
            "composite_score": r.composite_score,
            "regression_delta": r.regression_delta,
            "dataset_version": r.dataset_version,
            "judge_model": r.judge_model,
            "run_at": r.run_at,
        }
        if expand_judges:
            # NULL on rows from before migration 055 (single-judge mode);
            # callers detect single vs ensemble by `judge_models is None`.
            entry["judge_models"] = r.judge_models
        out.append(entry)
    return out


# ---------------------------------------------------------------------------
# Delegation A/B aggregation (T-AE Phase 0 P0.6).
#
# Reads rows with use_delegation IS NOT NULL and computes per-agent
# deltas between the delegation-on and delegation-off branches. The
# output drives the per-vertical kill-criterion: if the median delta is
# < 5% for a vertical for two consecutive evaluation windows,
# delegate_agent is disabled for that vertical's tenants.
# ---------------------------------------------------------------------------


@dataclass
class DelegationABEntry:
    """Per-agent aggregation of delegation-on vs delegation-off eval
    composites. Populated by :func:`compute_delegation_ab_delta`."""
    agent_id: str
    industry: str
    n_with: int
    n_without: int
    median_with: float
    median_without: float
    # Signed median delta; positive = delegation helped, negative = hurt.
    median_delta: float
    # The delta as a fraction of the baseline (without-delegation
    # median), expressed as a float like 0.12 for 12%. None when the
    # without-delegation median is zero (avoids divide-by-zero).
    relative_delta: float | None
    # Interpretation hint for the admin UI.
    verdict: str  # "helps" | "hurts" | "neutral"


_DELEGATION_KILL_THRESHOLD = 0.05  # 5% — per plan kill-criterion


async def compute_delegation_ab_delta(
    db: AsyncSession,
    *,
    since_days: int = 28,
    tenant_id: str | None = None,
) -> list[DelegationABEntry]:
    """Aggregate per-agent delegation-A/B deltas over the last
    ``since_days`` days.

    Implementation:
      1. Select rows where ``use_delegation IS NOT NULL`` and
         ``run_at >= now() - since_days``.
      2. Group by (agent_id, use_delegation) and compute the median
         composite score for each branch.
      3. For each agent with BOTH branches present, compute the
         median delta and classify as helps / hurts / neutral using
         the ``_DELEGATION_KILL_THRESHOLD`` (5%).

    Agents that only have one branch in the window are excluded —
    without both sides the delta is meaningless.
    """
    since = datetime.now(timezone.utc) - timedelta(days=since_days)
    stmt = select(
        AgentEvalRunRow.agent_id,
        AgentEvalRunRow.use_delegation,
        AgentEvalRunRow.composite_score,
    ).where(
        and_(
            AgentEvalRunRow.use_delegation.is_not(None),
            AgentEvalRunRow.run_at >= since,
        )
    )
    if tenant_id is not None:
        stmt = stmt.where(AgentEvalRunRow.tenant_id == tenant_id)

    rows = (await db.execute(stmt)).all()

    # Bucket: {agent_id: {True: [scores], False: [scores]}}
    buckets: dict[str, dict[bool, list[float]]] = defaultdict(
        lambda: {True: [], False: []}
    )
    for agent_id, use_del, score in rows:
        buckets[agent_id][bool(use_del)].append(float(score))

    out: list[DelegationABEntry] = []
    for agent_id, branches in sorted(buckets.items()):
        with_scores = branches[True]
        without_scores = branches[False]
        if not with_scores or not without_scores:
            continue  # single-branch agents are not A/B-comparable
        median_with = statistics.median(with_scores)
        median_without = statistics.median(without_scores)
        delta = median_with - median_without

        rel_delta: float | None
        if median_without == 0:
            rel_delta = None
        else:
            rel_delta = delta / median_without

        if rel_delta is None:
            verdict = "neutral" if abs(delta) < 1e-6 else "indeterminate"
        elif abs(rel_delta) < _DELEGATION_KILL_THRESHOLD:
            verdict = "neutral"
        elif rel_delta > 0:
            verdict = "helps"
        else:
            verdict = "hurts"

        out.append(DelegationABEntry(
            agent_id=agent_id,
            industry=_industry_of(agent_id),
            n_with=len(with_scores),
            n_without=len(without_scores),
            median_with=float(median_with),
            median_without=float(median_without),
            median_delta=float(delta),
            relative_delta=rel_delta,
            verdict=verdict,
        ))
    return out


async def compute_delegation_ab_delta_per_industry(
    db: AsyncSession,
    *,
    since_days: int = 28,
    tenant_id: str | None = None,
) -> dict[str, DelegationABEntry]:
    """Aggregate the per-agent deltas up to one verdict per industry.

    For each industry:
      * Pool the per-agent medians weighted equally (simple median).
      * Verdict is the industry-level classification under the 5%
        kill-criterion.

    The kill-criteria doc specifies that delegation is disabled
    per-vertical when a vertical's median delta is below 5% for two
    consecutive windows. This helper produces the one-window snapshot
    the scheduler compares against the prior window.
    """
    per_agent = await compute_delegation_ab_delta(
        db, since_days=since_days, tenant_id=tenant_id,
    )

    by_industry: dict[str, list[DelegationABEntry]] = defaultdict(list)
    for entry in per_agent:
        by_industry[entry.industry].append(entry)

    out: dict[str, DelegationABEntry] = {}
    for industry, entries in sorted(by_industry.items()):
        medians_with = [e.median_with for e in entries]
        medians_without = [e.median_without for e in entries]
        rel_deltas = [
            e.relative_delta for e in entries if e.relative_delta is not None
        ]
        if not rel_deltas:
            continue
        ind_median_with = statistics.median(medians_with)
        ind_median_without = statistics.median(medians_without)
        ind_delta = ind_median_with - ind_median_without
        ind_rel_delta = statistics.median(rel_deltas)
        if abs(ind_rel_delta) < _DELEGATION_KILL_THRESHOLD:
            verdict = "neutral"
        elif ind_rel_delta > 0:
            verdict = "helps"
        else:
            verdict = "hurts"

        out[industry] = DelegationABEntry(
            agent_id=f"<industry:{industry}>",
            industry=industry,
            n_with=sum(e.n_with for e in entries),
            n_without=sum(e.n_without for e in entries),
            median_with=float(ind_median_with),
            median_without=float(ind_median_without),
            median_delta=float(ind_delta),
            relative_delta=float(ind_rel_delta),
            verdict=verdict,
        )
    return out
