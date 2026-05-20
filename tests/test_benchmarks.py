"""Capability 2 — public benchmark runner + registry.

Verifies:
  * ``available_verticals`` returns every seeded YAML.
  * ``load_benchmark`` parses a real file off disk.
  * ``run_benchmark`` persists a ``BenchmarkRunRow`` with the right
    aggregate shape given a mocked head-to-head summary.
  * A bad vertical raises FileNotFoundError with a helpful message.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.db import Base
from cyrenza.eval.benchmarks import (
    BenchmarkSpec,
    available_verticals,
    load_benchmark,
    run_benchmark,
)
from cyrenza.eval.head_to_head import HeadToHeadOutcome, HeadToHeadSummary
from cyrenza.eval.judges import JUDGE_DIMENSIONS
from cyrenza.models import BenchmarkRunRow


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    db_path = tmp_path / "bench_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


def test_available_verticals_finds_seed_set():
    vs = available_verticals()
    assert "finance" in vs
    assert "legal" in vs
    assert "commercial_real_estate" in vs


def test_load_benchmark_parses_finance_seed():
    spec = load_benchmark("finance")
    assert spec.vertical == "finance"
    assert spec.agent_id == "credit-risk"
    assert len(spec.prompts) >= 3
    assert spec.description


def test_load_benchmark_missing_vertical_raises():
    with pytest.raises(FileNotFoundError, match="not found"):
        load_benchmark("nonexistent-vertical")


@pytest.mark.asyncio
async def test_run_benchmark_persists_aggregate_row(isolated_db):
    spec = BenchmarkSpec(
        vertical="finance",
        agent_id="credit-risk",
        prompts=["Value Acme.", "Assess covenants."],
        reference_answers={},
        description="",
    )
    dims = {d: 1.5 for d in JUDGE_DIMENSIONS}

    # Stub the head-to-head run: cyrenza wins both.
    outcome_a = HeadToHeadOutcome(
        prompt="Value Acme.",
        cyrenza_response="c", cyrenza_model="claude-sonnet",
        cyrenza_composite=8.0, cyrenza_dimensions={d: 8.0 for d in JUDGE_DIMENSIONS},
        rival_response="r", rival_provider="openai", rival_model="gpt-5",
        rival_composite=6.5, rival_dimensions={d: 6.5 for d in JUDGE_DIMENSIONS},
    )
    outcome_b = HeadToHeadOutcome(
        prompt="Assess covenants.",
        cyrenza_response="c2", cyrenza_model="claude-sonnet",
        cyrenza_composite=7.8, cyrenza_dimensions={d: 7.8 for d in JUDGE_DIMENSIONS},
        rival_response="r2", rival_provider="openai", rival_model="gpt-5",
        rival_composite=6.0, rival_dimensions={d: 6.0 for d in JUDGE_DIMENSIONS},
    )
    summary = HeadToHeadSummary(
        agent_id="credit-risk",
        rival_provider="openai",
        rival_model="gpt-5",
        total_prompts=2,
        cyrenza_wins=2,
        rival_wins=0,
        ties=0,
        cyrenza_mean_composite=7.9,
        rival_mean_composite=6.25,
        mean_dimension_deltas=dims,
        outcomes=[outcome_a, outcome_b],
    )

    class _FakeAgent:
        agent_id = "credit-risk"
        spec = {"agent_id": "credit-risk"}

    async def _fake_h2h(**kwargs):
        return summary

    with patch("cyrenza.eval.benchmarks.run_head_to_head", new=_fake_h2h):
        row = await run_benchmark(
            spec, agent=_FakeAgent(),
            rival_provider="openai", rival_model="gpt-5",
            session=isolated_db,
        )
        await isolated_db.commit()

    persisted = (await isolated_db.execute(
        select(BenchmarkRunRow).where(BenchmarkRunRow.id == row.id)
    )).scalar_one()
    assert persisted.vertical == "finance"
    assert persisted.rival_provider == "openai"
    assert persisted.rival_model == "gpt-5"
    assert persisted.total_prompts == 2
    assert persisted.cyrenza_wins == 2
    assert persisted.cyrenza_mean_composite == pytest.approx(7.9)
    assert persisted.rival_mean_composite == pytest.approx(6.25)
    # Outcomes JSONB carries per-prompt detail the admin triage reads
    assert len(persisted.outcomes) == 2
    assert persisted.outcomes[0]["winner"] == "cyrenza"
    assert "delta_dimensions" in persisted.outcomes[0]
