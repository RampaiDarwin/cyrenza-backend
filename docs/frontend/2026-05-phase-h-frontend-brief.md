# Phase H — Frontend Brief

**Audience:** Cyrenza Platform frontend (Next.js).
**Date:** 2026-05-10.
**Status:** backend complete.

## TL;DR

Phase H is **how the agents work** — not a new feature section. The matter primitive is backend infrastructure. There is **no top-level "Matters" tab** in the navigation. Everything Phase H ships is felt inside Conversations, the Daily Brief, and the Inbox you already have, plus a small inspector panel attached to each conversation.

If you remember one thing: **the user never thinks "open the Matters page."** They open a conversation. The agent is consistent across days. The brief tells them what changed overnight. The inbox surfaces interrupts. That's the whole product surface.

---

## What changed in the chat experience

### 1. Conversations get richer columns on every assistant message

| Column | Type | What FE does with it |
|---|---|---|
| `parent_message_id` | string \| null | When set, render the message **threaded** (indented) under the parent. |
| `stage_index` | int \| null | Pairs with `parent_message_id`. Render "Stage N of M" where M is the parent's planned stage count. |
| `audience` | string \| null | Show small audience badge under the message (`partner`, `associate`, `client`, etc.). |
| `followup_status` | string \| null | Drives a status badge on the parent message: `pending` → "Stage 2 in flight, ~28 min" / "Waiting on Clio sync"; `delivered` → checkmark; `failed` → red banner with "Re-evaluate" / "Dismiss". |
| `matter_revision_at_write` | int \| null | Drives the "may be stale" badge (see #2). |
| `metadata_.audience_variants` | object | Maps `{audience: variantText}`. Render an audience toggle on the message; switching is FE-only (no API call). |

### 2. "May be stale" badge on prior responses

For any assistant message with `matter_revision_at_write` set, poll on conversation render or every 60s while open:

```
GET /v1/conversations/{conversation_id}/messages/{message_id}/staleness
```

Response:

```json
{
  "is_stale": true,
  "reasons": [
    {"code": "new_blocker_added", "description": "A new blocker was added after this response: client awaiting signature"},
    {"code": "memory_correction_after_write", "description": "You corrected the agent on this matter after this response: Always cite the trial-court docket number first."}
  ],
  "revision_at_write": 7,
  "current_revision": 9,
  "revision_delta": 2
}
```

If `is_stale === true`, render a subtle "may be stale" badge. Tooltip lists the reason descriptions. One click on the badge surfaces a "Re-evaluate" CTA:

```
POST /v1/conversations/{conversation_id}/messages/{message_id}/re-evaluate
```

Returns `{queued_job_id, parent_message_id, matter_id, status: "queued"}`. The follow-on lands in the conversation as a threaded message under the original (via the same `parent_message_id` mechanism). FE doesn't poll for completion — when the next conversation render runs, the new threaded message is there.

Reason codes: `deadline_moved_into_48h | new_blocker_added | new_decision_recorded | open_item_closed | memory_correction_after_write | revision_delta`.

### 3. Threaded follow-ons

When the agent commits to delivering more later (multi-stage plan or "I'll get back to you once X"), the system queues async jobs and lands the follow-ons as threaded messages under the original. From the FE:

- Listen for new messages with `parent_message_id` set.
- Render them indented under the parent.
- Update the parent's `followup_status` badge live as it changes.

You don't see the agent's "I'll deliver in 3 stages" *directive* — that's a tool call, stripped before the message is persisted. You see the parent message (Stage 1) with a `followup_status: "pending"` badge, and Stage 2 + Stage 3 land as children when ready.

### 4. Audience variants — instant toggle

When the user picks more than one audience to render for, the agent emits one message + zero-or-more variants. The persisted message has:

- `content` = the primary rendering (matches `audience`)
- `metadata_.audience_variants` = `{"client": "...", "associate": "..."}`

FE renders an audience selector under the message. Each chip = an audience. Default chip = `audience`. Click another chip → swap visible body to `metadata_.audience_variants[clicked]`. Pure FE state. No API call.

To request additional variants on the next turn, set `requested_audience_variants` on the chat request:

```json
{
  "message": "...",
  "preferred_audience": "partner",
  "requested_audience_variants": ["client", "associate"]
}
```

### 5. Anchoring a conversation to a matter (invisible to the user)

When the FE knows which matter the user is working on (e.g. they clicked into a thread from a search/filter, or the conversation list has a "this conversation continues an engagement" link), set on every chat request:

```json
{
  "message": "...",
  "entity_type": "matter | deal | property | claim | engagement | campaign | project",
  "entity_id": "aurora"
}
```

This pins:
- Routing: every turn goes to the agent who owns this engagement.
- Matter state: the agent reads workplan + recent activity at every turn.
- Drop-in surfaces: any unacked proactive surfaces for this engagement render in the agent's response prose.
- Memory scope: corrections tag to this engagement.

The user doesn't know about `entity_type` / `entity_id`. The FE knows because it tracked which engagement the user is working on (a column / sidebar grouping / search filter / however the FE chooses to surface it — see "Engagement awareness" below).

---

## What changed in the Daily Brief

The brief composer already exists. Two new item kinds land at the top, ranked above the ambient items:

| Kind | When it appears | Render |
|---|---|---|
| `failed_followon_promise` | Agent promised a follow-on that didn't come through (max retries exhausted) | Red icon, "the agent owed you X but didn't deliver." Click → conversation, anchored to the parent message. CTA: re-evaluate or dismiss. |
| `matter_reassignment_suggestion` | An engagement's primary agent has been delegating heavily to one secondary specialist over a window | Yellow icon, "the {engagement} has been routing to {agent}; consider reassigning." Click → conversation inspector with reassign drawer pre-filled. |

Existing kinds continue to work: `watcher_firing`, `matter_async_update`, `pov_supersession`, `connector_sync`, `artifact_edit`. New priority order: failed promises → reassignments → watchers → matter async → pov → connectors → artifact edits.

The brief is **per-user, workspace-scoped**. A user only sees brief items for engagements in workspaces they own (their personal workspace) or are members of (shared workspaces). Two users in the same firm with separate personal workspaces don't see each other's brief items.

---

## What changed in the Inbox

The Inbox (proactive messages) endpoint is already wired. Same endpoint, now correctly workspace-scoped:

```
GET /v1/users/me/proactive-messages?only_unread=true&days=7&limit=50
POST /v1/users/me/proactive-messages/{decision_id}/ack
```

No FE changes needed beyond what's already there. The fix is server-side: the inbox now respects workspace membership so users in the same tenant don't leak proactive surfaces across personal workspaces.

---

## Engagement awareness — a small affordance, not a section

The user benefits from knowing "this conversation is part of an ongoing engagement; here's what else is happening on it." Recommended pattern: a small inspector panel attached to the active conversation, **not a separate Matters page**.

### Suggested shape

A toggleable side panel (right rail) on the conversation page. When open, it shows:

- **This engagement:** name, primary agent, status.
- **Other conversations on this engagement:** small list with last-touched dates. Click → switch conversations.
- **Recent activity:** last 5 vault uploads / artifacts / connector pulls relevant to this engagement.
- **Settings (small button → drawer):**
  - Async work on / off
  - Proactive surfacing on / off
  - Daily message cap
  - Quiet hours (UTC)
  - Reassign primary agent
- **Reassignment suggestion** (when present): same content as the brief item, slightly more prominent in this view.

The inspector reads:

```
GET /v1/matters/{matter_id}                # full view
GET /v1/matters/{matter_id}/workplan       # light poll for live updates
GET /v1/matters/{matter_id}/conversations  # for the "other conversations" list
```

And writes via:

```
PATCH /v1/matters/{matter_id}              # reassign + toggle settings
```

How does the FE know the `matter_id`? Two places:

1. **The conversation row carries it.** When a conversation is matter-anchored, the conversation has a link row (`MatterConversationLinkRow`) the FE can read on conversation load. (Backend exposes this via the conversation detail endpoint's existing payload — confirm shape with backend if it's not currently surfaced; trivial addition if needed.)
2. **The user invokes "anchor this conversation to an engagement"** via a header action — typed entity_type + entity_id, stored on the conversation, used as `entity_type` + `entity_id` on subsequent chat requests.

### Optional: "by engagement" grouping in the conversations sidebar

Same conversations, optional grouping toggle. Reads `GET /v1/matters` to list engagements the user can see + uses each engagement's `recent_conversations` to expand into a tree.

This is **optional** — only build if customers ask for it. Default conversation sidebar (chronological) handles most flows.

---

## What you should NOT build

- A top-level "Matters" tab.
- A dedicated "Matters list" page.
- A standalone "Matter detail" page with workplan as a hero artifact.
- A "Workplan" UI component the user manipulates directly.

The workplan is the agent's notebook. The user feels its effects through grounded answers, brief items, and proactive surfaces — they don't open it as a UI page.

---

## Endpoint reference (read by the new affordances)

| Endpoint | Used by | Purpose |
|---|---|---|
| `GET /v1/matters` | Optional sidebar grouping | List engagements user can see (workspace-scoped) |
| `GET /v1/matters/{id}` | Conversation inspector | Full engagement view with `reassignment_suggestion` |
| `GET /v1/matters/{id}/workplan` | Inspector live-poll | Lighter payload for the live "what's current" view |
| `GET /v1/matters/{id}/conversations` | Inspector "other conversations" list | Cross-conversation visibility within an engagement |
| `PATCH /v1/matters/{id}` | Settings drawer | Reassign agent + change settings (audit-logged) |
| `GET /v1/users/me/proactive-messages` | Existing inbox | Workspace-scoped now (server-side fix; FE unchanged) |
| `POST /v1/users/me/proactive-messages/{id}/ack` | Existing inbox | Idempotent dismiss |
| `GET /v1/conversations/{id}/messages/{msg}/staleness` | "May be stale" badge | Per-message staleness check |
| `POST /v1/conversations/{id}/messages/{msg}/re-evaluate` | "Re-evaluate" CTA | Queues an async re-evaluation; follow-on lands threaded |

Admin endpoints (`/v1/admin/async-work/*`) exist for operations dashboards. Not part of the customer FE.

---

## ChatRequest fields summary

```typescript
interface ChatRequest {
  // ... existing fields ...

  // Phase H — anchor to an engagement (optional). When set, every turn:
  // - routes to the engagement's primary agent
  // - loads matter state into the system prompt
  // - applies workspace + member access controls
  entity_type?: "matter" | "deal" | "property" | "claim" | "engagement" | "campaign" | "project";
  entity_id?: string;

  // Phase H.6 — render the response for this audience (optional).
  preferred_audience?: string;

  // Phase H.7 — also render variants in the same turn (optional).
  // Cap: 4. Primary (preferred_audience) is deduped from the list.
  requested_audience_variants?: string[];
}
```

---

## Marker syntax: not your problem

The agent declares follow-ups, audience variants, and incomplete commitments via **schema-validated tool calls** (Tier-1 fix). The backend strips any legacy marker text from the visible response. FE never sees `[PLAN:...]`, `[INCOMPLETE:...]`, or `[AUDIENCE_VARIANT:...]` in `content`. You see the structured outcomes via:

- `parent_message_id` + `stage_index` for multi-stage
- `followup_status` on the parent for "Waiting on Clio sync"
- `metadata_.audience_variants` for the audience toggle

---

## Open design choices for FE

These are calls you should make based on customer feedback, not decisions baked into the backend:

1. **Inspector panel on by default vs. opt-in?** A pinned right rail vs. a toggle button. Recommend opt-in (a small icon in the conversation header that opens the inspector). Most chats don't need it visible.

2. **Audience toggle UI shape.** Chips under the message vs. a settings menu. Recommend chips for discoverability — the user should notice the variant exists.

3. **Staleness polling cadence.** On conversation render only? Every 60s while open? A websocket push when revision changes? The lightest implementation is "on render + on user focus." Add interval polling later if customer signal asks for it.

4. **Engagement-grouping sidebar toggle.** As described above — optional. Customer signal will tell you whether it's wanted.

---

## Questions for backend?

- Conversation detail endpoint shape (does it currently surface `matter_id` for matter-anchored conversations?) — confirm before building the inspector.
- Reassign-agent UX on PATCH — backend returns 400 for unknown agent / non-tenant agent. Surface as a field-level error.
- Anchoring a conversation post-creation — currently happens via `entity_type` + `entity_id` on chat request; the link is created on first matter-scoped turn. If FE needs an explicit "associate this conversation with this engagement" action, that's a small backend addition.

---

## Test coverage on the backend

233 dedicated tests across the matter system (Phase H + Phase I). Every column, endpoint, and behavior listed above has paired tests. CI gates green: migrations continuous, no dormant flags, protected routers have auth.

If you find a contract that isn't backed by a test, flag it — we'll add the test before merging the FE work.

---

## Phase I additions — five extensions on top of Phase H

Phase I shipped the following five capabilities. They keep the same shape as the Phase H reframe: **infrastructure first; small affordances on existing surfaces, not a separate section.**

### A. Engagement KPIs

**Endpoint:** `GET /v1/matters/{matter_id}/kpis?window_days=30` — returns activity volume (cycles, surfaces, ack metrics), commitment-keeping (follow-on delivery rate), cost (chat + async-work split), collaboration (delegations), and error counts. Pure read, no LLM.

**FE pattern:** the conversation inspector shows a small "engagement metrics" sub-panel listing the headline numbers. Click → opens a fuller view with the 30-day chart. Optional; only show when the inspector is opened on a matter with > 1 conversation.

Response shape:

```json
{
  "tenant_id": "...",
  "matter_id": "...",
  "period_start": "2026-04-10T...",
  "period_end": "2026-05-10T...",
  "cycles_run": 42,
  "surfaces_count": 8,
  "surfaces_acked_count": 6,
  "surfaces_dismissed_under_60s": 1,
  "followons_promised": 5,
  "followons_delivered": 4,
  "followons_failed": 1,
  "cost_chat_usd": 1.23,
  "cost_async_work_usd": 0.34,
  "cost_total_usd": 1.57,
  "delegations_count": 3,
  "errors_count": 0,
  "surface_precision": 0.83,
  "followon_delivery_rate": 0.80
}
```

### B. Customer-facing matter sharing

**Endpoints:**
- `POST /v1/matters/{id}/shares` — create a token; returns the raw token EXACTLY ONCE. Body: `{audience_label, expires_in_days, invited_label?, permissions?}`.
- `GET /v1/matters/{id}/shares` — list active (and optionally revoked) shares.
- `DELETE /v1/matters/{id}/shares/{share_id}` — revoke immediately.
- **Public, unauthenticated:** `GET /shared/matter/{token}` — external viewer endpoint. Token gates access. Returns redacted matter view per the share's permissions.

**FE pattern:** in the conversation inspector, a "share with client / opposing counsel" button opens a drawer:
- Audience picker (`client | opposing_counsel | regulator | partner_firm | other`).
- Expiry picker (default 7 days).
- Permission toggles (workplan summary on by default; decisions / blockers / memories opt-in).
- Generate button → returns the raw token + a `/shared/matter/{token}` URL the user can copy.

The token is shown to the creator exactly once; the database stores only its hash. Revoked or expired shares return 404 from the public endpoint.

### C. Predictive surfacing — learned thresholds

**Endpoint update:** `GET /v1/admin/async-work/drift` now returns a `thresholds` block alongside the snapshot + alerts:

```json
{
  "snapshot": {...},
  "alerts": [...],
  "thresholds": {
    "surface_rate_ceiling": 0.30,
    "auto_dismiss_ceiling": 0.50,
    "max_surfaces_per_matter_ceiling": 10,
    "source": "default | learned | admin_override"
  }
}
```

**FE pattern:** admin dashboard shows the active thresholds and their source. When `source === "learned"`, render the curve (observed_rate vs ceiling). Insufficient signal: `source === "default"` — show as "Defaults applied; insufficient ack volume to learn yet (need ≥ 20 acked surfaces)."

### D. Multi-agent co-owners

**Endpoints:**
- `GET /v1/matters/{id}/owners` — list every owner on the matter (primary + co-owners + observers).
- `POST /v1/matters/{id}/owners` — add a co-owner or observer. Body: `{agent_id, role}`.
- `DELETE /v1/matters/{id}/owners/{agent_id}` — remove a non-primary owner. Primary is changed via `PATCH /v1/matters/{id}` (which keeps `MatterRow.assigned_agent_id` in sync).

**FE pattern:** in the conversation inspector, the "engagement" section now shows all owners with their roles:

> **This engagement is owned by:**
> - `legal_corporate` (primary)
> - `finance_m_and_a` (co-owner)
> - `legal_compliance` (observer)
>
> [Add owner]

Co-owners run their own async cycles. The user can address either co-owner explicitly via `ChatRequest.agent_id` to switch the active agent for one turn.

### E. Cross-matter intelligence

**Endpoint:** `GET /v1/workspaces/{workspace_id}/cross-matter-findings?window_days=180&min_recurrence=3` — returns patterns detected across matters in a workspace (decision recurrence, deadline clustering, blocker recurrence).

**FE pattern:** ambient. The findings get persisted as workspace-scoped memories, so they appear automatically in matter-anchored chats via the existing `memory_context` block in the system prompt. The FE doesn't need to render a "patterns" page.

When a customer wants to see them explicitly, the workspace-level "engagement summary" view (optional, build only if asked) reads this endpoint and lists the findings.

**Cross-workspace findings (`GET /v1/users/me/cross-matter-findings`):** the user-scoped variant walks every workspace the user is in, applies their ethical-wall exclusions, and returns patterns spanning their full visible matter set. Each finding carries:

- `workspace_id` — the workspace label, or `"cross_workspace"` when the cluster spans multiple workspaces
- `evidence.workspaces_involved` — list of contributing workspace IDs
- `evidence.detection` — `"semantic"` (embeddings cluster paraphrases) or `"hash"` (exact-text fallback when embeddings unavailable)

Render single-workspace findings as "this pattern in your {workspace_name}"; render `cross_workspace` findings as "this pattern across {N} of your engagements." Walls are enforced server-side — a walled matter never contributes to a finding shown to the walled user.

Response shape:

```json
{
  "workspace_id": "...",
  "window_days": 180,
  "count": 2,
  "findings": [
    {
      "kind": "decision_recurrence",
      "summary": "This firm has consistently decided \"settle by Q3 if offer ≥ $4M\" across 3 active matters in this workspace.",
      "matter_ids": ["m1", "m2", "m3"],
      "evidence": {"decision_id": "dec:...", "decision_text": "...", "matter_count": 3}
    }
  ]
}
```

Three pattern kinds today: `decision_recurrence`, `deadline_clustering`, `blocker_recurrence`. Each carries `matter_ids` (the matters that exhibit the pattern) + `evidence` (kind-specific structured data).

---

## Updated endpoint table

| Endpoint | Used by | Purpose |
|---|---|---|
| `GET /v1/matters` | Optional sidebar grouping | List engagements user can see |
| `GET /v1/matters/{id}` | Conversation inspector | Full engagement view + reassignment_suggestion |
| `GET /v1/matters/{id}/workplan` | Inspector live-poll | Light payload |
| `GET /v1/matters/{id}/conversations` | Inspector "other conversations" | Cross-conversation visibility |
| `PATCH /v1/matters/{id}` | Settings drawer | Reassign primary agent + change settings |
| **`GET /v1/matters/{id}/kpis`** (Phase I A) | Inspector metrics sub-panel | Engagement KPIs |
| **`GET /v1/matters/{id}/owners`** (Phase I D) | Inspector owners list | List primary + co-owners + observers |
| **`POST /v1/matters/{id}/owners`** (Phase I D) | Add-owner action | Add co-owner / observer |
| **`DELETE /v1/matters/{id}/owners/{agent_id}`** (Phase I D) | Remove-owner action | Remove non-primary owner |
| **`POST /v1/matters/{id}/shares`** (Phase I B) | Share-with-client drawer | Create external share token |
| **`GET /v1/matters/{id}/shares`** (Phase I B) | Share management | List active/revoked shares |
| **`DELETE /v1/matters/{id}/shares/{share_id}`** (Phase I B) | Share management | Revoke share |
| **`GET /shared/matter/{token}`** (Phase I B, **public**) | External viewer | Token-gated redacted view |
| **`GET /v1/workspaces/{id}/cross-matter-findings`** (Phase I E) | Optional workspace summary | Single-workspace cross-matter patterns |
| **`GET /v1/users/me/cross-matter-findings`** (Phase I E ext) | Optional user summary | User-scoped: cross-workspace patterns + wall enforcement + semantic clustering |
| `GET /v1/users/me/proactive-messages` | Existing inbox | Workspace-scoped surfaces |
| `POST /v1/users/me/proactive-messages/{id}/ack` | Existing inbox | Idempotent dismiss |
| `GET /v1/conversations/{id}/messages/{msg}/staleness` | "May be stale" badge | Per-message staleness |
| `POST /v1/conversations/{id}/messages/{msg}/re-evaluate` | "Re-evaluate" CTA | Queue async re-evaluation |
| `GET /v1/admin/async-work/drift` | Admin drift dashboard | Now includes `thresholds` block |
| Other admin async-work endpoints | Operations | (unchanged) |
