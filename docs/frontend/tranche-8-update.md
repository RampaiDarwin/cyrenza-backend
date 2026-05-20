# Tranche 8 — Frontend-Facing Update

## Summary

Tranche 8 is the **Firm Knowledge Moat** — three learning loops that
turn Cyrenza from "tool that answers" into "system that remembers
what the firm produced." Most of the machinery is backend / prompt /
RAG, but there's a meaningful admin surface FE needs to wire.

All three loops are **opt-in per tenant**. Default OFF. A tenant sees
nothing different until an admin enables them.

## New admin endpoints

All under `/v1/admin/firm-knowledge/` (require tenant `admin` or
`owner` role — same pattern as the existing admin surface).

### Settings

```
GET  /v1/admin/firm-knowledge/settings
PATCH /v1/admin/firm-knowledge/settings
```

Reads / mutates the tenant-level knobs:

```json
{
  "tenant_id": "...",
  "auto_index": false,
  "retention_days": 365,
  "discoverable_by": "tenant_wide",
  "live_overrides": 0,
  "candidate_overrides": 0
}
```

PATCH accepts any subset. `discoverable_by` ∈
`{tenant_wide, workspace_only, creator_only}`. `retention_days`
clamped to `[1, 3650]`.

> The response currently includes a deprecated
> `memory_correction_detection: true` field for FE back-compat. The
> correction detector runs unconditionally as of the April 2026
> dormant-flag purge; the field is a constant and will be removed in
> a follow-up release. Do not read it in new code.

### Prompt overrides (Loop B)

```
GET   /v1/admin/firm-knowledge/overrides?status=candidate
POST  /v1/admin/firm-knowledge/overrides/{id}/approve
POST  /v1/admin/firm-knowledge/overrides/{id}/reject   (body: {reason})
POST  /v1/admin/firm-knowledge/overrides/{id}/archive
```

Override row shape:

```json
{
  "id": "...",
  "tenant_id": "...",
  "agent_id_pattern": "legal:*",
  "pattern": "edit_type=additions supporting=7 (workflow wf-123)",
  "override_text": "Use \"must\" instead of \"shall\" in contractual obligations.",
  "confidence": 0.75,
  "status": "candidate",
  "supporting_edit_count": 7,
  "source_cluster_id": "cluster:abc123...",
  "approved_by": null,
  "approved_at": null,
  "rejected_reason": null,
  "created_at": "...",
  "updated_at": "..."
}
```

`status` lifecycle: `candidate` → `live` / `rejected` / `archived`.

### Correction + remember memories (Loop C)

```
GET /v1/admin/firm-knowledge/memories?limit=50
```

Returns recent `memory_type='user_correction'` memories and
`trigger='remember_tool'` memories, most recent first. Useful for
admins to audit what the correction detector captured and what
agents voluntarily remembered.

## New tool agents can call

`remember(content, reason, scope='workspace', importance=0.7)` — the
agent saves a fact it detected during a conversation. FE doesn't
need to expose this directly; it appears in tool call traces.

## Behavioural changes (what the user sees when a tenant opts in)

### Loop A — firm knowledge in responses

When `auto_index=True`, every artifact the tenant generates is
indexed into the firm's RAG corpus tagged `source_type='firm_generated'`.
Subsequent agent responses will:

* Consult the firm's prior work via `vault_search` before drafting.
* Cite prior artifacts with attribution: *"Per your firm's prior
  work on X (artifact_id=...), the standard approach is..."*
* Apply a 1.25x relevance boost to firm-generated hits over vault
  content when the query matches both.

### Loop B — firm preferences in prompts

Approved prompt-override candidates (admin clicks "Approve" in the
overrides inbox) become `status='live'` and are injected into every
matching agent's system prompt under a `## FIRM-SPECIFIC PREFERENCES`
section. The agent mentions the rule in voice but doesn't cite the
override directly.

### Loop C — corrections stick

When a user types a correction ("no, the fiscal year ends March 31"),
the correction detector captures it as a `user_correction` memory.
Future conversations in the same scope have this auto-recalled into
the system prompt as a `## RELEVANT MEMORIES` section, so agents
don't repeat the mistake.

The agent can also voluntarily save context via the `remember` tool.

## UI notes

* **Overrides inbox**: recommend a simple queue of candidates with
  approve/reject/archive actions and a preview of `override_text`.
  Show `supporting_edit_count` as the social-proof signal.
* **Settings panel**: three toggles — auto-index, correction
  detection, discoverability. Confirm destructive-sounding changes
  (retention_days ↓) with a modal.
* **Memories audit**: listview with scope chips and created_at. The
  admin can't delete individual memories via this endpoint (Tranche 9
  adds delete + export).

## Metrics for dashboards

Five new Prometheus counters/gauges (all labelled by `tenant_id`):

* `cyrenza_firm_knowledge_artifacts_indexed_total{quality}`
* `cyrenza_firm_knowledge_retrieval_hits_total{boost_applied}`
* `cyrenza_edit_clusters_created_total`
* `cyrenza_prompt_overrides_active` (gauge — current live count)
* `cyrenza_correction_memories_saved_total{scope}`

## What didn't change

* Chat endpoint contract / SSE shape.
* Tool call format.
* Existing admin endpoints.
* Authentication.

## Cross-refs

* [`docs/product/phases.md`](../product/phases.md) — authoritative flag inventory.
* [`docs/operations/firm_knowledge.md`](../operations/firm_knowledge.md) — ops runbook.
