# Cyrenza — Phase / Feature Flag Inventory

Single source of truth for which features are live, which are behind
flags, and which are scaffolded-but-dormant. Updated every tranche.

This doc exists because we had shipped scaffolds (`learning_*`,
`routing_shadow_mode`, etc.) that misrepresented readiness — code
existed, flags existed, but the feature didn't actually deliver
user-visible value. The Tranche 7 audit cleaned that up, and the
April 2026 dormant-flag purge killed every `bool = False` that
wasn't a kill switch / cost gate / env dependency. This doc keeps
it honest. The CI gate in
[`scripts/check_no_dormant_flags.py`](../../scripts/check_no_dormant_flags.py)
now enforces the rule at merge time.

## Legend

| Status | Meaning |
|---|---|
| **Live** | Shipped, default-on, observed in production. No flag. |
| **Live (flagged)** | Shipped; flag is ON by default but kept as a kill switch. |
| **Canary** | Default OFF; tenants opt in via admin settings. |
| **Deferred** | Planned but not started. |

## Tranche 10 — Professional-Grade Deliverables (live as of 2026-04-16)

Two workstreams: editorial reviewer (10A) and end-to-end citation
traceability (10B). Full operator docs in
[`docs/operations/reviewer.md`](../operations/reviewer.md) and
[`docs/operations/provenance.md`](../operations/provenance.md).

### 10A — Editorial Reviewer

| Flag / feature | Status | Default | Gate | Notes |
|---|---|---|---|---|
| `system-reviewer` agent | Live | — | system industry (excluded from routing) | YAML at `_system/reviewer.yaml`; agent_id `system-reviewer`. Runs unconditionally on every synthesised artifact. |
| `artifacts.review_status` column | Live | `not_reviewed` | — | `passed` / `failed` / `not_reviewed` lifecycle. |
| Issues banner on response | Live | — | populates when `review_status='failed'` | FE renders inline; never silently shipped. |

### 10B — Citation Traceability

| Flag / feature | Status | Default | Gate | Notes |
|---|---|---|---|---|
| `[PROV:...]` markers | Live | — | — | Synthesizer prompt addendum + parser run unconditionally. No flag. |
| `artifact_provenance_coverage_min` | Live | 0.80 | global setting | Quality gate trigger fraction. Set to 0.0 to disable gating (markers still emitted). |
| `artifact_provenance` table | Live | — | — | One row per resolved marker, persisted on synthesis. |
| `GET /v1/artifacts/{id}/provenance` | Live | — | tenant-scoped | Powers the FE sources drawer. |
| Markdown / HTML clickable refs | Live | — | — | `[^p1]` and `<sup><a>` respectively. |
| DOCX / PDF text pre-pass + Sources | Live | — | — | Inline `[N]` + Sources section. Native footnote/anchor primitives are T11 work. |

### Explicitly **retired** in Tranche 10

Nothing. Tranche 10 is additive.

### Retired in the April 2026 dormant-flag purge

* `artifact_reviewer_enabled` — the reviewer is now unconditional.
  The flag was Canary/OFF with no tenant ever enabling it; the Tranche
  10 decision was "if you can't justify reviewing, don't ship." Every
  synthesised artifact passes the reviewer; the reviewer fails open on
  LLM outage so it never blocks delivery.
* `artifact_provenance_markers_enabled` — PROV markers are the only
  citation format the synthesiser emits. The rule lives in
  `tools/artifact_synthesis/prompts.py::SYSTEM_PROMPT` rule #2.
* `eval_harness_enabled` — Sunday 02:00 weekly job runs every week
  for every agent with a committed dataset. The $40–200/week cost
  is worth the regression signal.
* `memory_correction_detection` — the correction detector runs
  unconditionally. Cost is bounded by the regex pre-check; only
  messages with a correction-like surface marker reach the Haiku call.

### Deferred out of Tranche 10

* **Native Word footnote / clickable PDF anchor primitives** — T11.
  T10 ships visible text-superscript citations + Sources sections,
  which delivers the user-visible benefit; the binary-format
  primitives wait for the renderer-body migration the Tranche 7 plan
  scoped.
* **PPTX provenance rendering** — slides need slide-aware citation
  layout; T11.
* **Per-industry reviewer prompt overlays** — single shared reviewer
  prompt today.

## Tranche 9 — Proof + Proactive (live as of 2026-04-16)

Two independent workstreams: offline eval harness (9A) and the
watcher subscription system (9B). Full operator docs in
[`docs/operations/eval.md`](../operations/eval.md) and
[`docs/operations/watchers.md`](../operations/watchers.md).

### 9A — Offline Evaluation Harness

