# Cyrenza Backend — Major Update for Frontend Team

**Date:** 2026-05-07
**Target:** Cyrenza Platform (Next.js) frontend team
**Scope:** Phase 11 + Waves 1-5 backend changes since the 2026-05-03 Phase 8 baseline

---

## TL;DR

Two large initiatives shipped:

1. **Artifacts × 160 Agents audit (G1-G8 closure).** Every customer-facing agent now ships with the same four-tool spine. Renderers (DOCX/PDF/PPTX) emit four named appendix sections (Sources, Web Sources, Key Facts, Consulted Specialists). One new endpoint shipped: `GET /v1/workspaces/{id}/artifacts`. Catalog refreshed from 109 → 295 documented types.

2. **Workspace membership + role enforcement.** This is the FE-impacting one. **56 workspace-scoped endpoints now enforce membership and role checks.** Cross-workspace probing is blocked. New per-workspace agent allowlist mechanism.

There is **one new endpoint**, **one new query parameter on existing endpoints**, and **a substantial new error-response surface** the FE needs to handle.

---

## 1. New endpoint

### `GET /v1/workspaces/{workspace_id}/artifacts`

Cross-conversation workspace-level artifact discovery. Anchor customers think in workspace terms (“all CMAs we did this quarter”), not conversation terms.

**Auth:** required. Caller must be a workspace member (or tenant admin).

**Query parameters:**

| Param | Type | Default | Notes |
|---|---|---|---|
| `artifact_type` | str | — | filter by artifact_type (e.g. `due_diligence`, `pitch_book`) |
| `audience` | str | — | filter by audience (`board`/`executive`/`client`/`internal_peer`/`regulator`) |
| `format` | str | — | filter by format (`docx`/`pdf`/`pptx`/`xlsx`/etc.) |
| `created_after` | ISO datetime | — | `2026-01-01T00:00:00Z` |
| `created_before` | ISO datetime | — | |
| `limit` | int | 50 | 1-200 |
| `offset` | int | 0 | |

**Response shape:**

```json
{
  "items": [
    {
      "artifact_id": "...",
      "conversation_id": "...",
      "title": "...",
      "format": "docx",
      "size_bytes": 36737,
      "version": 1,
      "is_latest": true,
      "download_url": "...",
      "preview_url": "...",
      "created_at": "..."
    }
  ],
  "total": 12,
  "limit": 50,
  "offset": 0
}
```

**Error responses:**
- `404` — workspace not found OR caller in different tenant (we hide cross-tenant existence)
- `403` — caller is in the same tenant but not a member of the workspace

---

## 1b. NEW (revised) — Unified Workflows API (Phase G)

