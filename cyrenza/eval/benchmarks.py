"""Capability 2 — public benchmark registry + runner.

A *benchmark* is a curated prompt set bound to one vertical (finance,
legal, commercial real estate) that the platform runs head-to-head
against a named rival on a monthly cadence. The resulting
:class:`BenchmarkRunRow` drives the unauthenticated
``/benchmarks/{vertical}`` public page so prospects can see real
win-rate data, and the admin triage endpoints so the product team
can explore per-prompt outcomes.

Design notes:

  * Prompt curation is the expensive part and is intentionally
    handled outside this module. Benchmark YAML lives in
    ``cyrenza/eval/benchmarks/{vertical}.yaml``; the plan calls for
    100 prompts per pilot vertical but this repo ships a minimal
    seed set so the pipeline is exercisable from day one.
  * The runner reuses :func:`run_head_to_head` so the scoring
    surface is identical to the admin-only head-to-head mode — no
    chance of divergent rubrics.
  * Results are **global**, not per-tenant. The public endpoint does
    not require auth and the table is not in RLS.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import structlog
import yaml
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.eval.head_to_head import HeadToHeadSummary, run_head_to_head
from cyrenza.models import BenchmarkRunRow

logger = structlog.get_logger(__name__)


BENCHMARKS_DIR = Path(__file__).parent / "benchmarks"


@dataclass(frozen=True)
class BenchmarkSpec:
    """One curated benchmark suite."""

    vertical: str
    agent_id: str
    prompts: list[str]
    reference_answers: dict[str, str]
    description: str


def load_benchmark(vertical: str) -> BenchmarkSpec:
    """Read ``cyrenza/eval/benchmarks/{vertical}.yaml`` and return a
    :class:`BenchmarkSpec`. Raises if the file is missing so the
    scheduled runner surfaces the misconfiguration rather than
    silently skipping a vertical."""
    path = BENCHMARKS_DIR / f"{vertical}.yaml"
    if not path.exists():
        raise FileNotFoundError(
            f"Benchmark spec not found: {path}. Add the vertical's prompt set to cyrenza/eval/benchmarks/."
        )
    with open(path) as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict):
        raise ValueError(f"Malformed benchmark spec: {path}")
    prompts = list(raw.get("prompts") or [])
    if not prompts:
        raise ValueError(f"Benchmark {vertical} has no prompts — the file must declare at least one.")
    references = dict(raw.get("reference_answers") or {})
    return BenchmarkSpec(
        vertical=str(raw.get("vertical") or vertical),
        agent_id=str(raw["agent_id"]),
        prompts=[str(p) for p in prompts],
        reference_answers={str(k): str(v) for k, v in references.items()},
        description=str(raw.get("description") or ""),
    )


def available_verticals() -> list[str]:
    """Return every vertical that has a registered benchmark YAML.
    Stable ordering for the public leaderboard."""
    if not BENCHMARKS_DIR.exists():
        return []
    return sorted(p.stem for p in BENCHMARKS_DIR.glob("*.yaml"))


async def run_benchmark(
    spec: BenchmarkSpec,
    *,
    agent,
    rival_provider: str,
    rival_model: str,
    session: AsyncSession,
) -> BenchmarkRunRow:
    """Execute one benchmark end-to-end and persist a ``BenchmarkRunRow``.

    Returns the persisted row (caller commits)."""
    summary: HeadToHeadSummary = await run_head_to_head(
        agent=agent,
        prompts=spec.prompts,
        rival_provider=rival_provider,
        rival_model=rival_model,
        reference_answers=spec.reference_answers,
    )
    row = BenchmarkRunRow(
        id=str(uuid.uuid4()),
        vertical=spec.vertical,
        rival_provider=rival_provider,
        rival_model=rival_model,
        agent_id=spec.agent_id,
        total_prompts=summary.total_prompts,
        cyrenza_wins=summary.cyrenza_wins,
        rival_wins=summary.rival_wins,
        ties=summary.ties,
        cyrenza_mean_composite=summary.cyrenza_mean_composite,
        rival_mean_composite=summary.rival_mean_composite,
        mean_dimension_deltas=dict(summary.mean_dimension_deltas),
        outcomes=[
            {
                "prompt": o.prompt[:500],
                "cyrenza_composite": o.cyrenza_composite,
                "rival_composite": o.rival_composite,
                "winner": "cyrenza" if o.cyrenza_wins else "rival",
                "cyrenza_model": o.cyrenza_model,
                "rival_model": o.rival_model,
                "delta_composite": o.delta_composite,
                "delta_dimensions": o.delta_dimensions(),
            }
            for o in summary.outcomes
        ],
        run_at=datetime.now(UTC),
    )
    session.add(row)
    logger.info(
        "benchmark_run_persisted",
        vertical=spec.vertical,
        rival_provider=rival_provider,
        rival_model=rival_model,
        total_prompts=row.total_prompts,
        cyrenza_wins=row.cyrenza_wins,
    )
    return row
