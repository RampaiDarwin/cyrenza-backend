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
) -> list[dict[str, Any]]:
    """List every flagged regression in the window. Used by the
    ops alert surface."""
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
    return [
        {
            "id": r.id,
            "agent_id": r.agent_id,
            "prompt_hash": r.prompt_hash,
            "composite_score": r.composite_score,
            "regression_delta": r.regression_delta,
            "dataset_version": r.dataset_version,
            "judge_model": r.judge_model,
            "run_at": r.run_at,
        }
        for r in rows
    ]
