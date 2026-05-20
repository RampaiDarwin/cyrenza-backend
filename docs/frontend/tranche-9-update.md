# Tranche 9 — Frontend-Facing Update

## Summary

Tranche 9 ships two independent workstreams:

* **9A — Proof of Quality.** Admin-facing eval leaderboard showing
  every agent's composite score + per-dimension trend over the
  selected window. Flagged regressions surface in a companion feed.
* **9B — Proactive Agents.** A `Watcher` subscription system:
  users (or agents, via tool) set up conditional triggers that fire
  notifications + optional workflow runs. Four subtypes ship.

Both are additive. No existing endpoints change. Opt-in per tenant.

## New endpoints

### 9A — Eval (admin only)

All under `/v1/admin/eval/` — require `admin` or `owner` role.

```
GET  /v1/admin/eval/leaderboard?industry=legal&window_days=30
GET  /v1/admin/eval/regressions?window_days=7
POST /v1/admin/eval/run-agent/{agent_id}?max_prompts=10
```

Leaderboard entry shape:

```json
{
  "agent_id": "cy-legal-contract-review",
  "industry": "legal",
  "dataset_version": "t9.v1",
  "n_runs": 50,
  "window_days": 30,
  "composite_mean": 8.12,
  "composite_p50": 8.25,
  "composite_trend": 0.31,
  "dimension_means": {
    "depth": 8.5, "citation_density": 7.9,
    "domain_vocabulary": 8.1, "factual_correctness": 8.4,
    "structural_quality": 7.7
  },
  "regression_count": 0,
  "latest_run_at": "2026-04-13T02:07:11Z"
}
```

### 9B — Watchers (user + admin)

All under `/v1/watchers/` — any authenticated user sees their own;
admins see every tenant row.

```
POST   /v1/watchers                    create
GET    /v1/watchers                    list (caller-scoped)
GET    /v1/watchers/{id}               detail
PATCH  /v1/watchers/{id}               edit
DELETE /v1/watchers/{id}               soft-delete (active=False)

GET    /v1/watchers/firings?unacked=true
POST   /v1/watchers/firings/{id}/ack
```

### Watcher create payload

```json
{
  "watcher_type": "deadline",
  "label": "Acme MSA renewal",
  "schedule_cron": null,
  "config": {
    "target_date": "2026-08-31T23:59:59+00:00",
    "alert_days": [14, 7, 1],
    "description": "Auto-renews 60 days after notice",
    "workflow_id": "wf-msa-renewal-review",
    "notification_level": "normal"
  }
}
```

### Watcher types

| `watcher_type` | Required config | Fires when |
|---|---|---|
| `topic_change` | `query`, `sources` | vault_search / web_search results diff materially |
| `deadline` | `target_date`, `alert_days` | N days before target; once each per marker |
| `market_data` | `feed`, `symbol`, `metric`, `operator`, `threshold` | crosses or meets threshold |
| `document_event` | `connector`, `event`, `filter_match` | connector sync emits a matching event |

`document_event` watchers are **not** set up via the agent tool —
admins configure them through the connector settings UI. Topic
change / deadline / market data are available to the `create_watcher`
agent tool.

### Composition with workflows

Every watcher config carries an optional `workflow_id`. When set,
the firing payload includes:

```json
{
  "workflow_id": "wf-msa-renewal-review",
  "workflow_params": { "deadline_days": 14 },
  "workflow_run_pending": true
}
```

The FE should render a **Run this workflow now** action that posts
to `/v1/workflows/{workflow_id}/run` with the `workflow_params`.
The engine does NOT auto-execute the workflow on fire — that's
Tranche 10 work (async worker + `WorkflowRunRow` with
`trigger_type='watcher'`). For Tranche 9 the firing records the
binding so the UX is one click away.

## Notifications panel

Render `GET /v1/watchers/firings?unacked=true` as a top-level
notifications dropdown (bell icon pattern). Each firing has:

* `message` — human-readable one-liner.
* `severity` — low / normal / high. High-severity rings a
  different style and triggers email/slack amplification when the
  tenant has opted in.
* `result_payload` — structured data varying by watcher type.
  Examples:
  * Deadline: `{days_remaining, target_date, source_file_id, fired_marker}`.
  * Topic change: `{query, snippet_count, snippet_preview}`.
  * Market data: `{symbol, metric, operator, threshold, current, prior}`.
  * Document event: `{connector, event, payload}`.
* `ack_status` — unacked / acked / dismissed. Acking slides it off
  the dropdown.

## New agent tool — `create_watcher`

Agents can set up watchers during a conversation ("let me know when
SEC publishes new guidance on ETF share classes"). The tool appears
in tool call traces as any other tool would. No FE change beyond
rendering the trace.

## Metrics

Five new Prometheus series (all labelled by `tenant_id` where relevant):

* `cyrenza_agent_eval_score{agent_id, dimension}` — gauge, latest run.
* `cyrenza_agent_eval_regression_total{agent_id}` — counter.
* `cyrenza_watcher_fired_total{tenant_id, watcher_type, severity}` — counter.
* `cyrenza_deadline_extracted_total{tenant_id}` — counter.
* `cyrenza_notification_dispatched_total{tenant_id, severity, channel}` — counter.

## Settings knobs (admin)

All on `tenant_quotas` or global settings; surfaced as:

* `eval_judge_model` (global) — defaults to `claude-opus-4-6`.
* `watchers_enabled` (global) — per-minute engine tick kill switch.
* `watcher_email_for_high_severity` (global) — email amplification; requires SMTP config.
* `watcher_slack_for_high_severity` (global) — slack amplification; requires Slack adapter config.
* `deadline_extraction_enabled` (global) — ingest-time deadline classifier; opt-in per cost gate.

> The `eval_harness_enabled` flag referenced in earlier revisions of
> this doc was deleted in the April 2026 dormant-flag purge. The
> Sunday 2am weekly job runs unconditionally for every agent with a
> committed dataset.

## What didn't change

* Chat endpoint contract.
* Tool call format.
* Existing admin surface.
* Workflows API.

## Deferred to Tranche 10

* Async worker that auto-executes watcher-bound workflows (today
  the firing records intent; FE triggers run).
* Full 50-prompt datasets for all 80 agents (shipped: 2 reference
  datasets for `cy-legal-contract-review` and
  `cy-finance-valuation-analysis`).

## Cross-refs

* [`docs/product/phases.md`](../product/phases.md) — flag inventory.
* [`docs/operations/eval.md`](../operations/eval.md) — eval ops runbook.
* [`docs/operations/watchers.md`](../operations/watchers.md) — watchers ops runbook.
