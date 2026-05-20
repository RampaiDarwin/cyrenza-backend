# Artifact Rendering — FE Fixes

**Status:** backend changes (prompt discipline + deprecation marker) shipped 2026-05-10. FE work expected ~3 hours total.
**Audience:** FE team owning artifact rendering (`apps/workspace/src/components/ui/chat/artifact-download-card.tsx`, `Session.tsx`, `stores/chat/chatStore.ts`).
**Why:** A critical BE→FE→user assessment found six concrete failure modes around how artifacts surface to the user. Backend fixed the agent-discipline side (when to create / not create); the user-visible quality issues live in the FE.

---

## What changed on the backend (you can rely on these)

### A. Agent discipline — fewer over-created artifacts

The `## ARTIFACT CREATION` block in the prompt was permissive. It told the agent WHEN to call create_artifact ("any professional deliverable") but had no NOT-WHEN list. Result: agents created 800-word docs for chat questions like *"what's the difference between LBO and MBO?"*

Now: explicit NOT-WHEN list is in the prompt:
- Conversational Q&A
- Single-sentence/paragraph answers
- Quick clarifications
- Side comparisons embedded in chat answers
- Anything addressable in <300 words of chat
- Speculative offers the user didn't ask for

You should see fewer artifact spawns for casual chat questions starting today.

### B. Phase H.8 alignment — artifact narration removed

The prompt previously told the agent: *"NARRATION BEFORE THE CALL: tell the user 'Let me produce the [memo] now…'"*. This contradicted the Phase H.8 contract ("DO NOT narrate your tool calls in prose") and the same pattern that bled prose narration into other tools.

Now removed. The chip already says "Drafting docx: <title>" — that's the narration. Visible chat text is the deliverable's framing, not "let me produce now."

### C. `artifact_block_start/stop` SSE events — DEPRECATED

These events are redundant with `tool_result` for the same `create_artifact` call. Both carry the same `artifact_id / title / format / size_bytes / download_url / filename`. The FE has TWO render paths today:

1. `onBlockStart` (line 1352, type=artifact) → initialises `streaming.artifacts` map
2. `onBlockStop` (artifact metadata) → no handler does anything with this today
3. `tool_result` (carrying full artifact data + review + format_suggestion) → opens DocPanel + renders ArtifactDownloadCard

The dual path is a state-divergence risk. **The `tool_result` path is the canonical one** — it carries strictly more information (review status, retry_count, format_suggestion, synthesis metadata) and matches how every other tool surfaces.

**Action required from FE:** migrate to `tool_result`-only rendering. Once that ships and is confirmed in production, the BE will delete the `artifact_block_start/stop` emissions. Both events still fire today so the FE doesn't break during migration.

---

## FE Work

### Fix 1 — Streaming-artifact placeholder in chat

**Current:** `Session.tsx:919` returns `null` for streaming artifacts. The DocPanel side panel opens, but the main chat shows nothing for 30-90s during synthesis.

**Required:** when an artifact is mid-generation, render an inline placeholder in chat. Title + format + a "synthesizing…" indicator + an optional ETA. Replaces with the full `ArtifactDownloadCard` when the artifact lands.

```tsx
// In Session.tsx, where streaming artifacts render:
{streaming.artifacts.has(artifactId) && (
  <ArtifactSynthesisPlaceholder
    title={meta.title}
    format={meta.format}
    artifactType={meta.artifact_type}
    // optional: backend exposes synthesis tier in tool_result;
    // could show "Drafting with Opus — typically 60-90s for memos"
  />
)}
```

Component spec:
- Card-shaped, same width as `ArtifactDownloadCard`
- Skeleton state with pulsing animation
- Title (no fallback — required from `tool_executing.input` or `content_block_start.content_block`)
- Format icon (docx/pdf/xlsx/pptx)
- Single line: "Synthesizing — usually takes 30-90 seconds"
- No spinner; the chip already shows the spinner for the tool call

This is the single highest-impact FE change. Today users genuinely don't know if anything is happening during synthesis.

### Fix 2 — Render review banner on `passed`

**Current (`artifact-download-card.tsx:386-431`):**
- `review_status === "failed"` → red banner with issues
- `review_status === "not_reviewed"` → info banner "shipped without reviewer confirmation"
- `review_status === "passed"` → **NOTHING** (silent)

**Problem:** the reviewer is Cyrenza's quality moat. When it works, the user can't tell. Successful reviews are invisible.

**Required:** add a small "Reviewed" badge to the artifact card when `review_status === "passed"`. Subtle, not loud — but VISIBLE.

```tsx
{reviewStatus === 'passed' && (
  <div className="flex items-center gap-1 text-xs text-emerald-600 mt-2">
    <CheckCircle className="h-3 w-3" />
    <span>Reviewed by {reviewedBy} · 0 issues</span>
  </div>
)}
```

`reviewedBy` comes from `tool_result.data.review.reviewed_by`. It's the reviewer's agent_id (e.g. `reviewer_finance_credit`). Display the human-readable form (strip the `reviewer_` prefix, replace underscores with spaces, title-case).

### Fix 3 — Surface `retry_count` on artifact details

**Current:** backend includes `review.retry_count` on the result. FE drops it.

**Why it matters:** an artifact that passed on first attempt is a different signal from one that passed on attempt 4 (synthesis failed three times, escalated tiers, finally landed). Both ship; both look identical to the user today.

