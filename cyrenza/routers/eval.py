"""Eval harness admin router (Tranche 9 9A).

Surfaces the leaderboard and recent regressions for the admin UI.
All endpoints require tenant ``admin`` or ``owner`` role via
:func:`cyrenza.app_utils.require_admin`.

Endpoints:

* ``GET /v1/admin/eval/leaderboard`` — score trends per agent,
  filterable by industry + window.
* ``GET /v1/admin/eval/regressions`` — flagged regressions in the
  last N days.
* ``POST /v1/admin/eval/run-agent/{agent_id}`` — ad-hoc run of the
  eval suite against one agent (useful for post-deploy verification).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_admin

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["admin", "eval"])


class LeaderboardEntry(BaseModel):
    agent_id: str
    industry: str
    dataset_version: str
    n_runs: int
    window_days: int
    composite_mean: float
    composite_p50: float
    composite_trend: float
    dimension_means: dict[str, float]
    regression_count: int
    latest_run_at: datetime | None


class LeaderboardResponse(BaseModel):
    window_days: int
    industry: str | None
    total_agents: int
    entries: list[LeaderboardEntry]


@router.get(
    "/admin/eval/leaderboard",
    response_model=LeaderboardResponse,
)
async def get_eval_leaderboard(
    industry: str | None = Query(
        default=None,
        description=(
            "Filter to a single industry "
            "(legal, finance, insurance, ...)."
        ),
    ),
    window_days: int = Query(default=30, ge=1, le=365),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Leaderboard of every agent's eval composite score + trend
    across the chosen window."""
    require_admin(auth)
    from cyrenza.eval.reports import build_leaderboard

    entries = await build_leaderboard(
        db=session, industry=industry, window_days=window_days,
        tenant_id=auth.tenant_id,
    )
    return LeaderboardResponse(
        window_days=window_days,
        industry=industry,
        total_agents=len(entries),
        entries=[LeaderboardEntry.model_validate(e, from_attributes=True) for e in entries],
    )


class RegressionEntry(BaseModel):
    id: str
    agent_id: str
    prompt_hash: str
    composite_score: float
    regression_delta: float | None
    dataset_version: str
    judge_model: str
    run_at: datetime


@router.get(
    "/admin/eval/regressions",
    response_model=list[RegressionEntry],
)
async def get_eval_regressions(
    window_days: int = Query(default=7, ge=1, le=90),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List every flagged regression in the last ``window_days``."""
    require_admin(auth)
    from cyrenza.eval.reports import recent_regressions

    rows = await recent_regressions(
        db=session, window_days=window_days,
        tenant_id=auth.tenant_id,
    )
    return [RegressionEntry(**r) for r in rows]


class AdHocRunResponse(BaseModel):
    agent_id: str
    prompts_run: int
    prompts_passed: int
    regressions_flagged: int
    composite_mean: float | None


@router.post(
    "/admin/eval/run-agent/{agent_id}",
    response_model=AdHocRunResponse,
)
async def run_eval_for_agent(
    agent_id: str,
    http_request: Request,
    max_prompts: int = Query(default=10, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Run the eval suite against a single agent. Bounded by
    ``max_prompts`` so an admin can sanity-check without waiting
    for a full 50-prompt run."""
    require_admin(auth)
    from cyrenza.eval.runner import run_dataset_for_agent

    # Pull registry from app.state — matches the workflows router
    # pattern and works under the test client's dependency overrides.
    registry = getattr(http_request.app.state, "agent_registry", None)
    if registry is None:
        raise HTTPException(503, "Agent registry unavailable")

    agent = registry.get(agent_id)
    if agent is None:
        raise HTTPException(404, f"Agent not found: {agent_id}")

    results = await run_dataset_for_agent(
        agent=agent, db=session,
        tenant_id=auth.tenant_id, max_prompts=max_prompts,
    )
    await session.commit()

    if not results:
        return AdHocRunResponse(
            agent_id=agent_id, prompts_run=0,
            prompts_passed=0, regressions_flagged=0,
            composite_mean=None,
        )

    passed = sum(1 for r in results if not r.parse_issue)
    regressions = sum(1 for r in results if r.regression_flag)
    composites = [r.composite for r in results if not r.parse_issue]
    mean = round(sum(composites) / len(composites), 3) if composites else None
    return AdHocRunResponse(
        agent_id=agent_id,
        prompts_run=len(results),
        prompts_passed=passed,
        regressions_flagged=regressions,
        composite_mean=mean,
    )
