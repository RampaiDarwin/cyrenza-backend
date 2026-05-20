"""Capability 2 — public benchmark reports.

Unauthenticated endpoint that surfaces Cyrenza's monthly head-to-head
results per vertical. Consumed by the marketing site so prospects
can see real win-rate data without a login.

One endpoint today:

  * ``GET /benchmarks/{vertical}`` — latest run per rival for the
    requested vertical. Returns JSON; the FE renders the HTML page
    (handled in the Next.js repo, not here).
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc, select

from cyrenza.db import get_session_factory
from cyrenza.eval.benchmarks import available_verticals
from cyrenza.models import BenchmarkRunRow

router = APIRouter(tags=["benchmarks"])


class BenchmarkSnapshotResponse(BaseModel):
    rival_provider: str
    rival_model: str
    agent_id: str
    run_at: datetime
    total_prompts: int
    cyrenza_wins: int
    rival_wins: int
    ties: int
    win_rate: float
    cyrenza_mean_composite: float
    rival_mean_composite: float
    mean_dimension_deltas: dict[str, float]


class BenchmarkVerticalResponse(BaseModel):
    vertical: str
    snapshots: list[BenchmarkSnapshotResponse]


@router.get(
    "/benchmarks/{vertical}",
    response_model=BenchmarkVerticalResponse,
)
async def get_benchmark_vertical(vertical: str):
    """Latest run per rival for the requested vertical. Public — no
    auth required. Returns 404 when the vertical has no benchmark
    spec registered."""
    if vertical not in available_verticals():
        raise HTTPException(
            status_code=404,
            detail=(f"No benchmark registered for vertical '{vertical}'. Available: {available_verticals()}"),
        )
    factory = get_session_factory()
    async with factory() as session:
        # One run per (rival_provider, rival_model); pick the newest.
        stmt = (
            select(BenchmarkRunRow)
            .where(BenchmarkRunRow.vertical == vertical)
            .order_by(desc(BenchmarkRunRow.run_at))
            .limit(50)
        )
        rows = list((await session.execute(stmt)).scalars().all())
    # Keep the latest per rival — dedupe while preserving ordering.
    latest_per_rival: dict[tuple[str, str], BenchmarkRunRow] = {}
    for row in rows:
        key = (row.rival_provider, row.rival_model)
        if key not in latest_per_rival:
            latest_per_rival[key] = row

    snapshots = [
        BenchmarkSnapshotResponse(
            rival_provider=r.rival_provider,
            rival_model=r.rival_model,
            agent_id=r.agent_id,
            run_at=r.run_at,
            total_prompts=r.total_prompts,
            cyrenza_wins=r.cyrenza_wins,
            rival_wins=r.rival_wins,
            ties=r.ties,
            win_rate=(r.cyrenza_wins / r.total_prompts if r.total_prompts > 0 else 0.0),
            cyrenza_mean_composite=r.cyrenza_mean_composite,
            rival_mean_composite=r.rival_mean_composite,
            mean_dimension_deltas=dict(r.mean_dimension_deltas or {}),
        )
        for r in latest_per_rival.values()
    ]
    return BenchmarkVerticalResponse(vertical=vertical, snapshots=snapshots)
