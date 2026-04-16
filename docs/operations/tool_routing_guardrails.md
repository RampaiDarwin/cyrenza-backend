# Tool Routing Guardrails — Operations

The Tranche 6 routing guardrails are layered defence against agents
choosing the wrong tool for large-N document workflows. Three layers
each fire a distinct outcome label that's visible in
`tool_invocation_audit` and Prometheus.

## Thresholds

| Constant | Default | Source | Effect |
|---|---|---|---|
| `FANOUT_SOFT_LIMIT` | **20 files** | `cyrenza/tools/vault/fanout.py` | `vault_fetch(folder_id=…)` returns top-20 + `suggested_next_action` hint |
| `FANOUT_HARD_LIMIT` | **100 files** | `cyrenza/tools/vault/fanout.py` | `vault_fetch(folder_id=…)` **refuses** with `ToolResult.error` |
| `LOOP_SOFT_WARN` | **5 calls** | `cyrenza/pipeline/tool_routing.py` | After 5 single-file `vault_fetch` calls in one turn, system nudge injected into next round |
| `LOOP_HARD_CEILING` | **10 calls** | `cyrenza/pipeline/tool_routing.py` | 11th single-file `vault_fetch` errors with `routing_loop_ceiling` |

## What counts as a "single-file" `vault_fetch`

Only `vault_fetch(file_id=…)` with **no** `folder_id` and **no**
`query`. Folder fan-out and query-scoped chunk reads are legitimate
compound operations and don't tick the loop counter.

```python
# Counts:
vault_fetch(file_id="a")
vault_fetch(file_id="b")

# Does NOT count:
vault_fetch(file_id="a", query="What does it say about X?")  # query-scoped
vault_fetch(folder_id="folder-1")                            # fan-out
```

## Reading `tool_invocation_audit`

Find the most recent routing-guard fires:

```sql
SELECT created_at, agent_id, tool_name, outcome, error,
       input_summary->>'prior_calls' AS prior_calls,
       input_summary->>'refusal_reason' AS reason
FROM tool_invocation_audit
WHERE outcome = 'redirected_to_batch'
ORDER BY created_at DESC
LIMIT 50;
```

Detect agents with chronic loop patterns (use this for Tranche 7
prompt fine-tuning):

```sql
SELECT agent_id,
       COUNT(*) FILTER (WHERE outcome = 'redirected_to_batch') AS nudges,
       COUNT(*) FILTER (WHERE outcome = 'redirected_to_batch'
                        AND error LIKE '%Loop detected%') AS hard_refuses
FROM tool_invocation_audit
WHERE created_at > now() - interval '24 hours'
GROUP BY agent_id
ORDER BY hard_refuses DESC, nudges DESC
LIMIT 20;
```

Per-tool latency outliers:

```sql
SELECT tool_name, percentile_disc(0.95) WITHIN GROUP (ORDER BY duration_ms)
FROM tool_invocation_audit
WHERE created_at > now() - interval '1 hour'
GROUP BY tool_name
ORDER BY 2 DESC;
```

## Prometheus

| Metric | What it tells you |
|---|---|
| `cyrenza_batch_routing_redirected_total{from_tool, to_tool, agent_id}` | Routing-guard fires per agent. Spike = agent prompt drift. |
| `cyrenza_tool_invocations_total{tool_name, outcome}` | Tool usage + outcome distribution. |
| `cyrenza_tool_invocation_duration_seconds{tool_name}` | p50/p95/p99 per tool. |
| `cyrenza_vault_search_match_type_total{match_type}` | Are agents getting filename, semantic, or hybrid hits? |
| `cyrenza_artifact_integrity_gate_triggered_total{reason}` | Phase A integrity gate fires. |

## When to bump thresholds

| Symptom | Action |
|---|---|
| Legitimate workflow needs 8 fetches in one turn (e.g. consolidating from a fixed set) | Bump `LOOP_HARD_CEILING` per-tenant via override (Tranche 7 column on `TenantQuotaRow`); for now, refactor the workflow to use `batch_process` |
| Recruiters want > 100-file fan-out previews | Raise `FANOUT_HARD_LIMIT` in `cyrenza/tools/vault/fanout.py` — but consider a separate "preview" mode rather than serving 200-file overviews via vault_fetch |
| Soft nudge fires but agent ignores it | Inspect the agent's `tool_usage_guidance` block; rerun `tools/regen_tool_guidance.py` |

## Disabling temporarily

The guards are pure code; there's no feature flag. To disable for a
specific debugging session, monkey-patch `detect_loop_pattern` to
always return `RoutingDecision(should_warn=False, should_refuse=False)`
in a debug shell — never in production code.

## Sweep job

`_run_tool_audit_sweep` runs every 5 minutes from
`cyrenza/scheduler/runner.py`. Hard-deletes
`tool_invocation_audit` rows older than 48 hours. Bound: ~1M rows
per high-volume tenant per day; sweep keeps the table small.
