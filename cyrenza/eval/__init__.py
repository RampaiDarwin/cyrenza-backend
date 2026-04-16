"""Offline evaluation harness (Tranche 9 9A).

Proof that Cyrenza is actually getting better — and a regression
fence that catches when it isn't. Every Sunday at 2am local, the
scheduler walks every active agent, runs a curated 50-prompt
dataset, scores each response with an Opus-tier judge, and
persists the scores into :class:`AgentEvalRunRow`.

The leaderboard endpoint (``GET /v1/admin/eval/leaderboard``) reads
those rows. Regressions get flagged when the composite score drops
≥ ``settings.eval_regression_stdev`` below the rolling 8-week
baseline for the same prompt.

Package surface:

* ``cyrenza/eval/datasets/`` — per-agent YAML prompt files.
* ``cyrenza/eval/judges.py`` — judge prompts + scoring helpers.
* ``cyrenza/eval/runner.py`` — the core "run one prompt" path.
* ``cyrenza/eval/reports.py`` — leaderboard + regression assembly.

The harness runs unconditionally every Sunday 2am. Cost is roughly
$40-80/week across the fleet; regression signal is worth it.
"""

from __future__ import annotations

from cyrenza.eval.judges import (  # noqa: F401
    JUDGE_DIMENSIONS,
    JudgeScores,
    composite_score,
    score_response,
)
from cyrenza.eval.runner import (  # noqa: F401
    EvalDatasetPrompt,
    EvalRunResult,
    load_dataset,
    run_one_prompt,
)
