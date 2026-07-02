"""Tranche 9 9A — eval harness tests.

Covers:

* Dataset YAML loading + version gate
* Judge prompt parsing (fenced JSON, trailing comma, key-value fallback)
* Composite score weights
* Regression detection vs rolling baseline
* Leaderboard assembly + industry filter
* Runner persistence
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from cyrenza.eval.judges import (
    JUDGE_DIMENSIONS,
    _parse_judge_output,
    composite_score,
    score_response,
)
from cyrenza.eval.reports import (
    _industry_of,
    _trend,
    build_leaderboard,
    recent_regressions,
)
from cyrenza.eval.runner import (
    DATASET_SCHEMA_VERSION,
    _compute_regression,
    load_dataset,
)
from cyrenza.models import AgentEvalRunRow, TenantRow, UserRow

TENANT = "t-eval"
USER = "u-eval"


async def _seed_tenant(db_session):
    t = TenantRow(id=TENANT, name="Eval Tenant", slug="eval-tenant")
    u = UserRow(
        id=USER, tenant_id=TENANT, email="u@eval.test",
        username="u-eval", role="user", status="active",
    )
    db_session.add(t); db_session.add(u)
    await db_session.flush()


# ---------------------------------------------------------------
# Dataset loading
# ---------------------------------------------------------------


def test_committed_legal_dataset_loads():
    ds = load_dataset("contract-review")
    assert ds is not None
    assert ds.version == DATASET_SCHEMA_VERSION
    assert len(ds.prompts) >= 5
    # Prompt hash is stable.
    assert len(ds.prompts[0].prompt_hash) == 32


def test_committed_finance_dataset_loads():
    ds = load_dataset("valuation-analysis")
    assert ds is not None
    assert ds.prompts


def test_unknown_agent_returns_none():
    assert load_dataset("cy-does-not-exist") is None


def test_wrong_version_rejected(tmp_path, monkeypatch):
    # Point at a temp dataset with the wrong version.
    monkeypatch.setattr(
        "cyrenza.eval.runner.DATASETS_DIR", tmp_path,
    )
    (tmp_path / "cy-fake.yaml").write_text(
        "version: WRONG\nprompts: []\n",
    )
    assert load_dataset("cy-fake") is None


def test_industry_extraction_from_legacy_prefix():
    """Legacy ``cy-<industry>-<name>`` pattern still parses (fallback
    when the registry lookup fails / agent isn't loaded)."""
    assert _industry_of("cy-finance-valuation") == "finance"
    assert _industry_of("cy-legal-x") == "legal"


def test_industry_extraction_falls_back_to_unknown():
    """Short ID with no cy- prefix and no live registry → unknown."""
    assert _industry_of("") == "unknown"
    assert _industry_of("just-some-id") == "unknown"


# ---------------------------------------------------------------
# Judge scoring
# ---------------------------------------------------------------


def test_composite_score_weights():
    scores = {
        "depth": 10.0,
        "citation_density": 10.0,
        "domain_vocabulary": 10.0,
        "factual_correctness": 10.0,
        "structural_quality": 10.0,
    }
    assert composite_score(scores) == pytest.approx(10.0)


def test_composite_handles_missing_dimension():
    # Only depth given — weighted slice only
    scores = {"depth": 10.0}
    result = composite_score(scores)
    # Depth weight is 0.30 → 3.0
    assert 2.9 <= result <= 3.1


def test_composite_clamps_to_10():
    bad = {d: 100 for d in JUDGE_DIMENSIONS}
    assert composite_score(bad) == 10.0


def test_parse_fenced_json_judge_output():
    raw = (
        "```json\n"
        '{"depth": 9, "citation_density": 8, "domain_vocabulary": 7,\n'
        ' "factual_correctness": 8, "structural_quality": 7,\n'
        ' "rationale": "solid answer"}\n'
        "```"
    )
    js = _parse_judge_output(raw, judge_model="opus")
    assert not js.parse_issue
    assert js.scores["depth"] == 9.0
    assert js.scores["structural_quality"] == 7.0
    assert "solid answer" in js.rationale


def test_parse_judge_output_tolerates_trailing_comma():
    raw = (
        "```json\n"
        '{"depth": 5, "citation_density": 5, "domain_vocabulary": 5,\n'
        ' "factual_correctness": 5, "structural_quality": 5,}\n'
        "```"
    )
    js = _parse_judge_output(raw, judge_model="opus")
    assert not js.parse_issue
    assert js.scores["depth"] == 5.0


def test_parse_judge_output_key_value_fallback():
    # Un-fenced, pseudo-markdown — the parser falls back to regex.
    raw = (
        "depth: 7\n"
        "citation_density: 6\n"
        "domain_vocabulary: 8\n"
        "factual_correctness: 7\n"
        "structural_quality: 6\n"
    )
    js = _parse_judge_output(raw, judge_model="opus")
    assert not js.parse_issue
    assert js.scores["depth"] == 7.0


def test_parse_judge_output_garbage_flags_issue():
    js = _parse_judge_output("sorry I cannot score that", judge_model="opus")
    assert js.parse_issue
    assert js.composite == 0.0


@pytest.mark.asyncio
async def test_score_response_happy_path(monkeypatch):
    fake_reply = (
        "```json\n"
        '{"depth": 8, "citation_density": 7, "domain_vocabulary": 9,\n'
        ' "factual_correctness": 8, "structural_quality": 7}\n'
        "```"
    )

    async def _fake_stream(*args, **kwargs):
        from cyrenza.llm.providers import BlockDelta
        yield BlockDelta(delta_type="text_delta", text=fake_reply)

    with patch(
        "cyrenza.llm.providers.get_provider",
    ) as mock_provider, patch(
        "cyrenza.llm.registry.get_model",
    ) as mock_model:
        inst = type("I", (), {"stream": lambda self, **kw: _fake_stream()})()
        mock_provider.return_value = inst
        mock_model.return_value = type("M", (), {"provider": "anthropic", "model_id": "opus"})()
        js = await score_response(
            prompt="Example prompt",
            response="Example response body.",
            judge_model="claude-opus-4-6",
        )

    # STALE (2026-07): score_response now returns a JudgeEnsembleResult
    # (single-judge ensemble by default), not a flat JudgeScores. The
    # per-judge fields (parse_issue / scores / judge_model) live on
    # js.primary; the ensemble surfaces n_valid + median_dimension_scores().
    assert js.n_valid == 1
    assert not js.primary.parse_issue
    assert js.median_dimension_scores()["depth"] == 8.0
    assert js.primary.judge_model == "claude-opus-4-6"


# ---------------------------------------------------------------
# Regression detection
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_regression_needs_prior_runs(db_session):
    await _seed_tenant(db_session)
    flag, delta = await _compute_regression(
        agent_id="cy-x", prompt_hash="p1",
        new_composite=5.0, db=db_session,
    )
    # No baseline → no flag
    assert flag is False
    assert delta is None


@pytest.mark.asyncio
async def test_regression_flags_material_drop(db_session, monkeypatch):
    await _seed_tenant(db_session)
    now = datetime.now(UTC)
    # Seed 4 prior runs around a mean of 8.0.
    for i, score in enumerate([7.8, 8.0, 8.1, 8.2]):
        db_session.add(AgentEvalRunRow(
            id=f"r-{i}", tenant_id=TENANT, agent_id="cy-x",
            dataset_version="t9.v1", prompt_hash="p1",
            prompt_tags=[], composite_score=score,
            scores={"depth": score},
            judge_model="opus",
            run_at=now - timedelta(days=7 * (4 - i)),
        ))
    await db_session.commit()

    flag, delta = await _compute_regression(
        agent_id="cy-x", prompt_hash="p1",
        new_composite=5.5, db=db_session,
    )
    assert flag is True
    assert delta is not None
    assert delta < 0


@pytest.mark.asyncio
async def test_regression_ignores_small_drop(db_session):
    await _seed_tenant(db_session)
    now = datetime.now(UTC)
    for i, score in enumerate([7.8, 8.0, 8.1, 8.2]):
        db_session.add(AgentEvalRunRow(
            id=f"r-{i}", tenant_id=TENANT, agent_id="cy-x",
            dataset_version="t9.v1", prompt_hash="p1",
            prompt_tags=[], composite_score=score,
            scores={"depth": score},
            judge_model="opus",
            run_at=now - timedelta(days=7 * (4 - i)),
        ))
    await db_session.commit()
    # Baseline ≈ 8.025, floor 0.3, k=1.5 → reject threshold ≈ 7.575.
    # 7.9 is a tiny dip — well above the threshold, should NOT flag.
    flag, delta = await _compute_regression(
        agent_id="cy-x", prompt_hash="p1",
        new_composite=7.9, db=db_session,
    )
    assert flag is False
    assert delta == pytest.approx(-0.125, abs=0.01)


# ---------------------------------------------------------------
# Leaderboard
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_leaderboard_empty_window_returns_empty(db_session):
    await _seed_tenant(db_session)
    result = await build_leaderboard(db=db_session, window_days=30)
    assert result == []


@pytest.mark.asyncio
async def test_leaderboard_groups_and_ranks(db_session):
    await _seed_tenant(db_session)
    now = datetime.now(UTC)
    rows = [
        ("cy-legal-x", 8.5),
        ("cy-legal-x", 8.2),
        ("cy-legal-y", 6.0),
        ("cy-finance-z", 9.1),
    ]
    for i, (agent_id, score) in enumerate(rows):
        db_session.add(AgentEvalRunRow(
            id=f"lb-{i}", tenant_id=None, agent_id=agent_id,
            dataset_version="t9.v1", prompt_hash=f"p{i}",
            prompt_tags=[], composite_score=score,
            scores={d: score for d in JUDGE_DIMENSIONS},
            judge_model="opus",
            run_at=now - timedelta(days=1),
        ))
    await db_session.commit()

    board = await build_leaderboard(db=db_session, window_days=30)
    # Sorted by composite_mean desc → finance-z first.
    assert board[0].agent_id == "cy-finance-z"
    # Legal filter collapses to 2 agents.
    legal = await build_leaderboard(
        db=db_session, window_days=30, industry="legal",
    )
    ids = [e.agent_id for e in legal]
    assert "cy-legal-x" in ids
    assert "cy-finance-z" not in ids


@pytest.mark.asyncio
async def test_recent_regressions_returns_flagged(db_session):
    await _seed_tenant(db_session)
    now = datetime.now(UTC)
    db_session.add(AgentEvalRunRow(
        id="reg-1", tenant_id=None, agent_id="cy-legal-x",
        dataset_version="t9.v1", prompt_hash="p1",
        prompt_tags=[], composite_score=4.0,
        scores={"depth": 4.0}, judge_model="opus",
        regression_flag=True, regression_delta=-3.5,
        run_at=now - timedelta(hours=12),
    ))
    db_session.add(AgentEvalRunRow(
        id="reg-2", tenant_id=None, agent_id="cy-legal-y",
        dataset_version="t9.v1", prompt_hash="p2",
        prompt_tags=[], composite_score=8.0,
        scores={"depth": 8.0}, judge_model="opus",
        regression_flag=False,
        run_at=now - timedelta(hours=1),
    ))
    await db_session.commit()

    regs = await recent_regressions(db=db_session, window_days=7)
    assert len(regs) == 1
    assert regs[0]["agent_id"] == "cy-legal-x"


def test_trend_increasing_series_positive():
    vals = [5.0, 5.5, 6.0, 6.5, 7.0, 7.5]
    assert _trend(vals) > 0


def test_trend_decreasing_series_negative():
    vals = [9.0, 8.5, 8.0, 7.5, 7.0, 6.5]
    assert _trend(vals) < 0


def test_trend_insufficient_data_returns_zero():
    assert _trend([7.0]) == 0.0
