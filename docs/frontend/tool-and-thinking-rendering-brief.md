# Tool + Thinking Rendering — Frontend Update (2026-05)

> **PARTIALLY SUPERSEDED.** Read `docs/frontend/2026-05-tier-1-2-3-frontend-update.md` for the canonical brief. The wire-level fixes (live progress flush, single content_block_stop per tool, display_label, agent_name) and the SSE event vocabulary documented below are still accurate. The "Tier 1 + Tier 2 voice / continuity / firm-knowledge conventions" section near the bottom of this doc — the part that proposed `[CONFIDENCE:...]` markers as coloured dots and described `## Where we left this` / `## What we've done on this` as section-heading conventions to render — is **REMOVED**. Do not build UI for those patterns. The agent no longer emits them.

## What changed and why

You've been seeing tools "get mangled" and "appear in between streamed responses." That was a **real backend bug**, plus a missing rendering contract. Three things shipped this week to fix it. Read the bug-cause section first, then the new fields, then the recommended FE state machine.

---

## Bug fixed: duplicate `content_block_stop` for tool blocks (the mangling)

**Symptom you were seeing:** tool cards rendered, then content from the next round began streaming "around" them — text deltas, thinking, sometimes another tool — while the previous tool's `tool_executing` / `tool_progress` / `tool_result` events were still arriving. Visual chaos.

**Root cause:** every tool block was getting **two** `content_block_stop` events with the same `index`:

```
content_block_start    type=tool_use, id=tu_X, name=Y, input={}
content_block_delta    type=input_json_delta, partial_json="..."   × N
content_block_stop     index=N                                     ← provider closed early
                                                                     ↳ FE sees block CLOSED here
tool_executing         tool_use_id=tu_X, ...                       ← arrives AFTER close
tool_progress          tool_use_id=tu_X, ...                       ← arrives AFTER close
tool_result            tool_use_id=tu_X, ...                       ← arrives AFTER close
content_block_stop     index=N, metadata={success, ms}             ← second close, with metadata
```

The first stop fired when the LLM finished *declaring* the call (input JSON streamed). The second fired after the tool actually *ran*. Between them, every tool execution event arrived for an "already-closed" block. A naïve FE that treated `content_block_stop` as the final state for an index lost or misrouted those events.

**Fix:** tool_use blocks now defer their close until the tool actually runs. The wire is now:

```
content_block_start    type=tool_use, id=tu_X, name=Y, input={}
content_block_delta    type=input_json_delta, partial_json="..."   × N
                                                                     ↳ block stays OPEN
tool_executing         tool_use_id=tu_X, display_label="…"
tool_progress          tool_use_id=tu_X, phase, percent, message    × N (LIVE during exec)
tool_result            tool_use_id=tu_X, output, is_error, ms, display_label
content_block_stop     index=N, metadata={tool_name, success, execution_time_ms}
                                                                     ↳ FE flushes block here, ONCE
```

**Locked by:** `tests/test_tool_block_lifecycle.py` — five tests asserting exactly one close per tool block, in correct order. Drift breaks CI.

Text and thinking blocks still close immediately on the LLM's `BlockStop` (no behaviour change for them).

---

## Bug fixed: `tool_progress` events were buffered until tool completion

**Symptom:** a `vault_analyze_corpus` taking 60s showed nothing on the wire for the whole minute, even though the tool was internally reporting `12 of 47 documents`.

**Fix:** the agentic loop now races the tool task against the progress queue. Phase markers flush live. Locked by `tests/test_tool_progress_live_flush.py`.

---

## New field: `display_label` on `tool_executing` and `tool_result`

You no longer need per-tool branching to render Harvey-style bullets. The backend pre-renders the string from `tool_name + input_args`:

| tool_name | input | display_label |
|---|---|---|
| `web_search` | `{query: "closing conditions"}` | `Searching the web for "closing conditions"` |
| `web_search` | `{query: "10-K", regulatory_only: true}` | `Searching regulatory sources for "10-K"` |
| `web_fetch_url` | `{url: "https://..."}` | `Fetching https://...` |
| `vault_search` | `{query: "RWI policy"}` | `Searching vault for "RWI policy"` |
| `vault_fetch_file` | `{file_id: "f-123"}` | `Reading file f-123` |
| `vault_fetch_chunks` | `{file_id: "f-1", query: "indemnity"}` | `Reading f-1 for "indemnity"` |
| `vault_fetch_folder` | `{folder_id: "fld-1"}` | `Reading folder fld-1` |
| `vault_analyze_folder` | `{folder_id, instruction}` | `Analysing folder fld-1 — extract terms` |
| `vault_analyze_corpus` | `{query, folder_ids: [a,b]}` | `Analysing 2 folders for "Project Triton"` |
| `vault_corpus_cluster_details` | `{cluster_id: "c-7"}` | `Drilling into cluster c-7` |
| `vault_entity_search` | `{entity_type, entity_id}` | `Searching matter m-7` |
| `vault_search` | `{query: "..."}` | `Searching knowledge base for "..."` |
| `firm_knowledge_check` | `{topic: "Aurora IP"}` | `Checking firm history for "Aurora IP"` |
| `document_extract` | `{file_id: "f-9"}` | `Extracting content from f-9` |
| `create_artifact` | `{title, format}` | `Drafting docx: CMA — Sea Point` |
| `delegate_to_agent` | `{to_agent_id}` | `Consulting reviewer-finance` |
| `capiq_query` | `{query}` | `Querying Capital IQ for "..."` |
| `westlaw_query` | `{query}` | `Searching Westlaw for "..."` |
| `costar_query` | `{query}` | `Searching CoStar for "..."` |
| `batch_process` | `{file_ids: [..], instruction}` | `Processing 12 documents — extract terms` |
| `calculator` | `{expression}` | `Computing 1.07 ** 5` |
| `remember` | `{kind}` | `Saving preference to memory` |
| `create_watcher` | `{name}` | `Setting up watcher Project Triton` |

