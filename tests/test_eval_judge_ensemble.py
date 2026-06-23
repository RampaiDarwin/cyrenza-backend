"""Cross-family judge ensemble — current contract.

History (2026-06-12 debt sweep): the transplanted version of this file
asserted the pre-redesign API — a ``_median_composite`` free function, a
``_resolve_judge_models`` settings resolver, and a
``JudgeEnsembleResult(per_judge=...)`` constructor. The production
redesign moved the median logic into :class:`JudgeEnsembleResult`
properties (``composite``, ``n_valid``, ``median_dimension_scores``),
replaced settings-driven resolution with the explicit
``judge_models_override`` parameter (driven per-dataset via
``dataset.judges`` in the runner), and renamed the per-judge call to
``_score_response_single``. This module tests what exists.

Known intentional contract changes captured here:

* ``to_persistable()`` now DROPS parse-failed judges (the JSONB surface
  only carries usable signal); the old shape included them with
  ``parse_issue`` flags.
* Multi-judge mode runs judges sequentially with per-judge isolation —
  one judge's exception downgrades to ``parse_issue=True`` without
  poisoning the others.
* ``settings.eval_judge_models`` still defaults to the cross-family trio
  but is currently read by no production code path — the only live
  multi-judge driver is a dataset-level ``judges:`` list. The pinning
  test stays so the default is honest whenever the wiring lands.
"""

from __future__ import annotations

