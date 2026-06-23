# Runbook — Tool Circuit Trip

**Owns:** the per-tool circuit breaker (`cyrenza/pipeline/tool_circuit.py`) and the consecutive-error gate inside the agentic loop (`cyrenza/pipeline/_tool_execution.py`).

**Risk class:** medium severity, narrow blast radius. The circuit breaker is **defensive infrastructure** — it short-circuits a tool that's failing repeatedly so the agentic loop doesn't burn budget on calls that won't succeed. A trip indicates a tool's upstream is unhealthy; the circuit is doing its job. The runbook exists to triage *which* tool, *which* upstream, and *whether the customer experience needs intervention*.

Two gates are additive:
* **Per-tool rolling window** (`ToolCircuitTracker`) — opens after N failures within a time window for the same tool. Skip subsequent calls in the same turn.
* **Consecutive-errors gate** (`MAX_CONSECUTIVE_TOOL_ERRORS = 3`) — breaks the agentic loop if the last 3 tool calls (any tools) all errored. Different from the per-tool window; protects against generalised tool-environment failure.

---

## Symptoms

* Customer reports "the agent gave up" or "the agent skipped the tool I asked for"
* SSE stream shows `error_event` with `code=tool_loop_failure`
* SSE stream shows tool blocks closing with `metadata.success=false` AND `metadata.circuit_open=true`
* Tool-specific UI cards show "Tool unavailable — please retry" inline
* Per-tenant tool success rate drops on a specific tool

## Signals

* **Prometheus**
  * `cyrenza_tool_circuit_open_total{tool_name=...}` — count of short-circuits per tool. Rate >1/min on any tool = action.
  * `cyrenza_tool_invocation_total{tool_name, outcome=...}` — distribution. Watch the `error` outcome rate per tool.
  * `cyrenza_consecutive_tool_failures_total` — global gate trip count. Rare; spikes mean a generalised problem.
* **Logs**
  * `tool_circuit_open_short_circuit` — circuit fired
  * `consecutive_tool_failures` — global gate fired (rare)
  * `tool_failure` — individual tool errors with `tool_name`, `error_code`, `tenant_id`
  * `tool_loop_hard_refuse` — loop-detection guardrail fired (different — see vault tool routing)
* **Dashboards**
  * Tool success rate per tool per tenant — primary diagnostic surface

---

## Identify the tool, then the upstream

Tools group by their upstream:

| Tool | Upstream | Status page |
|---|---|---|
| `web_search` | Parallel AI (primary), Serper (fallback) | https://parallel.ai/status, https://serper.dev/status |
| `web_fetch_url` | Direct HTTP via SSRF sidecar | Internal |
| `vault_*` (search, fetch, analyze, etc.) | Weaviate + Postgres | Self-hosted |
| `firm_knowledge_check` | Weaviate (firm_only filter) | Self-hosted |
| `vault_search` | Weaviate | Self-hosted |
| `document_extract` | Internal (PyMuPDF + OCR) | Self-hosted |
| `create_artifact` | LLM provider (synthesis) | Anthropic / OpenAI |
| `delegate_to_agent` | LLM provider (mini-loop) | Anthropic / OpenAI |
| `capiq_query` | Capital IQ (S&P) | Vendor portal |
| `westlaw_query` | Westlaw (Thomson Reuters) | Vendor portal |
| `costar_query` | CoStar | Vendor portal |
| `calculator` | Internal (AST eval) | n/a — should never circuit-trip; if it does, that's a bug |
| `batch_process` | LLM provider + storage | Anthropic / OpenAI |

The first triage step is identifying which tool's circuit opened. From there, the upstream determines the rest of the runbook flow.

---

## Immediate triage (5 min)

1. **Identify the failing tool.**
   ```promql
   topk(5, sum by (tool_name) (rate(cyrenza_tool_circuit_open_total[10m])))
   ```

2. **Check the failure mode.** Is it timeouts, errors, or rate limits?
   ```promql
   sum by (tool_name, error_code) (rate(cyrenza_tool_invocation_total{outcome="error"}[10m]))
   ```
   `error_code=upstream_timeout` → vendor slow; `error_code=rate_limit_exceeded` → quota; `error_code=auth` → credential rotation needed; `error_code=internal` → likely our bug.

3. **Check the upstream's status page** for the affected tool's vendor.

4. **Check tenant scope.** Single tenant or all tenants?
   ```promql
   topk(5, sum by (tenant_id) (rate(cyrenza_tool_circuit_open_total{tool_name="X"}[10m])))
   ```
   Single-tenant is usually a credentials-or-quota issue. Multi-tenant is usually an upstream-vendor outage.

---

## Containment (15 min)

* **Vendor outage (upstream errors at scale)**: confirm circuit is doing its job — the tool short-circuits and the agentic loop continues with other tools. The user sees "Tool unavailable" inline. Communicate ETA via status page.

* **Vendor rate-limit hit**:
  * For shared-quota tools (web_search, capiq, westlaw, costar): coordinate with the vendor on raising the cap.
  * For per-tenant rate limits: increase the tenant's budget temporarily, or rate-limit the tenant if abuse-pattern.
  * The circuit will auto-close once the next call succeeds.

* **Credential expired**: rotate the credential via admin endpoints (`/v1/admin/connectors/{tenant_id}` for connector creds, environment variable for global creds like the OpenAI key). Restart pods if using process-cached credentials.

* **Self-hosted infra (Weaviate, Postgres, OCR)**: this is operational. Check the underlying service:
  ```bash
  # Weaviate
  curl -s http://weaviate:8080/v1/.well-known/ready
  # Postgres
  pg_isready -h <host>
  ```
  Restart the pod or scale up replicas as needed.

* **Calculator circuit trip**: this is always a bug — the calculator is a pure local AST eval with no upstream. File a P1 issue immediately and inspect logs for the input that triggered it.

* **Consecutive-errors gate (global)**: this is rare. It means the last 3 tool calls (any tools) all errored. Usually means a major outage (LLM provider down → both `create_artifact` and `delegate_to_agent` fail). Refer to the relevant upstream's runbook.

---

## Recovery

* **Vendor recovers**: the circuit auto-closes on the next successful call. No manual reset.
* **Quota raised**: tools resume immediately on the next call. Monitor budget.
* **Credentials rotated**: tools resume on next call (after pod restart if cached).
* **Self-hosted infra restored**: tools resume on next call.

---

## Postmortem checklist

* [ ] Did the per-tool circuit open at the right threshold? (Default: 3 failures in 30 seconds. Tune if too aggressive or too lenient.)
* [ ] Did the agentic loop continue successfully with other tools while one was short-circuited? (Should — the design is "skip this tool, try alternatives.")
* [ ] Did the SSE stream close cleanly for the failing tool calls? (After the 2026-05 fix, even gate-tripped tools must emit `tool_result` + `content_block_stop` before the loop breaks. Confirm via property tests `tests/test_sse_wire_invariants_property.py`.)
* [ ] Did the customer see a coherent message inline? ("Tool X temporarily unavailable" vs a frozen stream)
* [ ] Did fallback chains work? (web_search Parallel→Serper)
* [ ] How many turns hit `circuit_open_short_circuit`? (Trust degradation count; >50 in an hour = customer-facing incident)
* [ ] Vendor incident report URL and our action items
* [ ] Update this runbook if a new diagnostic step or error code surfaced
* [ ] If this was a self-hosted infra issue, file a separate post-mortem on the infra side
