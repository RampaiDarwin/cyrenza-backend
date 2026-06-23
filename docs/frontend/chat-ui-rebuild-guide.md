# Chat UI Rebuild Guide

This guide walks the FE team through a **complete rebuild of the chat-message rendering layer**. It is not a patch list. The current rendering — INPUT/OUTPUT JSON dumps, per-tool cards with timing badges, technical tool names, raw `[^W1]` markup, fragmented prose — is structurally wrong. The fix is to throw it out and build a new layout from the mental model down.

If you read one section, read **The mental model** below. The implementation falls out of it.

---

## 1. The mental model

A Cyrenza chat message is a **memo** in delivery. Specifically: a senior associate is producing a deliverable for the user. Along the way, the associate consults sources. When they finish, they hand over the memo with a short cover note flagging things to know.

The FE renders three layers, in this order:

| Layer | What it is | Visual treatment |
|---|---|---|
| **Working log** | The "Working..." section showing what the associate is doing — thinking + tool calls. Streams live during the turn. | Compact, contained, italic/dim styling. Collapses to a one-liner once the response arrives. |
| **The response** | The actual prose answer (and any artifact card). The substance. | Prominent. Normal text styling. Citation footnotes inline as clickable superscripts. |
| **Cover note** | The `Flags:` line at the end. | A small italic line below the response. |

That's it. There is no debugger UI, no JSON, no INPUT/OUTPUT headers, no per-tool cards. A senior memo doesn't have those because a senior associate's email doesn't have those.

**The reference UX:** Harvey's working log. Claude.ai's response prose. Bloomberg's citation panel. Combine.

---

## 2. The component tree

Build these top-down:

```
<ChatThread>
  <Message role="user">{text}</Message>
  
  <Message role="assistant">
    <MessageHeader agentName plan_phase modelLabel />     ← from message_start
    
    <WorkingLog>                                          ← collapsible container
      <ThinkingBlock />                                   ← optional, italic/dim
      <ToolBullet />                                      ← × N, one line each
      ...
    </WorkingLog>
    
    <ResponseProse>                                       ← the substance
      {textDeltas with footnote refs}
    </ResponseProse>
    
    <ArtifactCard />                                      ← optional, when artifact emitted
    
    <FlagsLine />                                         ← optional, italic
  </Message>
  
  <CitationPanel />                                       ← right-side slide-in, controlled by footnote clicks
  
  <Message role="user">{text}</Message>
  ...
</ChatThread>
```

That's the entire shape. Five components inside an assistant message. Nothing else.

---

## 3. Component: `<MessageHeader />`

Minimal. Renders from `message_start`:

```tsx
<MessageHeader>
  <AgentName>{message.agent_name}</AgentName>             ← "Cy Finance Credit Memo Agent"
  {plan_mode && <PlanModeBadge phase={plan_phase} />}     ← "Planning" or "Executing"
  <ModelLabel>{message.model}</ModelLabel>                ← small, muted
</MessageHeader>
```

That's the whole header. No timestamp prominently (put it on hover if anywhere), no tool count, no token usage badge, no anything else.

**Visual:** name in normal weight, plan-mode badge as a small pill if active, model label as a small muted text. Single line.

---

## 4. Component: `<WorkingLog />` — the centerpiece

This is what you're rebuilding most aggressively. Right now it's a vertical wall of JSON-dump cards. It needs to become a tight working scan.

### Shape

```tsx
<WorkingLog open={isStreaming}>
  <WorkingHeader>
    {isStreaming ? "Working..." : `Used ${toolBullets.length} sources`}
    <CollapseToggle />
  </WorkingHeader>
  
  <WorkingBody>
    {thinkingBlock && <ThinkingBlock text={thinkingBlock.text} streaming={thinkingActive} />}
    
    {toolBullets.map(t => (
      <ToolBullet
        key={t.tool_use_id}
        label={t.display_label}
        running={!t.complete && !t.error}
        failed={t.error}
        progress={t.latestProgress}        ← optional: phase + message
      />
    ))}
  </WorkingBody>
</WorkingLog>
```

### Behaviour

- **While streaming:** `Working...` header + spinner. Auto-expanded.
- **After streaming completes:** collapse to a one-liner (`Used 6 sources`). Click chevron to re-expand.
- **No JSON anywhere.** Don't accept it; don't render it.

### Visual

A subtle container — left border or background tint — clearly separating the working log from the response prose below. Smaller font (~13px vs 15px for prose). Slightly muted color.

