# Frontend Updates — Cyrenza Backend v4

## Overview

The backend has shipped a major set of platform additions across **security/compliance, vault, artifacts, and synthesis.** Most of it is backward compatible — existing frontend behavior keeps working — but there are new endpoints, new SSE event types, and new UX opportunities that the frontend should know about.

This document covers everything the frontend team needs to know in priority order.

> **Revision note (April 2026 dormant-flag purge):** earlier revisions
> of this doc described an orchestration engine (multi-phase workflow
> planner, approval gates, `execution_id` / `approval_decision`
> resume protocol, `disable_approval_gates` request flag). The entire
> orchestration subsystem and those request/SSE fields were deleted.
> The pipeline is now a single agentic loop
> (`cyrenza/pipeline/stream.py`): the model streams text and calls
> tools, no phase events, no approval gates. The sections covering
> those features have been removed from this doc. `ExecutionPlanRow`
> and `PhaseLogRow` are preserved in the schema so the workflow
> router can replay past conversations that ran before the
> deletion — but no new rows are written.

---

## What's New This Cycle (April 2026 backend response)

Backend reviewed the April 2026 frontend integration report end-to-end. Findings:

**Two real bugs surfaced by your contract assumptions — all fixed.**

1. **`MessageOut` had no `metadata` field.** The conversation history endpoint was constructing `MessageOut` without including `m.metadata_` at all. Read side fixed: `metadata` is now a first-class field on `MessageOut` and the projection passes `m.metadata_ or {}`.

2. **`POST /v1/vault/templates` shape mismatch.** You ship a flat body with `logo_url`, `header_text`, etc. at the top level. Backend was demanding a nested `template_config: {...}` wrapper. Now accepts both shapes — the flat body wins, the response echoes both — so your existing client code works without changes.

**Plus three follow-up calls the backend just shipped (April 9):**

3. **`GET /v1/conversations/{conv_id}/messages/{msg_id}/tool-results/{tool_use_id}` is live** — fetches the un-truncated tool output for the "Show full" disclosure on the tool-call card. Persistence cap is 256KB per tool call (anything bigger is a hint to use an artifact). Returns 410 Gone for legacy messages persisted before this column existed. See §10 below.

4. **Confidential / restricted vault files are now hidden from non-owners in the listing**, not just blocked at `/download`. The frontend's lock-icon UX still works for files the user CAN see (e.g. their own confidential files). For files belonging to others, the listing simply doesn't include them. Admin and owner roles bypass the filter and see everything. See §11 below.

5. **Server-side admin gate on `POST/DELETE /v1/vault/templates`.** Templates apply tenant-wide to every artifact of a format, so they're privileged writes. Only `admin` and `owner` roles can create or delete now. The list endpoint stays open to everyone. Your client-side gate is now defense-in-depth, not the only barrier. See §12 below.

