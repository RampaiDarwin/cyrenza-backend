# Routing Dashboard — PromQL Queries (Tranche 7)

This doc pins the four queries operations run weekly against the
Tranche 6 routing guardrail metrics. The queries stay in Prometheus
(no dashboards-as-code yet) and their outputs feed the Monday ops
review. Tranche 8 will add a 30-day validation window that proposes
per-tenant overrides when a query crosses a threshold for >7 days.

## The four numbers we watch

| Name | Threshold | What it tells us |
|---|---|---|
| **Soft-nudge rate** | < 2% of turns | Agents self-corrected after the warning and switched to `batch_process` / `vault_analyze_folder`. Too high → routing matrix in `tool_usage_guidance` isn't landing; revisit the agent YAMLs. |
| **Hard-ceiling rate** | < 0.1% of turns | Agents slammed into the 11th-call ceiling. Any non-zero result is a behavior smell — the nudge at 5 should have been enough. |
| **Fan-out redirect rate** | < 5% of fan-out calls | Users asked an agent to walk a >100-file folder. Redirect working as designed; but a rising trend means users are bumping into the hard limit. |
| **Folder size distribution** | p99 < 500 files | Working-set size of folders agents actually traverse. Rising p99 → we need to revisit `FANOUT_SOFT_LIMIT` / `FANOUT_HARD_LIMIT` or the `batch/hierarchical.py` scale-up path. |

Thresholds are **observational** in Tranche 7. Tranche 8 wires the
thresholds to per-tenant adjustment via
`tenant_quotas.routing_thresholds` and proposes overrides from the
rolling 30-day window.

## Queries

### 1. Soft-nudge rate (per tenant, per agent)

```promql
# Fraction of turns where the stream layer injected a routing nudge
# into the next round. Healthy: <2%.
sum by (tenant_id, agent_id) (
  increase(cyrenza_batch_routing_redirected_total{
      from_tool="vault_fetch_file",
      to_tool="batch_process"
  }[7d])
)
/
sum by (tenant_id, agent_id) (
  increase(cyrenza_tool_invocation_total{
      tool_name="vault_fetch_file"
  }[7d])
)
```

### 2. Hard-ceiling rate (per tenant, per agent)

```promql
# Fraction of turns where the stream layer HARD-refused a
# vault_fetch_file call because the chain passed the 10-call ceiling.
# Healthy: <0.1%. Any sustained non-zero value is a regression.
sum by (tenant_id, agent_id) (
  increase(cyrenza_tool_invocation_total{
      tool_name="vault_fetch_file", outcome="routing_loop_ceiling"
  }[7d])
)
/
sum by (tenant_id, agent_id) (
  increase(cyrenza_tool_invocation_total{
      tool_name="vault_fetch_file"
  }[7d])
)
```

### 3. Fan-out redirect rate (tenant-wide)

```promql
# Fraction of vault_fetch_folder calls that hit the 100-file hard
# refuse and routed to batch_process. Healthy: <5%. A rising trend
# means users frequently target folders bigger than the fan-out
# limit — consider tuning the limit per-tenant.
sum by (tenant_id) (
  increase(cyrenza_batch_routing_redirected_total{
      from_tool="vault_fetch_folder", to_tool="batch_process"
  }[7d])
)
/
sum by (tenant_id) (
  increase(cyrenza_tool_invocation_total{
      tool_name="vault_fetch_folder"
  }[7d])
)
```

### 4. Folder size distribution (tenant-wide)

```promql
# Approximate size of folders traversed via vault_fetch_folder.
# Use the histogram (emitted per call) to see p50/p90/p99.
histogram_quantile(0.99,
  sum by (tenant_id, le) (
    rate(cyrenza_vault_folder_file_count_bucket[7d])
  )
)
```

Note: if the histogram isn't yet exported by `fanout_fetch`, fall
back to a discrete breakdown in the audit table:

```sql
-- tool_invocation_audit live view (run against Postgres).
SELECT
  tenant_id,
  percentile_cont(0.5)  WITHIN GROUP (ORDER BY (input_summary->>'file_count')::int) AS p50,
  percentile_cont(0.9)  WITHIN GROUP (ORDER BY (input_summary->>'file_count')::int) AS p90,
  percentile_cont(0.99) WITHIN GROUP (ORDER BY (input_summary->>'file_count')::int) AS p99,
  count(*) AS n_calls
FROM tool_invocation_audit
WHERE tool_name = 'vault_fetch_folder'
  AND created_at > NOW() - INTERVAL '7 days'
GROUP BY tenant_id
ORDER BY p99 DESC;
```

## Weekly checklist (Monday ops review)

1. Run each of the four queries across the last 7d window.
2. For any tenant/agent crossing the threshold, open an issue tagged
   `routing-regression`.
3. If the same tenant crosses the same threshold 3 weeks in a row,
   propose a `tenant_quotas.routing_thresholds` override and land it
   via `/v1/admin/tenants/{id}/quotas` (see Tranche 7 migration 025
   for the column).
4. Post the week's top-5 outliers into the #ops-review Slack
   channel with the PromQL link.

## Cross-refs

- [`docs/operations/tool_routing_guardrails.md`](tool_routing_guardrails.md) — full guardrail spec (soft/hard thresholds, fan-out limits, loop detection semantics).
- [Migration 025](../../alembic/versions/025_path_to_a.py) — adds `tenant_quotas.routing_thresholds` JSON column for per-tenant overrides.
- [`cyrenza/pipeline/tool_routing.py`](../../cyrenza/pipeline/tool_routing.py) — source of truth for `LOOP_TARGET_TOOL`, `LOOP_SOFT_WARN`, `LOOP_HARD_CEILING`.