---

## 5. Component: `<ToolBullet />` — one line per tool

This is the single most important component. Right now it's a multi-block element with INPUT/OUTPUT headers and JSON dumps. It needs to become **one line**.

### Shape

```tsx
<ToolBullet>
  <Indicator state={state} />        ← spinner | check | x | nothing (subtle)
  <Label>{label}</Label>             ← display_label string, single line
  {progress && <Progress hint={progress.message} />}  ← optional, tiny grey suffix
</ToolBullet>
```

### State machine

| State | Source | Render |
|---|---|---|
| `running` | `tool_executing` arrived, no `tool_result` yet | Inline spinner + label |
| `progress` | `tool_progress` event(s) | Spinner + label + tiny grey suffix from `phase` / `message` |
| `complete` | `tool_result` arrived, `is_error=false` | Subtle dot or check, label, no decoration |
| `failed` | `tool_result` arrived, `is_error=true` | Greyed label, `(failed)` suffix in muted text |

Correlate by `tool_use_id` — same id appears on `tool_executing`, every `tool_progress`, and the `tool_result`. Build a state map keyed by `tool_use_id`.

### Visual

- One line, single horizontal bullet
- Font: same as working log body (~13px)
- Color: muted slate / grey
- Spacing: tight, ~24-28px row height
- No card chrome, no border, no INPUT/OUTPUT, no timing

### Examples — these are real `display_label` strings

```
  Searching the web for "Aurora fleet renewal"
  Searching vault for "RWI policy"
  Reading folder Aurora Specialty Insurance Portfolio (P&C)
  Reading file 02_5_Year_Claims_Register.xlsx
  Checking firm history for "Aurora Holdings IP"
  Drafting docx: CMA — Sea Point
  Consulting cy_finance_credit_memo
  Querying Capital IQ for "Mercury Capital"
```

Render each as a single line. Done.

---

## 6. Component: `<ThinkingBlock />`

When the agent is thinking, the `content_block_start type=thinking` arrives, then `content_block_delta type=thinking_delta` chunks, then `content_block_stop`.

### Shape

```tsx
<ThinkingBlock>
  <ThinkingText streaming={streaming}>{accumulatedText}</ThinkingText>
</ThinkingBlock>
```

### Visual

- Italic
- Muted color (50–70% opacity)
- Indent matches tool bullets (so it visually sits inside the working log)
- While streaming: animated cursor at the end (the typing dot)
- On `content_block_stop`: pause briefly, then auto-collapse with `+N more` toggle
- Click the toggle to re-expand

### Honoring `show_thinking`

If `ChatRequest.show_thinking` is `false`, the backend suppresses thinking events entirely — they won't arrive on the SSE stream. The FE should still render a presence indicator during the silent gap before the first text delta arrives:

```
"[Agent name] is thinking..."   ← animated dots, italic, muted
```

This is the indicator the backend is waiting on before flipping the `show_thinking` default to `false`. Once it lands, the default flips and the working log gets even cleaner — most agents will just show the tool bullets without the thinking text.

---

## 7. Component: `<ResponseProse />`

The agent's actual answer. Markdown, with citation footnote refs as clickable superscripts.

### Shape

```tsx
<ResponseProse>
  {/* render markdown with custom footnote-ref handler */}
  <Markdown
    content={accumulatedText}
    components={{
      footnoteRef: ({ markerId }) => (
        <FootnoteRef
          markerId={markerId}                    ← "[^W1]", "[^1]", etc.
          tooltip={citationByMarkerId[markerId]} ← from message_delta.citations
          onClick={() => openCitationPanel(markerId)}
        />
      ),
    }}
  />
</ResponseProse>
```

### Markdown footnote-ref detection

Use a markdown parser that handles GitHub-Flavored-Markdown footnote syntax (`[^N]`). Pattern to match:

```
\[\^([A-Za-zΦ]{0,8}\d+)\]
```

Match groups by prefix:
- `[^N]` → vault chunk (PROV)
- `[^WN]` → web page
- `[^FN]` → structured fact
- `[^ΦN]` → firm prior artifact
- `[^CN]` → agent consultation
- `[^CapIQN]` / `[^WlwN]` / `[^CoStarN]` → domain-native

Render each as a clickable superscript with hover tooltip. Click opens `<CitationPanel />`.

### Visual

- Normal body text styling
- Citation refs as small superscripts: `0.85em`, slightly raised, subtle underline on hover
- Font color matches body; refs in slightly distinct color (muted blue) so they're discoverable

