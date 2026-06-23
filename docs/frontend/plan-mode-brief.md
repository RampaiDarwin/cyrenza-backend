# Frontend Brief — Plan Mode

Phase G addition. Status: backend live. FE work required to surface the new
SSE metadata + render plan / checkpoint cards.

## TL;DR

Plan Mode is an *auto-detected conversation arc*, not a user-facing toggle.
The agent enters the arc on its own when the system predicts the turn
warrants deliberate planning (high-stakes agent, heavy workflow deliverable,
or — soon — intent classifier signal). The arc spans multiple turns:

1. **Clarification** (optional) — agent asks questions before planning.
2. **Proposed plan** — structured markdown block with steps + checkpoints.
3. **User approval / amendment** — user replies "proceed" or asks for edits.
4. **Execution segments** — agent runs steps, halts at each `## CHECKPOINT`.
5. **Final synthesis** — agent calls `create_artifact`, reviewer runs, done.

The arc is derived from conversation history each turn — no DB tables, no
new endpoints. The only FE wiring is reading two new SSE metadata fields
and rendering plan + checkpoint cards in chat.

## What changed in the SSE protocol

### `message_start` event (`data.message`)

Two new fields, always present:

```json
{
  "id": "msg_...",
  "type": "message",
  "role": "assistant",
  "agent_id": "legal-trial-prep",
  "model": "claude-opus-4-6",
  "conversation_id": "...",
  "thinking_enabled": true,
  "plan_mode": true,
  "plan_phase": "planning"
}
```

- `plan_mode` (bool) — whether the assistant is operating inside the plan-mode
  arc this turn. Always present; `false` when off.
- `plan_phase` (string) — `"off"` | `"planning"` | `"executing"`.

Use these to render a mode badge (e.g. an inline pill near the agent name)
and to enable plan-card / checkpoint-card layout.

### `message_delta` event

One new optional field:

```json
{
  "delta": { "stop_reason": "end_turn" },
  "usage": { "input_tokens": 1234, "output_tokens": 567 },
  "awaiting_checkpoint_confirmation": true
}
```

- `awaiting_checkpoint_confirmation` (bool, only present when true) — set on
  the final frame when the assistant halted mid-execution at a `## CHECKPOINT`
  marker. Render an inline confirm/redirect affordance below the assistant's
  text so the user can resume the plan with one click.

## Detecting and rendering the proposed plan

When `plan_phase === "planning"` and the assistant emits text, watch for the
canonical markdown heading:

```
## PROPOSED PLAN
```

When you see it, switch the message's renderer from "regular chat" to
"plan card." The plan card has a fixed structure the agent is instructed
to follow:

```markdown
## PROPOSED PLAN

**Objective:** <one sentence>

**Inputs to read:**
- <bullet list>

**Steps:**
1. <step> — tools: <comma-separated>
2. <step> — tools: <comma-separated>
   ## CHECKPOINT — <what user confirms>
3. <step> — tools: <comma-separated>

**Risks / unknowns:**
- <bullet list>

**What I need from you to proceed:**
<question OR "Confirm to proceed.">
```

Suggested renderer features:

- **Approve** button — posts a follow-up turn with `message: "proceed"` to
  the same conversation. The agent will then execute the plan.
- **Edit** affordance — make the plan markdown editable in place (Google
  Docs-style). On submit, post a follow-up turn whose `message` is the
  edited plan text. The agent treats edited plans as the new authoritative
  plan and asks for re-confirmation.
- **Skip plan** button — posts a follow-up with
  `{ message: <original request>, skip_planning: true }` to the chat
  endpoint. The agent will execute the original request directly without
  planning.

## Detecting and rendering checkpoints

When `plan_phase === "executing"` and the final `message_delta` carries
`awaiting_checkpoint_confirmation: true`, the assistant has halted at a
`## CHECKPOINT` heading inside its own text. Locate the heading in the
final assistant message and render a confirm/redirect affordance directly
below it:

- **Confirm / continue** — posts a follow-up turn with `message: "proceed"`.
- **Redirect** — focuses the input box pre-populated with a redirect template
  (e.g. *"Actually, let's …"*) so the user can edit and submit. The agent
  treats this as an amendment and re-emits a revised plan.

## Per-user preference (recommended UX, optional in v1)

A user-settings switch:

- **Always skip planning** — when on, every chat from this user goes through
  with `skip_planning: true` regardless of agent / workflow defaults. Power
  users who know their prompts and want speed.

The backend reads this from `auth.preferences.skip_planning_default` if you
choose to surface it via the user-prefs endpoint. v1 backend defers to the
per-turn `skip_planning` flag; the per-user setting is a UX layer.

## What the agent will NOT do

- The agent never produces an artifact during a `planning` phase. The tool
  whitelist is server-clamped — `create_artifact`, `delegate_agent`,
  `remember`, `create_watcher`, and connector adapters are all unavailable.
  No FE-side guard required.
- The agent cannot start synthesizing during `planning` even if it tried —
  the dispatcher rejects write-tool calls in this phase.
- The agent does not pause mid-turn for human input. Each turn stays
  one-pass — checkpoints are end-of-turn boundaries, not blocking calls.

## Why no toggle?

Auto-detection protects the users most likely to misframe a request — the
ones least likely to know a "Plan Mode" toggle exists. Power users who want
speed have the per-turn `skip_planning` flag and (optionally) the per-user
preference. The per-turn flag should appear as a button next to the plan
card, not in the chrome.

## Test surface

Backend test coverage: `tests/test_plan_mode.py` — 55 tests across resolution
precedence, phase derivation, tool clamp, approval detection, prompt-block
injection, schema acceptance, and YAML coverage.

Look for the `plan_mode` field on `message_start` events in any new chat
turn against an agent flagged `plan_mode_policy: always` (e.g.
`legal-trial-prep`, `legal-ma-due-diligence`, `audit-support`,
`cre-development-feasibility`). The first response should contain
`## PROPOSED PLAN`.
