"""R9 — per-dataset judge override, current contract.

History (2026-06-12 debt sweep): the transplanted version tested a
``_resolve_judge_models`` priority resolver and a judge-mode metric
call inside ``score_response``. The redesign removed both — resolution
is now implicit in :func:`score_response` (a non-empty
``judge_models_override`` list replaces the single-judge default), and
the runner threads ``dataset.judges`` through as that override. The
``record_eval_judge_mode`` recorder still exists in
``observability.metrics`` but no production code calls it (orphaned by
the redesign) — the metric tests are gone with the feature.

Live surfaces covered here:

1. ``score_response`` invocation semantics — the override list REPLACES
   the default judge; an empty override falls through to single-judge.
2. ``load_dataset`` reads the top-level ``judges:`` YAML field with
   list-coercion and entry cleaning.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
import yaml

from cyrenza.eval.judges import JudgeEnsembleResult, JudgeScores, score_response
from cyrenza.eval.runner import load_dataset

# ---------------------------------------------------------------------------
# score_response — override semantics
# ---------------------------------------------------------------------------


def _fixture_scores(judge_model: str | None) -> JudgeScores:
    return JudgeScores(
        scores={"depth": 8.0}, composite=8.0,
        judge_model=judge_model or "default",
    )


@pytest.mark.asyncio
class TestScoreResponseOverrideSemantics:
    async def test_override_list_replaces_default_judge(self):
        """When the dataset pins a single judge, only THAT judge runs —
        the override REPLACES the default, it doesn't augment it. The
        whole point of the opt-in is to cut cost."""
        called: list = []

        async def fake_single(*, prompt, response, reference_answer, judge_model):
            called.append(judge_model)
            return _fixture_scores(judge_model)

        with patch(
            "cyrenza.eval.judges._score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="p", response="r",
                judge_models_override=["claude-sonnet-4-6"],
            )
        assert called == ["claude-sonnet-4-6"]
        assert isinstance(result, JudgeEnsembleResult)
        assert result.n_valid == 1

    async def test_two_model_override_runs_both_in_order(self):
        called: list = []

        async def fake_single(*, prompt, response, reference_answer, judge_model):
            called.append(judge_model)
            return _fixture_scores(judge_model)

        with patch(
            "cyrenza.eval.judges._score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="p", response="r",
                judge_models_override=[
                    "claude-opus-4-6", "claude-sonnet-4-6",
                ],
            )
        assert called == ["claude-opus-4-6", "claude-sonnet-4-6"]
        assert result.n_valid == 2

    async def test_empty_override_falls_through_to_single_judge(self):
        """An empty ``judges:`` list (or absent field) must mean "use
        the harness default", not "run zero judges"."""
        called: list = []

        async def fake_single(*, prompt, response, reference_answer, judge_model):
            called.append(judge_model)
            return _fixture_scores(judge_model)

        with patch(
            "cyrenza.eval.judges._score_response_single",
            new=AsyncMock(side_effect=fake_single),
        ):
            result = await score_response(
                prompt="p", response="r", judge_models_override=[],
            )
        assert called == [None]
        assert result.extras == []
        assert result.n_valid == 1


# ---------------------------------------------------------------------------
# load_dataset — reads the ``judges:`` YAML field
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
        # Ignore rather than crash — R9 is opt-in; a broken override
        # falls through to the harness default.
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