### What the prose now looks like

The agent writes paragraph-driven prose. There are NO stock chatbot headings (`## Where we left this`, `## What we've done on this`). Continuity is conveyed naturally ("Picking up from where we left this — last week you decided X..."). Firm precedent is woven in ("On three prior SaaS deals we have held the indemnity cap at 1× purchase price [^Φ1]..."). Confidence is in the words ("Three of five comparables support this; the remaining two are silent."), NOT in coloured dots or `[CONFIDENCE:...]` tags (the backend strips those if the model leaks them).

Don't add visual treatment based on detecting headings. Just render markdown. The agent uses headings sparingly and only when warranted.

---

## 8. Component: `<ArtifactCard />`

When the agent produces an artifact, the SSE stream emits:

```
content_block_start type=artifact, index, artifact_id, title, format
content_block_stop  type=artifact, metadata: {artifact_id, title, format, size_bytes, download_url, filename}
```

Render a single download card, full-width inside the message:

```tsx
<ArtifactCard>
  <ArtifactIcon format={metadata.format} />              ← icon per format (docx, xlsx, pdf, pptx, md, html)
  <ArtifactInfo>
    <ArtifactTitle>{metadata.title}</ArtifactTitle>
    <ArtifactMeta>{metadata.format.toUpperCase()} · {formatSize(metadata.size_bytes)}</ArtifactMeta>
  </ArtifactInfo>
  <DownloadButton href={metadata.download_url}>Download</DownloadButton>
  <PreviewButton onClick={() => openArtifactPreview(metadata.artifact_id)}>Preview</PreviewButton>
</ArtifactCard>
```

Visual: card chrome here is fine — it's a discrete deliverable, not a tool call. Match the platform's general card styling.

---

## 9. Component: `<FlagsLine />`

The agent ends substantive deliverables with a `Flags:` line. Pin it below the artifact card (or below the prose if no artifact):

```tsx
<FlagsLine>
  <FlagsLabel>Flags</FlagsLabel>
  <FlagsBody>{flagsText}</FlagsBody>
</FlagsLine>
```

### Detection

Look for a line starting with `Flags:` or `Flags: none.` at the END of the assistant's prose. Strip it from `<ResponseProse>` and render it separately.

### Visual

Small, italic, slightly muted. One paragraph. If `Flags: none.`, render exactly that (a stable presence is itself a trust signal).

---

## 10. Component: `<CitationPanel />` — the side panel

Top-level component, NOT inside the message. Slides in from the right when a footnote is clicked. Replaces content on next click. Closes on X / outside-click / Esc.

Full contract is in `docs/frontend/citation-footnote-rendering.md`. Summary:

```tsx
<CitationPanel
  open={!!activeMarkerId}
  citation={citationByMarkerId[activeMarkerId]}
  onClose={() => setActiveMarkerId(null)}
>
  <CitationHeader sourceType={citation.source_type} />
  <CitationBody>
    {/* one renderer per source_type:
         web → title, domain, snippet, "Open in new tab"
         vault → filename, page, chunk text, "Open file"
         firm → artifact title, snippet, "Open artifact"
         consultation → receiver name, sub-question, full answer (recursive markdown w/ its own footnote refs)
         fact → fact value, kind, source
         capiq/westlaw/costar → provider attribution, query, record summary, deep link
    */}
  </CitationBody>
</CitationPanel>
```

Width ~480px on desktop, full-width drawer on mobile.

---

## 11. State management — handling the SSE stream

### Per-message state shape

```typescript
interface AssistantMessage {
  id: string;
  agent_id: string;
  agent_name: string;
  plan_mode: boolean;
  plan_phase: "off" | "planning" | "executing";
  
  thinkingText: string;         ← accumulated from thinking_delta events
  thinkingActive: boolean;       ← true while thinking block is open
  
  responseText: string;          ← accumulated from text_delta events
  
  toolsByUseId: Record<string, ToolState>;
  toolOrder: string[];           ← tool_use_ids in arrival order, for render order
  
  artifact?: ArtifactMetadata;   ← from artifact content_block_stop
  
  citationsByMarkerId: Record<string, Citation>;  ← from message_delta.citations
  
  flags?: string;                ← extracted from response prose at end
  
  streamPhase: "starting" | "streaming" | "done" | "error";
  stopReason?: "end_turn" | "tool_use" | "max_tokens" | "error";
}

interface ToolState {
  tool_use_id: string;
  tool_name: string;
  display_label: string;
  state: "running" | "complete" | "failed";
  latestProgress?: { phase: string; message?: string; percent?: number };
  startedAt: string;
}
```