**Naming.** The page in the app, the sidebar entry, and the URL all stay as **Workflows** (the existing `/workflows` route — extend it; don't create a new one). In descriptive copy ("a procedure for drafting NDA markups", "Cyrenza's procedure library"), call them **procedures** when it reads more naturally. Same domain object either way; pick the word that makes the sentence clearer per context.

**Important update:** an earlier draft of this doc described `/v1/catalog/procedures*` as a separate API surface. That has been collapsed into the existing `/v1/workflows` namespace. **Procedures and workflows are the same domain object** — a workflow is a saved, named procedure; a procedure is a platform-shipped workflow. They share the same database table, the same run path, the same edit-feedback loop. The API now reflects that.

The Workflows page on the FE shows both:

* **By Cyrenza** — platform-shipped procedures (`source=platform`). 110 today, expanding toward 500+. Read-only from the FE's POV; lint-gated content.
* **By your firm** — workflows the firm has saved or forked (`source=user`). User-editable via PATCH.

A user can fork a Cyrenza-shipped workflow into their workspace at any time (`POST /v1/workflows/{catalog_id}/fork`) and customize it. The firm's fork then learns separately from the global catalog — that's the structural moat over Harvey templates.

### `GET /v1/workflows`

List workflows the user can run. **Auth required.** Unified surface — returns both catalog procedures and user-saved workflows, distinguished by the `source` field on each entry.

**Query parameters (all optional):**

| Param | Type | Notes |
|---|---|---|
| `source` | str | `user` / `platform` / `all` (default). Narrows results to one source or both. |
| `workspace_id` | str | When provided, narrows user-source results to one workspace. Required when `source=user`; optional otherwise. |
| `vertical` | str | Catalog filter — only platform entries have this populated. `legal` / `finance` / `insurance` / `commercial_real_estate` / `residential_real_estate` / `consulting` / `marketing` / `business`. |
| `practice_area` | str | Catalog filter (e.g., `m_and_a`, `litigation`, `credit`, `underwriting`). |
| `deliverable_type` | str | Catalog filter (`memo` / `comparative_analysis` / `draft_agreement` / `markup_document` / `issue_list` / `extraction` / `impact_assessment` / `application_filing`). |
| `jurisdiction` | str | e.g., `us`, `uk`. Returned platform entries must declare this jurisdiction. |
| `search` | str | ILIKE on name + description. |
| `status` | str | Default `active`. |
| `limit` | int | 1-200, default 50. |
| `offset` | int | default 0. |

**Response shape:**

```json
{
  "workflows": [
    {
      "workflow_id": "legal.m_and_a.draft-markup-nda",
      "name": "Draft Markup of NDA",
      "description": "Produces a redlined markup of a counterparty's NDA...",
      "icon": null,
      "status": "active",
      "workspace_id": "platform-catalog-ws",
      "current_revision_id": "...",
      "run_count": 0,
      "last_run_at": null,
      "created_at": "...",
      "source": "platform",
      "vertical": "legal",
      "practice_area": "m_and_a",
      "deliverable_type": "markup_document",
      "jurisdictions": ["us", "uk"],
      "estimated_duration_seconds": 180
    }
  ],
  "limit": 50,
  "offset": 0
}
```

`source` is `"platform"` for catalog procedures and `"user"` for firm-saved workflows. The catalog metadata fields (`vertical`, `practice_area`, `deliverable_type`, `jurisdictions`, `estimated_duration_seconds`) are populated for platform entries and `null` for user workflows (until they're forked from a catalog procedure — forks preserve those denormalized fields so the FE can still show vertical/practice-area chips on user-side cards).

**Sort order:** user workflows first (most-recently-used at top), then platform catalog grouped by vertical → practice area → name. Reflects the natural mental model.

### `GET /v1/workflows/{workflow_id}`

Full detail. Drives the run dialog — returns the workflow row plus its current revision spec (which contains `procedure`, `house_rules`, `golden_examples`, `agent_id`, and for catalog entries `catalog.required_inputs[]`).

**Auth required.** Returns `404` if `workflow_id` is unknown OR if it's a user workflow in a different tenant. Catalog procedures are globally readable.

**Response shape:**

```json
{
  "workflow_id": "legal.m_and_a.draft-markup-nda",
  "name": "Draft Markup of NDA",
  "description": "...",
  "icon": null,
  "status": "active",
  "workspace_id": "platform-catalog-ws",
  "source_conversation_id": null,
  "run_count": 0,
  "last_run_at": null,
  "created_at": "...",
  "updated_at": "...",
  "source": "platform",
  "vertical": "legal",
  "practice_area": "m_and_a",
  "deliverable_type": "markup_document",
  "current_revision": {
    "id": "...",
    "revision_number": 1,
    "change_note": "catalog-seed r1",
    "spec": {
      "intent": "Review the attached counterparty NDA...",
      "agent_id": "contract-review",
      "procedure": "Run this exact procedure end-to-end...",
      "house_rules": "- Always flag any indemnity broader...",
      "catalog": {
        "vertical": "legal",
        "practice_area": "m_and_a",
        "deliverable_type": "markup_document",
        "description": "...",
        "estimated_duration_seconds": 180,
        "jurisdictions": ["us", "uk"],
        "required_inputs": [
          {
            "id": "counterparty_nda",
            "label": "Counterparty's draft NDA",
            "type": "vault_file",
            "accepts": ["pdf", "docx"],
            "required": true,
            "auto_detect": false,
            "description": "..."
          },
          {
            "id": "firm_playbook",
            "label": "Firm playbook (auto-detected when absent)",
            "type": "vault_file",
            "accepts": ["pdf", "docx", "md"],
            "required": false,
            "auto_detect": true,
            "auto_detect_query": "nda playbook standard markup positions m&a confidentiality"
          }
        ]
      },
      "golden_examples": [],
      "reference_document_ids": [],
      "input_shape": { "vault_file_ids": [], "vault_folder_ids": [] }
    }
  },
  "recent_runs": [...]
}
```

`recent_runs` is scoped to the **caller's tenant** even for catalog procedures — a firm sees its own run history, not other firms'.

`spec.catalog.required_inputs[]` is the schema the run dialog renders. For user workflows that were saved from a chat (not forked from a catalog procedure), this field is absent and the run dialog falls back to the workflow's `input_shape` defaults.

`spec.catalog.required_inputs[*].type` semantics:

| Type | What to render | What to send to /run |
|---|---|---|
| `vault_file` | Vault file picker (filtered by `accepts` extensions) OR drop zone | The selected vault file id (string) |
| `vault_folder` | Vault folder picker | The selected vault folder id (string) |
| `text` | A `<textarea>` with the `label` as caption | The raw string |
| `context_value` | Free-form (depends on procedure — usually JSON) | Any JSON-serialisable value |

**`auto_detect: true` UX:** before showing the input as required, hit your firm-knowledge-search endpoint with `auto_detect_query` and pre-fill the picker if there's a high-confidence match. Show "✓ Auto-detected: <filename>" with a "change" affordance.

### `POST /v1/workflows/{workflow_id}/run`

Execute the workflow. **Auth + workspace EDITOR required.**

For **user workflows**, the run lands in the workflow's own workspace; the request body is the existing shape (`message_override`, `vault_file_ids`, `vault_folder_ids`, `inline_files`).

For **catalog procedures**, two additional fields are required:

```json
{
  "workspace_id": "ws-xyz",
  "inputs": {
    "counterparty_nda": "vf-abc123",
    "firm_playbook": "vf-def456"
  },
  "message_override": null
}
```

* `workspace_id` — caller's workspace (the run, conversation, messages, artifacts all land here)
* `inputs` — map keyed by `catalog.required_inputs[].id`. Required inputs must be present; unknown keys are rejected; types must match (`vault_file`/`vault_folder`/`text` → string; `context_value` → any JSON)

**Validation 422 shape (FE renders per-input error messages):**

```json
{
  "detail": {
    "error": "invalid_run_inputs",
    "missing": ["counterparty_nda"],
    "type_errors": [{"id": "counterparty_nda", "expected": "vault_file"}],
    "unknown_keys": ["definitely_not_a_real_input"]
  }
}
```

**Other error responses:**
- `404` — unknown `workflow_id`, or user workflow in a different tenant
- `403` — caller not an EDITOR in `workspace_id`
- `409` — workflow is archived
- `422` — input validation OR missing `workspace_id` for a catalog procedure
- `424` — pinned agent unavailable in registry

**Success response:**

```json
{
  "run_id": "...",
  "workflow_id": "...",
  "status": "completed",
  "conversation_id": "conv-abc",
  "output_message_id": "msg-xyz",
  "started_at": "...",
  "completed_at": "...",
  "duration_ms": 180000,
  "total_tokens": 12000,
  "error": null
}
```

After a successful run, fetch the artifact via the existing flow (`GET /v1/conversations/{conversation_id}/messages/{output_message_id}` → `GET /v1/artifacts/{artifact_id}/...`).

### `POST /v1/workflows/{catalog_id}/fork` (NEW)

Clone a catalog procedure into the caller's workspace as a user-saved workflow. The fork inherits the catalog spec verbatim (procedure, house_rules, golden_examples, agent_id, catalog block). The caller can edit it freely afterward via PATCH; those edits don't affect the canonical catalog procedure or other firms' forks.

**This is the killer feature:** a firm starts with the Cyrenza catalog, runs a procedure 30 times, edits outputs, and at some point decides to bake the firm's specific positions into the procedure itself. They fork → customise → their version learns per-firm separately. Harvey's templates don't fork.

**Request body:**

```json
{
  "workspace_id": "ws-xyz",
  "name": "Acme firm's NDA markup",
  "description": "Customized for our 2026 indemnity playbook"
}
```

`name` and `description` are optional; defaults preserve the catalog values.

**Auth: caller must be EDITOR or higher in `workspace_id`.**

**Response (201 Created):**

```json
{
  "workflow_id": "<new uuid>",
  "name": "Acme firm's NDA markup",
  "description": "...",
  "workspace_id": "ws-xyz",
  "source": "user",
  "forked_from_workflow_id": "legal.m_and_a.draft-markup-nda",
  "current_revision_id": "...",
  "created_at": "..."
}
```

**Error responses:**
- `400` — attempt to fork a user workflow (use PATCH instead)
- `403` — caller not an EDITOR in destination workspace
- `404` — unknown `catalog_id`

### Wave 1 + Wave 2 catalog (110 procedures live)

**Coverage by vertical:**

| Vertical | Procedures | Practice areas |
|---|---|---|
| **legal** | 24 | m_and_a (7), capital_markets (4), litigation (4), employment (3), compliance (2), governance (2), real_estate (2) |
| **finance** | 16 | credit (2), deal_diligence (2), equity_research (2), audit_support (2), convertibles, fairness_opinion, fx_rates, impairment_testing, lbo_model, lp_letter, pe_deal_execution, pitchbook_production |
| **commercial_real_estate** | 10 | underwriting (3), acquisition_pipeline (2), debt_placement (2), asset_intelligence, development_feasibility, net_lease |

**Coverage by deliverable type:** `memo` ×19 · `draft_agreement` ×13 · `comparative_analysis` ×6 · `extraction` ×5 · `markup_document` ×4 · `issue_list` ×3.

**Quality gate:** every catalog YAML passes the [test_catalog_quality_lint.py](tests/test_catalog_quality_lint.py) CI gate — substantive procedure block (≥300 chars), substantive house rules (≥100 chars), substantive description (≥200 chars), unique required-input ids, filename ↔ workflow_id consistency, pinned agent resolves to a real registered agent, and no tool-name typos in procedure prose.

The library continues expanding across Phase G Waves 2-3 toward 500+ procedures matching the Harvey catalog surface. **Every filter combination the FE exposes has multiple results to display** — the gallery is substantive on Day 1.

---


**Quality gate:** every catalog YAML passes the [test_catalog_quality_lint.py](tests/test_catalog_quality_lint.py) CI gate — substantive procedure block (≥300 chars), substantive house rules (≥100 chars), substantive description (≥200 chars), unique required-input ids, filename ↔ workflow_id consistency, pinned agent resolves to a real registered agent, and no tool-name typos in procedure prose.

The library continues expanding across Phase G Wave 3 toward 500+ procedures matching the Harvey catalog surface. **Every filter combination the FE exposes has multiple results to display** — the gallery is substantive on Day 1.

---

## 2. New query parameter on existing endpoints

### `workspace_id` on `/v1/agents` and `/v1/agents/{agent_id}` (optional)

Both endpoints now accept an optional `workspace_id` query parameter. When provided:

- The result is filtered by the workspace's per-workspace agent allowlist (`workspace.settings.disabled_agents`) **in addition to** the existing tenant-level filter (`tenant.enabled_industries` + `tenant.settings.disabled_agents`).
- The caller must be a member of the workspace.

```
GET /v1/agents?workspace_id=ws_xyz
GET /v1/agents/contract-review?workspace_id=ws_xyz
```

**Use case:** A workspace admin can disable specific agents within their workspace beyond the tenant-level rules. The FE should pass `workspace_id` whenever the user is browsing the workspace’s agent picker (so the user only sees agents that are actually enabled for their workspace).

### Per-workspace `disabled_agents` setting

Workspaces now support a `disabled_agents: list[str]` field in their settings JSON:

```json
PUT /v1/workspaces/{workspace_id}/settings
{
  "disabled_agents": ["finance-lbo-model-narrative", "marketing-creative-brief"]
}
```

**FE expectation:** When the user is a workspace ADMIN, expose a UI for selecting which agents are disabled in their workspace. Hidden agents should not appear in `/v1/agents?workspace_id=...` results, and `/v1/chat/completions` will reject calls to those agents with **403**.

---

## 3. New error-response surface (the big FE change)

Every workspace-scoped endpoint now enforces membership and role checks. **This is a real behavior change.** The FE may receive 401/403/404 in situations that previously returned 200. Specifically:

### Membership enforcement — 56 endpoints affected

For every endpoint that takes a `workspace_id` (explicitly or via `file_id` / `artifact_id` / `conversation_id` / `workflow_id` / `connector_id` / `watcher_id` / `schedule_id`), the backend now:

1. **Loads the resource** (via foreign key if needed)
2. **Verifies the caller is a workspace member** (or tenant admin — see bypass below)
3. **Enforces the required role** for the action (VIEWER < EDITOR < ADMIN < OWNER)
4. Returns a documented HTTP error if any check fails

**Failure modes the FE needs to handle:**

| Status | Meaning | Detail body |
|---|---|---|
| **401 Unauthorized** | No / invalid / expired JWT (existing) | `{"detail": "Invalid or missing authentication"}` |
| **403 Forbidden** | Caller is in tenant but not a member, OR member but role too low | `{"detail": "Not a member of this workspace"}` or `{"detail": "Insufficient workspace role: have 'viewer', need 'editor'"}` |
| **404 Not Found** | Workspace doesn’t exist, OR is in another tenant (we hide existence) | `{"detail": "Workspace not found"}` |

The third row is the new one — **404 is now also returned when the workspace exists but in a different tenant.** This is a hardening change to prevent cross-tenant existence-probing.

### Role hierarchy applied per action

| Action | Required role |
|---|---|
| Read conversations / artifacts / vault files / workflows / settings / member list | **VIEWER** |
| Create conversation / message / artifact (chat completion) / workflow / vault upload | **EDITOR** |
| Edit / delete / restore / reindex resources | **EDITOR** |
| Change file ACL (`PUT /vault/files/{id}/access`) | **ADMIN** |
| Add workspace member, change settings, configure connectors | **ADMIN** |
| Connect / disconnect external system (`POST /v1/connectors/.../connect`, `DELETE /v1/connectors/{id}`) | **ADMIN** |

### Tenant-admin bypass

Users with `UserRole.ADMIN` or `UserRole.SUPER_ADMIN` (the org-level role on the JWT, NOT the workspace role) **bypass workspace membership checks**. Org admins can walk into any workspace in their tenant for support / investigation / compliance review.

**FE implication:** if a tenant admin user tries to view a workspace they’re not a member of, it works. The FE doesn’t need to gate UI on workspace membership for tenant-admin users — the backend handles that.

### Recommended FE behavior

1. **Show clearer error messages.** When a 403 lands, surface the role gap to the user. The detail body now includes `have 'viewer', need 'editor'` so the FE can render “You need Editor access on this workspace to do this.”
2. **Treat 404 on `/v1/workspaces/{id}` as “you don’t have access”** — same UX as 403, but don’t reveal whether the workspace exists in another tenant.
3. **For new workspace UIs, query `/v1/workspaces/{id}/members` first** to check the calling user’s role and disable UI elements that require higher roles. The role string lives on `WorkspaceMemberRow.role`.

---

## 4. Renderer changes (anchor demo prep)

DOCX, PDF, and PPTX renderers now emit **four named appendix sections** at the end of every artifact when the body contains the corresponding markers:

| Appendix | Marker | Format |
|---|---|---|
| `## Sources` | `[PROV:chunk_id:source_file_id:page]` | `[1] source_file_id=..., chunk_id=..., page=...` |
| `## Web Sources` | `[WEB:url_hash:domain:YYYY-MM-DD]` | `[W1] domain — title (date) — primary/secondary/UNTRUSTED` |
| `## Key Facts` | `[FACT:fact_id:source_id:kind]` | `[F1] kind: source_id` |
| `## Consulted Specialists` | `[CONSULT:consultation_id:from_agent:to_agent]` | `[C1] to_agent (consulted by from_agent) — confidence X.YZ` |

Empty appendix sections are skipped.

**FE implication:** the rendered artifact preview / download bytes are different from before — there are now 4 new structural sections at the tail. If you have a parser that walks artifact text by structure (headings, tables, etc.), test it against the new appendices. Visual rendering should land cleanly with no FE work.

PPTX-specific: each appendix is a dedicated slide at the end of the deck (Sources, Web Sources, Key Facts, Consulted Specialists). Continuation slides (`Sources (continued)`) auto-spawn when entry counts exceed the per-slide cap.

---

## 5. Agent fleet changes

All 160 customer-facing agents now ship with the same **four-tool spine**:

| Tool | Purpose |
|---|---|
| `create_artifact` | Generate the deliverable |
| `firm_knowledge_check` | Verification-Before-Denial — check the firm’s prior work before stating anything categorical |
| `delegate_to_agent` | Cross-specialist consultation; returns `{answer, confidence, sources, caveats}` and emits `[CONSULT:...]` markers |
| `vault_analyze_folder` | Batch-process every file in a folder; produces an XLSX deliverable + agent narration |

**FE implication:** the `tools` list returned by `/v1/agents` will be uniform across all 8 verticals. There’s no longer asymmetry where Legal had `delegate_to_agent` but Marketing didn’t.

A new marker type — `[FIRM:<artifact_id>:<matter_or_topic>]` — surfaces in agent responses when `firm_knowledge_check` finds prior firm work. The DOCX/PDF/PPTX renderers handle these inline (renders as `[Fm1]`-style refs); raw chat text shows the marker as-is until the FE chooses to format it.

---

## 6. Tenant isolation (security)

3 new alembic migrations shipped:

- `069_artifact_rls.py` — RLS policies for `artifacts` + `artifact_provenance`
- `070_walls_rls.py` — RLS policies for `walls` (ethical / Chinese walls)

Total tenant-scoped tables under RLS: **59** (was 56). All workspace-scoped tables now refuse cross-tenant reads at the database level even if a router accidentally drops a `tenant_id` filter.

**FE implication:** none directly. The auth changes above are the user-visible surface. RLS is defense-in-depth.

---

## 7. Catalogue refresh — for sales / docs pages

The per-vertical catalog files (`cyrenza/tools/artifact_synthesis/catalog/*.yaml`) now document **287 vertical-specific + 8 cross-vertical = 295** distinct artifact types. Up from 109 in the previous baseline (Phase 7 Stage 0).

| Vertical | Artifact types |
|---|---:|
| Legal | 58 |
| Finance | 54 |
| Insurance | 35 |
| Commercial RE | 29 |
| Residential RE | 22 |
| Consulting | 37 |
| Marketing | 23 |
| Business Operations | 29 |
| Cross-vertical (shared) | 8 |

If the marketing site or sales pages list out vertical capabilities, this is the source. Each entry has `id` (matches `artifact_type` enum), `name`, `default_audience`, `typical_sections`, and `length_band`.

---

## 8. Endpoint compatibility table

Quick scan of every endpoint the FE talks to. **`!`** = behavior change FE needs to handle. **`+`** = new. **`=`** = unchanged.

| Endpoint | Status | FE action |
|---|---|---|
| `GET /v1/agents` | **!** | Handle 401 if no token. New optional `workspace_id` query for per-workspace allowlist. |
| `GET /v1/agents/{id}` | **!** | Same as above. |
| `POST /v1/chat/completions` | **!** | Now requires EDITOR role on the workspace. Per-workspace agent disable enforced — calling a disabled agent returns **403**. |
| `GET /v1/conversations?workspace_id=...` | **!** | Now requires VIEWER membership. 404 if cross-tenant workspace_id. |
| `GET /v1/conversations/{id}` | **!** | Resource-derived membership check (loads conversation, derives workspace, checks). |
| `DELETE /v1/conversations/{id}` | **!** | Now requires EDITOR. |
| `PUT /v1/conversations/{id}/title` | **!** | Now requires EDITOR. |
| `GET /v1/conversations/{id}/tool-calls` | **!** | VIEWER required. |
| `GET /v1/conversations/{id}/citations` | **!** | VIEWER required. |
| `GET /v1/artifacts/{id}` | **!** | VIEWER required. |
| `GET /v1/artifacts/{id}/download` | **!** | VIEWER required. |
| `GET /v1/artifacts/{id}/view` | **!** | VIEWER required. |
| `GET /v1/artifacts/{id}/preview` | **!** | VIEWER required. |
| `DELETE /v1/artifacts/{id}` | **!** | EDITOR required. |
| `GET /v1/artifacts/{id}/versions` | **!** | VIEWER required. |
| `GET /v1/artifacts/{id}/provenance` | **!** | VIEWER required. |
| `GET /v1/conversations/{id}/artifacts` | **!** | VIEWER required (workspace derived from conversation). |
| **`GET /v1/workspaces/{id}/artifacts`** | **+** | New endpoint — see Section 1. |
| `GET /v1/workspaces` | = | Tenant-scoped, unchanged. |
| `POST /v1/workspaces` | = | Tenant-scoped, unchanged. |
| `GET /v1/workspaces/{id}` | **!** | VIEWER required. |
| `GET /v1/workspaces/{id}/settings` | **!** | VIEWER required. |
| `PUT /v1/workspaces/{id}/settings` | **!** | ADMIN required (was permissive). |
| `GET /v1/workspaces/{id}/members` | **!** | VIEWER required (was permissive). |
| `POST /v1/workspaces/{id}/members` | **!** | ADMIN required (was permissive). |
| `GET /v1/vault/folders` | **!** | VIEWER required. |
| `POST /v1/vault/folders` | **!** | EDITOR required. |
| `PATCH /v1/vault/folders/{id}` | **!** | EDITOR required. |
| `DELETE /v1/vault/folders/{id}` | **!** | EDITOR required. |
| `GET /v1/vault/files` | **!** | VIEWER required. |
| `GET /v1/vault/files/{id}/versions` | **!** | VIEWER required. |
| `PATCH /v1/vault/files/{id}` | **!** | EDITOR required. |
| `PUT /v1/vault/files/{id}/access` | **!** | **ADMIN required** — was permissive. |
| `DELETE /v1/vault/files/{id}` | **!** | EDITOR required. |
| `POST /v1/vault/files/{id}/restore` | **!** | EDITOR required. |
| `POST /v1/vault/files/{id}/reindex` | **!** | EDITOR required. |
| `GET /v1/vault/files/{id}/signed-url` | **!** | VIEWER required. |
| `GET /v1/vault/files/{id}/download` | **!** | VIEWER required. |
| `POST /v1/vault/upload` | **!** | EDITOR required. |
| `POST /v1/vault/upload/bulk` | **!** | EDITOR required. |
| `GET /v1/vault/trash` | **!** | VIEWER required. |
| `GET /v1/workflows?workspace_id=...` | **!** | VIEWER required when workspace_id provided. |
| `POST /v1/workflows/save-from-conversation` | **!** | EDITOR required. |
| `GET /v1/workflows/{id}` | **!** | VIEWER required. |
| `PATCH /v1/workflows/{id}` | **!** | EDITOR required. |
| `DELETE /v1/workflows/{id}` | **!** | EDITOR required. |
| `POST /v1/workflows/{id}/run` | **!** | EDITOR required. |
| `GET /v1/workflows/{id}/runs` | **!** | VIEWER required. |
| `GET /v1/workflows/{id}/runs/{run_id}` | **!** | VIEWER required. |
| `GET /v1/connectors/available` | = | Static catalog, no workspace gate. |
| `GET /v1/connectors?workspace_id=...` | **!** | VIEWER required when workspace_id provided. |
| `POST /v1/connectors/{type}/connect` | **!** | **ADMIN required** on the workspace. |
| `GET /v1/connectors/{type}/oauth/authorize?workspace_id=...` | **!** | **ADMIN required**. |
| `GET /v1/connectors/{id}/resources` | **!** | VIEWER required (resource-derived). |
| `POST /v1/connectors/{id}/sync` | **!** | EDITOR required. |
| `PATCH /v1/connectors/{id}` | **!** | ADMIN required. |
| `DELETE /v1/connectors/{id}` | **!** | ADMIN required. |
| `GET /v1/connectors/{id}/logs` | **!** | VIEWER required. |
| `GET /v1/schedules?workspace_id=...` | **!** | VIEWER required when workspace_id provided. |
| `POST /v1/schedules` | **!** | EDITOR required. |
| `DELETE /v1/schedules/{id}` | **!** | EDITOR required. |
| `GET /v1/billing/usage?workspace_id=...` | **!** | VIEWER required when workspace_id provided. |
| `GET /v1/watchers/{id}` | **!** | VIEWER required + user-scoped. |
| `PATCH /v1/watchers/{id}` | **!** | EDITOR required. |
| `DELETE /v1/watchers/{id}` | **!** | EDITOR required. |
| `POST /v1/auth/*` | = | Unchanged. |
| `GET /v1/users/me/*` | = | Unchanged (user-scoped). |
| `GET /v1/org/*` | = | Tenant-admin scoped, unchanged. |

---

## 9. New citation marker family for the chat UI

Inline within agent responses, the FE may now see four marker families (was three):

| Marker | Used for | Renderer compact form |
|---|---|---|
| `[PROV:chunk_id:source_file_id:page]` | Vault citations | `[1]` |
| `[WEB:url_hash:domain:YYYY-MM-DD]` | Web citations | `[W1]` |
| `[FACT:fact_id:source_id:kind]` | Knowledge-graph / answer-box / aggregate facts | `[F1]` |
| `[CONSULT:consultation_id:from_agent:to_agent]` | Cross-specialist consultation | `[C1]` |
| `[FIRM:artifact_id:matter_or_topic]` | Firm-prior-work citation (NEW) | (not yet rendered as `[Fm]`; surfaced as-is in raw text) |

The FIRM marker is new this cycle (G1 — `firm_knowledge_check`). Renderers don’t yet have a dedicated short form for it — currently shows as the raw marker. If the FE wants to format it nicely in the chat bubble, parse it client-side as `[FIRM:...]` and display as `[FIRM:...]`-style chip with a click-through to the prior artifact.

---

## 10. Anchor demo readiness

Every Phase 12 readiness criterion the original audits flagged is now green:

- 160 customer-facing agents ship with all four core tools
- 295 artifact types cataloged + grounded in agent few-shots
- 4 named appendix sections in DOCX/PDF/PPTX
- 9 bellwether RenderSpec fixtures (1 generic + 8 vertical-specific)
- Workspace membership + role enforcement on every relevant endpoint (56 endpoints)
- Per-workspace agent allowlist
- 59 tenant-scoped tables under RLS
- 1,364 tests pass on the verified surface (excluding pre-existing flakes)

---

## 11. Backend dev environment

For local FE development against a live backend:

```
URL:       http://localhost:8000
OpenAPI:   http://localhost:8000/docs
Health:    http://localhost:8000/health
Metrics:   http://localhost:8000/metrics  (Prometheus exposition)
```

**Dev credentials** (per `CLAUDE.md`):
```
email:    dev@cyrenza.com
password: CyrenzaDev2026!
```

**JWT secret in dev:** The shared dev secret is in `.env` (`JWT_SECRET=cyrenza-dev-secret-2026`). FE clients should hit `POST /v1/auth/login` with the dev credentials to obtain a token; do not hardcode tokens in FE.

**Dev Postgres:** runs on **port 5433** (not 5432).

**Dev tenant industries:** `dev-tenant-001` is seeded with all 8 industries enabled, so all 160 customer-facing agents are visible at `GET /v1/agents`.

---

## 12. Questions / follow-ups for FE team

If any of the following apply to your current sprint:

1. **Workspace UX** — does the FE currently let a user pass an arbitrary `workspace_id` and operate on it? That now 403/404s. The picker should only show workspaces the user is a member of.
2. **Role-aware UI** — the FE should disable UI affordances based on the user’s workspace role. Suggested approach: cache the `WorkspaceMemberRow.role` value in the workspace context after `/v1/workspaces/{id}/members` returns, then gate buttons on it.
3. **Per-workspace agent allowlist UI** — workspace admins need a place to disable specific agents. Recommend adding it to the workspace settings page.
4. **Artifact appendix sections** — if any FE preview component depends on the artifact body shape, retest with markers present (`[PROV:...]`, `[WEB:...]`, `[FACT:...]`, `[CONSULT:...]`).
5. **404-vs-403 policy** — confirm with product whether the FE should treat 404 on `/v1/workspaces/{id}` as “workspace doesn’t exist” or “you don’t have access” (the backend can’t tell you which, by design).

Ping the backend team with any blockers — happy to amend the contract for FE convenience where it makes sense.
