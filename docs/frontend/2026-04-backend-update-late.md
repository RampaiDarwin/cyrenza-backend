# Backend Update for the Frontend Team — Late April 2026

**Scope:** everything the backend has shipped since the mid-April update (`2026-04-backend-update.md`, which went out after Vault Tranche 4+5). This doc is the sequel, not a replacement — read it alongside the April one.

**Covers:** Tranche 11 (web search modernization), Tranche 12 (artifact pipeline polish), Remediation Phases 0-7 (reviewer unification + silent-failure lockdown + firm-knowledge durability), PR1 through PR10 (security, supervision, persistence retention, learning pipeline), and PR-F1 / PR-F2 (connector envelope encryption + KEK rotation). Plus PR-S1 / PR-S2 / PR-S3 which are internal stream-module refactors with no FE impact.

---

## Bottom line

- **One new citation format** — `[CONSULT:...]` for agent-to-agent consultations. That brings the total to four (`PROV`, `WEB`, `FACT`, `CONSULT`). Four sibling appendices, one per format, surface in rendered artifacts.
- **Two new appendix sections** users will see — *Key Facts* (from `FACT` markers) and *Consulted Specialists* (from `CONSULT` markers). PPTX gets dedicated slides for both.
- **Trust tiers on web sources** — every web citation now carries a 1-4 tier (`primary_source` / `secondary_source` / `unclassified` / `untrusted`) that HTML exposes as `data-trust-tier` / `data-trust-label` for styling.
- **Orphaned citation markers now render as a visible `[?]` sentinel** (instead of silently vanishing) and flip the artifact's `review_status` to `failed`. Treat `[?]` in rendered output as a user-visible signal that something's wrong.
- **Two new admin endpoints** worth dashboards: `/v1/admin/review-rollup/{tenant_id}` (weekly reviewer pass-rate trends) and `/v1/admin/firm-knowledge/artifact-templates` (template override CRUD + approval queue — extends the template-overrides surface from the April doc).
- **One admin surface cross-referenced** — shadow tests, routing tuner, and KEK rotation are documented in full in [`docs/operations/frontend_admin_endpoints_brief.md`](../operations/frontend_admin_endpoints_brief.md) (13 endpoints, three admin pages). That brief is the source of truth for those pages; don't re-derive from this doc.
- **Webhook signing changed** — outbound deliveries now sign over `timestamp.body`, not just `body`, and add `X-Webhook-Timestamp`. Receivers already in production will need to update verification logic.
- **Format suggestion banner** — `create_artifact` tool results can now include a `format_suggestion` block (`{from, to, reason}`) when the agent's chosen format doesn't fit the content. Wire a one-click re-render CTA.
- **New SSE events** — `agent_routed`, `routing_ambiguous`, `tool_executing`, `tool_progress`, `tool_result`, `conversation_title`, `token_budget_warning`, `provider_switch`. Most have been live for a while but the FE may not be consuming them yet.
- **No breaking API changes.** Everything is additive. The one behaviour change that matters externally is webhook signature verification.

---

## Table of contents

