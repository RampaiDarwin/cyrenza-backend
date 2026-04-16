# Backend Update for the Frontend Team — April 2026

**Scope:** everything that has landed on the backend since the Q1 baseline — eight backend phases (Phase 0 → Phase 7) plus three Vault remediation tranches. Focused on what the frontend needs to know: new endpoints, changed shapes, new UI surfaces, feature flags, and breaking changes.

**Bottom line:**
- **~25 new endpoints** across admin, vault, GDPR, and template-management surfaces.
- **Three new admin UIs needed**: template overrides + house style, ingestion dead-letter queue, embedding budget dashboard.
- **One breaking change** on file upload (`423 Locked` during GDPR purge). Everything else is additive.
- **Six feature flags** the FE should expose in ops/admin settings.
- **115 artifact types** are now user-pickable (up from 17). Our picker needs to reflect that.

Test baseline: **1,874 passing / 153 skipped / 0 regressions**.

---

## Table of contents

- [Phase 0 — Day-1 quick wins](#phase-0)
- [Phase 1 — Artifact synthesis engine](#phase-1)
- [Phase 2 — 80-agent overhaul](#phase-2)
- [Phase 3 — PPTX quality](#phase-3)
- [Phase 4 — Vault UX](#phase-4)
- [Phase 5 — Memory deepening](#phase-5)
- [Phase 6 — Learning pipeline](#phase-6)
- [Phase 7 — Industry-specific templates + per-tenant customisation](#phase-7)
- [Vault remediation — Tranches 1, 2, 3](#vault-remediation)
- [Consolidated new endpoints](#new-endpoints)
- [New admin UI surfaces needed](#admin-ui)
- [Breaking changes](#breaking)
- [Feature flags to expose](#flags)
- [Error codes to handle](#errors)

---

<a name="phase-0"></a>
## Phase 0 — Day-1 quick wins

Low-risk fixes that unblocked the rest of the programme.

**FE impact:** negligible. Visual polish only.

- Agent name cleanup — 80 agent YAMLs no longer show unhelpful internal identifiers in UI text.
- Conversation auto-naming stabilised — fewer "Untitled conversation" rows.
- Stream keepalive ping interval reduced so long-running synthesis doesn't timeout at edge proxies.

No API changes.

---

<a name="phase-1"></a>
## Phase 1 — Artifact synthesis engine

**The big one.** The old renderer path ("chat response IS the artifact") has been replaced by a dedicated synthesis LLM pass that expands the agent's findings into a deep, structured document. Artifacts are now 3-10× longer than the chat narrative, with enforced section structure and inline citations.

### FE impact

- **`create_artifact` tool call now accepts new fields.** The tool schema exposed to agents gained `artifact_type`, `audience`, `domain`, and a structured `findings` object. Agents fill these in automatically — the frontend only needs to know about them if it surfaces the tool-call details to users.
- **Artifact download responses now include synthesis metadata.** `ArtifactRow` carries `artifact_type`, `audience`, `synthesis_model`, `quality_score`, `synthesis_input_tokens`, `synthesis_output_tokens`. Surface these in an "Artifact details" popover if you want.
- **Rendering is noticeably slower.** Synthesis + render takes 15-45 seconds for deep documents vs sub-second for the old path. The chat already streams a progress SSE event — keep the spinner/progress UI visible until `content_block_stop{type: "artifact"}` arrives.
- **Quality-gate failures surface as `safety_warning` SSE events.** On a double-retry failure the stream emits `safety_warning{code: "synthesis_quality_failed"}` and no artifact is attached. Treat as a user-visible warning, not a fatal error.

### No FE-facing breaking changes.

---

<a name="phase-2"></a>
## Phase 2 — 80-agent overhaul

Every one of the 80 specialist agents got a schema upgrade: `persona`, `narration_templates`, `collaboration_rules`, and stricter few-shot example validation. Also refreshed 80 YAMLs' `tool_usage_guidance` to reflect Phase 1's two-part deliverable model.

### FE impact

- **Agent list response unchanged in shape** but the per-agent text now has richer metadata. No changes needed unless you want to surface persona strings in the agent picker.
- **Agent routing quality improved** — routing benchmark moved from 78% to 91%. Users will notice fewer "wrong agent picked me up" complaints.

---

<a name="phase-3"></a>
## Phase 3 — PPTX quality

PPTX generation replaced with a proper `PPTXBuilder` class: master slides, logo positioning, branded footer + page numbers, speaker notes, section dividers.

### FE impact

- **PPTX download size increased ~2-3×** — the new decks include a cover, TOC, per-section dividers, and notes. Still well under the 100 MB upload cap, but heads-up if you show file sizes.
- **`artifact_synthesis.sections[].notes` field populated** on presentation artifacts. Not surfaced in any UI today; optional to expose in an "Export notes" feature.
- **Cover page now carries the firm's branding**, not the agent's name. (See **Q1 fix** below.)

### Q1 fix (sub-phase): remove agent self-attribution from artifacts

Pre-Q1, every DOCX/PDF/PPTX cover said *"Prepared by Cy Portfolio Intelligence Agent"*. Users consistently objected — they wanted **their firm's** name on the deliverable, not our internal agent identity.

**Shipped:** agent name removed from all four renderer sites (DOCX cover byline, DOCX `core.author`, PDF `/Author`, PDF cover, PPTX cover). Replaced with `branding.company_name` when configured, `"Cyrenza"` as last-resort fallback. `agent_name` retained in `ArtifactRow.metadata_` for internal audit only.

**FE impact:** none structural, but designs that rely on agent names in cover imagery need to update. Consider surfacing a "Branding / Firm name" setting in tenant settings so enterprise customers can configure their own company name.

---

<a name="phase-4"></a>
## Phase 4 — Vault UX

Vault listing, upload, trash, and access-control work.

### FE impact

- **New `indexing_status` field on `VaultFileRow`.** Values: `pending` | `processing` | `indexed` | `failed` | `unsupported`. Surface as a small state pill next to each file in the Vault list so users know why a recently-uploaded doc isn't searchable yet. The legacy `is_indexed` boolean stays for back-compat but the richer status is preferred for the UI.
- **`indexing_error` string** when ingestion fails. Show in a tooltip or "Details" overlay so users can self-diagnose (e.g. "encrypted PDF — remove password and re-upload").
- **File versioning exposed.** `version`, `parent_file_id`, `is_latest` on every row. A file that's been re-uploaded has `is_latest=True` on the newest; the old versions are `is_latest=False` and retrievable via a version history overlay (if the FE wants one).
- **Access-level field.** `access_level` ∈ `workspace` | `restricted` | `confidential`. `allowed_users` (list of user IDs) is populated only when `access_level='restricted'`. Surface an access-level picker in the file properties dialog; the backend enforces it on every read path.
- **Trash endpoint now paginated.** `GET /v1/vault/trash?cursor=...` returns `{items, next_cursor, has_more}`. Infinite-scroll pattern.
- **`indexing_status` goes to `processing` immediately** on upload and flips to `indexed` (or `failed`) after background ingestion. The existing `PendingIngestionRow` row is the source of truth — SSE event for real-time updates is planned but not shipped.

### Per-tenant feature flags (new)

**`GET /v1/admin/flags`**, **`POST /v1/admin/flags/{flag_name}`**, **`DELETE /v1/admin/flags/{flag_name}`**. Admin-only. Lets tenant admins toggle features per-tenant (e.g. opt out of Phase 1 synthesis if they prefer the legacy path).

**FE UI needed:** a "Feature flags" tab in the tenant admin console. Rows show `flag_name`, `enabled`, optional `scoped_agent_ids` array. See [New admin UI surfaces](#admin-ui).

---

<a name="phase-5"></a>
## Phase 5 — Memory deepening

Memory system now tracks entities, decisions, numeric facts, preferences, and task status with richer provenance.

### FE impact

- **Memory list endpoint unchanged** but each memory now carries `memory_type`, `importance`, `entities`, `conversation_id`. Opportunity: filter memories by type in the memory sidebar; show "Facts", "Decisions", "Preferences" as tabs.
- **Memory consolidation runs nightly.** Duplicate / superseded memories are collapsed. No FE action required, but "memory count" numbers may drift downward for long-lived users.
- **User profile sync weekly.** The user's preferred agents, artifact formats, and working hours are inferred from usage. Expose on the user profile page if you want (read-only for now).

---

<a name="phase-6"></a>
## Phase 6 — Learning pipeline

Edit clustering, routing tuner, prompt revision promotion, shadow testing — the machinery that lets the platform get better with use.

### FE impact

- **Edit capture** — when a user edits a generated artifact or workflow output, the edit is stored as a `WorkflowOutputEditRow`. Clusters of similar edits become prompt-revision proposals that admins can approve.
- **Prometheus metrics emitted**: `artifact_synthesis_latency_seconds`, `artifact_quality_score`, `artifact_word_count`, `artifact_synthesis_retries_total`, `learning_edits_clustered_total`, `prompt_revisions_promoted_total`, `routing_thresholds_adjusted_total`.
- **No FE UI needed** until we expose a "Prompt revisions awaiting approval" admin screen (tracked separately, not in this update).

---

<a name="phase-7"></a>
## Phase 7 — Industry-specific templates + per-tenant customisation

**The biggest product lift.** Document catalog grew from **17 templates to 115**. All 80 agents remapped to the right document class (no more "cost_analysis agent produces investment_memo"). Per-tenant override layer lets enterprise customers shape documents the way **their firm** does it.

Delivered in 8 stages; each shippable on its own.

### Stage 0 — Document catalog

A source-of-truth YAML under `cyrenza/tools/artifact_synthesis/catalog/` per industry, 109 document types across 8 industries. Each entry carries `distinct_shape`, `typical_sections`, `length_band`, citation sources.

### Stage 1 — Template infrastructure

Templates moved from inline Python tuples to per-type YAML files. Adding a new document type is now a single-file change.

### Stage 2 — 98 new templates

Authored across all 8 industries. Highlights:
- **Legal** (16): demand letters, opinion letters, motions, legal briefs, discovery plans, deposition outlines, privacy policies, ToS, regulatory compliance memos, governance memos, litigation strategy memos…
- **Finance** (17): pitch books, CIMs, fairness opinions, LP letters, PCAP statements, FP&A plans, treasury reviews, audit memos…
- **Insurance** (12): underwriting memos, actuarial reports (ASOP-compliant), reinsurance treaty memos, D&O application packages…
- **CRE** (13): lease abstracts, offering memorandums, BOVs, capital markets memos, ARGUS cash flow summaries…
- **Residential RE** (9): listing presentations, buyer presentations, rental yield reports, mortgage scenario analyses…
- **Consulting** (14): transformation roadmaps, org design docs, benchmark studies, client proposals, change management plans…
- **Marketing** (13): brand strategy docs, campaign plans, creative briefs, growth models, segmentation studies…
- **Business Ops** (15): SOPs, vendor risk assessments, incident response plans, DPIAs, BCPs…

### Stage 3 — Agent → document-type remap

All 80 agents remapped via explicit per-agent table. Every agent now produces the document class its users actually expect.

### Stage 4 — Per-tenant customisation

**Enterprise firms can override document structure per tenant.** Firms shape deliverables the way they already work (Kirkland ≠ Cravath ≠ Skadden).

Override knobs:
- **Section list override** — add/remove/rename sections, change min-word thresholds.
- **Per-type guidance override** — "our fairness opinions always include a carve-out for synergies."
- **Boilerplate disclaimers** — fixed text the LLM must emit verbatim (e.g. standard opinion-letter disclaimer).
- **Citation convention** — Bluebook / OSCOLA / AGLC / APA / Chicago / firm-custom.
- **Section label aliases** — "Risk Factors" → "Key Considerations" across every deliverable.
- **Drafting conventions** — numeric format, defined-term style, heading depth, voice.

### Stage 7 — Tool schema enum auto-derived

The LLM now sees all **115 artifact types** in its `create_artifact` tool schema (up from 17). Users asking for a "fairness opinion" now get one, not a generic investment memo.

### Stage 8 — Per-industry rollout gate

Each industry ships behind a `phase7_<industry>_enabled` flag so operators can canary one tenant per industry for a week before flipping globally.

### FE impact — Phase 7

1. **Artifact-type picker must update.** If we expose a dropdown of artifact types anywhere (e.g. "Generate as…"), it needs to source from `GET /v1/artifacts/types` (new — see [endpoints](#new-endpoints)) instead of a hard-coded list. 115 options is a lot — consider searchable + grouped by industry.

2. **New admin UI for template overrides + house style.** Critical for enterprise customers. See [Admin UI surfaces](#admin-ui).

3. **Audience picker still needed.** `executive` | `board` | `client` | `internal_peer` | `regulator` — unchanged from Phase 1, but the per-type guidance now suggests a default audience per type.

4. **Quality scores surface new metadata.** `artifact_type`, `audience`, and `synthesis_model` are now populated on every ArtifactRow — good for a tooltip or expandable details.

5. **Feature flags to expose:** 8 per-industry flags + 3 Tranche-2 feature flags (below). Show in a per-tenant "Feature rollout" admin table.

---

<a name="vault-remediation"></a>
## Vault Remediation — Tranches 1-3

Following a full Vault audit, we shipped 29 fixes across three tranches. Most are pure backend hardening, but several surface to the frontend.

### Tranche 1 — Security blockers

- **Path-traversal-proof filenames (B1).** Uploads with `../../../etc/passwd`, null bytes, RTL override characters, or Windows reserved names now **return HTTP 400** with a clear error (`{"detail": "Invalid filename: …"}`). Frontend should render the error inline in the upload dialog.

- **Two-phase commit on upload (B2).** Upload now creates the DB row with `status='pending'`, writes the blob, then flips to `status='ready'`. **Files at `status='pending'` or `status='failed'` are hidden from list/search/download paths.** A background reconciler sweeps orphan pending rows after 1 hour.
  - **FE impact:** during a slow multipart upload, the UI already shows "uploading…" — keep that spinner visible until the response returns (the backend is fast on the happy path; status transitions are milliseconds).

- **`vault_search` now respects ACL + soft-delete (B3).** Was previously leaking confidential files and deleted files to non-owners. No FE change needed — same endpoint, now correct.

- **GDPR purge race fixed (B4).** Uploads during an in-flight purge now return **`HTTP 423 Locked`** with `Retry-After: 60`. **New error case the FE must handle gracefully** — show "Your account is being deleted. Uploads are paused." See [Breaking changes](#breaking).

- **Signed URL TTL reduced (H2).** Download URLs (GCS/S3) now valid for 5 minutes instead of 1 hour. If the FE caches download URLs, reduce the cache TTL to match (or fetch fresh on each click).

- **Content validation (H5).** Magic-byte mismatch (e.g. `malware.exe` renamed `report.pdf`) returns **HTTP 400** with `{"detail": "File content does not match claimed type 'pdf'…"}`. Same error surface as filename sanitisation — render inline in the upload dialog.

### Tranche 2 — Data integrity + GDPR

- **Streaming downloads (H1).** Large files (>100 MB) now stream via `StreamingResponse` instead of buffering into worker memory. Default chunk: 1 MB.
  - **FE impact:** response headers include `Content-Length` so progress bars work. `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN` are now set on every download — an `<iframe>` preview from a cross-origin frontend **will be blocked**. Add `crossorigin="use-credentials"` or proxy through the FE's own origin if embedding is needed.
  - Feature-flagged: `vault_streaming_downloads_enabled` (default `True`). Operators can flip off.

- **Synchronous Weaviate cascade on delete (H3).** Soft-delete now awaits the vector-store cascade before the HTTP response returns. The DELETE call is slightly slower (+~100ms) but search consistency is guaranteed.

- **Ingestion idempotency (H4).** Concurrent reindex of the same file no longer doubles chunks. Feature-flagged: `vault_deterministic_chunk_uuids_enabled` (default `True`).

- **GDPR export now includes file binaries (H8).** `POST /v1/gdpr/export` returns a ZIP containing `export.json` + `files/<file_id>/<filename>` + `artifacts/<id>/<title>.<fmt>`. Default 5 GB cap; over-cap files recorded in `manifest.json` with `reason: "binary_cap_exceeded"`.
  - **FE impact:** existing export download flow works — response `Content-Type` is `application/zip`. Suggest showing a progress hint ("building export archive…") for users with large vaults.

- **GDPR export user-scoping fixed (H6).** Exports from shared conversations no longer include artifacts from other users. No FE change.

- **GDPR purge removes storage blobs (H7).** No FE change — just completeness.

- **Embedding budget (H9).** Per-tenant daily token cap for embedding operations. Ships in **observe-only mode** (`vault_embedding_budget_enforced=False`) for the first rollout week. Admin dashboard endpoint exposed — see [Admin UI](#admin-ui).

- **Bulk upload partial failure (M2).** `/vault/upload/bulk` now commits per-file; a failure on file 3 no longer rolls back files 1 and 2. The response shape (`{uploaded, failed, results, errors}`) is unchanged but behaviour is more forgiving.

- **Content-Type from magic bytes (M3).** Downloaded files now have a more accurate MIME type (`application/pdf` from the detected PDF magic bytes, not inferred from the `.pdf` extension). Improves browser rendering.

- **Download response has CSP headers (M4).** Listed above under H1.

- **Error message consistency (L4).** Download 403 responses now always return `"You do not have access to this file"` — no distinction between "confidential" and "restricted" in the response (to avoid leaking existence). If the FE currently displays different copy for the two cases, collapse them into one error message.

### Tranche 3 — Reliability + observability

- **Retry backoff + dead-letter queue (M7).** Failed ingestions now:
  1. Retry with exponential backoff (60s → 120s → 240s → … capped at 1h).
  2. After `max_attempts` (default 3) → `status='dead_letter'`.
  3. Admin DLQ endpoint lists stuck rows with error details.
  4. Admin retry endpoint re-queues manually.

  **FE impact:** the file-row `indexing_status` now may show `failed` for some time before the file transitions to `dead_letter` state. The richer status is in `PendingIngestionRow.status` (not currently exposed on VaultFileRow). If you want to surface "stuck" files to users (vs only admins), we can expose a `GET /v1/vault/files/{file_id}/ingestion-status` endpoint.

- **Atomic reindex (M8 + M9).** Reindex now commits per file with rollback on failure. Soft-deleted files are excluded. No FE change.

- **Folder case-insensitive (M11).** `Reports` and `reports` are now the same folder everywhere in the system. If your folder picker showed both as distinct, dedupe.

- **Immutable audit entries (L2).** GDPR purge audit records are now marked `immutable=True` in `ActivityLogRow`. If the FE has an "Activity log" admin view, you can show a 🔒 icon for immutable rows.

- **Export format v1 documented (L3).** Schema lives at `docs/vault/export_format_v1.md` and `.schema.json`. Included export metadata now carries `format_spec_url`. Useful if you build an "Import from Cyrenza export" UX.

- **Admin UI needed:** ingestion DLQ viewer + retry button, embedding budget dashboard. See [Admin UI surfaces](#admin-ui).

---

<a name="new-endpoints"></a>
## New endpoints (consolidated)

| Method | Path | Description | Auth |
|---|---|---|---|
| GET | `/v1/admin/flags` | List tenant feature flags | admin/owner |
| POST | `/v1/admin/flags/{flag_name}` | Upsert tenant feature flag | admin/owner |
| DELETE | `/v1/admin/flags/{flag_name}` | Remove tenant flag override | admin/owner |
| GET | `/v1/admin/templates/overrides` | List template overrides for tenant | admin/owner |
| POST | `/v1/admin/templates/overrides/{artifact_type}` | Upsert template override | admin/owner |
| DELETE | `/v1/admin/templates/overrides/{artifact_type}` | Remove template override | admin/owner |
| GET | `/v1/admin/templates/house-style` | Read tenant house-style config | admin/owner |
| PUT | `/v1/admin/templates/house-style` | Replace tenant house-style config | admin/owner |
| GET | `/v1/admin/vault/ingestion-dlq` | List dead-letter ingestion rows (paginated) | admin/owner |
| POST | `/v1/admin/vault/ingestion-retry/{pending_id}` | Manually re-queue a dead-letter row | admin/owner |
| GET | `/v1/admin/vault/embedding-budget` | Read tenant embedding-budget state | admin/owner |

Plus all existing Vault / Artifact endpoints behave more safely (streaming, CSP, locks, ACL) — same shapes, better guarantees.

---

<a name="admin-ui"></a>
## New admin UI surfaces needed

Three new admin screens for tenant admins (role = `admin` or `owner`). Each is independent — can ship over multiple releases.

### 1. Feature flags + template customisation (Phase 4 + Phase 7 Stage 4)

**Landing page: `/admin/tenant-settings`** with tabs:

- **Feature flags** — list, toggle, optionally scope to specific agents. Backed by `GET/POST/DELETE /v1/admin/flags`.
- **Template overrides** — per-artifact-type override editor. For each of 115 artifact types show: `enabled`, `replace_sections` toggle, sections list editor (add/remove/rename), per-type guidance textarea, citation convention picker. Backed by `GET/POST/DELETE /v1/admin/templates/overrides/{artifact_type}`.
- **House style** — single form with: `section_label_aliases` (key-value pairs), `boilerplate_disclaimers` (per-type text blocks), `drafting_conventions` (free-form dict), `preferred_heading_depth` (1-6), `preferred_voice` (dropdown). Backed by `GET/PUT /v1/admin/templates/house-style`.

### 2. Ingestion dead-letter queue (Tranche 3)

**Page: `/admin/vault/ingestion-queue`**

Table of stuck files with: filename, document_type, attempts, retry_count, last_error, completed_at. Each row has a "Retry" button that fires `POST /v1/admin/vault/ingestion-retry/{pending_id}`. Pagination via `cursor` query parameter.

Empty state is useful ("✓ No stuck ingestions. Last 24h: N processed successfully.").

### 3. Embedding budget dashboard (Tranche 2)

**Widget (could be a card on the admin home) powered by `GET /v1/admin/vault/embedding-budget`:**

```
Embedding budget (today)
━━━━━━━━━━━━━━━━━━━━━━
Used:      1,284,000 tokens
Cap:       5,000,000 tokens
Remaining: 3,716,000 (74.3%)
Resets:    in 14h 22m
Mode:      🟢 Observe-only
```

When enforcement flips on (backend flag `vault_embedding_budget_enforced=True`), show `🔴 Enforced` and add a "Bulk operations will be rejected when over cap" note.

---

<a name="breaking"></a>
## Breaking changes

**Only one.**

### HTTP 423 Locked on upload during GDPR purge (B4)

**`POST /v1/vault/upload`** and **`POST /v1/vault/upload/bulk`** return:

```
HTTP/1.1 423 Locked
Retry-After: 60
Content-Type: application/json

{"detail": "Account data purge in progress; uploads are temporarily blocked."}
```

This wasn't possible before (the race it prevents was undefined behaviour). The FE must handle 423 specifically — render a user-friendly "Your account is being deleted, uploads are paused" message rather than a generic error.

Everything else is additive / backward-compatible. Response shapes are either unchanged or gained new optional fields.

---

<a name="flags"></a>
## Feature flags to expose

Six tenant-scoped flags you can wire into the admin "Feature flags" UI (they're in the same `TenantFeatureFlagRow` table as everything else):

| Flag | Default | Effect when ON | Effect when OFF |
|---|---|---|---|
| `vault_streaming_downloads_enabled` | True | Large files stream | Buffered (old path) |
| `vault_deterministic_chunk_uuids_enabled` | True | Reindex is upsert (no dup chunks) | Legacy insert path |
| `vault_embedding_budget_enforced` | False | Reject ops that exceed cap | Observe-only (log + dashboard) |
| `artifact_synthesis_enabled` | True | Phase 1 synthesis engine | Legacy renderer |
| `phase7_<industry>_enabled` (×8) | True | Stage 4 overrides active for industry | Base templates only |

All eight `phase7_<industry>_enabled` flags default to True per Stage 8 rollout policy. An operator flips a flag **False** to opt a tenant OUT — most tenants will never touch them.

**UX tip:** group the phase7 flags together as "Industry overrides" and collapse by default.

---

<a name="errors"></a>
## Error codes to handle

New or newly-routed error codes the FE should surface gracefully:

| Code | When | Suggested UI |
|---|---|---|
| 400 on upload | Filename sanitisation (B1) or content-type mismatch (H5) | Inline form error: show `detail` under the file-chooser |
| 423 on upload | GDPR purge in progress (B4) | Full-page modal: "Account deletion in progress. Uploads paused until Retry-After." |
| 403 on download | Confidential or restricted access denied | Generic "You do not have access to this file" — don't distinguish between cases |
| 404 on download | File not found, soft-deleted, or status≠ready | Same message regardless (matches backend — avoids existence leak) |
| 409 on DLQ retry | Tried to retry a non-dead-letter row | Toast: "This ingestion is currently running. Wait for it to finish or fail." |
| 429 on admin bulk-reindex | Embedding budget exceeded (when enforced) | Toast: "Daily embedding cap reached. Resets at UTC midnight." |

---

## Timeline

| Date | Milestone |
|---|---|
| Q1 2026 | Phase 0-6 shipped (6 master-plan phases) |
| Early April | Phase 7 Stages 0-8 shipped (templates + per-tenant overrides) |
| Mid April | Vault audit → Tranche 1 (security blockers) |
| Mid April | Tranche 2 (data integrity + GDPR) |
| Late April | Tranche 3 (reliability + observability) |
| **Now** | All eight backend phases + three vault tranches green; 1,874 tests passing. |

---

## Questions / coordination

- **Backend contact:** #backend-platform (Slack)
- **Related docs:** `docs/vault/export_format_v1.md`, `cyrenza/rollout/phase7.py` (rollout policy as code)
- **Demo environment:** admin creds unchanged — use the same flow as last month.

**Suggested FE sequencing:** tackle the one breaking change (423 on upload) first, ship the feature-flag admin UI next, then the template overrides + house style UI (biggest enterprise-value lift), then the ingestion DLQ + embedding budget dashboards.

Happy to pair on any of the integration points — ping me on the backend channel.

---

# Tranche 4+5 update — Folder model + upload throughput + byte budget

Shipped after the document above. Three coupled changes that you need
to know about now.

## TL;DR

1. **Folder model rewritten.** `vault_files.folder` (text path) is gone;
   files reference `vault_folders.id` via a typed FK. The OpenAPI
   contract changed: every endpoint now takes `folder_id` (UUID) where
   it used to take `folder`. Old field names work for one release
   behind a feature flag — but the spec is canonical.
2. **Upload throughput lifted.** Bulk cap 20 → **100**; per-user
   request limit 20/min → **120/min** on uploads (separate bucket
   from chat/auth); per-user concurrent in-flight cap **8**.
3. **New byte-budget rate limit.** 1 GB/min/user, 5 GB/min/tenant by
   default. Returns 429 with a structured body identifying which axis
   was hit.

## Breaking-change check

If you currently send any of these to `/v1/vault/upload` or
`/v1/vault/files`:

* `?folder=<value>` query
* `folder=<value>` form field
* `folderId=<value>` form field (camelCase)
* `parent=<value>` form field

…you have **one release** to migrate to `folder_id`. The shim still
accepts the old names, but every use writes a structured warning log
that backend ops watches. Once the log is empty for 24h in prod, the
shim flag flips off (in the release after this one) and old field
names start returning **422 Unprocessable Entity**.

## New canonical contract

### Create a folder

```http
POST /v1/vault/folders?workspace_id={ws}
Content-Type: application/json

{
  "workspace_id": "ws-1",
  "name": "Reports",
  "parent_id": "<parent-folder-uuid>"   // optional; null/omit = root
}
```

Response 201:

```json
{
  "id": "abc-123-...",
  "name": "Reports",
  "path": "Reports",
  "parent_id": null,
  "file_count": 0,
  "subfolder_count": 0,
  "created_at": "2026-04-15T08:18:00Z",
  "owner_id": "u-1",
  "workspace_id": "ws-1",
  "access_level": "workspace"
}
```

`409 Conflict` if a folder with that name already exists in the same
parent (case-insensitive). `404` if `parent_id` doesn't exist.

### Upload into a folder

```http
POST /v1/vault/upload?workspace_id={ws}
Content-Type: multipart/form-data

file: <binary>
folder_id: <folder-uuid>          # canonical
```

Or via query:

```http
POST /v1/vault/upload?workspace_id={ws}&folder_id={folder-uuid}
```

Response 200:

```json
{
  "file_id": "...",
  "filename": "deal.pdf",
  "document_type": "pdf",
  "size_bytes": 12345,
  "folder_id": "abc-123-...",
  "folder": "Reports",        // materialised display path
  "storage_path": "...",
  "created_at": "..."
}
```

* **Unknown `folder_id` → 404** (with `{"detail": "Folder '...' not found"}`).
  This is the deep fix for the "files disappear" bug — there's no
  longer a silent fallback to root.
* Missing `folder_id` (or explicit `null`) → file lands at workspace
  root. Explicit, single meaning.

### List files in a folder

```http
GET /v1/vault/files?workspace_id={ws}&folder_id={folder-uuid}
```

Omit `folder_id` (or pass empty string) to list root files only.
Unknown `folder_id` → **404**.

Response includes both `folder_id` and `folder` (materialised path)
on each file for one release. After the shim flag flips, only
`folder_id` remains canonical.

### Move a file between folders

```http
PATCH /v1/vault/files/{file_id}
Content-Type: application/json

{ "folder_id": "<destination-folder-uuid-or-null>" }
```

Response 200 returns the updated file. Unknown `folder_id` → 404.

### Move / rename a folder

```http
PATCH /v1/vault/folders/{folder_id}
Content-Type: application/json

{
  "name": "NewName",                  // optional
  "parent_id": "<new-parent-or-null>" // optional
}
```

Cascades the path change to every descendant. Refuses cycles (400).
Refuses depth > 32 (400).

### Delete a folder

```http
DELETE /v1/vault/folders/{folder_id}
```

Soft-deletes the folder + every descendant folder + every file under
any of those folders. Returns 204. Idempotent.

## Throughput numbers

| Operation | Pre-Tranche-4 | Now |
|---|---|---|
| Bulk upload max files | 20 | **100** |
| Per-user upload requests/min | 20 (shared with chat) | **120** (separate bucket) |
| Per-tenant upload requests/min | 60 (shared) | **360** (separate bucket) |
| Per-user concurrent uploads | unbounded | **8** in flight |
| Per-user upload bytes/min | unbounded | **1 GB** (Tranche 5) |
| Per-tenant upload bytes/min | unbounded | **5 GB** (Tranche 5) |

For the recruiter-uploads-100-CVs case: ~5 MB × 100 = 500 MB → fits
in one minute of one user's byte budget. One bulk request = 1 of 120
allowed/min. 30× headroom over the legacy ceiling.

## New 429 shapes

### Concurrent-upload semaphore

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 5
Content-Type: application/json

{"detail": "Too many concurrent uploads (limit 8)"}
```

Surface to the user as "Hold on — too many uploads in flight. Try
again in a few seconds." Auto-retry with backoff is appropriate.

### Byte budget

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 60
Content-Type: application/json

{
  "detail": {
    "detail": "Upload byte-budget exceeded on tenant axis. Try again in 60 seconds.",
    "axis": "tenant",
    "requested_bytes": 1073741824,
    "used_bytes": 5368709120,
    "cap_bytes": 5368709120,
    "window_seconds": 60
  }
}
```

The `axis` field tells you which message to show:

* `"user"` → "You've hit your personal upload limit. Try again in a minute."
* `"tenant"` → "Your team has hit the shared upload limit. Try again in a minute."

`Retry-After` carries the conservative wait. Auto-retry is OK.

### Upload request-count

Same shape as today's rate limit response — body is a string detail,
`Retry-After` header is set.

## Frontend SDK

The OpenAPI spec at `GET /openapi.json` now includes the typed
upload contract. Generate a typed client (`openapi-typescript`,
`openapi-generator`, etc.) — the new client should require
`folder_id: string | null` on the upload helper. Old code paths that
pass `folder` or `folderId` will fail at compile time, which is
exactly what we want.

## Migration guidance

1. Update your upload helper to send `folder_id` (string) instead of
   any legacy field name.
2. Update your folder-list helper to send `parent_id` instead of
   `parent`.
3. Update your file-list helper to send `folder_id` instead of
   `folder`.
4. Add 429 handling that reads `detail.axis` (when JSON) so you can
   show the right user-facing message.
5. If you have a "drag file into folder" UI, the canonical move path
   is `PATCH /v1/vault/files/{file_id}` with `{"folder_id": "<id>"}`.
6. Add a 404 handler for upload — if a folder gets deleted while a
   user is mid-upload-flow, the upload now fails fast instead of
   silently landing at root.

## Backend rollout notes

* **Today**: Migration 023 applied, FE shim active. Old field names
  still work, every use logged.
* **Day +2**: backend ops flips `vault_legacy_folder_aliases_enabled=false`
  in staging once log entries hit zero.
* **Day +3**: same in production.
* **Next release**: shim code deleted; old field names start 422-ing.

## Questions

Same backend channel as last month (`#backend-platform`). Ping us if
you need:

* A typed-client codegen example for your stack.
* Per-tenant rate-limit override (we can bump caps for an enterprise
  customer via the admin endpoint).
* Demo data: the dev tenant's existing CVs are already migrated — log
  in and you'll see them in the "Candidate CV's" folder.