import statistics
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.eval.judges import (
    JudgeEnsembleResult,
    JudgeScores,
    composite_score,
    score_response,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _scores(model_id: str, *, depth: float = 8.0, citation: float = 7.0,
            domain: float = 7.0, factual: float = 8.0, structural: float = 7.0,
            parse_issue: bool = False) -> JudgeScores:
    """Build a :class:`JudgeScores` with all 5 dimensions populated.
    Composite uses the production weighting via :func:`composite_score`
    so these fixtures can never drift from the real formula."""
    raw = {
        "depth": depth, "citation_density": citation,
        "domain_vocabulary": domain, "factual_correctness": factual,
        "structural_quality": structural,
    }
    return JudgeScores(
        scores=raw,
        composite=composite_score(raw),
        rationale="",
        parse_issue=parse_issue,
        judge_model=model_id,
    )


def _ensemble(*judges: JudgeScores) -> JudgeEnsembleResult:
    """Wrap fixture judges in the primary/extras constructor shape."""
    if not judges:
        return JudgeEnsembleResult(primary=None, extras=[])
    return JudgeEnsembleResult(primary=judges[0], extras=list(judges[1:]))


# ---------------------------------------------------------------------------
# Median composite — now a property on JudgeEnsembleResult
# ---------------------------------------------------------------------------


class TestEnsembleMedianComposite:
    def test_three_valid_judges_composite_is_median(self):
        per = [
            _scores("a", depth=8.0),
            _scores("b", depth=7.0),
            _scores("c", depth=9.0),
        ]
        ens = _ensemble(*per)
        assert ens.n_valid == 3
        expected = statistics.median([j.composite for j in per])
        assert ens.composite == pytest.approx(expected)

    def test_parse_issue_judge_excluded_from_median(self):
        per = [
            _scores("a", depth=8.0),
            _scores("b", depth=7.0),
            _scores("c", parse_issue=True),  # excluded
        ]
        ens = _ensemble(*per)
        assert ens.n_valid == 2
        valid = [per[0].composite, per[1].composite]
        assert ens.composite == pytest.approx(statistics.median(valid))

    def test_all_judges_parse_issue_gives_zero_composite(self):
        ens = _ensemble(
            _scores("a", parse_issue=True),
            _scores("b", parse_issue=True),
            _scores("c", parse_issue=True),
        )
        assert ens.composite == 0.0
        assert ens.n_valid == 0

    def test_empty_ensemble_gives_zero(self):
        ens = _ensemble()
        assert ens.composite == 0.0
        assert ens.n_valid == 0


# ---------------------------------------------------------------------------
# JudgeEnsembleResult — to_persistable + dimension medians
# ---------------------------------------------------------------------------


class TestJudgeEnsembleResultShape:
    def test_to_persistable_matches_jsonb_column_shape(self):
        ens = _ensemble(
            _scores("claude-opus-4-6", depth=9.0),
            _scores("gpt-5.4", depth=7.0),
        )
        payload = ens.to_persistable()
        assert isinstance(payload, list) and len(payload) == 2
        for entry in payload:
            assert set(entry.keys()) == {"model_id", "scores", "composite"}
            assert isinstance(entry["scores"], dict)
            assert isinstance(entry["composite"], float)

    def test_to_persistable_drops_parse_failed_judges(self):
        """Contract change vs the pre-redesign shape: parse-failed
        judges are excluded so persistence only carries usable signal."""
        ens = _ensemble(
            _scores("claude-opus-4-6", depth=9.0),
            _scores("gpt-5.4", parse_issue=True),
        )
        payload = ens.to_persistable()
        assert len(payload) == 1
        assert payload[0]["model_id"] == "claude-opus-4-6"

    def test_median_dimension_scores_excludes_parse_issue_judges(self):
        ens = _ensemble(
            _scores("a", depth=8.0, citation=7.0),
            _scores("b", depth=6.0, citation=9.0),
            _scores("c", depth=10.0, citation=10.0, parse_issue=True),
        )
        med = ens.median_dimension_scores()
        # Median of [8.0, 6.0] = 7.0 ; median of [7.0, 9.0] = 8.0.
        # Judge "c" is excluded.
        assert med["depth"] == 7.0
        assert med["citation_density"] == 8.0

    def test_median_dimension_scores_empty_when_no_valid_judges(self):
        ens = _ensemble(_scores("a", parse_issue=True))
        assert ens.median_dimension_scores() == {}


# ---------------------------------------------------------------------------
# score_response — single-judge default + multi-judge via override
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestScoreResponseEnsemble:
    """``score_response`` runs one judge by default and the full list
    when ``judge_models_override`` names 2+ models. The per-judge call
    (``_score_response_single``) is mocked so no real provider runs."""

    async def test_override_trio_aggregates_to_median_composite(self):
        async def fake_single(*, prompt, response, reference_answer, judge_model):
            depth = {
                "claude-opus-4-6": 8.0,
                "gpt-5.4": 7.0,
                "gemini-2.5-pro": 9.0,
            }.get(judge_model, 6.0)
            return _scores(judge_model, depth=depth)

        with patch(
            "cyrenza.eval.judges._score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="test", response="answer",
                judge_models_override=[
                    "claude-opus-4-6", "gpt-5.4", "gemini-2.5-pro",
                ],
            )
        assert isinstance(result, JudgeEnsembleResult)
        assert result.n_valid == 3
        all_judges = [result.primary, *result.extras]
        assert len(all_judges) == 3
        per_composites = [j.composite for j in all_judges]
        assert result.composite == pytest.approx(
            statistics.median(per_composites)
        )

    async def test_one_judge_raises_downgrades_to_parse_issue(self):
        """One judge's exception must not poison the ensemble — the
        failed judge surfaces as ``parse_issue=True`` and is excluded
        from the median by ``n_valid``."""
        async def fake_single(*, prompt, response, reference_answer, judge_model):
            if judge_model == "gpt-5.4":
                raise RuntimeError("simulated provider outage")
            return _scores(judge_model, depth=8.0)

        with patch(
            "cyrenza.eval.judges._score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="test", response="answer",
                judge_models_override=[
                    "claude-opus-4-6", "gpt-5.4", "gemini-2.5-pro",
                ],
            )
        assert result.n_valid == 2
        failed = [
            j for j in [result.primary, *result.extras] if j.parse_issue
        ]
        assert len(failed) == 1
        assert failed[0].judge_model == "gpt-5.4"

    async def test_all_judges_fail_returns_zero_composite(self):
        async def fake_single(*, prompt, response, reference_answer, judge_model):
            raise RuntimeError("everything is broken")

        with patch(
            "cyrenza.eval.judges._score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="test", response="answer",
                judge_models_override=[
                    "claude-opus-4-6", "gpt-5.4", "gemini-2.5-pro",
                ],
            )
        assert result.n_valid == 0
        assert result.composite == 0.0
        # All three judges still appear (primary + extras) with
        # parse_issue=True so the attempt record is complete in-memory;
        # to_persistable() is what drops them.
        all_judges = [result.primary, *result.extras]
        assert len(all_judges) == 3
        assert all(j.parse_issue for j in all_judges)

    async def test_no_override_runs_single_judge(self):
        """Default mode is one judge call (judge_model=None falls to
        the configured default inside _score_response_single)."""
        called: list = []

        async def fake_single(*, prompt, response, reference_answer, judge_model):
            called.append(judge_model)
            return _scores(judge_model or "default", depth=8.0)

        with patch(
            "cyrenza.eval.judges._score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(prompt="test", response="answer")
        assert called == [None]
        assert result.extras == []
        assert result.n_valid == 1

    async def test_explicit_judge_model_runs_only_that_judge(self):
        called: list[str] = []

        async def fake_single(*, prompt, response, reference_answer, judge_model):
            called.append(judge_model)
            return _scores(judge_model, depth=8.0)

        with patch(
            "cyrenza.eval.judges._score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="test", response="answer",
                judge_model="claude-haiku-4-5",
            )
        assert called == ["claude-haiku-4-5"]
        assert result.extras == []
        assert result.n_valid == 1


# ---------------------------------------------------------------------------
# Pinning — settings default has 3 distinct providers
# ---------------------------------------------------------------------------


class TestEnsembleConfigPinning:
    def test_default_judge_models_covers_three_distinct_providers(self):
        """The point of the ensemble default is cross-family bias
        reduction. Pin the default to span 3 provider families. (The
        setting is currently unwired — no production reader — but the
        default must stay honest for whenever the wiring lands.)"""
        import json

        from cyrenza.config import get_settings

        settings = get_settings()
        ids = json.loads(settings.eval_judge_models)
        assert len(ids) >= 3

        def _provider(model_id: str) -> str:
            if model_id.startswith("claude-"):
                return "anthropic"
            if model_id.startswith("gpt-") or model_id.startswith("o"):
                return "openai"
            if model_id.startswith("gemini-"):
                return "google"
            return "other"

        providers = {_provider(m) for m in ids}
        assert len(providers) >= 3, (
            f"Default ensemble must span at least 3 distinct providers; "
            f"got {providers} from {ids}"
        )
