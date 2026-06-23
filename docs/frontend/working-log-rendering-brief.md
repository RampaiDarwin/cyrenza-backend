# Working-Log Rendering — FE Brief

**Priority:** highest open FE quality item.

## The reference — Harvey's pattern

```
Working...
  • Processing the prompt
  • Assessing the query
    [thinking text — italic / dim]
  
  Searching Mercury Capital Partners for relevant information
    closing conditions precedent to closing requirements
  Searching Mercury Capital Partners for relevant information
    due diligence findings risks required actions
  Searching Mercury Capital Partners for relevant information
    RWI policy representations warranty insurance
  
  Drafting plan
  
  [final response renders below]
```

What's there, what's not:

- One line per tool. Two if you want to put the query in a sub-bullet.
- **No result summaries.** No "Found 4 files." No "Listed 4 file(s) in 'Aurora Specialty Insurance Portfolio'." Nothing that says what the tool came back with.
- **No timing.** No "595.6ms" badge.
- **No INPUT / OUTPUT JSON dumps.** Anywhere.
- **No technical tool names.** "Searching Mercury Capital Partners" not "Vault Fetch Folder".
- The agent's prose answer is where outcomes live. The working log is just a scan of "here are the searches I ran."

## What the backend ships

Each tool fires three events the FE may consume. **You only need to render one field — `display_label`.** Everything else is signal for layout / state / error handling.

```json
event: tool_executing
data: {
  "tool_use_id": "tu_X",
  "tool_name": "vault_fetch_folder",
  "display_label": "Reading folder Aurora Specialty Insurance Portfolio (P&C)",
  "started_at": "2026-05-09T..."
}
```

```json
event: tool_progress  (× N during long tool runs)
data: {
  "tool_use_id": "tu_X",
  "phase": "extract",
  "percent": 50,
  "message": "12 of 47 documents"
}
```

```json
event: tool_result
data: {
  "tool_use_id": "tu_X",
  "tool_name": "vault_fetch_folder",
  "is_error": false,
  "execution_time_ms": 595.6,
  "full_size_bytes": 1234,
  "display_label": "Reading folder Aurora Specialty Insurance Portfolio (P&C)"
}
```

That's the entire wire payload for one tool. There is no `input` field. There is no `output` field. There is no `output_summary` field.

## What to render — one line per tool

```
Reading folder Aurora Specialty Insurance Portfolio (P&C)
Searching vault for "RWI policy"
Reading 02_5_Year_Claims_Register.xlsx
Checking firm history for "fleet renewal autonomous features"
Searching the web for "commercial fleet telematics ADAS credits 2025"
Drafting docx: Aurora Fleet Renewal Strategy Memo
```

**That's it.** Each is one line. Each line is `display_label`. No second line below it. No result. No timing.

If you want to put the query in a sub-bullet (Harvey-style), the `display_label` already includes it inline (`"Searching vault for 'RWI policy'"`) so you don't need to. If you prefer Harvey's sub-bullet pattern, parse the quoted portion out and render it indented — but it's optional polish, not required.

## Per-tool examples

| `display_label` |
|---|
| `Searching the web for "Aurora fleet renewal"` |
| `Searching vault for "RWI policy"` |
| `Reading folder Aurora Specialty Insurance Portfolio (P&C)` |
| `Reading file 02_5_Year_Claims_Register.xlsx` |
| `Reading f-001 for "indemnity caps"` |
| `Checking firm history for "Aurora Holdings IP"` |
| `Searching knowledge base for "fairness opinion"` |
| `Drafting docx: CMA — Sea Point` |
| `Consulting cy_finance_credit_memo` |
| `Querying Capital IQ for "Mercury Capital"` |
| `Processing 47 documents — extract terms` |

Render each as a single line in the working-log container.

## States to render

| State | Trigger | What to render |
|---|---|---|
| Running | `tool_executing` arrived, `tool_result` not yet | The bullet with a small inline spinner / pulsing dot |
| Long-running (optional) | `tool_progress` events arriving while running | Append `phase` + `message` as a tiny grey suffix on the bullet (e.g. "extract — 12 of 47 documents") |
| Complete | `tool_result.is_error == false` | The bullet, no decoration. Spinner gone. |
| Failed | `tool_result.is_error == true` | The bullet greyed/strikethrough, or with a small "(failed)" suffix in muted text. The agent's prose will explain what happened. |

## Working-log container

Wrap everything between `message_start` and the first text delta in a single visual container with a `Working` header:

