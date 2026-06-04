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

from datetime import datetime, UTC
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


# ---------------------------------------------------------------------------
# Phase C — smoke-status surface
# ---------------------------------------------------------------------------


class SmokeStatusEntry(BaseModel):
    agent_id: str
    latest_run_at: datetime | None
    prompts_run: int
    prompts_passed: int
    responded_rate: float
    tools_called_rate: float
    artifact_type_rate: float
    prov_resolved_rate: float


class SmokeStatusResponse(BaseModel):
    window_days: int
    total_agents: int
    entries: list[SmokeStatusEntry]


def _safe_ratio(num: int, den: int) -> float:
    return round(num / den, 3) if den else 0.0


@router.get(
    "/admin/eval/smoke-status",
    response_model=SmokeStatusResponse,
)
async def get_smoke_status(
    window_days: int = Query(default=7, ge=1, le=90),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Latest smoke-assertion pass rates across every agent with rows
    in the window."""
    require_admin(auth)
    from datetime import datetime as _dt
    from datetime import timedelta
    from datetime import timezone as _tz

    from sqlalchemy import select

    from cyrenza.models import AgentSmokeRunRow

    cutoff = _dt.now(UTC) - timedelta(days=window_days)
    stmt = select(AgentSmokeRunRow).where(
        AgentSmokeRunRow.run_at >= cutoff,
    )
    rows = list((await session.execute(stmt)).scalars().all())

    by_agent: dict[str, list[AgentSmokeRunRow]] = {}
    for r in rows:
        by_agent.setdefault(r.agent_id, []).append(r)

    entries: list[SmokeStatusEntry] = []
    for agent_id, agent_rows in sorted(by_agent.items()):
        n = len(agent_rows)
        passed = sum(
            1 for r in agent_rows
            if r.responded and r.tools_called_ok
            and r.artifact_type_ok and r.prov_resolved_ok
        )
        latest = max((r.run_at for r in agent_rows), default=None)
        entries.append(SmokeStatusEntry(
            agent_id=agent_id,
            latest_run_at=latest,
            prompts_run=n,
            prompts_passed=passed,
            responded_rate=_safe_ratio(
                sum(1 for r in agent_rows if r.responded), n,
            ),
            tools_called_rate=_safe_ratio(
                sum(1 for r in agent_rows if r.tools_called_ok), n,
            ),
            artifact_type_rate=_safe_ratio(
                sum(1 for r in agent_rows if r.artifact_type_ok), n,
            ),
            prov_resolved_rate=_safe_ratio(
                sum(1 for r in agent_rows if r.prov_resolved_ok), n,
            ),
        ))

    return SmokeStatusResponse(
        window_days=window_days,
        total_agents=len(entries),
        entries=entries,
    )


class ArtifactSmokeEntryModel(BaseModel):
    artifact_type: str
    format: str
    integrity_ok: bool
    reviewer_parseable: bool
    measured_bytes: int
    measured_words: int
    error: str | None
    run_at: datetime | None


class ArtifactSmokeResponse(BaseModel):
    total: int
    passed: int
    failed: int
    entries: list[ArtifactSmokeEntryModel]


@router.get(
    "/admin/eval/artifact-smoke",
    response_model=ArtifactSmokeResponse,
)
async def get_artifact_smoke_status(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Latest ``ArtifactSmokeRunRow`` per artifact_type (collapsed)."""
    require_admin(auth)

    from sqlalchemy import select

    from cyrenza.models import ArtifactSmokeRunRow

    stmt = select(ArtifactSmokeRunRow).order_by(
        ArtifactSmokeRunRow.run_at.desc(),
    )
    rows = list((await session.execute(stmt)).scalars().all())

    latest: dict[str, ArtifactSmokeRunRow] = {}
    for r in rows:
        latest.setdefault(r.artifact_type, r)

    entries = [
        ArtifactSmokeEntryModel(
            artifact_type=r.artifact_type,
            format=r.format,
            integrity_ok=r.integrity_ok,
            reviewer_parseable=r.reviewer_parseable,
            measured_bytes=r.measured_bytes or 0,
            measured_words=r.measured_words or 0,
            error=r.error,
            run_at=r.run_at,
        )
        for _, r in sorted(latest.items())
    ]
    passed = sum(1 for e in entries if e.integrity_ok and e.reviewer_parseable)
    return ArtifactSmokeResponse(
        total=len(entries),
        passed=passed,
        failed=len(entries) - passed,
        entries=entries,
    )


class TriggerSmokeResponse(BaseModel):
    agents_run: int
    prompts_run: int
    prompts_passed: int


@router.post(
    "/admin/eval/trigger-smoke",
    response_model=TriggerSmokeResponse,
)
async def trigger_agent_smoke_now(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Run the nightly agent smoke synchronously."""
    require_admin(auth)
    from cyrenza.db import _session_factory
    from cyrenza.eval.smoke import run_nightly_smoke_across_all_agents

    if _session_factory is None:
        raise HTTPException(503, "DB session factory unavailable")

    summary = await run_nightly_smoke_across_all_agents(
        session_factory=_session_factory,
    )
    return TriggerSmokeResponse(
        agents_run=int(summary.get("agents_run", 0)),
        prompts_run=int(summary.get("prompts_run", 0)),
        prompts_passed=int(summary.get("prompts_passed", 0)),
    )


class TriggerArtifactSmokeResponse(BaseModel):
    total: int
    passed: int
    failed: int
    written: int


@router.post(
    "/admin/eval/trigger-artifact-smoke",
    response_model=TriggerArtifactSmokeResponse,
)
async def trigger_artifact_smoke_now(
    use_live_reviewer: bool = Query(default=False),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Run the 115-type artifact smoke synchronously."""
    require_admin(auth)
    from cyrenza.db import _session_factory
    from cyrenza.tools.artifact_synthesis.smoke import (
        persist_report,
        run_all_artifact_smoke,
    )

    report = run_all_artifact_smoke(use_live_reviewer=use_live_reviewer)
    written = 0
    if _session_factory is not None:
        written = await persist_report(
            report, session_factory=_session_factory,
        )
    return TriggerArtifactSmokeResponse(
        total=report.total,
        passed=report.passed,
        failed=report.failed,
        written=written,
    )