- [1. Tranche 11 — Web search modernization](#t11)
- [2. Tranche 12 — Artifact pipeline polish](#t12)
- [3. Remediation Phases 0-7](#remediation)
- [4. `[CONSULT:...]` — fourth citation format](#consult)
- [5. Security + stability (PR1-PR10)](#prs)
- [6. Connector encryption + KEK rotation (PR-F1 / PR-F2)](#connector-kek)
- [7. Admin endpoints cross-reference](#admin-endpoints)
- [8. SSE event inventory — what the FE should be consuming](#sse)
- [9. New endpoints (consolidated)](#endpoints)
- [10. New admin UI surfaces](#admin-ui)
- [11. Behavioural changes + error codes](#errors)
- [12. Migration checklist for the FE](#migration)

---

<a name="t11"></a>
## 1. Tranche 11 — Web search modernization

Five phases (`T11.P0` through `T11.P5`). The web-search stack was rebuilt end-to-end: real provider backends (no stubs), Redis cache, URL canonicalisation, cross-result dedup, trust tiers, a structured-facts citation type, and a full-page `web_fetch` tool.

### FE-impacting changes

- **`[FACT:fact_id:source_id:kind]` — new citation marker.** Appears inline in artifact body text anywhere the synthesizer is citing a structured fact returned from search (Serper `knowledgeGraph`, `answerBox`, aggregates). Renderers turn it into `[F1]`, `[F2]`, … with a dedicated **Key Facts** appendix section.
  - `kind` ∈ `{knowledge_graph, answer_box, aggregate}` — useful for icon/label differentiation in the drawer.
  - Full list and metadata live on `ArtifactProvenanceRow.provenance_detail` JSONB alongside the other markers. Source: `cyrenza/tools/artifact_synthesis/provenance.py`.

- **Trust tier on every web citation.** `ArtifactProvenanceRow` (when `kind='web'`) and the HTML renderer both expose `trust_tier` ∈ `{1, 2, 3, 4}` with the label `{primary_source, secondary_source, unclassified, untrusted}`.
  - HTML artifact body renders `<sup class="prov-ref" data-trust-tier="1" data-trust-label="primary">[W1]</sup>`. FE can CSS-style by tier (e.g. green badge for tier 1, amber for tier 3, red for tier 4).
  - PPTX renders a trailing `" — primary source"` / `" — UNTRUSTED"` suffix on each Sources-slide row.
  - Tenants can override the trust map via admin config (per-tenant resolver) — not exposed as a first-class UI today, tracked for later.

- **`web_fetch` tool is now a first-class research primitive.** Agents use it to pull full-page content (not just search snippets) when a source looks high-value. The FE doesn't surface the tool directly, but you'll see more `tool_use{name: "web_fetch"}` blocks with full URLs as inputs. Same tool-result SSE shape as `web_search`.

- **Redis-cached search results.** Repeat queries within the TTL (3600s general / 86400s regulatory) skip the provider round-trip. The tool-result block duration drops from ~1-3s to <50ms on cache hit. No FE contract change, just faster.

- **Observability counters.** Seven new Prometheus series (`cyrenza_web_search_*`). No FE impact but worth knowing for ops dashboards.

### What didn't change

- The `web_search` tool-call shape, SSE event, and tool-result body are unchanged (new fields are additive).
- The existing `[WEB:url_hash:domain:YYYY-MM-DD]` marker is unchanged — `[FACT:...]` sits alongside it.

---

<a name="t12"></a>
## 2. Tranche 12 — Artifact pipeline polish

Seven phases (`T12.P1` through `T12.P7`). The artifact generation path got tighter quality gates, better PPTX output, per-tenant template CRUD, a weekly reviewer rollup, a content-driven format advisor, and a visible orphan-marker sentinel.

### FE-impacting changes

- **`[?]` orphan sentinel is now visible in artifact output.** When a citation marker can't be resolved to a source (missing from the provenance map), the renderer emits a literal `[?]` where the superscript would normally go. This is deliberate — it replaces the old silent-drop behaviour. When the FE sees `[?]` in rendered artifact content:
  - `review_status` on that artifact will be `failed`.
  - `review_issues` will contain a `major` issue with `code='prov_marker_orphan_rendered'`.
  - Surface the existing "Review Issues" banner from Tranche 10 — it already handles this case.

- **Artifact revisions-diff endpoint.**
  ```
  GET /v1/artifacts/{artifact_id}/revisions-diff
  ```
  Returns an array of per-revision diff objects showing what changed across retry iterations:
  ```json
  [
    {
      "size_bytes_delta": 1243,
      "quality_score_delta": 0.08,
      "review_status_transition": "failed → passed",
      "review_issue_count_delta": -2,
      "title_changed": false
    }
  ]
  ```
  UX hook: on the artifact detail drawer, add a "view changes" link when `version > 1` that shows what the retry pass fixed.

- **Template library admin endpoints (extends April-doc template overrides).**
  - `POST /v1/admin/firm-knowledge/artifact-templates` — upsert a per-tenant override (created with `enabled=False` by default — requires explicit approval).
  - `GET /v1/admin/firm-knowledge/artifact-templates?enabled=true|false` — list, filtered by approval state.
  - `PATCH /v1/admin/firm-knowledge/artifact-templates/{template_id}/approve` — flip `enabled=False → True`. Invalidates the resolver's 60s cache.
  - `DELETE /v1/admin/firm-knowledge/artifact-templates/{template_id}` — soft-archive.
  - Pair these endpoints with the April doc's "Template overrides" admin tab — add an **Approval queue** sub-tab listing `enabled=False` rows with an "Approve" CTA.

- **Reviewer rollup endpoint.**
  ```
  GET /v1/admin/review-rollup/{tenant_id}?limit=12
  ```
  Returns weekly aggregates per reviewer model (default: last 12 weeks / one quarter):
  ```json
  {
    "tenant_id": "...",
    "rows": [
      {
        "reviewer_model": "claude-opus-4-6",
        "window_start": "2026-04-13T00:00:00Z",
        "window_end": "2026-04-20T00:00:00Z",
        "total_reviews": 142,
        "passed_count": 131,
        "failed_count": 7,
        "not_reviewed_count": 4,
        "blocking_issues": 0,
        "major_issues": 9,
        "minor_issues": 18,
        "failure_class_distribution": {
          "reviewer_contract_error": 3,
          "outage_timeout": 1,
          "major_with_retry_exhausted": 3
        }
      }
    ]
  }
  ```
  Build a tenant-admin dashboard card: line chart of pass rate over the last 12 weeks plus a stacked bar of failure classes. Ops uses this to detect reviewer drift.

- **Format-suggestion banner on `create_artifact`.** The tool's `ToolResult.data` may now carry:
  ```json
  {
    "format_suggestion": {
      "from": "docx",
      "to": "xlsx",
      "reason": "Content has 24 rows of tabular data — spreadsheet is a better fit."
    }
  }
  ```
  When present, render a one-click banner above the artifact card: *"Re-render as xlsx?"* with the `reason` below. The suggestion is content-driven (`>20` rows → xlsx, `>=3` charts → pptx, xlsx-but-narrative → docx). No silent format swap — the user decides.

- **PPTX got three new appendix slides.**
  - **Key Facts slide** — emitted when any `[FACT:...]` markers exist. Format: `[F1] google.com (knowledge_graph) — <fact text>`.
  - **Consulted Specialists slide** — emitted when any `[CONSULT:...]` markers exist. Format: `[C1] to_agent (requested by from_agent): "sub_question excerpt" — 840ms, confidence 0.82, 2 caveats`.
  - **Sources slide** — two-column layout (Vault | Web), emitted when any `PROV` or `WEB` markers exist. Web column shows `domain — title (published_at) — tier-badge`.
  - The FE doesn't need to do anything for these — they ship in the PPTX bytes. Just know the decks are ~3 slides longer than before when research-heavy.

- **Stricter quality gate.** The V2 tightening adds: per-section word floors (each required section clears its own `min_words`), hedge-verb uncited density, per-industry filler-phrase rate. Result: `review_status` is more often `failed` with actionable issues rather than passing weak output. No new FE field; the existing `review_issues` list carries more concrete items.

### Optional-section picker (internal)

The synthesis pipeline now LLM-picks which *optional* template sections to include based on whether the findings digest actually supports them. Purely internal — users see artifacts with fewer empty sections. No API surface.

---

<a name="remediation"></a>
## 3. Remediation Phases 0-7

Eight commits of quality / reliability / observability work. Most is backend-only but three items surface to the FE.

### FE-impacting changes

- **9 industry-specialised reviewer agents.** Every artifact now goes through an industry-matched reviewer instead of a single generic one:
  - `system-reviewer` (generic fallback)
  - `system-reviewer-legal`
  - `system-reviewer-finance`
  - `system-reviewer-commercial-re`
  - `system-reviewer-residential-re`
  - `system-reviewer-insurance`
  - `system-reviewer-consulting`
  - `system-reviewer-marketing`
  - `system-reviewer-business`

  The agent selection is automatic (by the calling agent's `industry` field). The FE only needs to know this if you're exposing `reviewed_by_agent` in the artifact detail popover — it'll be one of these nine IDs.

- **`review_status='not_reviewed'` is a real outcome.** The reviewer fails-open on outage, parse failure, missing YAML, and contradictory verdicts rather than blocking the artifact. `review_status` now has three terminal values:
  - `passed` (happy path)
  - `failed` (blocking / major issues, one retry exhausted) — show the banner
  - `not_reviewed` (fail-open) — show a muted info strip ("This artifact shipped without reviewer confirmation") rather than a warning

  `review_issues` is empty on `not_reviewed`. The specific failure class is **not** exposed per-artifact today — it's recorded on the `cyrenza_artifact_reviewer_failure_class_total` metric (labels: `outage_timeout | outage_network | outage_5xx | outage_other | parse_failed | industry_specialist_missing | yaml_missing | contradiction`) and in the structured log line. Ops watches the rollup dashboard (§2 above) for drift. If the FE needs the class surfaced per-artifact, ask — it's a trivial column add.

- **Firm-knowledge ingestion is now durably queued.** Artifacts that complete synthesis enqueue a `FirmKnowledgeIngestRow` (migration 041); the scheduler drains every 60s with `[10, 60, 300]` second retry backoff and a DLQ at `max_attempts=3`.
  - **Ops dashboard candidate**: a small "Firm knowledge queue" card showing `pending / processing / retrying / failed / completed` counts. Not critical for v1 — the queue is normally empty. Good to have when tenants report "my artifact isn't showing up in search yet."
  - **Inline citation markers are stripped at ingest time** so re-indexed chunks never carry stale references. No FE-visible impact, but worth knowing when debugging RAG hits.

### Silent-failure lockdown (internal)

Pipeline paths that used to swallow errors now record a failure-class label and tick an SLO counter. Nothing FE-visible; mentioned because it's why many counters changed at the same time.

---

<a name="consult"></a>
## 4. `[CONSULT:...]` — fourth citation format

Agent-to-agent consultation is now a first-class concept with its own citation marker. A specialist agent can delegate a sub-question to a sibling (`delegate_to_agent` tool), and the resulting structured answer is attributed in the caller's artifact via a `CONSULT` marker. Runbook: [`docs/operations/agent_consultations.md`](../operations/agent_consultations.md).

### Marker format

```
[CONSULT:consultation_id:from_agent:to_agent]
```

- `consultation_id` — 12 hex chars, SHA-256 prefix over `tenant_id | from_agent | to_agent | sub_question | created_at`. Stable; matches `AgentConsultationRow.id`.
- `from_agent` / `to_agent` — agent ID slugs (e.g. `cre-investment-memo`, `credit-risk`).

### What the FE sees

- **Inline superscript in artifact content.** Renders as `[C1]` in DOCX/PDF/XLSX and as `<sup class="consult-ref" data-marker-id="...">[C1]</sup>` in HTML. Markdown emits `[^c1]` footnotes. PPTX gets a dedicated **Consulted Specialists** slide.
- **"Consulted Specialists" appendix** in every long-form format:
  ```
  [C1] credit-risk (requested by cre-investment-memo):
       "What's the default probability on this sponsor?"
       — 840ms, confidence 0.82, 2 caveats
  ```
- **Drawer metadata** lives on `ArtifactProvenanceRow.provenance_detail.consultation_metadata` JSONB — contains `sub_question`, `answer_summary`, `confidence`, `caveats`, `duration_ms`, `tokens_used`. Surface these in a hover drawer: title = `from_agent → to_agent`, body = `answer_summary`, chips = `caveats`, footer = `duration + confidence`.
- **Transitive sources.** A consultation's underlying `[PROV:...]` / `[WEB:...]` / `[FACT:...]` markers surface in the *caller's* Sources / Web Sources / Key Facts appendices. The CONSULT marker adds agent-attribution without hiding the evidence chain. The linkage lives on `provenance_detail.receiver_sources` — useful if you want to render "C1 drew on: [1], [W2]".

### What the FE does NOT need to do

- No new endpoint for consultation CRUD — they're implementation detail of the artifact.
- No feature flag — consultations are emitted whenever an agent uses `delegate_to_agent`.
- The marker registry (`cyrenza.tools.artifact_synthesis.provenance.MARKER_REGISTRY`) is where new marker types register — there is no hand-rolled dispatch anywhere, so the FE can keep its four-sibling-appendix model stable.

---

<a name="prs"></a>
## 5. Security + stability (PR1-PR10)

Ten PRs, mostly backend hardening. The FE-impacting items:

### PR1 — Critical security

- **Refresh-token rotation hardening.** The `POST /v1/auth/refresh` response shape is **unchanged** (still `{access_token, refresh_token, token_type, expires_in}`). What changed is server-side validation — tenant-ID format check, RLS context, cross-tenant-mismatch rejection. Clients that hit this endpoint the correct way won't notice. Clients that somehow mix tenants in a single refresh flow will now 401 instead of silently succeeding.

- **Agent detail endpoint** (`GET /v1/agents/{agent_id}`) now rejects cross-tenant lookups. If the FE caches an agent ID from tenant A and queries it while the session is tenant B, the response is 404 (not the row). Same behaviour as other `/v1/` endpoints — noted here because the agent detail page was the last hold-out.

- **Slack adapter is SSRF-safe.** `_push_via_webhook` and `_validate_webhook` now validate the webhook URL is not a private / loopback / cloud-metadata IP before any HTTP. If a tenant misconfigures their Slack webhook URL to a private address, the adapter returns a 400-style error with a `url_not_allowed` code instead of making the request. No FE change unless you surface adapter-push errors — in which case display the error message from the `PushResult`.

- **Webhook delivery signing changed.** Receiver-side change, not FE-side — noting because if any FE code currently *receives* Cyrenza webhooks it needs to update verification.
  - Old: `X-Webhook-Signature` = HMAC-SHA256(`body`, secret)
  - New: `X-Webhook-Signature` = HMAC-SHA256(`f"{timestamp}.{body}"`, secret), plus a new `X-Webhook-Timestamp` header carrying the Unix seconds the signature was computed at.
  - Receivers must verify timestamp is within ±300s (replay window) AND the HMAC matches `f"{timestamp}.{body}"`. Use `cyrenza.webhooks.dispatch.verify_webhook_signature` as the reference implementation (`hmac.compare_digest`, timing-safe).
  - `X-Webhook-Event` header (event type) is unchanged.

### PR2 — Data-flow security

- **Vault resolver ACL is now mandatory.** Internal change — existing endpoints still enforce ACL; previously-private helpers (`resolve_folder_to_file_ids`) now require an auth context parameter. No new FE 403 paths.
- **Memory scope cap** — non-admin users who trigger Haiku-classified corrections with `scope='tenant'` get downgraded to `scope='workspace'`. No FE surface; noted for completeness.
- **`spec.narrative` prompt-injection guard** — user-provided narrative is now wrapped in `<user_provided_context>…</user_provided_context>` in the synthesis prompt. No FE change.

### PR3 — Supervision + watcher reliability + notification rate limit

- **Notification rate limit.** Watcher-firing notifications have a per-user / per-channel rate limit. When a burst exceeds the cap, subsequent notifications are dropped server-side (ticked on `cyrenza_notification_rate_limited_total{channel}`) and a structured log line is emitted. No per-firing `rate_limited` flag is exposed in the API today — it's metric/log only. If product decides users should see rate-limit state, we'd add it explicitly.
- Watcher CRUD endpoint shapes are unchanged. The existing `/v1/watchers/{id}/firings` response shape is the same as before.

### PR4 — Pipeline quality + reviewer failure-class split

Same as under Remediation section 3 — expanded `review_failure_class` values. No new fields beyond what's documented there.

### PR5 — Persistence retention

- `ActivityLogRow` older than 90 days gets archived to an append-only partition. Existing `GET /v1/admin/debug/activity-log` queries still work; archived rows are included unless `?archived=false`.

### PR6 / PR7 — Shadow tests + routing tuner

Fully documented in [`docs/operations/frontend_admin_endpoints_brief.md`](../operations/frontend_admin_endpoints_brief.md) (10 endpoints, two admin pages). Read that doc — don't re-derive from here.

### PR8 — Prompt refiner extraction

Internal refactor (extracted `prompt_refiner.py`). No FE impact.

### PR9 — CLAUDE.md consolidation

Documentation only. No FE impact.

### PR10 — Shadow-tester wiring + missing tests

Closes gaps in PR6. No FE contract change.

---

<a name="connector-kek"></a>
## 6. Connector encryption + KEK rotation (PR-F1 / PR-F2)

Connector credentials (OAuth tokens, API keys for QuickBooks / Clio / HubSpot / …) are now encrypted at rest using envelope encryption: each row has a wrapped data encryption key (DEK), and all DEKs are unwrapped via a versioned key encryption key (KEK) held in env config.

Three admin endpoints shipped for this:
- `GET /v1/admin/connectors/kek-status`
- `POST /v1/admin/connectors/backfill-envelope`
- `POST /v1/admin/connectors/rotate-kek`

**Full API shapes + suggested UI**: [`docs/operations/frontend_admin_endpoints_brief.md`](../operations/frontend_admin_endpoints_brief.md) section 3. Operator runbook: [`docs/operations/connector_kek_rotation.md`](../operations/connector_kek_rotation.md).

No user-facing change — existing connector list / configure / sync flows work identically.

---

<a name="admin-endpoints"></a>
## 7. Admin endpoints cross-reference

The following already-shipped admin surfaces still need FE pages. Don't build from scratch — use the briefs:

| Surface | Endpoints | Source of truth |
|---|---|---|
| Shadow tests (A/B prompt overrides) | 6 | [`docs/operations/frontend_admin_endpoints_brief.md`](../operations/frontend_admin_endpoints_brief.md) §1 |
| Routing tuner (threshold proposals) | 4 | same doc §2 |
| KEK rotation (connector encryption) | 3 | same doc §3 |
| Template overrides (artifact templates) | 4 (new, this doc §2) | this doc + April doc §"Admin UI surfaces" |
| Review rollup (reviewer drift dashboard) | 1 (new, this doc §2) | this doc |
| Ingestion DLQ + embedding budget | 3 (April doc) | April doc §"Admin UI surfaces" |
| Feature flags (per-tenant overrides) | 3 (April doc) | April doc §"Phase 4" |

Count: **24 admin endpoints** across 7 surfaces. Most are operator / ops tools — not blockers for user-facing work.

---

<a name="sse"></a>
## 8. SSE event inventory — what the FE should be consuming

The SSE protocol hasn't changed shape, but 10 event types are emitted today that the FE may not be consuming. Full definitions in [`cyrenza/pipeline/events.py`](../../cyrenza/pipeline/events.py).

| Event | When emitted | FE action |
|---|---|---|
| `message_start` | Stream begins. Carries `agent_id`, `model`, `conversation_id`, `request_id` (Phase A2). | Render message shell; capture `request_id` for error toasts. |
| `agent_routed` | After routing completes. Carries `agent_id`, `agent_name`, `industry`, `routing.confidence`, `routing.confidence_tier`, `routing.candidates`, `routing.routing_version`. | Show "Routed to X" chip with confidence badge. Candidates are the top-5 alternatives — useful for a "why this agent?" drawer. |
| `routing_ambiguous` | Routing confidence is below accept threshold AND no workspace default is set. Carries `candidates`, `suggested_prompt`, `timeout_seconds`. | Render disambiguation UI: "Which specialist should handle this?" with candidate list. User pick → re-submit with `agent_id` set. Server accepts top candidate after timeout. |
| `content_block_start` | Any content block begins (text / thinking / tool_use / artifact). | Standard Anthropic content-block rendering. |
| `content_block_delta` | Incremental update (text / thinking / artifact bytes). | Append to the right block by `index`. |
| `content_block_stop` | Block finished. Carries metadata (tool duration, result preview, artifact download URL). | Finalise the block. |
| `tool_executing` | The moment a tool actually starts executing (NOT when the `tool_use` content block first appears — those can be seconds apart while the LLM streams the tool's JSON input). Carries `tool_use_id`, `tool_name`, `input`, `started_at`. | Swap the "preparing tool call" indicator to a live spinner at this event, not at `content_block_start`. |
| `tool_progress` | Intra-tool progress for long-running work (batch_process, vault_analyze_folder, vault_search multi-step rerank). Carries `phase` (stable short string), `percent` (0-100, optional), `message` (optional one-liner). | Replace the spinner with a staged progress UI: phase name + percent bar + message. Valid `phase` values are tool-specific — e.g. batch_process emits `plan / extract / synthesize / cross_intel`. |
| `tool_result` | Tool finished. Carries `output` (first 4000 chars; full size in `full_size_bytes`), `is_error`, `execution_time_ms`. | Show collapsible result card. The truncation is intentional — long tool outputs would blow up the SSE payload. |
| `conversation_title` | Auto-generated title for a new conversation. Carries `conversation_id`, `title`. | Update the sidebar title immediately; don't wait for `message_stop`. |
| `token_budget_warning` | Context usage approaching limit. Carries `used_tokens`, `budget`, `usage_pct`. | Show a soft warning strip ("Conversation getting long — consider starting a new one") at `>80%`. |
| `provider_switch` | LLM provider fell back mid-stream (e.g. Anthropic → OpenAI). Carries `from_provider`, `to_provider`, `to_model`, `reason`. | Optional: small neutral chip ("Switched to backup model: reason"). Doesn't require user action. |
| `message_delta` | Final message frame. Carries `stop_reason`, `usage`, **`citations`** (new — aggregated `[PROV:...]` list when visible text contained markers, one-per-superscript). | Render the source drawer from `citations`. |
| `message_stop` | Always last. | Finalise the turn. |
| `ping` | Keepalive during slow operations. | Ignore. |
| `safety_warning` | PII / faithfulness / synthesis-quality warning. Carries `warning.type`, `warning.message`. | Non-fatal — show a warning strip above the message. |
| `stream_error` | Fatal stream error. Carries **flat** `error_code` / `error_message` only. | Read `error_code` / `error_message`. (Phase A — 2026-05-15 — removed the legacy nested `error.{type, message}` shape.) |

**Removed in Phase A (2026-05-15):** `APPROVAL_REQUESTED` and `APPROVAL_RESUMED` event types were deleted — they had been declared in the enum but had no emission sites and no FE consumer. If a future approval-gate flow ships, it will use the `choice` event with an approval-shaped affordance rather than dedicated events.

**Reconnect contract:** every event carries an `event_id`. On disconnect, the FE can reconnect with `Last-Event-ID: <last_event_id>` and the server replays any buffered events (Phase A1 "SSE stream accumulation" — already shipped).

---

<a name="endpoints"></a>
## 9. New endpoints (consolidated)

Everything shipped since the April doc, alphabetical. Cross-references indicate the brief where the full contract lives.

| Method | Path | Purpose | Auth | Ref |
|---|---|---|---|---|
| GET | `/v1/admin/connectors/kek-status` | KEK rotation status | admin/owner | ops brief §3 |
| POST | `/v1/admin/connectors/backfill-envelope` | Convert legacy rows to envelope | admin/owner | ops brief §3 |
| POST | `/v1/admin/connectors/rotate-kek` | Re-wrap DEKs to new KEK version | admin/owner | ops brief §3 |
| GET | `/v1/admin/firm-knowledge/artifact-templates` | List template overrides | admin/owner | this doc §2 |
| POST | `/v1/admin/firm-knowledge/artifact-templates` | Upsert template override (enabled=False) | admin/owner | this doc §2 |
| PATCH | `/v1/admin/firm-knowledge/artifact-templates/{id}/approve` | Approve template override | admin/owner | this doc §2 |
| DELETE | `/v1/admin/firm-knowledge/artifact-templates/{id}` | Soft-archive template override | admin/owner | this doc §2 |
| GET | `/v1/admin/review-rollup/{tenant_id}` | Weekly reviewer-drift rollup | admin/owner | this doc §2 |
| GET | `/v1/admin/routing/thresholds` | Routing threshold state + overrides | admin/owner | ops brief §2 |
| GET | `/v1/admin/routing/proposals` | List routing-threshold proposals | admin/owner | ops brief §2 |
| POST | `/v1/admin/routing/proposals/{id}/approve` | Approve proposal | admin/owner | ops brief §2 |
| POST | `/v1/admin/routing/proposals/{id}/reject` | Reject proposal | admin/owner | ops brief §2 |
| POST | `/v1/admin/shadow-tests` | Create shadow test | admin/owner | ops brief §1 |
| GET | `/v1/admin/shadow-tests` | List shadow tests | admin/owner | ops brief §1 |
| GET | `/v1/admin/shadow-tests/{id}` | Detail + diff aggregate | admin/owner | ops brief §1 |
| GET | `/v1/admin/shadow-tests/{id}/diffs` | Paginated diff samples | admin/owner | ops brief §1 |
| POST | `/v1/admin/shadow-tests/{id}/promote` | Promote candidate overrides | admin/owner | ops brief §1 |
| POST | `/v1/admin/shadow-tests/{id}/abandon` | Abandon shadow test | admin/owner | ops brief §1 |
| GET | `/v1/artifacts/{id}/revisions-diff` | Per-revision diff objects | auth | this doc §2 |

Plus all pre-existing endpoints behave with tighter guarantees: stricter RLS, cross-tenant 404 not 403, uniform error envelope.

---

<a name="admin-ui"></a>
## 10. New admin UI surfaces

Three new admin screens (beyond the three from the April doc). Each is independent and can ship over multiple releases.

### A. Template override approval queue (extends April-doc "Template overrides")

New sub-tab on `/admin/tenant-settings → Template overrides`:

- Table of `enabled=False` rows (filter: "Pending approval" is the default view).
- Columns: `artifact_type`, `created_by`, `created_at`, `replace_sections` boolean, excerpt of `override_type_guidance`.
- Actions: **Approve** (PATCH `/…/{id}/approve`) and **Archive** (DELETE `/…/{id}`).
- Toggle at top to switch between "Pending" / "Approved" / "Archived".
- Polling: refresh on page mount + after approve/archive.

### B. Reviewer-drift dashboard

New page `/admin/reviewers/drift` (or a card on `/admin/home`):

- Backed by `GET /v1/admin/review-rollup/{tenant_id}?limit=12`.
- **Top chart**: pass rate (`passed_count / total_reviews`) over the 12-week window. One line per distinct `reviewer_model`.
- **Bottom chart**: stacked bar of `failure_class_distribution` across the window. Legend: one colour per class.
- **Alert strip**: when the most recent week's pass rate is >2σ below the 12-week mean, render a red banner: "Reviewer drift detected for claude-opus-4-6 (pass rate 73% vs baseline 94%)."
- Polling: on-mount only; the rollup is recomputed weekly.

### C. Firm-knowledge ingestion queue (optional)

New widget on `/admin/home` or a sub-page of the existing Vault admin:

- Backed by a new/existing admin endpoint (if the FE wants it, we can expose `/v1/admin/firm-knowledge/ingest-queue`).
- Shows counts: `pending / processing / retrying / failed / completed` over last 24h.
- "Failed" count is the DLQ — link to a detail view with per-row `last_error` and a "Retry" button.
- Low priority for v1 — the queue is normally empty. Build if ops complains about opaque "my artifact isn't searchable yet" tickets.

---

<a name="errors"></a>
## 11. Behavioural changes + error codes

No new breaking HTTP status codes. A handful of new scenarios the FE should handle explicitly:

| Scenario | Response shape | Suggested UX |
|---|---|---|
| Artifact has an orphan marker | Rendered output contains `[?]`; `review_status='failed'`, `review_issues[]` contains a major `prov_marker_orphan_rendered`. | Existing Review Issues banner already covers this; no new code path. |
| Format-suggestion present | `create_artifact` tool result's `data.format_suggestion = {from, to, reason}`. | One-click "Re-render as {to}" banner above the artifact card. |
| Reviewer failed open | `review_status='not_reviewed'`, `review_issues=[]`. Failure class is metric/log only (not on the row). | Muted info strip ("Shipped without reviewer confirmation") — *not* the red warning banner. |
| Shadow-test already decided | `POST /…/promote` or `/abandon` on a `promoted`/`abandoned` test returns the row unchanged (idempotent). | Toast: "Already {promoted/abandoned}. No change." |
| KEK rotation dry-run | `POST /…/rotate-kek` with `dry_run=true` returns planned counts only. | Show a clear "Dry run — no changes written" banner; default dry-run to ON in the modal. |
| Cross-tenant agent detail | `GET /v1/agents/{agent_id}` against another tenant's agent returns 404. | Standard 404 handling — do not distinguish "not found" from "other tenant's". |

Webhook-receiver migration — if any FE-managed webhook receivers are in the wild:

| Old | New | Migration |
|---|---|---|
| Signature = HMAC(`body`, secret) | Signature = HMAC(`f"{timestamp}.{body}"`, secret) | Read `X-Webhook-Timestamp` header, prepend to body with a `.` before HMAC-comparison. |
| No timestamp header | `X-Webhook-Timestamp: <unix_seconds>` | Verify within ±300s of `now()`; reject older / future. |
| Direct `==` comparison | Use `hmac.compare_digest` | Required — direct comparison is timing-leaky. |

---

<a name="migration"></a>
## 12. Migration checklist for the FE

Suggested ordering — independent items, can ship in any order.

**Cosmetic / low-risk (do first)**
- [ ] Render the `[?]` orphan sentinel from artifact content (no new UI — the existing Review Issues banner already catches the review state).
- [ ] Wire `format_suggestion` banner on artifact cards.
- [ ] Add `agent_routed` confidence-tier chip above the assistant message.
- [ ] Replace tool spinner with `tool_executing` + `tool_progress` for long-running tools.

**Citation surface (medium)**
- [ ] Add the *Key Facts* appendix renderer (mirrors the existing Sources / Web Sources pattern).
- [ ] Add the *Consulted Specialists* appendix renderer + hover drawer (data on `provenance_detail.consultation_metadata`).
- [ ] Add trust-tier styling on web citations (`data-trust-tier` + `data-trust-label`).
- [ ] Wire the `message_delta.citations` aggregated list into the source drawer.

**Admin (medium — ship when ops / enterprise asks)**
- [ ] Template override approval queue.
- [ ] Reviewer rollup / drift dashboard.
- [ ] Shadow tests page (follow ops brief §1).
- [ ] Routing tuner page (follow ops brief §2).
- [ ] KEK status page (follow ops brief §3).

**Error handling (low-risk but important)**
- [ ] `review_status='not_reviewed'` muted info strip.
- [ ] Webhook receiver signature verification update (if any are shipped).

**Disambiguation (medium — new feature)**
- [ ] `routing_ambiguous` SSE: show candidate picker with timeout countdown; re-submit with explicit `agent_id` on pick.

---

## Questions / coordination

- **Backend contact**: `#backend-platform` (Slack).
- **Primary references**:
  - [`docs/frontend/2026-04-backend-update.md`](2026-04-backend-update.md) — April doc (prior to this).
  - [`docs/operations/frontend_admin_endpoints_brief.md`](../operations/frontend_admin_endpoints_brief.md) — admin endpoints full brief.
  - [`docs/operations/agent_consultations.md`](../operations/agent_consultations.md) — consultation marker runbook.
  - [`docs/operations/reviewer.md`](../operations/reviewer.md) — reviewer ops runbook.
  - [`docs/operations/provenance.md`](../operations/provenance.md) — provenance ops runbook.
  - [`docs/operations/connector_kek_rotation.md`](../operations/connector_kek_rotation.md) — KEK rotation runbook.
  - [`docs/architecture/artifact_failure_classes.md`](../architecture/artifact_failure_classes.md) — failure-class contract.

- **Demo environment**: admin creds unchanged — use the same flow as last month.

Happy to pair on any integration points — ping the backend channel. If a specific system above (consultations, trust tiers, rollup dashboard) would benefit from a live walkthrough, say so and we'll set up a 30-min screen-share.