### Event handlers

```typescript
function handleSSEEvent(event: StreamEvent, msg: AssistantMessage): AssistantMessage {
  switch (event.event) {
    case "message_start":
      return { ...msg, ...event.data.message, streamPhase: "streaming" };
    
    case "content_block_start": {
      const block = event.data.content_block;
      if (block.type === "thinking")     return { ...msg, thinkingActive: true };
      if (block.type === "tool_use")     return msg; // wait for tool_executing for the bullet
      if (block.type === "artifact")     return { ...msg, artifact: { ...block, complete: false } };
      return msg;
    }
    
    case "content_block_delta": {
      if (event.data.delta.type === "thinking_delta")
        return { ...msg, thinkingText: msg.thinkingText + event.data.delta.thinking };
      if (event.data.delta.type === "text_delta")
        return { ...msg, responseText: msg.responseText + event.data.delta.text };
      if (event.data.delta.type === "input_json_delta")
        return msg; // ignored for rendering
      return msg;
    }
    
    case "content_block_stop": {
      const meta = event.data.metadata;
      if (meta?.type === "artifact")
        return { ...msg, artifact: { ...msg.artifact, ...meta, complete: true } };
      // For text/thinking blocks, just clear streaming flags:
      if (msg.thinkingActive && !meta?.tool_name)
        return { ...msg, thinkingActive: false };
      return msg;
    }
    
    case "tool_executing":
      return addOrUpdateTool(msg, event.data.tool_use_id, {
        tool_use_id: event.data.tool_use_id,
        tool_name: event.data.tool_name,
        display_label: event.data.display_label,
        state: "running",
        startedAt: event.data.started_at,
      });
    
    case "tool_progress":
      return updateToolProgress(msg, event.data.tool_use_id, {
        phase: event.data.phase,
        message: event.data.message,
        percent: event.data.percent,
      });
    
    case "tool_result":
      return updateToolState(msg, event.data.tool_use_id, {
        display_label: event.data.display_label,  // re-bind in case it differs from executing
        state: event.data.is_error ? "failed" : "complete",
      });
    
    case "agent_routed":
      return { ...msg, agent_id: event.data.agent_id, agent_name: event.data.agent_name };
    
    case "message_delta":
      return {
        ...msg,
        stopReason: event.data.delta.stop_reason,
        citationsByMarkerId: indexCitations(event.data.citations || []),
      };
    
    case "message_stop":
      return { ...msg, streamPhase: "done", flags: extractFlagsLine(msg.responseText) };
    
    case "stream_error":
      return { ...msg, streamPhase: "error", error: event.data };
    
    default:
      return msg;
  }
}
```

### What you DON'T need to handle

- `input` field on tool events — gone from the wire
- `output` field on tool events — gone from the wire  
- `output_summary` field — gone from the wire
- `[CONFIDENCE:...]` markers — stripped server-side, won't arrive
- `[ESTIMATE]` / `[VERIFY]` / `[UNVERIFIED]` / `[SPECIALIST REVIEW]` tags — stripped server-side
- `## Where we left this` / `## What we've done on this` heading detection — agent doesn't emit these

If your existing code looks for any of those, delete it.

---

## 12. What to delete from the current build

Open the current chat-message component and rip out:

