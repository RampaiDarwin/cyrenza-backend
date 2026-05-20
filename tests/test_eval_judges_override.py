"""R9 — per-dataset judge override + mode metric.

The eval harness defaults to a cross-family ensemble (opus + gpt + gemini)
for every agent. R9 lets an individual dataset YAML declare
``judges: [model_id, ...]`` to opt that agent into a cheaper judge config
— a single Sonnet judge for mature agents, a two-model pair for
"agreement-worthy" ones, the harness default for everything else.

These tests cover three surfaces:

1. ``_resolve_judge_models`` priority — explicit single > dataset list >
   settings.eval_judge_models > settings.eval_judge_model > registry fallback.
2. ``score_response`` forwards ``dataset_id`` + resolved ``mode`` to the
   judge-mode metric so ops can see which datasets opted in.
3. ``load_dataset`` reads the new top-level ``judges:`` YAML field and
   ``run_dataset_for_agent`` threads it through to ``run_one_prompt``.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
import yaml

from cyrenza.eval.judges import (
    JudgeEnsembleResult,
    JudgeScores,
    _resolve_judge_models,
    score_response,
)
from cyrenza.eval.runner import load_dataset

# ---------------------------------------------------------------------------
# _resolve_judge_models — dataset list override
# ---------------------------------------------------------------------------


class TestResolveJudgeModelsWithDatasetOverride:
    def test_dataset_override_returns_list_and_override_list_mode(self):
        ids, mode = _resolve_judge_models(
            None, judge_models_override=["claude-sonnet-4-6"],
        )
        assert ids == ["claude-sonnet-4-6"]
        assert mode == "override_list"

    def test_dataset_override_takes_priority_over_settings_ensemble(self):
        # Even though the default settings.eval_judge_models is the trio,
        # a dataset-level override wins.
        ids, mode = _resolve_judge_models(
            None,
            judge_models_override=["claude-opus-4-6", "claude-sonnet-4-6"],
        )
        assert ids == ["claude-opus-4-6", "claude-sonnet-4-6"]
        assert mode == "override_list"

    def test_explicit_single_judge_beats_dataset_override(self):
        # Explicit judge_model (the single-string admin/test override)
        # must beat the dataset list — preserves historical contract.
        ids, mode = _resolve_judge_models(
            "claude-haiku-4-5",
            judge_models_override=["claude-sonnet-4-6"],
        )
        assert ids == ["claude-haiku-4-5"]
        assert mode == "override_single"

    def test_empty_dataset_override_falls_through_to_settings(self):
        # Empty or None override must NOT short-circuit — otherwise
        # omitting ``judges:`` from YAML would accidentally degrade
        # to the single-judge fallback.
        ids, mode = _resolve_judge_models(
            None, judge_models_override=[],
        )
        # Falls through to settings trio.
        assert len(ids) >= 1
        assert mode == "ensemble"

    def test_whitespace_entries_in_override_are_dropped(self):
        ids, mode = _resolve_judge_models(
            None,
            judge_models_override=["claude-sonnet-4-6", "   ", ""],
        )
        assert ids == ["claude-sonnet-4-6"]
        assert mode == "override_list"

    def test_all_whitespace_override_falls_through(self):
        ids, mode = _resolve_judge_models(
            None, judge_models_override=["", "   "],
        )
        # Cleaned list is empty — fall through to settings, NOT
        # return an empty list.
        assert len(ids) >= 1
        assert mode == "ensemble"


# ---------------------------------------------------------------------------
# score_response — emits judge-mode metric with dataset label
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestScoreResponseEmitsJudgeModeMetric:
    """The R9 contract is that ``score_response`` emits a
    ``cyrenza_eval_judge_mode_total`` tick so ops can see which
    datasets have opted into cheaper judge configs."""

    async def test_override_list_mode_recorded(self):
        with patch(
            "cyrenza.eval.judges.score_response_single",
            new=AsyncMock(return_value=JudgeScores(
                scores={"depth": 8.0}, composite=8.0,
                judge_model="claude-sonnet-4-6",
            )),
        ), patch(
            "cyrenza.observability.metrics.record_eval_judge_mode",
        ) as recorder:
            await score_response(
                prompt="p", response="r",
                judge_models_override=["claude-sonnet-4-6"],
                dataset_id="contract-review",
            )
        recorder.assert_called_once()
        kwargs = recorder.call_args.kwargs
        assert kwargs["dataset"] == "contract-review"
        assert kwargs["mode"] == "override_list"

    async def test_ensemble_mode_recorded_when_no_override(self):
        with patch(
            "cyrenza.eval.judges.score_response_single",
            new=AsyncMock(return_value=JudgeScores(
                scores={"depth": 8.0}, composite=8.0,
                judge_model="claude-opus-4-6",
            )),
        ), patch(
            "cyrenza.observability.metrics.record_eval_judge_mode",
        ) as recorder:
            await score_response(
                prompt="p", response="r",
                dataset_id="actuarial-modeling",
            )
        recorder.assert_called_once()
        kwargs = recorder.call_args.kwargs
        assert kwargs["dataset"] == "actuarial-modeling"
        assert kwargs["mode"] == "ensemble"

    async def test_override_single_mode_recorded_for_explicit_judge(self):
        with patch(
            "cyrenza.eval.judges.score_response_single",
            new=AsyncMock(return_value=JudgeScores(
                scores={"depth": 8.0}, composite=8.0,
                judge_model="claude-haiku-4-5",
            )),
        ), patch(
            "cyrenza.observability.metrics.record_eval_judge_mode",
        ) as recorder:
            await score_response(
                prompt="p", response="r",
                judge_model="claude-haiku-4-5",
                dataset_id="case-law-research",
            )
        recorder.assert_called_once()
        kwargs = recorder.call_args.kwargs
        assert kwargs["mode"] == "override_single"

    async def test_missing_dataset_id_defaults_to_unknown(self):
        with patch(
            "cyrenza.eval.judges.score_response_single",
            new=AsyncMock(return_value=JudgeScores(
                scores={"depth": 8.0}, composite=8.0,
                judge_model="claude-opus-4-6",
            )),
        ), patch(
            "cyrenza.observability.metrics.record_eval_judge_mode",
        ) as recorder:
            await score_response(prompt="p", response="r")
        recorder.assert_called_once()
        kwargs = recorder.call_args.kwargs
        assert kwargs["dataset"] == "unknown"

    async def test_ensemble_runs_only_overridden_judges(self):
        """When the dataset pins a single judge, we must only invoke
        THAT judge — not the settings ensemble. The whole point of the
        opt-in is to cut cost, so running extra judges would defeat it.
        """
        called_with: list[str] = []

        async def fake_single(*, prompt, response, reference_answer, judge_model):
            called_with.append(judge_model)
            return JudgeScores(
                scores={"depth": 8.0}, composite=8.0, judge_model=judge_model,
            )

        with patch(
            "cyrenza.eval.judges.score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="p", response="r",
                judge_models_override=["claude-sonnet-4-6"],
            )
        assert called_with == ["claude-sonnet-4-6"], (
            "Dataset override must REPLACE the harness ensemble, not "
            "augment it — otherwise R9 doesn't save any money."
        )
        assert isinstance(result, JudgeEnsembleResult)
        assert result.n_valid == 1


# ---------------------------------------------------------------------------
# load_dataset — reads new ``judges:`` YAML field
# ---------------------------------------------------------------------------


class TestLoadDatasetJudgesField:
    def _write(self, tmp_path: Path, agent_id: str, body: dict) -> Path:
        path = tmp_path / f"{agent_id}.yaml"
        path.write_text(yaml.safe_dump(body))
        return path

    def _patch_datasets_dir(self, tmp_path: Path):
        return patch("cyrenza.eval.runner.DATASETS_DIR", tmp_path)

    def test_dataset_with_judges_field_is_exposed(self, tmp_path):
        self._write(tmp_path, "test-agent", {
            "version": "t9.v1",
            "judges": ["claude-sonnet-4-6"],
            "prompts": [{"prompt": "hello"}],
        })
        with self._patch_datasets_dir(tmp_path):
            ds = load_dataset("test-agent")
        assert ds is not None
        assert ds.judges == ["claude-sonnet-4-6"]

    def test_dataset_without_judges_field_defaults_to_empty_list(self, tmp_path):
        # Absence of ``judges:`` must mean "use harness default", not an
        # error — the field is strictly additive.
        self._write(tmp_path, "test-agent", {
            "version": "t9.v1",
            "prompts": [{"prompt": "hello"}],
        })
        with self._patch_datasets_dir(tmp_path):
            ds = load_dataset("test-agent")
        assert ds is not None
        assert ds.judges == []

    def test_dataset_with_multiple_judges_preserves_order(self, tmp_path):
        self._write(tmp_path, "test-agent", {
            "version": "t9.v1",
            "judges": ["claude-opus-4-6", "claude-sonnet-4-6"],
            "prompts": [{"prompt": "hello"}],
        })
        with self._patch_datasets_dir(tmp_path):
            ds = load_dataset("test-agent")
        assert ds is not None
        assert ds.judges == ["claude-opus-4-6", "claude-sonnet-4-6"]

    def test_dataset_with_non_list_judges_is_ignored(self, tmp_path):
        # Typo: somebody wrote ``judges: claude-sonnet-4-6`` (scalar).
        # We must ignore it rather than crash — R9 is opt-in; a broken
        # override falls through to the harness default.
        self._write(tmp_path, "test-agent", {
            "version": "t9.v1",
            "judges": "claude-sonnet-4-6",
            "prompts": [{"prompt": "hello"}],
        })
        with self._patch_datasets_dir(tmp_path):
            ds = load_dataset("test-agent")
        assert ds is not None
        assert ds.judges == []

    def test_dataset_with_whitespace_entries_cleans_them(self, tmp_path):
        self._write(tmp_path, "test-agent", {
            "version": "t9.v1",
            "judges": ["claude-sonnet-4-6", "", "   "],
            "prompts": [{"prompt": "hello"}],
        })
        with self._patch_datasets_dir(tmp_path):
            ds = load_dataset("test-agent")
        assert ds is not None
        assert ds.judges == ["claude-sonnet-4-6"]
