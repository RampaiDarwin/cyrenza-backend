# Tool + Plan Mode Rendering — FE Fixes

**Status:** backend shipped 2026-05-10. FE work expected ~3 hours total.
**Audience:** FE team owning chat rendering (`apps/workspace/src/components/ui/chat/*`, `Session.tsx`, `stores/chat/chatStore.ts`).
**Why:** The user reports two failure modes — plan mode renders as plain text, and tool calls show generic labels only after the session ends. Backend now provides the canonical signals to fix both.

---

## What changed on the backend (you can rely on these)

### A. `display_label` rides on `content_block_start` for tool blocks

Before today: `content_block_start.content_block` for a `tool_use` block carried `{ type, id, name }`. The agent-specific bullet (e.g. *"Fanning out across f-123 — portfolio artifacts"*) only arrived later on `tool_executing`. Between block-open and tool-execute, the FE had no label — there was a window of seconds where the tool card existed with a placeholder.

Now: `content_block_start.content_block` for a `tool_use` block also carries `display_label` — the agent's narration template (or the registry default) rendered with empty args. The label is computed from `tool_name + narration_templates` only, so it doesn't need the input JSON to have streamed yet.

**Wire:**
```ts
// On content_block_start:
if (event.content_block.type === 'tool_use') {
  startToolCall({
    tool_id: event.content_block.id,
    tool_name: event.content_block.name,
    display_label: event.content_block.display_label, // NEW — use this
    status: 'pending',
  });
}
```

`tool_executing` and `tool_result` still carry `display_label` and may refine it (the input JSON is fully parsed by then, so e.g. `{folder}` placeholder substitution is more accurate). Use the latest one received.

### B. Tool `display_label` is persisted on `MessageRow.tool_calls[i]`

Already shipped 2026-05-09. Conversation detail (`GET /v1/conversations/{id}`) and the `/tool-calls` flattener both surface `display_label` per persisted tool entry. No need to recompute from `tool_name`.

### C. Plan-mode `plan_phase` is on `message_delta` already

Already shipped Phase G. The wire signal is canonical:
- `message_start.plan_mode: bool` + `message_start.plan_phase: 'off' | 'planning' | 'executing'`
- `message_delta.awaiting_checkpoint_confirmation: true` when the agent halted at a `## CHECKPOINT` marker

---

## FE Work

### Fix 1 — Render `PlanCard` from SSE state, not regex sniffing

**Current (`Session.tsx:830-846`):**
```tsx
{proseContent && (
  hasProposedPlanHeading(proseContent)
    ? <PlanCard markdown={proseContent} ... />
    : <StreamingText content={proseContent} ... />
)}
```

`hasProposedPlanHeading` regex-tests the streamed text for `^##\s+PROPOSED\s+PLAN\b`. Failure modes:

- Model emits `## Proposed Plan` (capitalised differently) → regex fails → plan streams as plain text
- Model emits `## PLAN` (shorter heading) → regex fails → plan streams as plain text
- Model emits `## PROPOSED PLAN:` with a trailing colon → regex passes (technically) but token-by-token the regex might fire on the partial heading mid-stream — unstable
- Network glitch slices the heading across two `text_delta` chunks → regex fails until the next chunk lands

**Required change:** read `streaming.planPhase` from the store (capture from `message_start.plan_phase` and any `message_delta` updates). Render `PlanCard` when `planPhase === 'planning'`, regardless of heading text. Keep the regex sniff as a fallback for legacy stored messages that pre-date the SSE flag.

**Store changes (`stores/chat/chatStore.ts`):**
```ts
// Add to streaming state:
streaming: {
  // ... existing fields
  planMode: boolean;
  planPhase: 'off' | 'planning' | 'executing';
  awaitingCheckpointConfirmation: boolean;
}

// In onMessageStart (line ~1310):
state.streaming.planMode = event.plan_mode ?? false;
state.streaming.planPhase = event.plan_phase ?? 'off';

// In onMessageDelta (line ~1599):
if (event.awaiting_checkpoint_confirmation !== undefined) {
  state.streaming.awaitingCheckpointConfirmation =
    event.awaiting_checkpoint_confirmation;
}
```