```
┌─ Working
│
│  [thinking text — italic, dim]
│
│  Reading folder Aurora Specialty Insurance Portfolio (P&C)
│  Reading file 02_5_Year_Claims_Register.xlsx
│  Reading 03_Renewal_Strategy_Memo.docx for "fleet renewal"
│  Reading 04_Actuarial_Loss_Reserve_Review.docx for "loss reserve adequacy"
│  Searching the web for "fleet telematics autonomous safety credits"
│  Drafting docx: Aurora Fleet Renewal Strategy Memo
│
└─

[Final agent response renders below the working log]
```

Once the agent's first text delta arrives, the container can collapse to a one-line summary ("Used 5 sources" with a chevron to expand) — Harvey does this — but it's optional polish.

## What to NEVER render in the working log

| Pattern | Action |
|---|---|
| `INPUT` / `OUTPUT` headers | Remove entirely |
| Raw JSON of `input` field | Field isn't on the wire anymore — nothing to render |
| Raw JSON of `output` field | Field isn't on the wire anymore — nothing to render |
| Latency badge `595.6ms` | Remove. Sub-second timing is dev signal, not user signal. |
| Result summary line under the bullet | Removed from the wire — nothing to render |
| Technical tool names: `Rag Query`, `Vault Fetch Folder`, `Vault Fetch Chunks` | Replace with `display_label` |
| Tool-call as a card / block element | Render as compact bullet inside the working-log container |
| "Show INPUT" / "Show OUTPUT" disclosure | Remove. Power users (rare) can fetch the persisted record via `GET /v1/conversations/{cid}/messages/{mid}/tool-results/{tu_id}`. |

## Why no result summaries on the wire

Earlier draft of this brief proposed an `output_summary` field on `tool_result` ("Listed 4 file(s) in 'Aurora ...'", "No prior firm work on this topic"). That field is **gone**.

Reason: Harvey-grade working logs don't show outcomes for every tool. The agent's prose answer is where outcomes live ("I checked the matter folder and the deal vault — no current ABC certificate is on file..."). Surfacing per-tool result summaries doubles the visual noise and makes the working log look like a debug log rather than a senior associate's quick scan.

The `output_summary` builder module is retained in the codebase (`cyrenza/pipeline/tool_output_summary.py`) for possible internal use (eval reports, audit surfaces, debug logging) but is **not on the SSE wire**. Don't go looking for it on the FE.

## Migration checklist

1. **Remove the `INPUT` / `OUTPUT` JSON renderers** from your tool-call component. The fields aren't on the wire.
2. **Remove the latency badge** (or hide unless `execution_time_ms > 5000`).
3. **Remove the result-line renderer** if you wired one up for `output_summary` — that field is no longer on the wire.
4. **Bind the bullet text to `display_label`.** Single line. That's the whole bullet.
5. **Wrap the run of tool bullets** between `message_start` and the first text delta in a `Working` container.
6. **Render running state** with a spinner; remove on `tool_result`.
7. **Render error state** from `is_error: true` (greyed bullet or "(failed)" suffix).

## Acceptance check

A user prompts the Cy Insurance Commercial Fleet Agent with a fleet-renewal question. The agent runs 7 tool calls. The user sees:

```
Working
  Picking up from where we left this — your 2024 fleet program ...
  
  Searching knowledge base for "Aurora commercial fleet renewal"
  Reading folder Aurora Specialty Insurance Portfolio (P&C)
  Checking firm history for "fleet renewal autonomous features"
  Reading 03_Renewal_Strategy_Memo.docx for "fleet renewal"
  Reading file 02_5_Year_Claims_Register.xlsx
  Reading 04_Actuarial_Loss_Reserve_Review.docx for "loss reserve adequacy"
  Searching the web for "commercial fleet telematics ADAS credits 2025"
```

Followed by the agent's actual prose response.

That's the bar. **Single line per tool. No result lines. No JSON. No latency badges. No technical tool names.**

## Power-user escape hatch (for later, optional)

If a power user wants to inspect the raw input + output of a tool call (e.g. to debug why a search returned nothing), the persisted record is reachable via:

```
GET /v1/conversations/{cid}/messages/{mid}/tool-results/{tu_id}
```

Returns the full input args + output (capped at 256KB). FE can wire this behind a long-press / right-click / `> Show details` chevron. But default UX has zero JSON visible. Most users will never need this; ship the simple working log first.

## Reference

* `docs/frontend/2026-05-tier-1-2-3-frontend-update.md` — canonical 2026-05 brief
* `docs/frontend/citation-footnote-rendering.md` — citation rendering (separate FE work, also high priority)
* `cyrenza/pipeline/tool_display.py` — `display_label` builder
* `cyrenza/pipeline/events.py::tool_result_event` — wire contract
* `tests/test_tool_display_label.py` — locks the `display_label` strings
