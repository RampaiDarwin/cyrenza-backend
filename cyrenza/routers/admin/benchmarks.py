"""Capability 2 — admin benchmark triage endpoints.

The public page at ``/benchmarks/{vertical}`` shows aggregates. The
product team needs the per-prompt outcome detail to answer "why did
we lose on prompt Y?" — hence these admin-only endpoints.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import desc, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_admin
from cyrenza.models import BenchmarkRunRow

router = APIRouter(tags=["admin", "benchmarks"])


class BenchmarkOutcomeResponse(BaseModel):
    prompt: str
    cyrenza_composite: float
    rival_composite: float
    winner: str
    cyrenza_model: str
    rival_model: str
    delta_composite: float
    delta_dimensions: dict[str, float]


class BenchmarkRunDetailResponse(BaseModel):
    id: str
    vertical: str
    rival_provider: str
    rival_model: str
    agent_id: str
    run_at: datetime
    total_prompts: int
    cyrenza_wins: int
    rival_wins: int
    ties: int
    cyrenza_mean_composite: float
    rival_mean_composite: float
    mean_dimension_deltas: dict[str, float]
    outcomes: list[BenchmarkOutcomeResponse]


@router.get(
    "/admin/benchmarks/runs",
    response_model=list[BenchmarkRunDetailResponse],
)
async def list_benchmark_runs(
    vertical: str | None = Query(None, max_length=64),
    limit: int = Query(20, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List recent benchmark runs. Optionally filter by vertical."""
    require_admin(auth)
    stmt = select(BenchmarkRunRow).order_by(desc(BenchmarkRunRow.run_at)).limit(limit)
    if vertical:
        stmt = stmt.where(BenchmarkRunRow.vertical == vertical)
    rows = list((await session.execute(stmt)).scalars().all())
    return [_row_to_detail(r) for r in rows]


@router.get(
    "/admin/benchmarks/runs/{run_id}",
    response_model=BenchmarkRunDetailResponse,
)
async def get_benchmark_run(
    run_id: str,
    losing_only: bool = Query(
        False,
        description="When true, outcomes is filtered to prompts where "
        "Cyrenza lost — the 'why did we lose on prompt Y' view.",
    ),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Full per-prompt detail for one benchmark run."""
    require_admin(auth)
    row = (await session.execute(select(BenchmarkRunRow).where(BenchmarkRunRow.id == run_id))).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Benchmark run not found")
    detail = _row_to_detail(row)
    if losing_only:
        detail.outcomes = [o for o in detail.outcomes if o.winner != "cyrenza"]
    return detail


def _row_to_detail(row: BenchmarkRunRow) -> BenchmarkRunDetailResponse:
    return BenchmarkRunDetailResponse(
        id=row.id,
        vertical=row.vertical,
        rival_provider=row.rival_provider,
        rival_model=row.rival_model,
        agent_id=row.agent_id,
        run_at=row.run_at,
        total_prompts=row.total_prompts,
        cyrenza_wins=row.cyrenza_wins,
        rival_wins=row.rival_wins,
        ties=row.ties,
        cyrenza_mean_composite=row.cyrenza_mean_composite,
        rival_mean_composite=row.rival_mean_composite,
        mean_dimension_deltas=dict(row.mean_dimension_deltas or {}),
        outcomes=[
            BenchmarkOutcomeResponse(
                prompt=str(o.get("prompt") or ""),
                cyrenza_composite=float(o.get("cyrenza_composite") or 0.0),
                rival_composite=float(o.get("rival_composite") or 0.0),
                winner=str(o.get("winner") or ""),
                cyrenza_model=str(o.get("cyrenza_model") or ""),
                rival_model=str(o.get("rival_model") or ""),
                delta_composite=float(o.get("delta_composite") or 0.0),
                delta_dimensions=dict(o.get("delta_dimensions") or {}),
            )
            for o in (row.outcomes or [])
        ],
    )