| Flag / feature | Status | Default | Gate | Notes |
|---|---|---|---|---|
| Weekly eval job | Live | — | Sunday 02:00 cron | Runs unconditionally for every agent with a dataset. No flag. |
| `eval_judge_model` | Live | `claude-opus-4-6` | global setting | Drop to Sonnet for cost-constrained envs. |
| `eval_judge_weights` | Live | defaults in `judges.py` | global setting | JSON string override. |
| `eval_regression_stdev` | Live | 1.5 | global setting | Regression trigger sensitivity. |
| Committed datasets | Live | 2 reference agents | `cyrenza/eval/datasets/` | `cy-legal-contract-review`, `cy-finance-valuation-analysis`. Rest of fleet pending content authoring. |
| Leaderboard endpoints | Live | admin-only | `/v1/admin/eval/*` | `GET leaderboard`, `GET regressions`, `POST run-agent/{id}`. |

### 9B — Watchers / Triggers / Deadlines

| Flag / feature | Status | Default | Gate | Notes |
|---|---|---|---|---|
| `watchers_enabled` | Live (flagged) | True | global setting | Per-minute engine tick. Kill switch for cost control in dev. |
| `watcher_email_for_high_severity` | Canary | False | global setting | Requires SMTP config; no-op without it. |
| `watcher_slack_for_high_severity` | Canary | False | global setting | Requires Slack adapter config per tenant. |
| `deadline_extraction_enabled` | Canary | False | global setting | Ingest-time Haiku classifier populates `vault_files.extracted_deadlines` and auto-creates `deadline` watchers. Tenants opt in per cost gate. |
| Watcher CRUD | Live | — | `/v1/watchers/*` | User-scoped; admins see all. |
| `create_watcher` agent tool | Live | — | — | Agent-facing; supports topic_change / deadline / market_data. |
| Firings feed + ack | Live | — | `/v1/watchers/firings` | Notifications panel backend. |

### Explicitly **retired** in Tranche 9

Nothing. Tranche 9 is additive.

### Deferred out of Tranche 9

* **Async worker for watcher-triggered workflow runs.** Today the
  firing records the binding (`workflow_id`, `workflow_params`,
  `workflow_run_pending=True`); the FE surfaces a "Run this
  workflow" action that posts to the existing endpoint. A background
  worker + `WorkflowRunRow` with `trigger_type='watcher'` so firings
  auto-execute is future work.
* **Full 50-prompt eval datasets for every agent.** Tranche 9
  ships 2 reference datasets + the authoring schema. Filling out
  the remaining 78 agents is a content task.

## Tranche 8 — Firm Knowledge Moat (live as of 2026-04-16)

Three learning loops. Loop A + B are admin-configured per tenant.
Loop C runs unconditionally (correction detection is always on).
Full operator docs in
[`docs/operations/firm_knowledge.md`](../operations/firm_knowledge.md).

| Flag / feature | Status | Default | Gate | Notes |
|---|---|---|---|---|
| `firm_knowledge_auto_index` | Canary | False | `tenant_quotas` override | Loop A — indexes finalized artifacts as firm-generated RAG content. |
| `firm_knowledge_retention_days` | Live | 365 | `tenant_quotas` (integer) | Loop A — retention TTL for firm-generated chunks. |
| `firm_knowledge_discoverable_by` | Live | `tenant_wide` | `tenant_quotas` | Loop A — one of `tenant_wide`, `workspace_only`, `creator_only`. |
| Prompt-override refinement pipeline | Live | — | nightly scheduler | Loop B — writes candidates to `tenant_prompt_overrides` for admin approval. |
| Live override injection | Live | — | admin approval required | Loop B — approved overrides flow into `build_system_prompt` on every matching turn. |
| Correction detector | Live | — | — | Loop C — per-turn Haiku classifier. Runs unconditionally; regex pre-check bounds cost. |
| `remember` agent tool | Live | — | — | Loop C — agent-facing memory-save tool. Every call audited. |
| Proactive memory recall | Live | — | — | Loop C — top-5 relevant memories injected into each system prompt with scope filtering (conversation > workspace > tenant). |
| Firm-knowledge admin router | Live | — | tenant admin/owner role | `/v1/admin/firm-knowledge/*` — settings, overrides approval, correction-memory inspection. |

### Explicitly **retired** in Tranche 8

Nothing. Tranche 8 is additive.

## Tranche 7 — Path to A-Grade (live as of 2026-04-15)