**Persist on the Message object** so PlanCard renders correctly on history reload:
```ts
// In finalizeStream (line ~1633):
message.metadata.plan_phase = state.streaming.planPhase;
message.metadata.awaiting_checkpoint_confirmation =
  state.streaming.awaitingCheckpointConfirmation;
```

**Render logic (`Session.tsx`):**
```tsx
const planPhase = isLive
  ? streaming.planPhase
  : message.metadata?.plan_phase;
const shouldShowPlanCard =
  planPhase === 'planning' ||
  // Fallback for legacy persisted messages:
  (planPhase == null && hasProposedPlanHeading(proseContent));

{proseContent && (
  shouldShowPlanCard
    ? <PlanCard markdown={proseContent} isStreaming={isLive} ... />
    : <StreamingText content={proseContent} ... />
)}
```

### Fix 2 — Use `display_label` from `content_block_start` for tool blocks

**Current `onBlockStart` handler (`chatStore.ts:1352`):** when `event.content_block.type === 'tool_use'`, it creates a tool-call state entry. Today it pulls `tool_name` and waits for `tool_executing` to add the label.

**Required change:** read `display_label` from the same event:

```ts
if (event.content_block.type === 'tool_use') {
  state.toolCalls.set(event.content_block.id, {
    tool_id: event.content_block.id,
    tool_name: event.content_block.name,
    display_label:
      event.content_block.display_label ||  // NEW — preferred
      humanizeToolName(event.content_block.name),  // last-ditch fallback
    status: 'pending',
    // ...
  });
}
```

`tool_executing` and `tool_result` still arrive later; both carry `display_label` and may refine it once the input JSON is fully parsed (e.g. `{topic}` placeholder substitution). The handler should overwrite `display_label` on each event, not merge:

```ts
// onToolExecuting (line ~1809):
const tool = state.toolCalls.get(event.tool_use_id);
if (tool) {
  tool.display_label = event.display_label;  // overwrite
  tool.status = 'running';
}
```

### Fix 3 — End-to-end tool-card rendering test (FE harness)

The user's actual bug — *"USED 7 SOURCES … Tool Tool Tool …"* — was caused by a fault somewhere in BE → SSE → FE → DOM. Each layer has unit tests; nothing tested the entire path.

**Add a test that:**
1. Mocks an SSE stream with one `content_block_start` (tool_use, display_label="Searching the vault for 'X'") + one `tool_result` (display_label="Searching the vault for 'X'")
2. Mounts `<Session>` with the mocked stream
3. Asserts that the rendered DOM contains a `ToolCallCard` whose visible text is exactly `Searching the vault for "X"`
4. Asserts the card appears DURING streaming (before `message_stop`), not only after

This test would have caught the entire bug class instantly. Recommend it lands as part of this fix package so the regression-pin exists for future SSE-shape changes.

---

## Backend signals you now have (for reference)

| SSE event | Field | When | What it carries |
| --- | --- | --- | --- |
| `message_start` | `plan_mode: bool` | Once at turn start | True when the turn is in plan-mode arc |
| `message_start` | `plan_phase: 'planning' \| 'executing' \| 'off'` | Once at turn start | Current phase |
| `content_block_start` | `content_block.display_label: string` | When tool block opens | Agent-specific bullet (chip text). Available IMMEDIATELY — does not wait for input JSON. |
| `tool_executing` | `display_label: string` | When tool actually starts running | Refined label with input JSON substituted |
| `tool_result` | `display_label: string` | When tool completes | Same label, kept stable across running→completed states |
| `message_delta` | `awaiting_checkpoint_confirmation: bool` | At end of turn | True when agent halted at `## CHECKPOINT` mid-execution |

All five are wire-stable. None require regex sniffing. The FE should consume these directly.

---

## Order of work

1. (1 hr) **Fix 1** — `streaming.planPhase` capture + render flow.
2. (30 min) **Fix 2** — `display_label` from `content_block_start`.
3. (1 hr) **Fix 3** — end-to-end tool-card-rendering test.

Total ~2.5 hours. After this lands, the canonical SSE signals are the source of truth and the regex/text-sniff paths are fallbacks for legacy data only.
