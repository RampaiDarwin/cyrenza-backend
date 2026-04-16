# Tranche 7 — Frontend-Facing Update

## Summary

Tranche 7 is a tactical hardening pass across six audit areas. Most
changes are invisible from the UI (observability, tests, refactor,
scaffolding cleanup). This doc is the short list the frontend team
needs to know.

## API changes

### 1. Vault fetch split — new tool names

The old four-mode ``vault_fetch`` tool is retired. Three focused
tools replace it:

| Old | New | Purpose |
|---|---|---|
| ``vault_fetch(file_id=...)`` | ``vault_fetch_file(file_id=...)`` | full content of one file |
| ``vault_fetch(file_id, query)`` | ``vault_fetch_chunks(file_id, query, top_k)`` | query-scoped semantic chunks |
| ``vault_fetch(folder_id=...)`` | ``vault_fetch_folder(folder_id=...)`` | per-file folder overview |

**FE impact:** if any frontend surface references tool names (e.g.
the trace viewer, debug panel, docs), update the strings to the new
names. The agent-selected tools are already regenerated across all
80 YAMLs.

### 2. New endpoint — signed download URLs

```
GET /v1/vault/files/{file_id}/signed-url?ttl=3600
```

Returns:

```json
{
  "file_id": "...",
  "signed_url": "/v1/vault/files/.../download?signed=<TOKEN>",
  "token": "<TOKEN>",
  "expires_at": 1712345678,
  "ttl_seconds": 3600
}
```

* TTL clamped to [300s, 86400s] (5 min floor, 24 h ceiling).
* Token is bound to the tenant, user, and file. Cross-use impossible.
* Every issuance writes an ``account.signed_url_issued`` security event
  and ticks ``cyrenza_signed_url_issued_total``.

**Use case:** embed a clickable download link in an agent response
without re-authenticating the user. The download endpoint accepts a
new ``?signed=TOKEN`` query parameter and, when present, verifies the
token server-side instead of the usual auth flow.

### 3. Signed-URL-aware download endpoint

```
GET /v1/vault/files/{file_id}/download?signed=<TOKEN>
```

Optional ``signed`` query parameter. When omitted, the normal auth +
ACL path runs (unchanged). When present, the token is verified and
the byte stream is released even across sessions, as long as the
token is valid and unexpired.

### 4. Web search response shape tightening

The deprecated ``sources`` alias on ``web_search`` results is
retired. Use ``results`` — same shape, canonical from the start.

Shape reminder:

```json
{
  "query": "...",
  "results": [
    {"type": "organic", "title": "...", "url": "...",
     "domain": "...", "snippet": "...", "excerpts": [...],
     "date": "..."}
  ],
  "total_results": 10,
  "summary": "...",
  "provider": "parallel_ai",
  "retry_count": 0
}
```

New field: ``retry_count`` on Parallel AI responses — Tranche 7 wraps
the Parallel AI call in a 3-attempt retry loop. The value is 0 when
the first attempt succeeded; 1, 2, or 3 if retries were needed.

## Behavioural changes (observable)

### Thinking / visible response contract — hard gate

Previously observational; now a hard gate with one in-stream retry.
When the agent's visible output is shorter than its thinking, the
stream layer injects a remediation user message (server-side) and
re-invokes the model. The retry's output is streamed like any normal
round, so the user experience is a slightly longer streaming tail
rather than two separate responses.

Max one retry; second violation ships as-is with a logged
``thinking_visible_contract_double_violation`` event.

New metric: ``cyrenza_thinking_visible_retries_total`` — counts retries.

### Agent-to-agent delegation depth

The delegation depth ceiling (default 2) is now per-tenant
configurable via ``tenant_quotas.delegation_max_depth_override``.
Chain visibility improved: the error message now includes the full
hop path (e.g. ``credit-risk → contract-review → cre-valuation``)
instead of just the rejected target.

New metric: ``cyrenza_delegation_depth_exceeded_total{from_agent, to_agent, tenant_id}``.

## What didn't change

* The auth model (JWT + API key).
* Streaming SSE event shape (content-block model unchanged).
* Artifact generation entry point (``create_artifact`` tool name unchanged).
* Chat endpoint URL / contract.

## Deferred — don't rely on yet

* Marketing YAML diet (content cleanup). Agents still ship in current
  form; hygiene test pins the ceiling at 5x fleet median.

> Historical note (added April 2026): the orchestration engine and
> `citation_semantic_validation` flag referenced in earlier revisions
> of this doc were deleted in the dormant-flag purge. The single
> agentic loop in `cyrenza/pipeline/stream.py` is the only path now;
> PROV provenance + reviewer agent replaced citation semantic validation.

## Cross-refs

* [`docs/product/phases.md`](../product/phases.md) — the authoritative feature flag inventory.
* [`docs/operations/routing_dashboard_queries.md`](../operations/routing_dashboard_queries.md) — PromQL queries for the 4 routing thresholds.
* [`docs/operations/vault_retention.md`](../operations/vault_retention.md) — 30-day GDPR retention runbook.