**Required:** add `retry_count` to the `ArtifactSynthesis` type in `apps/workspace/src/stores/chat/types.ts`. Surface on the artifact card under "Show details" (where size + format already appear). Format:

- `retry_count = 0`: no display (default state, would be noise)
- `retry_count >= 1`: small "× N retries" badge in the details flyout

Don't make it loud — but don't drop the signal.

### Fix 4 — Signed URL refresh fallback on 403

**Current:** download URL passed straight to the browser. When the URL expires, the browser gets 403 → "access denied" toast (line 269-271). No retry.

**Why it matters:** users archive conversations, come back two weeks later, click download → broken with no recovery.

**Required:** detect 403 on the signed URL fetch, call `GET /v1/artifacts/{id}/signed-url` to mint a fresh one, then retry the download with the new URL.

```tsx
async function downloadArtifact(artifact: ArtifactMeta) {
  try {
    const resp = await fetch(artifact.download_url);
    if (resp.status === 403) {
      // URL expired — mint a fresh one
      const fresh = await api.artifacts.signedUrl(artifact.artifact_id);
      const retry = await fetch(fresh.download_url);
      if (!retry.ok) throw new Error('Refresh failed');
      return retry;
    }
    return resp;
  } catch (err) {
    toast.error('Download failed — please try again');
  }
}
```

Endpoint already exists; the FE just needs to use it as a fallback instead of failing closed.

### Fix 5 — FE-side filename slugify on the fallback path

**Current (`artifact-download-card.tsx:282`):**
```ts
const filename = meta.filename || `${title}.${format}`;
```

**Problem:** if the BE-side filename is missing AND `title` contains special characters (`/`, `\`, `:`, `?`, `*`, `"`, `<`, `>`, `|`), the browser misinterprets the download path.

**Required:** apply a slugify on the fallback path:

```ts
function safeFilename(title: string, format: string): string {
  const slug = title
    .replace(/[/\\:?*"<>|]/g, '-')
    .replace(/\s+/g, '_')
    .slice(0, 200);
  return `${slug}.${format}`;
}

const filename = meta.filename || safeFilename(title, format);
```

Edge case, but real one. Cheap fix.

### Fix 6 — `tool_result`-only render path (deprecation migration)

**Current:** the FE has TWO artifact render code paths:
1. `onBlockStart` (type=artifact) → updates `streaming.artifacts` Map
2. `tool_result` (for create_artifact) → opens DocPanel + renders ArtifactDownloadCard

**Required:** consolidate to `tool_result` only.

Step 1 — in `chatStore.ts:onBlockStart`, drop the `type === 'artifact'` branch. The tool_use branch already handles `create_artifact` (line 1411).

Step 2 — `streaming.artifacts` map should populate from the `create_artifact` tool's `tool_executing` event (carries title + format from input args), then update from `tool_result` (carries the full metadata).

Step 3 — `chatStore.ts:onBlockStop` already does nothing for artifact blocks; verify and confirm it stays that way.

Step 4 — once shipped to production and confirmed working, send a Slack message to the BE team. We'll delete the `artifact_block_start/stop` emissions in `_tool_execution.py:820-855` in the next backend pass.

This is a 2-week coordinated migration. Not a same-day fix.

---

## Order of work (recommended)

| # | Fix | Cost | Impact |
|---|---|---|---|
| 1 | **Streaming-artifact placeholder** in chat | 1 hr | Closes the silent-30s UX gap; biggest visible win |
| 2 | **"Reviewed by" badge on passed status** | 30 min | Makes the quality moat visible |
| 3 | **Signed URL refresh fallback** | 30 min | Fixes archived-conversation downloads |
| 4 | **Filename slugify on fallback path** | 10 min | Edge-case correctness |
| 5 | **retry_count surface on details** | 20 min | Signal differentiation; nice-to-have |
| 6 | **`tool_result`-only render path migration** | 2 hrs (FE) + 30 min (FE→BE comms) | Removes a state-divergence risk; coordinated with BE deletion next cycle |

Total ~4.5 hours (single sprint).

## Backend signals you can rely on (final summary)

| Source | Field | Notes |
| --- | --- | --- |
| `tool_executing` (`create_artifact`) | `display_label` | "Drafting docx: <title>" |
| `tool_result` (`create_artifact`) | `data.artifact_id` | Stable artifact identifier |
| `tool_result` (`create_artifact`) | `data.title`, `data.format`, `data.size_bytes` | Required artifact metadata |
| `tool_result` (`create_artifact`) | `data.download_url`, `data.filename` | Download fields |
| `tool_result` (`create_artifact`) | `data.synthesis.retried`, `data.synthesis.quality_score`, `data.synthesis.word_count`, `data.synthesis.model` | Synthesis metadata |
| `tool_result` (`create_artifact`) | `data.review.status`, `data.review.reviewed_by`, `data.review.issues`, `data.review.retry_count` | Reviewer outcome |
| `tool_result` (`create_artifact`) | `data.format_suggestion` | One-click re-render hint (T12.P7) |
| `content_block_start` (type=artifact) | (DEPRECATED) | Don't read this anymore — migrate to tool_result |
| `content_block_stop` for artifact block | (DEPRECATED) | Same |
| `GET /v1/artifacts/{id}/preview` | bytes | Lazy-loaded preview thumbnail |
| `GET /v1/artifacts/{id}/signed-url` | `{ download_url, expires_at }` | Fresh signed URL on demand |