Unknown tools fall back to a humanised `tool_name`. Long subjects are ellipsised at ~80 chars. Source: `cyrenza/pipeline/tool_display.py`. Locked by `tests/test_tool_display_label.py` (33 tests).

**What the backend does NOT resolve:**
- `file_id` / `folder_id` → human-readable filenames (FE has the metadata)
- `to_agent_id` → display agent name (FE has the agent roster)
- Phase headers like "Processing the prompt" / "Drafting plan" — these are FE-derived from round structure (see below)

---

## Full SSE event vocabulary (single tool call)

```
content_block_start    type=tool_use
                       index=N
                       id=tu_X
                       name=web_search
                       input={}                                 ← empty initially

content_block_delta    type=input_json_delta
                       index=N
                       partial_json="..."                       ← × N as args stream

tool_executing         tool_use_id=tu_X
                       tool_name=web_search
                       input={query: "..."}                     ← full args now
                       display_label="Searching the web for ..."
                       started_at="2026-05-09T..."

tool_progress          tool_use_id=tu_X                         ← × N during execution
                       tool_name=web_search                       (LIVE — not buffered)
                       phase="searching" | "ranking" | …
                       percent=0..100                           (optional)
                       message="12 of 47 documents"             (optional, free-form, ≤200 chars)

tool_result            tool_use_id=tu_X
                       tool_name=web_search
                       input={query: "..."}
                       output="..."                             ← truncated at 4KB
                       full_size_bytes=N                        ← original size
                       is_error=false
                       execution_time_ms=4321.5
                       display_label="Searching the web for ..."

content_block_stop     index=N
                       metadata={
                         tool_name: "web_search",
                         success: true,
                         execution_time_ms: 4321.5
                       }
```

For `create_artifact` specifically, after `tool_result` succeeds the backend also emits an `artifact` content block:

```
content_block_start    type=artifact, index=N+1, artifact_id, title, format
content_block_stop     type=artifact, index=N+1, metadata={artifact_id, title,
                                                            format, size_bytes,
                                                            download_url, filename}
```

(both fire back-to-back; treat as a unit.)

---

## Recommended FE state machine per tool block

| Event | UI state |
|---|---|
| `content_block_start type=tool_use` | Render bullet placeholder. You have `name` and `id` but `input` is empty. Show `Humanise(tool_name)` as a temporary label. |
| `content_block_delta type=input_json_delta` | Optional: animate "preparing" — usually too fast to matter. |
| `tool_executing` | Replace label with `display_label`. Spinner = active. |
| `tool_progress` | Append phase chip / progress bar inside the bullet. Switch on `phase` for known stages; `message` is one-liner; `percent` 0–100 when known. |
| `tool_result` | Stop spinner. Show `display_label` + `execution_time_ms` + (optional) collapsible `output` panel. If `is_error=true`, paint red and show `output` as the error reason. |
| `content_block_stop` | Final settle — flip success/failure indicator from `metadata.success`. Authoritative for the success badge. |

**Critical:** correlate execution events by **`tool_use_id`** (stable across all events for one call), not by `block_index` (which advances). The block index is for layout; the tool_use_id is for state.

---

## Thinking blocks

Wire:
```
content_block_start    type=thinking, index=N
content_block_delta    type=thinking_delta, thinking="..."   × N
content_block_stop     index=N
```

No metadata. Render:
- Italic + dimmed (50–70% opacity)
- Visible by default during streaming with an animated cursor
- Auto-collapse when `content_block_stop` arrives, with `+N more lines` toggle
- Render markdown headers inside thinking text (`## Plan`, `## Approach`) as bold lead lines so the working log reads structured even mid-stream

---

## Working-log layout (the Harvey UX)

The full visual stack per assistant turn:

```
[message_start]                          → "Working…" header, agent name, plan_phase badge
[content_block (thinking)]               → Italic dimmed prose, autoscroll
[content_block (text)]                   → Normal body text
[tool_use → executing → progress → result → stop] × N tools  → Bulleted working log
[content_block (artifact)]               → Download card with title/format/size_bytes
[message_delta]                          → Stop reason; awaiting_checkpoint_confirmation toggles
                                            a "Continue" affordance for plan mode
[message_stop]                           → Final settle
```

