"""Cross-family judge ensemble (Plan-3 Item #5).

The eval harness used to call one judge model per response. PR5 added
``judge_model`` for visibility but didn't address the underlying
single-judge bias the audit's Finding #15 surfaced. This module tests
the new ensemble path:

* :func:`cyrenza.eval.judges.score_response` runs every model in
  ``settings.eval_judge_models`` in parallel and returns a
  :class:`JudgeEnsembleResult` whose ``composite`` is the median of
  the per-judge composites.
* Judges with ``parse_issue=True`` are dropped before the median.
* Per-judge LLM exceptions degrade gracefully — the failed judge
  becomes ``parse_issue=True`` and the others still contribute.
* The persistable JSONB shape matches what migration 055 expects.
"""

from __future__ import annotations

import statistics
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.eval.judges import (
    JUDGE_DIMENSIONS,
    JudgeEnsembleResult,
    JudgeScores,
    _median_composite,
    _resolve_judge_models,
    score_response,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _scores(model_id: str, *, depth: float = 8.0, citation: float = 7.0,
            domain: float = 7.0, factual: float = 8.0, structural: float = 7.0,
            parse_issue: bool = False) -> JudgeScores:
    """Build a :class:`JudgeScores` with all 5 dimensions populated."""
    raw = {
        "depth": depth, "citation_density": citation,
        "domain_vocabulary": domain, "factual_correctness": factual,
        "structural_quality": structural,
    }
    composite = (
        0.30 * depth + 0.20 * citation + 0.15 * domain
        + 0.25 * factual + 0.10 * structural
    )
    return JudgeScores(
        scores=raw,
        composite=round(composite, 3),
        rationale="",
        parse_issue=parse_issue,
        judge_model=model_id,
    )


# ---------------------------------------------------------------------------
# _resolve_judge_models
# ---------------------------------------------------------------------------


class TestResolveJudgeModels:
    def test_explicit_override_short_circuits_to_single_judge(self):
        ids, mode = _resolve_judge_models("claude-haiku-4-5")
        assert ids == ["claude-haiku-4-5"], (
            "An explicit judge_model override must short-circuit to "
            "single-judge mode for that model — preserves test/admin "
            "control."
        )
        assert mode == "override_single"

    def test_settings_list_returns_trio_in_declared_order(self):
        # Default settings.eval_judge_models is the trio.
        ids, mode = _resolve_judge_models(None)
        assert isinstance(ids, list) and len(ids) >= 1
        # Default trio: anthropic + openai + google
        assert "claude-opus-4-6" in ids
        assert "gpt-5.4" in ids
        assert "gemini-2.5-pro" in ids
        assert mode == "ensemble"


# ---------------------------------------------------------------------------
# _median_composite — pure function
# ---------------------------------------------------------------------------


class TestMedianComposite:
    def test_three_valid_judges_returns_median_and_count(self):
        per = [
            _scores("a", depth=8.0),
            _scores("b", depth=7.0),
            _scores("c", depth=9.0),
        ]
        composite, n_valid = _median_composite(per)
        # Sorted composites are roughly close; median is the middle.
        assert n_valid == 3
        # Sanity check — median of three valid composites is the median.
        expected = round(statistics.median([j.composite for j in per]), 3)
        assert composite == expected

    def test_one_judge_with_parse_issue_excluded_from_median(self):
        per = [
            _scores("a", depth=8.0),
            _scores("b", depth=7.0),
            _scores("c", parse_issue=True),  # excluded
        ]
        composite, n_valid = _median_composite(per)
        assert n_valid == 2
        valid = [per[0].composite, per[1].composite]
        assert composite == round(statistics.median(valid), 3)

    def test_all_judges_parse_issue_returns_zero_and_zero_valid(self):
        per = [
            _scores("a", parse_issue=True),
            _scores("b", parse_issue=True),
            _scores("c", parse_issue=True),
        ]
        composite, n_valid = _median_composite(per)
        assert composite == 0.0
        assert n_valid == 0

    def test_empty_per_judge_returns_zero(self):
        composite, n_valid = _median_composite([])
        assert composite == 0.0
        assert n_valid == 0


# ---------------------------------------------------------------------------
# JudgeEnsembleResult — to_persistable + dimension medians
# ---------------------------------------------------------------------------


class TestJudgeEnsembleResultShape:
    def test_to_persistable_matches_jsonb_column_shape(self):
        ensemble = JudgeEnsembleResult(
            per_judge=[
                _scores("claude-opus-4-6", depth=9.0),
                _scores("gpt-5.4", depth=7.0),
            ],
            composite=8.0,
            n_valid=2,
        )
        payload = ensemble.to_persistable()
        assert isinstance(payload, list) and len(payload) == 2
        # Each entry must have the keys the migration's JSONB column
        # documents — model_id, scores, composite, parse_issue.
        for entry in payload:
            assert set(entry.keys()) == {
                "model_id", "scores", "composite", "parse_issue",
            }
            assert isinstance(entry["scores"], dict)
            assert isinstance(entry["composite"], float)
            assert isinstance(entry["parse_issue"], bool)

    def test_primary_judge_model_is_first_non_empty(self):
        ensemble = JudgeEnsembleResult(
            per_judge=[
                JudgeScores(parse_issue=True, judge_model=""),
                _scores("gpt-5.4", depth=7.0),
            ],
            composite=7.0,
            n_valid=1,
        )
        # First non-empty judge_model is gpt-5.4 (index 1).
        assert ensemble.primary_judge_model == "gpt-5.4"

    def test_median_dimension_scores_excludes_parse_issue_judges(self):
        ensemble = JudgeEnsembleResult(
            per_judge=[
                _scores("a", depth=8.0, citation=7.0),
                _scores("b", depth=6.0, citation=9.0),
                _scores("c", depth=10.0, citation=10.0, parse_issue=True),
            ],
            composite=7.0,
            n_valid=2,
        )
        med = ensemble.median_dimension_scores()
        # Median of [8.0, 6.0] = 7.0 ; median of [7.0, 9.0] = 8.0
        # Judge "c" is excluded.
        assert med["depth"] == 7.0
        assert med["citation_density"] == 8.0


# ---------------------------------------------------------------------------
# score_response — end-to-end ensemble path with mocked single-judge
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestScoreResponseEnsemble:
    """The public ``score_response`` runs every judge in parallel, then
    aggregates. We mock the per-judge function (``score_response_single``)
    so these tests don't touch real LLM providers."""

    async def test_three_judges_aggregate_to_median_composite(self):
        async def fake_single(*, prompt, response, reference_answer, judge_model):
            # Each judge returns a known composite for predictable median.
            depth = {
                "claude-opus-4-6": 8.0,
                "gpt-5.4": 7.0,
                "gemini-2.5-pro": 9.0,
            }.get(judge_model, 6.0)
            return _scores(judge_model, depth=depth)

        with patch(
            "cyrenza.eval.judges.score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="test", response="answer",
            )
        assert isinstance(result, JudgeEnsembleResult)
        assert result.n_valid == 3
        assert len(result.per_judge) == 3
        # Median of the three judges' composites.
        per_composites = [j.composite for j in result.per_judge]
        assert result.composite == round(statistics.median(per_composites), 3)

    async def test_one_judge_raises_falls_back_to_parse_issue(self):
        """asyncio.gather without return_exceptions=True would raise on
        the first failed judge. The wrapper must catch each exception
        and downgrade to parse_issue=True so the others still contribute.
        """
        async def fake_single(*, prompt, response, reference_answer, judge_model):
            if judge_model == "gpt-5.4":
                raise RuntimeError("simulated provider outage")
            return _scores(judge_model, depth=8.0)

        with patch(
            "cyrenza.eval.judges.score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="test", response="answer",
            )
        assert result.n_valid == 2  # opus + gemini contributed
        # Exactly one judge has parse_issue=True (the GPT one that raised).
        failed = [j for j in result.per_judge if j.parse_issue]
        assert len(failed) == 1
        assert failed[0].judge_model == "gpt-5.4"

    async def test_all_judges_fail_returns_zero_composite(self):
        async def fake_single(*, prompt, response, reference_answer, judge_model):
            raise RuntimeError("everything is broken")

        with patch(
            "cyrenza.eval.judges.score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="test", response="answer",
            )
        assert result.n_valid == 0
        assert result.composite == 0.0
        # All three judges still appear in per_judge with parse_issue=True
        # so the persisted JSONB carries the full attempt record.
        assert len(result.per_judge) == 3
        assert all(j.parse_issue for j in result.per_judge)

    async def test_explicit_judge_model_runs_only_that_judge(self):
        """Single-judge mode (test/admin override) must skip the
        ensemble entirely."""
        called: list[str] = []

        async def fake_single(*, prompt, response, reference_answer, judge_model):
            called.append(judge_model)
            return _scores(judge_model, depth=8.0)

        with patch(
            "cyrenza.eval.judges.score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="test", response="answer",
                judge_model="claude-haiku-4-5",
            )
        assert called == ["claude-haiku-4-5"]
        assert len(result.per_judge) == 1
        assert result.n_valid == 1


# ---------------------------------------------------------------------------
# Pinning — settings default has 3 distinct providers
# ---------------------------------------------------------------------------


class TestEnsembleConfigPinning:
    def test_default_judge_models_covers_three_distinct_providers(self):
        """The whole point of the ensemble is cross-family bias
        reduction. If all three judges came from the same provider,
        the ensemble would only catch single-MODEL bias, not
        single-PROVIDER bias. Pin the default to span 3 families."""
        from cyrenza.config import get_settings
        import json

        settings = get_settings()
        raw = settings.eval_judge_models
        ids = json.loads(raw)
        assert len(ids) >= 3

        # Crude but stable provider classification.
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