| Flag / feature | Status | Default | Gate | Notes |
|---|---|---|---|---|
| `routing_thresholds` (tenant override) | Live | null | JSON on `tenant_quotas` | Per-tenant override of fan-out + loop-detection thresholds. |
| `delegation_max_depth_override` | Live | null | `tenant_quotas.delegation_max_depth_override` | Per-tenant ceiling for agent-to-agent delegation depth. |
| `artifact_synthesis_escalation_enabled` | Live (flagged) | True | global setting | On quality-gate retry, escalate the model tier (Sonnet → Opus). |
| `artifact_synthesis_aggressive_retry` | Canary | False | global setting | 3rd-attempt retry with extended thinking. Opt-in per cost gate. |
| `vault_fetch` split into 3 tools | Live | — | — | `vault_fetch_file`, `vault_fetch_chunks`, `vault_fetch_folder`. |
| `MAX_THINKING_VISIBLE_RETRIES` hard gate | Live | 1 | stream-layer constant | One in-stream retry when visible ≤ thinking; then ship what we have. |
| `signed_url_ttl_seconds` | Live | 300 | global setting | Signed download URL TTL floor/ceiling = [300, 86400]s. |
| Quality-beat tests | Live | skip-by-default | `pytest -m quality_beats` | 8 per-industry tests, run nightly with `CYRENZA_RUN_QUALITY_BEATS=1`. |
| YAML hygiene fence | Live | — | `tests/test_agent_yaml_hygiene.py` | No agent may exceed 5x fleet median lines. |

### Retired in the April 2026 dormant-flag purge

* `orchestration_enabled` + the entire `cyrenza/pipeline/orchestration/`
  subsystem (16 files). The orchestration engine was flag-gated,
  default OFF, with no production tenant opted in. The pipeline is
  now a single agentic loop (`pipeline/stream.py`). The `ExecutionPlanRow`
  and `ExecutionPhaseLogRow` historical-replay tables were dropped in
  Phase A (migration 080, 2026-05-15) — no live caller remained after
  the orchestration engine retired in April 2026.
* `citation_semantic_validation` — never wired into a tenant; the
  PROV coverage gate replaced the ambition.
* `routing_v2_enabled` — the v2 matcher was the only path for two
  tranches; the flag had no live callers.

### Explicitly **retired** in Tranche 7

* `routing_shadow_mode` (flag) + `routing_shadow.py` (module) +
  `_route_v1_legacy` (function) — shadow-comparison was observational
  and the v1 matcher had been gone for tranches. Deleted outright.
* `sources` back-compat alias in `web_search.py` — FE fully
  migrated to `results`.

### Deferred out of Tranche 7

* **Marketing YAML diet content trim** — the hygiene fence prevents
  regression (5x median). Content trim down to ~4K LOC per agent is a
  content task requiring domain-specific review per agent.
* **extract_folder_param shim removal** — the helper accepts multiple
  spellings (`folder`, `folder_id`, `folderId`, `parent`,
  `parent_folder`). Dropping the aliases is a breaking API change that
  needs coordinated FE work.

## Earlier phase inventory (pre-Tranche 7, for reference)

### Phase 1 — Artifact Synthesis

* `artifact_synthesis_enabled` — **Live (flagged)**, default True.
  Kill switch for emergency rollback.
* `artifact_synthesis_model` — global setting, default `claude-opus-4-6`.
* `artifact_synthesis_max_retries` — global setting, default 1.

### Phase 4 — Folder model consolidation

* Single `vault_folders` table; `VaultFileRow.folder` column retained
  as a derived / alias column.
* `extract_folder_param` input-tolerance shim — see Deferred above.

### Phase 5 — Byte-budget rate limiter

* `upload_byte_budget_enforced` — **Live (flagged)**, default True.
  Redis Lua + DB ledger fallback; when DB unavailable, fails open
  and the accounting metric ticks.
* `upload_bytes_per_min_user` — 1 GB/min, overridable per tenant.
* `upload_bytes_per_min_tenant` — 5 GB/min, overridable per tenant.

### Phase 6 — Vault + artifact tightening

* `vault_streaming_downloads_enabled` — **Live (flagged)**, default True.
* `vault_deterministic_chunk_uuids_enabled` — **Live (flagged)**, default True.
* `vault_embedding_budget_enforced` — **Canary**, default False.
  Observational for the first rollout week; operators watch
  `cyrenza_embedding_budget_accounting_skipped_total` before enabling.

## Update protocol

Any code change that:

1. Adds a new feature flag → append to the appropriate table above,
   documenting default, gate, and status.
2. Moves a flag from Canary → Live (flagged) → Live → Retired →
   update this doc in the same PR.
3. Retires a flag or deletes code → add a line to "Explicitly
   retired" in the current tranche section.

**CI gate:** `tests/test_no_dormant_flags.py` runs
`scripts/check_no_dormant_flags.py` on every CI build. Any
`bool = False` in `cyrenza/config.py` without an allowlist entry
(categorised as kill_switch / env_dependency / cost_gate / env_control)
fails the build. See [`CONTRIBUTING.md`](../../CONTRIBUTING.md)
"How We Ship" for the policy.