For consecutive tool calls, **stack them as one bulleted group** rather than separate cards. The Harvey reference shows this — multiple `vault_search` calls land as four sub-bullets under one "Working..." header, not four separate cards.

---

## Phase headers (FE-derived, not backend-emitted)

Harvey shows section headers like "Processing the prompt", "Assessing the query", "Drafting plan." These are derived FE-side from the round structure:

| Phase | Trigger |
|---|---|
| Processing | between `message_start` and the first `content_block_start` |
| Assessing the query | first thinking block in round 1 |
| Searching | run of consecutive tool calls in any round |
| Drafting | thinking block in round ≥2 (after at least one tool round) |
| Drafting (final) | text block in the final round (no tools follow) |

---

## What is `plan_mode` / `plan_phase`?

Two flags on `message_start`:

- `plan_mode: bool` — true when this turn is in the auto-detected planning arc (62 specialist agents have `plan_mode_policy: always`; auto for the rest)
- `plan_phase: "off" | "planning" | "executing"` — derived from conversation history each turn

When `plan_phase="planning"`: the agent will emit a `## PROPOSED PLAN` block and stop. Render a "Plan ready — review and approve to continue" affordance using `awaiting_checkpoint_confirmation` from `message_delta`.

When `plan_phase="executing"`: the agent is mid-plan, full toolkit. May halt at `## CHECKPOINT` markers — `message_delta.awaiting_checkpoint_confirmation=true` means "show the user a continue/redirect affordance."

See `docs/frontend/plan-mode-brief.md` for the full Plan Mode contract.

---

## Reference test fixtures

| Test | What it locks |
|---|---|
| `tests/test_tool_block_lifecycle.py` | Exactly one `content_block_stop` per tool block, correct ordering |
| `tests/test_tool_progress_live_flush.py` | Progress events flush DURING tool execution |
| `tests/test_tool_display_label.py` | Per-tool `display_label` substrings |
| `tests/test_tool_progress_events.py` | Progress queue plumbing + factory shapes |
| `tests/test_events.py` | Generic SSE event encoding |
| `tests/test_pipeline_beats.py` | End-to-end CMA bellwether — full event sequence |

---

## Tier 1 + Tier 2 voice / continuity / firm-knowledge conventions (2026-05)

Beyond the SSE wire, the backend now ships several **inline conventions in
the visible text** that the FE should render distinctly:

### Confidence is in the prose, not in markup

**Removed 2026-05.** The earlier draft of this brief proposed
`[CONFIDENCE:level:reason]` markers rendered as coloured dots. That convention
was removed — quality belongs in the WORK, not in machine-readable badges.
Senior memos and opinion letters do not carry confidence tags; the agent
expresses calibration through the prose itself ("Three of five comparables
support this; the remaining two are silent" / "We have not been able to
verify X" / "Subject to confirmation of the disclosure schedule").

The FE has nothing to render here — agents no longer emit confidence
markers. The directive lives in the system prompt's `## VOICE` block.

### Section heading conventions

The agent leads visible turns with structured headings the FE can detect
and render distinctly:

| Heading | Trigger | Recommended treatment |
|---|---|---|
| `## Where we left this` | First visible action on entity-tagged turns when memories exist | Soft callout box at the top, "Continuity" badge |
| `## What we've done on this` | First visible action on substantive turns when `firm_knowledge_check` returns hits | "Firm precedent" callout, distinct from regular content |
| `Flags:` | End of substantive deliverable turns | Pinned chip group below the artifact card; "0 flags" still renders |

### Failure narration

When a tool returns nothing, the agent now produces a four-line structured
response (what was checked / what was found / most likely reason / next
move). The FE can detect this pattern and render a distinct "Couldn't find
this" card with the four steps as labeled fields rather than free prose.

### House style — backend-only

`FirmHouseStyleRow` voice + drafting conventions + preferred positions
are now in every system prompt automatically. No FE work needed; the
output reflects them. (Optionally: a small "House style applied" badge
on the message header if the firm has any preferred positions configured.)

---

## Migration checklist for the FE

- [ ] **Stop treating `content_block_stop` as the final state for a tool block** if you saw any prior version of the wire. The new contract: `content_block_stop` is **after** `tool_result`, with metadata. If your code previously listened for `content_block_stop` to flip the bullet to "done," that path now fires at the right moment automatically.
- [ ] **Switch tool state correlation to `tool_use_id`** instead of `block_index`. The id is stable across `content_block_start`, all execution events, and `content_block_stop`.
- [ ] **Render `display_label` directly** instead of building strings from `tool_name + input_args`. Drop any per-tool prose mapping you wrote.
- [ ] **Render `tool_progress` live** — phase chip + percent + message. The events arrive during execution now, not in a burst at the end.
- [ ] **Stack consecutive tool calls as a bulleted group**, not separate cards. Compare to the Harvey reference UX.
- [ ] **Style thinking** with italic/dim styling, auto-collapse on stop. Keep the streaming cursor while active.
