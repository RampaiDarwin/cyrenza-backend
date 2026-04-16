# Eval Harness Operator Runbook

**TL;DR:** Every Sunday at 02:00 local, the scheduler walks every
agent with a committed dataset YAML, runs each prompt against the
agent, scores with an Opus-tier judge, and persists one
`AgentEvalRunRow` per (agent, prompt). Regressions flag automatically.
Runs unconditionally — no flag.

## How it fires

`cyrenza/scheduler/runner.py::_run_weekly_eval_suite` triggers on
the Sunday 02:00 cron tick. The harness runs across every agent
with a dataset, scored by a tenant-independent judge. There is no
per-tenant toggle — agents and datasets are fleet-wide.

## Datasets

Committed under `cyrenza/eval/datasets/<agent_id>.yaml`. Schema
version: `t9.v1`.

Ship status:

| Agent ID | Prompts | Status |
|---|---|---|
| `cy-legal-contract-review` | 5 | Reference dataset |
| `cy-finance-valuation-analysis` | 5 | Reference dataset |
| _All others_ | 0 | **Not yet authored** |

Target is 50 prompts per agent. Each dataset is a content task —
the schema is fixed; the content is the work.

## Cost envelope

One dataset run per agent, one week:

* 50 prompts × (1 agent call + 1 judge call).
* Agent call: ~2,000 output tokens @ Sonnet pricing ≈ $0.015.
* Judge call: ~500 output tokens @ Opus pricing ≈ $0.038.
* Per-agent-week: ~$2.65. Fleet of 80 agents: ~$212/week.

The plan estimated $40–80/week because most agents today have small
datasets. With full 50-prompt coverage, budget ~$200/week.

## Reading the metrics

### Score trend

```promql
avg_over_time(cyrenza_agent_eval_score{dimension="depth"}[30d])
```

Per-agent latest snapshot — use the `/v1/admin/eval/leaderboard`
endpoint for the richer view.

### Regression alarm

```promql
increase(cyrenza_agent_eval_regression_total[7d]) > 0
```

Any agent flagging regressions in a 7-day window should trigger a
review. Common causes: model provider degradation, agent prompt
edit that narrowed capability, dataset version bump (scores aren't
comparable across versions).

## Troubleshooting

### "Weekly job didn't fire"

1. Check scheduler logs for `weekly_eval_complete` in the last 7
   days.
2. Verify Sunday 02:00 local time fell within the window.
3. If `_session_factory` was `None` at fire time (DB not yet ready),
   the job early-returns; the next Sunday runs normally.

### "Agent X wasn't evaluated"

1. No dataset file: `ls cyrenza/eval/datasets/<agent_id>.yaml`.
2. Wrong schema version — check the YAML starts with
   `version: t9.v1`.
3. Scheduler log: `eval_dataset_version_mismatch`.

### "Judge parse errors spiking"

```sql
SELECT agent_id, COUNT(*)
FROM agent_eval_runs
WHERE run_at > NOW() - INTERVAL '7 days'
  AND composite_score = 0
  AND scores = '{}'::jsonb
GROUP BY agent_id;
```

Zero-score + empty-scores rows are parse failures. Look at the
judge model (might have changed its output format) or the dataset
YAML (malformed reference answer).

### "Scoring seems too lenient/strict"

Tune the composite weights via `settings.eval_judge_weights`:

```json
{"depth": 0.4, "factual_correctness": 0.3, ...}
```

Weights are normalised (they don't have to sum to 1). Bump
`settings.eval_regression_stdev` for a less sensitive alarm.

## Ad-hoc runs

Admins can drive a dataset run immediately via:

```bash
curl -X POST -H "Authorization: Bearer $TOK" \
  "https://.../v1/admin/eval/run-agent/cy-legal-contract-review?max_prompts=5"
```

Returns `{prompts_run, prompts_passed, regressions_flagged, composite_mean}`.
Use `max_prompts=5` for post-deploy smoke; the full 50-prompt run
takes ~10 minutes.

## Cross-refs

* [`cyrenza/eval/datasets/README.md`](../../cyrenza/eval/datasets/README.md) — dataset authoring.
* [Migration 027](../../alembic/versions/027_proof_and_proactive.py) — schema.
