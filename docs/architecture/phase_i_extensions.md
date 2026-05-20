# Phase I — Five Extensions on Phase H

**Date:** 2026-05-10. **Status:** complete. Migration head 079.

Phase I shipped the five extensions previously listed as "what's enabled next" — engagement KPIs, customer-facing matter sharing, predictive surfacing, multi-agent co-owners, and cross-matter intelligence. They all build on the Phase H matter primitive without changing its contract.

## What shipped

### A. Engagement-level KPIs

**Module:** `cyrenza/matters/kpis.py`. **Schema:** `matter_kpi_snapshots` (sidecar; tenant-scoped).

`compute_matter_kpis()` aggregates the audit log + billing surface into a `MatterKpis` dataclass: cycles, surface counts, ack metrics, follow-on delivery rate, cost split (chat vs. async-work), delegations, errors. Pure read; no LLM. `persist_daily_snapshot()` runs nightly via the scheduler and writes one row per (matter, day) — idempotent on re-run.

Endpoint: `GET /v1/matters/{matter_id}/kpis?window_days=30`. Returns the live snapshot. Workspace-scoped (member of matter's workspace required).

### B. Customer-facing matter sharing

**Module:** `cyrenza/matters/sharing.py`. **Router:** `cyrenza/routers/matter_shares.py`. **Schema:** `matter_shares` (tenant-scoped).

Token-based external view. The creator gets the raw token exactly once at create time; the database stores only its sha256 hash. Tokens carry an audience label (`client | opposing_counsel | regulator | partner_firm | other`), an expiry, and a permissions JSONB (default: workplan summary + artifacts; everything else opt-in). Revocable instantly. View-counter audit.

Endpoints:
- `POST /v1/matters/{id}/shares` (auth) — create token
- `GET /v1/matters/{id}/shares` (auth) — list
- `DELETE /v1/matters/{id}/shares/{share_id}` (auth) — revoke
- `GET /shared/matter/{token}` (**public, unauthenticated**) — token-gated redacted view

Redaction layer: `render_external_matter_view()` reads the share's permissions and includes only opt-in fields. Internal-only fields (working notes, memories, internal delegations) drop unless explicitly enabled.

### C. Predictive surfacing — learned per-tenant thresholds

**Module:** `cyrenza/learning/surfacing_thresholds.py`. **Schema:** `tenant_surfacing_thresholds`.

The initiative decider's hand-coded ceilings (surface_rate ≤ 0.30, auto_dismiss ≤ 0.50, max_per_matter ≤ 10) are now per-tenant overrides. `recompute_tenant_thresholds()` walks each tenant's last 30 days of ack data and writes proposed ceilings derived from observed rates × headroom multipliers, clipped to safe ranges. `get_tenant_thresholds()` resolves at decider call-time; NULL columns fall through to defaults.

Insufficient signal (< 20 acked surfaces in the window) → ceilings stay NULL → defaults still apply. The system never "learns" from a noisy week.

The admin drift endpoint (`GET /v1/admin/async-work/drift`) now returns a `thresholds` block alongside the snapshot + alerts so operators can see which ceiling each tenant is on (`default | learned | admin_override`).

### D. Multi-agent co-owners

**Module:** `cyrenza/matters/co_owners.py`. **Schema:** `matter_owners` sidecar (one row per owner, role: `primary | co_owner | observer`).

Phase H.5 made one specialist primary on each matter (`MatterRow.assigned_agent_id`). Phase I (D) extends this with peers via the sidecar. Roles:

- **primary** — mirrors `MatterRow.assigned_agent_id` (one per matter); the default chat-routing target.
- **co_owner** — peer of primary; runs its own async cycles when triggers fire; can be addressed explicitly via `ChatRequest.agent_id`.
- **observer** — reads matter state through the existing surfaces (cross-matter intelligence, brief) but doesn't run cycles.

`active_owner_agents_for_matter()` returns primary + co_owners (excludes observers). The trigger-enqueue path now produces one `AsyncWorkQueueRow` per active owner so each maintains workplan state from its own domain perspective. Single-owner matters (no sidecar rows) still get one queue item — the legacy contract is preserved.

Endpoints:
- `GET /v1/matters/{id}/owners` — list
- `POST /v1/matters/{id}/owners` — add (with registry + tenant-allowlist validation)
- `DELETE /v1/matters/{id}/owners/{agent_id}` — remove (refuses primary; use PATCH for that)

### E. Cross-matter intelligence

**Module:** `cyrenza/matters/cross_matter.py`. No new schema — findings persist as `MemoryRow(memory_type='cross_matter_finding', scope='workspace')` so the existing recall surface picks them up automatically on every matter-anchored chat.

Three pattern kinds today:

- **decision_recurrence** — same content-hashed decision text on N+ matters → "the firm has a pattern; this is what they decide."
- **deadline_clustering** — N+ matters with deadlines in the same ISO week → "plan capacity ahead of the burst."
- **blocker_recurrence** — same blocker description (whitespace-normalised) on N+ matters → "systemic issue, escalate beyond matter level."

Default `min_recurrence=3`. Workspace-scoped — patterns from workspace A don't leak into workspace B unless a user is a member of both.

Endpoint: `GET /v1/workspaces/{id}/cross-matter-findings?window_days=180&min_recurrence=3` — read-only. Workspace-membership required.

The analyser runs nightly via the scheduler (extending the daily-scan tick); results land as workspace memories.

## Schema deltas (migration 079)

| Table | Purpose |
|---|---|
| `matter_kpi_snapshots` | Daily KPI rollups per matter |
| `matter_shares` | Time-bounded external read tokens |
| `tenant_surfacing_thresholds` | Learned + admin-override ceilings |
| `matter_owners` | Sidecar for primary + co_owner + observer |

All four tables are in `_TENANT_SCOPED_TABLES` (`security/rls.py`). RLS policies apply at startup.

## Test coverage

`tests/test_phase_i_extensions.py` — 19 tests:

- KPIs: zero on quiet matter; counts cycles + surfaces correctly; daily snapshot is idempotent.
- Sharing: raw token returned once; database stores only the hash; expired share returns None on resolve; revoke makes token unresolvable; redaction layer hides unauthorised fields.
- Surfacing: defaults when no row; insufficient signal keeps NULL ceilings; sufficient signal writes proposed ceilings.
- Co-owners: fallback to primary for legacy matters; add co_owner makes it active; observer excluded from active; remove primary refused; trigger enqueue produces one queue item per active owner.
- Cross-matter: silent below threshold; decision_recurrence fires; blocker_recurrence fires; persist_findings dedups.

Plus 214 prior tests (Phase H + Phase H.5 + Phase H.6 + Phase H.7 + workspace scoping + Tier-1 fixes) — all green. CI gates pass: migrations continuous, no dormant flags, protected routers have auth.

**Total: 233 dedicated tests across the matter system.**

## What this changes for customers

- **KPIs:** firm management can answer "is this AI tool earning its keep on the Aurora matter?" — per-matter cost, cycle count, surface precision, follow-on delivery rate.
- **Sharing:** the same matter that holds the firm's internal workplan can be shared (read-only, time-bounded, redacted) with a client / opposing counsel / regulator. The audit trail stays intact; the recipient never needs a Cyrenza account.
- **Predictive surfacing:** different firms have different cadences. A litigation boutique on motion-deadlines and a corporate firm on 6-month closings get different ceilings, learned from their own ack patterns.
- **Co-owners:** M&A and other cross-domain matters genuinely have two domain stakeholders. Both run cycles; both maintain state; the user can address either explicitly. Consultations between co-owners stay first-class collaboration.
- **Cross-matter intelligence:** patterns become visible. The agent reading a new matter automatically sees workspace-relevant prior findings in its memory_context. The firm's institutional knowledge compounds.

## What's deliberately NOT in Phase I

- Outbound matter-driven integrations (Asana, calendar, Slack channel routing). Build when a customer asks.
- A team layer between user and workspace for very large firms. Watch for signal.
- A predictive-surfacing dashboard surface beyond the drift endpoint addition. Build a fuller admin view if operators ask.

## Phase I follow-on — semantic clustering + cross-workspace

Two extensions to the cross-matter intelligence story shipped in the same wave as the original Phase I work:

### Semantic decision clustering

**Module:** `cyrenza/matters/_decision_clustering.py`.

The original `analyse_workspace` matched decisions via content-hashed `decision_id` (exact text equality). Paraphrases missed. The semantic-clustering helper embeds every decision text via OpenAI's text-embedding-3-small and clusters by cosine similarity (default threshold 0.85). The integration in `analyse_workspace` and `analyse_user_cross_workspace` runs semantic clustering first; falls through to the legacy hash matching when embeddings are unavailable (no API key, network blip, etc).

The detection mode lands in the finding's `evidence.detection` field (`"semantic"` or `"hash"`) so operators can see which path produced each finding.

`evidence` for semantic findings carries `representative_text`, `cluster_member_count`, and up to 3 `sample_texts` so the finding shows the firm what the cluster looks like, not just a count.

### Cross-workspace patterns with ethical-wall enforcement

**Module:** `cyrenza/matters/cross_matter.py::analyse_user_cross_workspace`.
**Endpoint:** `GET /v1/users/me/cross-matter-findings`.

Walks every workspace the user can see (their personal + every shared workspace they're a member of), gathers matters across them, applies the user's ethical-wall exclusion sets per matter `entity_type` (via `cyrenza/security/walls.py::excluded_entity_ids_for_user`), and runs the analyser on the surviving matter set.

Three layers of privacy contract:

1. **Workspace membership** — only matters in workspaces the user owns or is a member of can contribute. A user in workspace A who isn't in workspace B never sees workspace B's matters.
2. **Ethical walls** — for every matter's `entity_type`, the user's wall exclusion set drops walled matters from analysis BEFORE pattern detection runs. A walled matter cannot contribute to a finding shown to that user, even when the same workspace is otherwise visible.
3. **Workspace labelling** — single-workspace patterns get the workspace_id label; multi-workspace patterns get `workspace_id="cross_workspace"` with `evidence.workspaces_involved` listing each contributing workspace. The FE can render them differently — "this pattern across your litigation team" vs. "this pattern across your litigation + corporate teams."

Same semantic-clustering / hash-fallback logic applies. Tests inject deterministic embeddings to cover both branches.

### Tests — 13 new

`tests/test_phase_i_semantic_and_cross_workspace.py`:

- Semantic clustering pure unit tests (paraphrase grouping, distinct-idea separation, outlier handling, threshold respect, embed-failure raise).
- Integration tests (`analyse_workspace` clusters paraphrased decisions; falls through to hash on embed failure; explicit disable works).
- Cross-workspace tests (finds patterns across visible workspaces; single-workspace pattern keeps workspace label; non-member workspaces invisible).
- Wall-enforcement tests (walled matter dropped; users not on either side of a wall unaffected).

**Total Phase I + extensions: 32 dedicated tests.** Full regression (Phase H + Phase I): **246 tests passing.**

## Phase I follow-on — matter-preferential retrieval (RAG / vault / firm knowledge)

After the audit on "how do matters connect to RAG and context," a real gap surfaced: matters scoped chat, async work, memory recall, and surfacing — but RAG, vault search, and firm-knowledge retrieval all operated at tenant scope. A litigation matter chat asking "what do we know about X" pulled chunks from across the entire firm vault rather than weighting the matter's own content.

### What shipped

**Module:** `cyrenza/matters/retrieval_scoping.py`. **No new schema.**

A small helper layer that the matter-aware tools opt into:

- `resolve_matter_source_ids(tenant_id, entity_type, entity_id, db)` — returns the vault file IDs scoped to the matter's `(entity_type, entity_id)` via `VaultFileRow.entity_type/entity_id` (T-AE Phase 1 P1.1 columns).
- `matter_preferential_retrieve(matter_source_ids, top_k, matter_scoped_fetch, tenant_wide_fetch, dedup_key)` — two-pass retrieval:
  1. Pass 1: matter-scoped fetch (high-relevance internal hits to the top)
  2. Pass 2: tenant-wide fetch fills the requested top_k, deduped against pass 1
  3. Returns `(results, stats)` where stats reports `matter_scoped_count`, `tenant_wide_count`, `deduped_count`
- `matter_context_from_tool_context(ctx)` — reads `_phase_h_entity_type` + `_phase_h_entity_id` off the tool context; returns `(None, None)` when not matter-anchored.

Why **preferential** rather than **exclusionary**: a matter on ACME might benefit from prior firm work on a different ACME matter, or from research artifacts that aren't matter-scoped. Strict matter-scoping would lose that. The two-pass pattern puts the matter's content at the top while keeping wider firm knowledge in the tail.

### Where it's wired

| Tool | Surface | Behaviour |
|---|---|---|
| `vault_search` | `cyrenza/tools/vault_search.py` | When matter-anchored AND no explicit `source_ids`/`folder_id` filter, runs two-pass `semantic_search`. Result payload carries `scope.matter_preferential=true` + pass stats. |
| `vault_search` | `cyrenza/tools/vault_search.py` | When matter-anchored AND no `scope_folder_id`, runs two-pass `hybrid_search` (filename + semantic). `hybrid_search` gained an explicit `scope_source_ids` kwarg for this. |
| `firm_knowledge_check` | `cyrenza/tools/firm_knowledge_check.py` | Soft-rerank: pulls 3× top_k, then promotes same-matter hits to the top of the result list, others follow. Caller's explicit `matter_id=...` kwarg still acts as a hard filter (legacy contract). |

The pattern is opt-in: tools that don't read the matter context (admin queries, batch ingestion, eval harness) keep their tenant-wide behaviour.

### What's still tenant-only (and why that's OK)

- **Document graph entities** (`cyrenza/knowledge/document_graph.py`) — uses `entity_type` for NER concepts (org, person, location), not for matter scoping. Different domain. Adding matter scope is a separate arc.
- **Connector sync ingestion** — connector data lands in vault as tenant-scoped files. To get matter scope on those, the caller would need to tag at sync time (configurable per-connector) — not done. When a vault file from a connector is later moved into a matter folder, the matter-scoping fix from T-AE Phase 1 (manual entity tag) handles it.
- **RAG ingestion** — chunks don't carry matter scope. The matter-preferential retrieval works around this by filtering AT QUERY TIME via source_ids; chunks themselves stay tenant-scoped. Fine for now; if cost ever becomes an issue, the chunks could carry matter scope as a separate column.

### Tests — 8 new

`tests/test_phase_i_matter_preferential_retrieval.py`:

- `resolve_matter_source_ids`: returns matter files; skips deleted + non-ready; returns empty when no matter files / invalid args.
- `matter_preferential_retrieve`: returns only matter when enough; fills with tenant-wide when short; dedups overlap; skips matter pass entirely when no source IDs (falls through cleanly).
- `matter_context_from_tool_context`: reads attrs correctly; returns `(None, None)` when half-set.

**Total Phase H + Phase I + extensions: 254 tests passing.**

## Next sequencing

The future-roadmap doc had six items. Five (KPIs, sharing, predictive surfacing, co-owners, cross-matter intelligence) shipped. Two follow-ons (semantic clustering + cross-workspace patterns with walls; matter-preferential retrieval for RAG / vault / firm knowledge) shipped. The remaining sixth — outbound integrations driven by the matter — is the natural next arc; pick it up when a customer asks.