**Smaller fixes worth knowing:**
- New `GET /v1/artifacts/{id}` endpoint (you assumed it existed; it didn't)
- `VaultFileInfo` now exposes `access_level` and `allowed_users` (defaults to `"workspace"` and `[]` server-side)
- `POST /users/me/request-deletion` "already_pending" branch now returns `purge_date` (was breaking your banner)

**Your other assumptions all check out.** All remaining SSE event field shapes match. CORS allow_headers committed. Soft-delete is real. Per-version vault file downloads are first-class (each version's `file_id` is directly downloadable). Templates are auto-applied per `(tenant, format)` with no `template_id` required on `/chat/completions`.

Detailed answers and section-by-section verification follow.

---

## Priority 1: Critical (Implement Soon)

### 1.1 Tenant Isolation Bug Fix (No Frontend Changes Needed)

The backend fixed a cross-tenant data leak in conversation message/artifact queries. **No frontend action needed** — same API responses, just safer. Mentioning so QA can verify nothing breaks.

### 1.2 Security Headers (No Frontend Changes Needed)

Every response now includes HSTS, X-Content-Type-Options, X-Frame-Options, Referrer-Policy, and Permissions-Policy headers. **No frontend action needed** unless you're embedding Cyrenza in iframes from other domains — `X-Frame-Options: DENY` blocks that. If you need iframe embedding, talk to backend.

### 1.3 CORS Hardening — Stage 0 Audit (SSE-specific)

CORS now restricts methods to `GET, POST, PUT, DELETE, OPTIONS` and uses an explicit header allowlist. The backend already distinguishes two request paths:

| Path | Target | CORS applies? |
|---|---|---|
| Axios calls through `/api/proxy` rewrite | Same-origin (Next.js server proxies) | **No** — server-to-server |
| SSE via `getStreamApiUrl()` | Direct `http://localhost:8000` | **Yes** — browser cross-origin |
| Direct `fetch()` against backend URL | Direct cross-origin | **Yes** |

**The backend is now configured with the full header set SSE needs.** Committed `allow_headers`:

```
Authorization       — JWT / API key
Content-Type        — POST bodies
X-Request-ID        — request correlation
X-Workspace-ID      — workspace scoping on cross-origin requests
X-Tenant-ID         — dev mode tenant override
Accept              — SSE negotiates text/event-stream
Cache-Control       — SSE clients send no-cache
Last-Event-ID       — SSE reconnection (RFC 8895)
```

And `expose_headers` (what the frontend can read off responses):
```
X-Request-ID        — correlation ID for error reporting
Content-Disposition — so frontend can extract download filenames
```

#### Stage 0 Checklist (1–2 hours)

**Step 1 — Delete 3 headers from `interceptors.ts` that shouldn't exist**

Remove these from the axios interceptor chain. They were doing nothing useful and caused CORS preflight issues:

| Header | Why delete |
|---|---|
| `X-Skip-Auth` | Dev hack. In dev, the backend accepts unauthenticated requests via `ENVIRONMENT=development`. Don't send a magic header. |
| `X-Org-ID` | Redundant with `tenant_id` in JWT. Backend reads tenant from JWT claims, not this header. |
| `X-Cy-Workspace` | Duplicate of `X-Workspace-ID`. Pick one — keep `X-Workspace-ID`. |

Zero functional impact — none of these were doing anything the backend couldn't already derive from the JWT.

**Step 2 — Test SSE in local dev**

Send a chat message and verify the content-block events flow:
`message_start` → `content_block_start` → `content_block_delta`
(`text_delta` / `thinking_delta` / `tool_use`) → `content_block_stop`
→ `message_delta` → `message_stop`. This catches the base CORS
preflight issue. Artifacts arrive as their own content block
(`content_block_start{type: "artifact"}`) rather than as a separate
event stream.

**Step 3 — If SSE still breaks after Steps 1–2**

Route SSE through the Next.js proxy too (same-origin, no CORS):

```typescript
// Before: getStreamApiUrl() returns http://localhost:8000
// After: getStreamApiUrl() returns /api/proxy (same-origin)
```

**Important:** verify the Next.js proxy doesn't buffer streaming responses. Default Next.js `rewrites()` handles chunked transfer encoding correctly, but custom middleware proxies may buffer the entire response before flushing, which breaks SSE. Test with a long-running SSE response to confirm events arrive incrementally, not in a single burst at the end.

#### What does NOT need to change

- **Axios calls through `/api/proxy`** — no CORS check, no changes needed
- **`X-Workspace-ID` on axios calls** — still allowed
- **Custom headers other than the 3 listed above** — fine if they're in the allowlist

#### Future cleanup (not blocking)

Two architectural smells worth noting but **not fixing now**:

1. **`X-Workspace-ID` as a header is unusual.** Most APIs put workspace in the URL path (`/v1/workspaces/{id}/conversations/...`) or body. Cyrenza's API mixes both. Standardize eventually, not now.
2. **`X-Tenant-ID` is only needed for dev-mode override.** The backend derives tenant from the JWT in production. The frontend should probably stop sending it in non-dev environments. Low priority.

Park these as future cleanup tickets.

---

## Priority 2: New Endpoints (Significant New Features)

### 2.1 GDPR Compliance Endpoints

**`POST /v1/users/me/request-deletion`**
User requests their account be deleted. Triggers a 30-day retention period.
- Response: `{ status, purge_date, message }`
- After 30 days, scheduler permanently purges all user data

**`POST /v1/users/me/cancel-deletion`**
Cancel a pending deletion request (within retention period).

**`GET /v1/users/me/deletion-status`**
Check status: `{ status: "active" | "deletion_pending", purge_date }`

**`POST /v1/users/me/export-data`**
GDPR Article 20 — exports all user data as a ZIP file containing JSON files for: profile, conversations + messages, vault file metadata, memories, artifacts.
- Returns: `application/zip` with `Content-Disposition: attachment`
- Frontend: trigger download or display "Your export is ready"

**Frontend UX recommendation:** Add a "Privacy & Data" section in user settings with:
- "Download My Data" button → calls export-data
- "Delete My Account" button → calls request-deletion, shows the 30-day countdown
- "Cancel Deletion" button if status is `deletion_pending`

### 2.2 Vault Versioning Endpoints

**`GET /v1/vault/files/{file_id}/versions`**
Returns the version chain for a file:
```json
[
  { "file_id": "...", "filename": "contract.pdf", "version": 3, "is_latest": true, "size_bytes": 102400, "created_at": "...", "content_hash": "abcdef..." },
  { "file_id": "...", "filename": "contract.pdf", "version": 2, "is_latest": false, ... },
  { "file_id": "...", "filename": "contract.pdf", "version": 1, "is_latest": false, ... }
]
```

**Frontend UX:** When a file is hovered or right-clicked, show a "View versions" option. Display version history with timestamps and the option to download any version. The current behavior (re-uploading a file with the same name) now creates a new version automatically — old versions are preserved.

### 2.3 Vault Trash + Restore

**`DELETE /v1/vault/files/{file_id}`** — Now performs **soft delete**. File is moved to trash, NOT permanently deleted. After 30 days the scheduler purges it.

**`GET /v1/vault/trash?workspace_id=X`**
List soft-deleted files in trash:
```json
[
  { "file_id": "...", "filename": "...", "size_bytes": ..., "deleted_at": "...", "deleted_by": "..." }
]
```

**`POST /v1/vault/files/{file_id}/restore`**
Restore a file from trash. Returns: `{ status: "restored", file_id }`

**Frontend UX:** Add a "Trash" view in the vault sidebar. Show files with deleted date and restore button. After 30 days files vanish permanently — show this in a tooltip.

### 2.4 Vault File Access Control

**`PUT /v1/vault/files/{file_id}/access`**
Set access level on a file (owner or admin only):
```json
{
  "access_level": "workspace" | "restricted" | "confidential",
  "allowed_users": ["user-id-1", "user-id-2"]
}
```

- `workspace` (default) — all workspace members can access
- `restricted` — only owner + users in `allowed_users` list
- `confidential` — only the file owner

**Frontend UX:** Add a "Share" or "Access" button on each file. Modal lets the owner select access level and (for `restricted`) add specific users. Show a lock icon on confidential files in the file list.

### 2.5 Artifact Endpoints (New)

**`DELETE /v1/artifacts/{artifact_id}`** — Soft-delete an artifact. 30-day retention.

**`GET /v1/artifacts/{artifact_id}/versions`**
Lists the version chain for an artifact (similar to vault file versions):
```json
[
  { "artifact_id": "...", "title": "...", "format": "docx", "version": 2, "is_latest": true, "preview_url": "...", "created_at": "..." }
]
```

**`GET /v1/conversations/{conversation_id}/artifacts`**
Lists all artifacts in a conversation. Useful for "Artifacts" tab in the conversation view:
```json
[
  { "artifact_id": "...", "title": "...", "format": "...", "size_bytes": ..., "download_url": "...", "preview_url": "..." }
]
```

### 2.6 Artifact Templates (Enterprise Branding)

**`POST /v1/vault/templates`** — Create a tenant artifact template
```json
{
  "name": "Law Firm NDA Template",
  "format": "docx",
  "template_config": {
    "logo_url": "https://...",
    "header_text": "ACME Law Firm LLP",
    "footer_text": "Privileged & Confidential",
    "primary_color": "#1a1a2e",
    "secondary_color": "#666666",
    "font_family": "Times New Roman"
  }
}
```

**`GET /v1/vault/templates?format=docx`** — List templates (optionally filter by format)

**`DELETE /v1/vault/templates/{template_id}`** — Delete a template

**Frontend UX:** Build a "Templates" section in admin settings. When a template exists for a format (DOCX/PDF/XLSX), all artifacts of that format will use it. **No frontend code needed at artifact-creation time** — the backend automatically applies the template.

---

## Priority 3: Critical New Endpoint — Inline Artifact Viewing

This addresses a major gap in the previous design. Previously the frontend only had `/download` which forced browsers to download files. Now there's a proper inline viewer endpoint.

### 3.1 GET /v1/artifacts/{artifact_id}/view

**Returns the full artifact in its ORIGINAL format with `Content-Disposition: inline`** — no conversion happens on the backend. The frontend is responsible for rendering each format using the right client-side approach.

```
GET /v1/artifacts/abc123/view
→ For PDF:  served as application/pdf (browser renders natively)
→ For DOCX: served as .docx (frontend renders via client-side viewer)
→ For XLSX: served as .xlsx (frontend renders via client-side viewer)
→ For markdown/html/txt/csv/json: served with correct MIME type
```

**Why no backend conversion?** DOCX ↔ PDF conversion always loses fidelity somewhere (fonts, tables, images, embedded objects). The artifact the agent produced is the canonical version — the frontend should render it as-is using a proper DOCX/XLSX viewer, not a converted approximation.

### 3.2 Recommended Frontend Implementation

**For PDF artifacts** — embed in an `<iframe>`, browser handles the rest:
```html
<iframe src="/v1/artifacts/abc123/view"
        width="100%" height="800"
        title="Artifact preview">
</iframe>
```
Native browser PDF viewer with zoom, search, scroll, page navigation. Zero dependencies.

**For DOCX artifacts** — use a client-side library like `docx-preview` or `mammoth.js`:
```javascript
import { renderAsync } from "docx-preview";

const res = await fetch(`/v1/artifacts/${artifactId}/view`, {
  headers: { Authorization: `Bearer ${token}` }
});
const blob = await res.blob();
await renderAsync(blob, containerRef.current);
```

Both libraries render DOCX to HTML in the browser with full fidelity — tables, headings, lists, images, and basic formatting. Recommended: **`docx-preview`** (better table support, preserves document styles more accurately).

**For XLSX artifacts** — use `sheetjs` (xlsx library) or `@grapecity/spreadjs`:
```javascript
import * as XLSX from "xlsx";

const res = await fetch(`/v1/artifacts/${artifactId}/view`, {
  headers: { Authorization: `Bearer ${token}` }
});
const buffer = await res.arrayBuffer();
const wb = XLSX.read(buffer);
// Render each sheet as an HTML table
const sheetHtml = XLSX.utils.sheet_to_html(wb.Sheets[wb.SheetNames[0]]);
```

For a spreadsheet-like interactive experience with formulas, cell selection, and formatting, use **SheetJS Pro** or **@grapecity/spreadjs**. For a simple read-only display, the free `xlsx` library is sufficient.

**For CSV artifacts** — parse with Papa Parse and render as a table:
```javascript
import Papa from "papaparse";

const res = await fetch(`/v1/artifacts/${artifactId}/view`, { headers: ... });
const text = await res.text();
const parsed = Papa.parse(text, { header: true });
// Render parsed.data as a table
```

**For markdown** — render with `react-markdown` or `marked.js`:
```javascript
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

const res = await fetch(`/v1/artifacts/${artifactId}/view`, { headers: ... });
const md = await res.text();
return <ReactMarkdown remarkPlugins={[remarkGfm]}>{md}</ReactMarkdown>;
```

**For HTML** — sanitize before rendering:
```javascript
import DOMPurify from "dompurify";
const res = await fetch(`/v1/artifacts/${artifactId}/view`, { headers: ... });
const html = await res.text();
return <div dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(html) }} />;
```

**For JSON/TXT** — pretty-print in a `<pre>` block:
```javascript
const res = await fetch(`/v1/artifacts/${artifactId}/view`, { headers: ... });
const text = await res.text();
return <pre>{text}</pre>;
```

### 3.3 The Three-Tier Artifact Display Pattern

The frontend has three artifact display surfaces. Use them together:

| Surface | Endpoint | Rendering | Use case |
|---|---|---|---|
| **Thumbnail card** | `GET /artifacts/{id}/preview` | PNG image (PDF first-page) or text snippet | Chat stream card, artifact list |
| **DocPanel** (side panel) | `GET /artifacts/{id}/view` | Client-side libraries (`react-pdf`, `docx-preview`, `xlsx`) | Quick review alongside chat |
| **Full View** (modal) | `GET /artifacts/{id}/view` | Same client-side libraries | Deep inspection, large screens |

**Recommended UX flow:**
1. In the chat stream, show a card with the preview thumbnail and "Open" button
2. Clicking "Open" opens the DocPanel side panel with the full document (already rendered via react-pdf/docx-preview/xlsx)
3. An "Expand" / "Full View" button in DocPanel opens a fullscreen modal using the **same** rendering libraries — just in a larger viewport
4. A "Download" button triggers `/download` for file save

### 3.3.1 DocPanel vs Full View — Hybrid Approach (Recommended)

If the frontend already has a DocPanel that renders PDF/DOCX/XLSX natively via `react-pdf`, `docx-preview`, and `xlsx` — **keep it**. That's the correct architecture. The `/view` endpoint is just a better data source than `/download` because it serves with `Content-Disposition: inline` and correct MIME types.

**Do not replace the client-side rendering with an iframe.** An iframe-only approach would lose the features that matter most for legal/finance users:

- **No citation highlighting** — when an agent says "see §8.2 of the contract," the frontend can't click through and highlight that section
- **No sheet tab navigation in XLSX** — a 12-tab financial model becomes an unnavigable render
- **No cell selection** — users can't copy values out of a spreadsheet
- **No in-document search integration** — `react-pdf` and `docx-preview` support search tied to the app; an iframe uses the browser's find
- **No programmatic navigation** — the frontend can't scroll to a cited paragraph from agent output

**Migration from `/download` to `/view`:** Both DocPanel and Full View modal should fetch from the same endpoint:

```typescript
// Use /view for rendering — semantically correct, inline disposition
const res = await fetch(`/v1/artifacts/${artifactId}/view`, {
  headers: { Authorization: `Bearer ${token}` }
});
const blob = await res.blob();
// Then render via appropriate library (react-pdf, docx-preview, xlsx)
```

One-line migration — rename `/download` to `/view` in the DocPanel fetch logic. No other code changes needed.

### 3.4 Existing Preview Endpoint (For List Thumbnails)

**`GET /v1/artifacts/{artifact_id}/preview`** still exists and returns:
```json
{
  "artifact_id": "...",
  "preview_url": "...",  // URL to thumbnail PNG (PDF first page) or text snippet
  "format": "pdf",
  "title": "...",
  "has_preview": true
}
```

Use this for **thumbnails** in artifact lists. Use `/view` for the **full document display**.

---

## Priority 4: New SSE Events (Significant UX Opportunity)

The streaming chat endpoint emits the Anthropic content-block event
model: `message_start`, `content_block_start / delta / stop`,
`message_delta`, `message_stop`, plus `ping`, `error`, and
`safety_warning`. Content blocks can be `thinking`, `text`,
`tool_use`, or `artifact`. See `cyrenza/pipeline/events.py` for the
authoritative shapes.

### 4.0 Reconnect after a dropped SSE connection (Phase A1)

Every streaming chat response now carries an `X-Stream-ID` header
AND every event's `id:` line is a monotonic Redis Stream id
(format `{ms}-{seq}`). If the client's network blips mid-response,
reconnect with:

```http
GET /v1/chat/completions/{stream_id}/resume
Authorization: Bearer <jwt>
Last-Event-ID: <the id the client last saw>
```

Server behaviour:

| State | Response |
|---|---|
| Stream completed | Replay events after `Last-Event-ID`, close. |
| Stream in-flight | Attach live via XREAD BLOCK; deliver new events as they arrive; close on `message_stop`. |
| Stream expired / wrong tenant | `HTTP 404 Stream not found` (deliberately not leaking existence). |
| `Last-Event-ID` absent | Replay from the start. |

Window: 1 hour default (per `settings.sse_stream_ttl_seconds`). A
stream older than that returns 404 regardless of who asks.

**FE integration:**

1. On the original request, capture `X-Stream-ID` from the response
   headers AND stash the latest event `id` as you receive events.
2. On any SSE parse/connection error while the stream is in
   flight, fire `GET /v1/chat/completions/{stream_id}/resume` with
   the saved `Last-Event-ID` header.
3. The resume response is a fresh SSE stream using the same event
   format — keep feeding it into your existing SSE parser.
4. 404 on resume means the window closed — surface a "connection
   lost" banner and let the user re-run the request.

Expose the `request_id` from `X-Request-ID` / the `message_start`
event alongside `stream_id` in bug reports so operators can pivot
into `GET /v1/admin/debug/trace/{stream_id}` (Phase A2).

> The `execution_plan` / `phase_start` / `phase_complete` /
> `approval_requested` / `approval_resumed` events described in
> earlier revisions of this doc were removed when the orchestration
> engine was deleted. Do not handle them — the stream never emits
> them. No resume protocol; no approval gate; no chained workflow
> phases. The model either calls a tool or streams text until
> `message_stop`.

### 4.3 Updated Existing Events

**`tool_result`** now includes `full_size_bytes`:
```json
{
  "tool_use_id": "...",
  "tool_name": "vault_search",
  "output": "... (truncated to 4KB)",
  "is_error": false,
  "execution_time_ms": 340.2,
  "full_size_bytes": 18432
}
```
Frontend can show "Click to expand full output (18KB)" when `full_size_bytes > output.length`.

**`token_budget_warning`** — Emitted when context usage exceeds 85%:
```json
{
  "type": "token_budget_warning",
  "used_tokens": 172000,
  "budget": 200000,
  "usage_pct": 0.86
}
```

UX: Show a subtle warning that the conversation is approaching its context limit. The user can still continue but may want to start a new conversation.

**Important context for users:** Memories persist across conversations. Tell the user "Starting a new conversation gives the agent a fresh working space — your accumulated knowledge is still accessible via memory recall." This is a Cyrenza-specific design point — the warning is about THIS conversation's working memory, not your knowledge.

**`provider_switch`** — Emitted when the LLM provider falls back:
```json
{
  "type": "provider_switch",
  "from_provider": "anthropic",
  "to_provider": "openai",
  "to_model": "gpt-5.4",
  "reason": "Primary provider failed after 3 retries"
}
```

UX: Subtle info-blue badge "Switched to backup model" — informational, not alarming.

---

## Priority 5: New `/metrics` Endpoint

**`GET /metrics`** returns Prometheus metrics. Not for the frontend chat UI directly, but if you're building an admin dashboard, you can scrape:
- `cyrenza_active_streams` — currently active SSE streams
- `cyrenza_pipeline_duration_seconds` — latency by agent
- `cyrenza_tool_calls_total` — tool usage counts
- `cyrenza_provider_fallback_total` — how often fallback occurs
- `cyrenza_circuit_breaker_state` — circuit breaker state per provider

---

## Priority 6: Frontend Architecture Decisions

These are cross-cutting frontend decisions that affect multiple features. Not backend changes, but opinionated recommendations on how new features should be built so they don't fragment the codebase.

### 6.1 Toast / Notification System

**Current state:** There's a custom 3-second bottom-right toast implemented locally in `Settings.tsx` and `WorkspaceSettings.tsx` (local `useState` + fixed `<div>` + `setTimeout`). Meanwhile, `sonner@2.0.0` is installed in `package.json` but never mounted.

**Recommendation: Migrate to sonner for all new features.**

The custom pattern has real limitations that will hit enterprise users within a sprint:

1. **No stacking** — two toasts fired quickly; the second replaces the first
2. **No dismissal** — users wait the full 3 seconds, no X button
3. **No action buttons** — can't do `toast("Deleted", { action: { label: "Undo", onClick: ... } })` which is the right pattern for vault trash / artifact deletion
4. **No promise-based toasts** — async operations (GDPR export, artifact preview generation) need loading → success → error state. Sonner handles this in one call.
5. **No severity variants** — one style for success, error, warning, info
6. **No accessibility** — no ARIA live region for screen readers
7. **Duplicated state** — every component duplicates the `useState` + `setTimeout` logic

**How to migrate without risk** (three steps):

**Step 1 (separate prep commit):** Mount `<Toaster />` at the root layout.

```tsx
// app.tsx or layout.tsx
import { Toaster } from "sonner";

export default function RootLayout({ children }) {
  return (
    <>
      {children}
      <Toaster
        position="bottom-right"
        richColors
        closeButton
        duration={3000}
      />
    </>
  );
}
```

Match the existing position (`bottom-right`) and duration (`3000ms`) so new toasts feel consistent with the old ones. One file change, zero behavior change for existing code, unlocks sonner everywhere.

**Step 2 (any feature commit):** Use sonner in all new code.

```tsx
import { toast } from "sonner";

// Instead of: setShowToast(true); setTimeout(() => setShowToast(false), 3000);
toast.success("File versions updated");
toast.error("Could not load artifact preview");

// Promise-based for async operations
toast.promise(fetch("/v1/users/me/export-data"), {
  loading: "Preparing your data export…",
  success: "Export ready — check your downloads",
  error: "Export failed. Please try again.",
});

// Action buttons for undo
toast("File deleted", {
  action: {
    label: "Undo",
    onClick: () => restoreFile(fileId),
  },
});
```

**Step 3 (normal maintenance):** When `Settings.tsx` or `WorkspaceSettings.tsx` is next touched for any reason — fixing a bug, adding a field — delete the custom toast code and use sonner. No migration sprint, no scheduled ticket. Standard "leave it better than you found it" during normal feature work.

**Optional wrapper** (10 lines, stable API that could theoretically swap libraries later):

```tsx
// lib/notify.ts
import { toast } from "sonner";

export const notify = {
  success: (msg: string) => toast.success(msg),
  error: (msg: string) => toast.error(msg),
  info: (msg: string) => toast.info(msg),
  warning: (msg: string) => toast.warning(msg),
  promise: toast.promise,
};
```

Sonner's API is already clean, so the wrapper is optional. But it gives a single place to add telemetry, error reporting, or swap libraries later.

**Where sonner specifically matters for upcoming features:**

Looking at what's coming in the FRONTEND_UPDATES tasks, several features map directly to sonner's strengths:

| Feature | Sonner pattern | Why the custom pattern can't do this |
|---|---|---|
| **GDPR "Download My Data"** | `toast.promise()` for the ZIP export | Export can take several seconds — needs loading state |
| **Vault trash + restore** | `toast("Deleted", { action: { label: "Undo", onClick } })` | Custom toast has no action buttons |
| **Artifact deletion** | Same undo pattern as vault trash | Same limitation |
| **Vault file access control** | `toast.success("Access level updated to confidential")` | Needs severity variants |
| **Approval gate decisions** | `toast.loading("Resuming workflow...")` before resume SSE starts | Custom pattern can't persistently show loading |
| **`provider_switch` SSE event** | `toast.info("Switched to backup model", { duration: 5000 })` | Needs info variant |
| **`token_budget_warning` SSE event** | `toast.warning("Conversation is using 86% of context")` | Needs warning variant |

**Alternative considered and rejected:** Keeping the custom pattern and extending it to add dismiss buttons, action buttons, variants, stacking, promise handling, and ARIA regions — at which point you've just rebuilt sonner. Use the library that's already in `package.json`.

### 6.2 Artifact Viewer — Already Correct

If DocPanel already uses `react-pdf`, `docx-preview`, and `xlsx` for native client-side rendering, **that's the right architecture** — keep it. See Section 3.3.1 for the hybrid approach with Full View modal. The only change needed is migrating the DocPanel fetch from `/download` to `/view` (one-line change).

---

## Priority 7: April 2026 Backend Decisions (Just Shipped)

These are the four backend changes shipped on April 9 in response to the frontend integration report's open questions. All four are live and tested. Pull when ready.

### 7.1 Tool Result Full Payload — Endpoint LIVE

**`GET /v1/conversations/{conversation_id}/messages/{message_id}/tool-results/{tool_use_id}`**

The "Show full" disclosure on the tool-call card now has a backing endpoint. When `full_size_bytes > output.length` on the SSE `tool_result` event, you can fetch the un-truncated body with:

```typescript
async function fetchFullToolResult(
  conversationId: string,
  messageId: string,
  toolUseId: string,
) {
  const res = await fetch(
    `/v1/conversations/${conversationId}/messages/${messageId}/tool-results/${toolUseId}`,
    { headers: { Authorization: `Bearer ${token}` } },
  );

  if (res.status === 410) {
    // Legacy message persisted before this column existed
    return { unavailable: true, reason: "legacy_message" };
  }

  if (!res.ok) throw new Error(await res.text());
  return res.json();
}
```

**Response shape:**
```json
{
  "tool_use_id": "tool_abc123",
  "tool_name": "vault_search",
  "input": { "query": "..." },
  "output": "<full string up to 256KB>",
  "is_error": false,
  "full_size_bytes": 184320,
  "truncated": false,
  "execution_time_ms": 340.2
}
```

**Important caveats:**
- Persistence is capped at **256KB per tool call** to bound message row size. Anything bigger gets `truncated: true` and the content is the first 256KB. Outputs that big should be served as artifacts, not raw tool output.
- **Legacy messages return 410 Gone.** Messages persisted before April 9, 2026 don't have `result_content` on their `tool_calls` entries. Your UI should gracefully handle this — display "This tool result is from before full-output persistence shipped" or just hide the disclosure for those messages.
- Multi-tenant isolation is enforced: requesting another tenant's `conversation_id` returns 404 (not 403).

**Where this matters in your code:**
You can now remove the TODO from the tool-call card disclosure. The badge with `(formatted bytes)` becomes a clickable "Show full" button that fetches and displays the body.

### 7.2 Confidential Vault Files — Hidden from Non-Owners

**Behavior change.** `GET /v1/vault/files` now filters by access level for non-privileged users (i.e. anyone whose role is not `admin` or `owner`):

| File access level | Visible to non-privileged user? |
|---|---|
| `workspace` (default) | Always |
| `restricted` | Only if owner OR in `allowed_users` |
| `confidential` | Only if owner |

For `admin` and `owner` roles, the filter is bypassed and they see all files regardless of access level.

**Why hide instead of lock-icon:** for legal/finance users, the *existence* of a file is itself sensitive metadata. A draft NDA in a deal team's vault reveals an in-progress deal. Lock icons are friendlier UX but leak existence. This is the safer enterprise default.

**What this means for your UI:**
- Your existing 🔒 / 🛡 icons still render correctly for files the current user CAN see (e.g. their own confidential files, or restricted files where they're in `allowed_users`)
- Files belonging to others with `confidential` or `restricted` access never appear in the listing — no need to render anything
- The "Share / Access" modal still hides for non-admin/owner users client-side, AND the `PUT /v1/vault/files/{id}/access` still 403s server-side if the caller isn't allowed
- Pagination cursors automatically respect the filter — no shape change to the response

**Edge case worth noting:** If a user creates a confidential file then changes role from owner to user, they'll still see their own file in the listing (owner_id matches user_id). This is the correct behavior — they own it.

### 7.3 Templates — Server-Side Admin Enforcement

**Behavior change.** `POST /v1/vault/templates` and `DELETE /v1/vault/templates/{id}` now require role `admin` or `owner`. Any other role gets `403 Forbidden` with body:

```json
{ "detail": "Only tenant admins or the owner can create or delete artifact templates" }
```

`GET /v1/vault/templates` is unchanged — still open to all authenticated users in the tenant so the chat UI can show "branded by template X" hints.

**What this means for your UI:**
- Your client-side admin tab gating is now defense-in-depth, not the only barrier. **Keep it** — it gives users a better UX (no failed POST round-trips) and protects against role-elevation bugs.
- If a user somehow triggers the create/delete endpoints without admin role, surface the 403 message verbatim in the toast (your existing `humanizeStreamError` flow will handle it).

**Why server-side enforcement:** Templates affect every artifact of a format generated by every user in the tenant — that's a tenant-wide write. A regular user creating a template would change branding for the entire org. Server-side check is a hard requirement for this level of impact.

> **Note (April 2026 purge):** this doc previously had a §7.4
> describing a `disable_approval_gates` field on
> `POST /v1/chat/completions` for workflow-mode chats to suppress
> orchestration approval gates. The field was removed along with
> the orchestration subsystem. Do not send it; the chat endpoint
> ignores unknown fields.

---

## Summary by Priority

### Critical (do soon)
| Task | Effort | Why |
|------|--------|-----|
| Migrate DocPanel fetch from `/download` → `/view` | Small | One-line change; correct inline disposition + MIME types. Keep existing `react-pdf`/`docx-preview`/`xlsx` rendering |
| Show preview thumbnails in artifact list cards | Small | `preview_url` is now populated |
| CORS Stage 0 — delete `X-Skip-Auth`, `X-Org-ID`, `X-Cy-Workspace` from axios interceptors + test 3 SSE scenarios | Small | Unblocks SSE cross-origin; backend header allowlist already committed (see 1.3) |
| Mount `<Toaster />` at root layout + migrate to sonner for new features | Small | Prep commit for all upcoming toast use (GDPR export, vault trash, artifact deletion, etc.) |

### High value (next sprint)
| Task | Effort | Why |
|------|--------|-----|
| GDPR settings panel (delete, export, status) | Medium | Required for enterprise customers in EU |
| Vault trash + restore UI | Medium | Users will accidentally delete files |
| Vault file versions UI | Medium | Lawyers/analysts need to track revisions |
| Artifact deletion + version history | Medium | Match the new backend capabilities |

### Medium value (when there's time)
| Task | Effort | Why |
|------|--------|-----|
| Vault file access control UI | Medium | Required for confidential documents |
| Artifact templates admin UI | Medium | Enterprise branding |
| Token budget warning indicator | Small | Better transparency |
| Provider switch info badge | Small | Polish |
| Tool result "show full" disclosure → call `/tool-results/{id}` (see §7.1) | Small | Endpoint is now live; remove the TODO |

### What does NOT need changes
- Existing chat completion request format
- Existing SSE event types (`text_delta`, `content_block_*`, `message_start/stop`, `tool_use`, etc.)
- Existing vault upload endpoint
- Existing artifact download endpoint (still works as attachment download)
- Existing conversation listing endpoints
- Existing auth flow (JWT, refresh tokens, API keys)

---

## Backend Endpoints Reference

Quick reference of all NEW or CHANGED endpoints:

### GDPR
- `POST /v1/users/me/request-deletion`
- `POST /v1/users/me/cancel-deletion`
- `GET /v1/users/me/deletion-status`
- `POST /v1/users/me/export-data` → application/zip

### Vault
- `DELETE /v1/vault/files/{file_id}` → CHANGED: now soft-delete
- `GET /v1/vault/trash?workspace_id=X` → NEW
- `POST /v1/vault/files/{file_id}/restore` → NEW
- `GET /v1/vault/files/{file_id}/versions` → NEW
- `PUT /v1/vault/files/{file_id}/access` → NEW

### Artifacts
- `GET /v1/artifacts/{id}` → NEW (April 9): full ArtifactMetadata for "Get one"
- `GET /v1/artifacts/{id}/view` → NEW: inline viewing in original format
- `GET /v1/artifacts/{id}/preview` → NEW: thumbnail/preview metadata
- `DELETE /v1/artifacts/{id}` → NEW: soft delete
- `GET /v1/artifacts/{id}/versions` → NEW: version chain
- `GET /v1/conversations/{id}/artifacts` → NEW: list conversation artifacts

### Conversations
- `GET /v1/conversations/{conv_id}/messages/{msg_id}/tool-results/{tool_use_id}` → NEW (April 9): full tool output (see §7.1). 256KB cap. Returns 410 for legacy messages.
- `GET /v1/conversations/{id}` → CHANGED (April 9): `MessageOut` now includes `metadata` field

### Templates
- `POST /v1/vault/templates` → NEW. CHANGED (April 9): now accepts flat body shape; admin/owner role required server-side
- `GET /v1/vault/templates?format=X` → NEW
- `DELETE /v1/vault/templates/{id}` → NEW. CHANGED (April 9): admin/owner role required server-side

### Chat
- `POST /v1/chat/completions` — unchanged contract. No orchestration
  fields (`execution_id`, `approval_decision`, `approval_feedback`,
  `disable_approval_gates`); those were removed with the
  orchestration subsystem.

### Observability
- `GET /metrics` → NEW: Prometheus metrics

### New SSE Event Types
- `token_budget_warning` — context usage >85%
- `provider_switch` — LLM fallback occurred
- `safety_warning` — PII / faithfulness warning, e.g. `synthesis_quality_failed`

---

## Open Questions for Backend Team

If anything in this document is unclear or you need additional endpoints, contact the backend team. Current open items:

1. **Workspace-aware artifact templates** — currently templates are tenant-level; should we add workspace-level templates for teams that need per-team branding?

### Resolved (no longer open)
- ~~Artifact viewer strategy (DocPanel vs iframe)~~ → Keep client-side rendering via `react-pdf`/`docx-preview`/`xlsx`. See §3.3.1.
- ~~Toast system~~ → Migrate to sonner (already in `package.json`). See §6.1.
- ~~CORS scope~~ → Stage 0 audit only. Backend `allow_headers` already committed. See §1.3.
- ~~Tool result full-payload fetch endpoint~~ → Shipped April 9. See §7.1.
- ~~Confidential vault file visibility~~ → Hidden from non-owners in listing. See §7.2.
- ~~Approval window / approval gate resume protocol~~ → Subsystem deleted in April 2026 dormant-flag purge.
- ~~Server-side template admin gate~~ → Enforced as of April 9. See §7.3.
- ~~Workflow-mode approval gate suppression / `disable_approval_gates`~~ → Deleted with the orchestration subsystem.
- ~~`message.metadata` round-trip~~ → Read side fixed (`MessageOut` has a `metadata` field, history projection passes it through).

## Backend Notes

**No backend format conversion.** The `/v1/artifacts/{id}/view` endpoint serves artifacts in their ORIGINAL format. DOCX stays DOCX, XLSX stays XLSX. This is intentional — conversion always loses fidelity, and the agent's generated artifact is the canonical version. The frontend renders each format with the appropriate client-side library (docx-preview for DOCX, sheetjs for XLSX, etc.) for full-fidelity display.

**Recommended libraries:**
- PDF → native `<iframe>` (no library needed)
- DOCX → [`docx-preview`](https://www.npmjs.com/package/docx-preview) or [`mammoth.js`](https://www.npmjs.com/package/mammoth)
- XLSX → [`xlsx`](https://www.npmjs.com/package/xlsx) (SheetJS) or [`@grapecity/spreadjs`](https://www.grapecity.com/spreadjs) for interactive spreadsheets
- Markdown → [`react-markdown`](https://www.npmjs.com/package/react-markdown) with remark-gfm
- CSV → [`papaparse`](https://www.papaparse.com/) + custom table renderer
- HTML → [`dompurify`](https://www.npmjs.com/package/dompurify) + `dangerouslySetInnerHTML`