- [ ] The `INPUT` / `OUTPUT` JSON-dump renderer for tool calls
- [ ] The latency badge (`595.6ms`)
- [ ] The technical tool name renderer (`Rag Query`, `Vault Fetch Folder`, `Vault Fetch Chunks`)
- [ ] Per-tool card chrome (border, background, padding) — replace with single-line bullet
- [ ] Any handler for `[CONFIDENCE:level:reason]` markers (the backend strips them; if you have detection code, it's dead)
- [ ] Any handler for `[ESTIMATE]` / `[UNVERIFIED]` / `[VERIFY]` / `[SPECIALIST REVIEW]` bracket tags
- [ ] Any detector for `## Where we left this` heading rendering as a callout
- [ ] Any detector for `## What we've done on this` heading rendering as a callout
- [ ] Any detector for "Failure narration" labelled-card rendering
- [ ] Any detector for "Bringing in X" / "X says:" delegation handoff cards

If a detector / renderer / handler is in the list above, delete the file or the handler. Don't keep it "just in case." It's dead code now.

---

## 13. Step-by-step rebuild plan

### Phase 1 — gut and replace tool rendering (highest UX impact)

1. Delete the existing tool-call component
2. Build `<ToolBullet />` — one line per tool, `display_label` only
3. Build `<WorkingLog />` — container that wraps consecutive tool bullets + thinking
4. Wire SSE event handlers to populate `toolsByUseId` and `toolOrder`
5. Replace per-card timing badges with the running/complete/failed indicator
6. **Acceptance:** prompt the Cy Insurance Commercial Fleet Agent on a renewal question. The 7 tool calls render as 7 single-line bullets inside a `Working` container, no JSON visible anywhere.

### Phase 2 — citation rendering (highest trust impact)

7. Add markdown footnote-ref detection to your markdown renderer
8. Build `<FootnoteRef />` component for the inline superscript
9. Build `<CitationPanel />` (slide-in from right; replace on click; close on X/outside/Esc)
10. Add per-source-type renderers in the panel (start with `web` and `vault`)
11. Wire footnote click → set `activeMarkerId` → panel opens
12. **Acceptance:** click `[^W1]` in the response prose, side panel slides in showing the web source's title, snippet, and "Open in new tab" button.

### Phase 3 — message header + artifact card (small but visible)

13. Build `<MessageHeader />` reading from `message_start` (agent_name, plan_mode, plan_phase)
14. Build `<ArtifactCard />` from `content_block_start type=artifact` + `content_block_stop type=artifact`
15. Build `<FlagsLine />` — extract from end of response prose, render below artifact

### Phase 4 — polish

16. Working log auto-collapses to "Used N sources" once response complete; chevron to expand
17. Thinking block auto-collapses on `content_block_stop`
18. Add `[Agent name] is thinking...` presence indicator for the silent gap before first text delta (this is the indicator the backend is waiting on before flipping `show_thinking` default to `false`)
19. Add `Show reasoning / Hide reasoning` toggle wired to `ChatRequest.show_thinking`
20. Add long-running indicator: if `tool_executing` arrives but `tool_result` doesn't after 5s, swap the bullet's leading icon to a subtle pulse

### Phase 5 — power-user disclosures (optional, ship later)

21. Add `> Show details` chevron on tool bullets that fetches `GET /v1/conversations/{cid}/messages/{mid}/tool-results/{tu_id}` to show raw input + output for the rare debug case
22. Mobile drawer behaviour for `<CitationPanel />`
23. Group consecutive same-tool calls visually (Harvey-style)

---

## 14. Wireframes — the entire surface, end-to-end

Here's what one assistant message looks like top-to-bottom for a real prompt — the "Aurora fleet renewal" case from earlier:

```
─────────────────────────────────────────────────────────────────
Cy Insurance Commercial Fleet Agent          [Executing]   sonnet-4
─────────────────────────────────────────────────────────────────

  ┌─ Working ────────────────────────────────── [collapse ▾]
  │  
  │  The user is asking about fleet renewal strategy across five
  │  locations with telematics and ADAS considerations. I'll pull
  │  the current Aurora program and any prior firm work first.
  │  
  │  Searching knowledge base for "Aurora commercial fleet renewal"
  │  Reading folder Aurora Specialty Insurance Portfolio (P&C)
  │  Checking firm history for "fleet renewal autonomous features"
  │  Reading 03_Renewal_Strategy_Memo.docx for "fleet renewal"
  │  Reading file 02_5_Year_Claims_Register.xlsx
  │  Reading 04_Actuarial_Loss_Reserve_Review.docx
  │  Searching the web for "commercial fleet telematics ADAS credits 2025"
  │  
  └────────────────────────────────────────────────────────────

Picking up from where we left this — your 2024 fleet program ran
through Liberty Mutual at a $5,000 per-vehicle deductible with
combined single limit of $1M. The 2025 claim history adds the
Vega wrongful-death matter (open, $4.2M reserved) and the Cabrera
FLSA action ($750K reserved); both push your three-year incurred
loss ratio above market for your fleet size.

The right move for the 2026 renewal is a layered approach[^1]:
hold Liberty Mutual at the primary attachment with a $25,000 SIR
on auto liability, lay $4M excess at Travelers with the
telematics-conditioned credit, and exit physical damage to a
high-deductible self-insured layer for the seven Houston tractors
that drive the loss frequency...

[continues with more analysis, footnote refs scattered through]

  ┌─ ARTIFACT ──────────────────────────────────────────────────
  │  📄 Aurora Fleet Renewal Strategy Memo
  │     DOCX · 45 KB
  │
  │     [Download]   [Preview]
  └────────────────────────────────────────────────────────────

Flags: (1) the 2025 reserve estimate on the Vega matter assumes
       defense-side settlement leverage that may not hold post-
       discovery; (2) telematics credits assume 100% rollout — a
       partial rollout shifts the pricing math materially.
─────────────────────────────────────────────────────────────────
```

When the user clicks `[^1]` in the prose, the side panel slides in from the right showing the firm's prior renewal memo.

That's the bar. Build to that wireframe, top to bottom.

---

## 15. Wire reference — what's actually on the SSE stream

Quick reference card. The full event vocabulary:

| Event | Key fields | What you do with it |
|---|---|---|
| `message_start` | `id`, `agent_id`, `agent_name`, `model`, `plan_mode`, `plan_phase` | Populate `<MessageHeader />` |
| `agent_routed` | `agent_id`, `agent_name`, `routing.confidence_tier` | Update agent name (rare; routing decision after message_start in some paths) |
| `content_block_start type=thinking` | `index` | Mark `thinkingActive = true` |
| `content_block_delta type=thinking_delta` | `thinking` (text) | Append to `thinkingText` |
| `content_block_start type=text` | `index` | (no UI change; deltas follow) |
| `content_block_delta type=text_delta` | `text` | Append to `responseText` |
| `content_block_start type=tool_use` | `id`, `name` | (mostly ignored — wait for `tool_executing`) |
| `content_block_delta type=input_json_delta` | `partial_json` | Ignore for rendering |
| `tool_executing` | `tool_use_id`, `tool_name`, `display_label`, `started_at` | Add tool to `toolsByUseId`, state=`running` |
| `tool_progress` | `tool_use_id`, `phase`, `percent`, `message` | Update tool's `latestProgress` |
| `tool_result` | `tool_use_id`, `display_label`, `is_error`, `execution_time_ms` | Set tool's state to `complete` or `failed` |
| `content_block_stop` | `index`, `metadata` | If `metadata.type=artifact`, populate `artifact`; otherwise close thinking/text block |
| `content_block_start type=artifact` | `index`, `artifact_id`, `title`, `format` | Initialize artifact card |
| `content_block_stop` (artifact) | `metadata: {artifact_id, title, format, size_bytes, download_url, filename}` | Finalize artifact card |
| `message_delta` | `delta.stop_reason`, `usage`, `citations`, `awaiting_checkpoint_confirmation` | Index citations by marker_id; capture stop reason |
| `message_stop` | (none) | Mark stream done; extract flags from response text |
| `ping` | (none) | Heartbeat; no UI change |
| `safety_warning` | `warning.type`, `warning.message` | Render an inline warning banner |
| `stream_error` | `error_code`, `error_message`, `recoverable`, `partial_content` | Render an error state |
| `provider_switch` | `from_provider`, `to_provider`, `to_model`, `reason` | Optional small banner |
| `token_budget_warning` | `used_tokens`, `budget`, `usage_pct` | Optional small banner |
| `routing_ambiguous` | `candidates`, `suggested_prompt`, `timeout_seconds` | Render a disambiguation prompt UI |
| `conversation_title_event` | `title` | Update sidebar conversation title |

Anything not in this table is either internal/ignored or hasn't shipped yet.

---

## 16. Reference docs

| Doc | Purpose |
|---|---|
| **This guide** | Build the new chat UI from scratch |
| `docs/frontend/2026-05-tier-1-2-3-frontend-update.md` | Canonical 2026-05 brief — what the backend ships |
| `docs/frontend/citation-footnote-rendering.md` | Detailed contract for the `<CitationPanel />` |
| `docs/frontend/working-log-rendering-brief.md` | Earlier brief on the working log — superseded by §4–5 of this guide where they conflict |
| `docs/frontend/plan-mode-brief.md` | Plan Mode contract |
| `cyrenza/pipeline/events.py` | Source of truth for the SSE event factory |
| `cyrenza/pipeline/tool_display.py` | `display_label` builder (the strings you render) |

---

## 17. The standard

Every component above should pass this test:

> Would a senior associate at a top-tier firm see this and think "this is a tool I would use to send work to a partner"?

If the component shows JSON, raw markup, technical names, latency badges, debug headers, or chatbot-shaped patterns — it fails. Rip it out.

If the component shows clean prose, a quick working scan, clickable footnotes, and a downloadable artifact — it passes.

That's the bar. Build to it.
