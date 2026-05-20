# Frontend Brief — Workflow Streaming via Chat SSE (202 + Background Task)

Phase G. Status: backend live. Replaces the synchronous-blocking POST /run
with a 202+background-task model. **Workflow runs now stream live in
Sessions like a normal chat — same SSE infrastructure, same hook, no temp-
conversation hack required.**

## TL;DR

Old contract:

```
POST /v1/workflows/{id}/run     → blocks 200s → 200 OK with full result
```

New contract:

```
POST /v1/workflows/{id}/run     → returns immediately → 202 Accepted
{
  "run_id": "...",
  "workflow_id": "...",
  "conversation_id": "...",   ← FE navigates here
  "stream_id": "...",          ← FE attaches via chat SSE
  "status": "queued"
}

GET /v1/chat/completions/{stream_id}/resume    ← existing chat SSE
GET /v1/workflows/runs/{run_id}                ← lifecycle status
POST /v1/workflows/runs/{run_id}/cancel        ← user-initiated abort
```

## The new run flow end-to-end

1. **User clicks Start.** FE posts `POST /v1/workflows/{id}/run` with
   `stream: true` (the new default; FE doesn't need to set it explicitly).
2. **Backend responds 202 immediately** with `run_id, conversation_id,
   stream_id, status: "queued"`. Headers carry the same identifiers
   (`x-stream-id`, `x-workflow-run-id`, `x-conversation-id`).
3. **Background task spawned** server-side. Pipeline runs against the
   prepared `conversation_id`, writes SSE frames to Redis via the existing
   `accumulate_stream` infrastructure — same path as interactive chat.
4. **FE navigates to the conversation** (`selectConversation(conversation_id)`
   then route to `Sessions/{conversation_id}`).
5. **FE attaches to the SSE stream** via the existing chat resume endpoint:
   `GET /v1/chat/completions/{stream_id}/resume` (no `Last-Event-ID` header
   for fresh attach; existing reconnect logic applies for mid-stream
   recovery).
6. **Existing chat infrastructure renders everything live** — text deltas,
   tool-call cards, plan-mode badges, checkpoint chips, citations,
   artifacts. No new components. No new hooks.
7. **`message_stop` lands.** The stream closes. The conversation is
   persisted to Postgres exactly like a normal chat turn. The FE shows the
   final state with artifacts.
8. **Run row finalized** by the background task (`status="completed"` /
   `failed`, `total_tokens`, `duration_ms`, `output_message_id`).

## SSE event protocol — unchanged

Every event the chat pipeline emits, the workflow run emits. Same shapes,
same field names. Plan Mode fields appear automatically because workflows
have `plan_mode_policy: always` set on most catalog entries:

```
event: message_start
data: {
  "message": {
    "id": "msg_...",
    "agent_id": "legal-ma-due-diligence",
    "model": "claude-opus-4-6",
    "conversation_id": "...",
    "thinking_enabled": true,
    "plan_mode": true,
    "plan_phase": "planning"
  }
}

event: content_block_start  (thinking)
event: content_block_delta  (thinking_delta)
event: content_block_stop
event: content_block_start  (tool_use: vault_fetch_chunks)
event: content_block_stop
event: content_block_start  (text)
event: content_block_delta  ("## PROPOSED PLAN...")
event: content_block_delta  ("...## CHECKPOINT...")
event: content_block_stop
event: message_delta
data: {
  "delta": { "stop_reason": "end_turn" },
  "usage": { "input_tokens": ..., "output_tokens": ... },
  "awaiting_checkpoint_confirmation": true
}
event: message_stop
```

## Lifecycle endpoints

### GET /v1/workflows/runs/{run_id}

Direct lookup by run_id. The FE doesn't need to carry workflow_id.

```json
{
  "run_id": "...",
  "workflow_id": "...",
  "conversation_id": "...",
  "status": "queued | running | completed | failed | cancelled",
  "trigger_type": "manual",
  "triggered_by": "user-id",
  "started_at": "2026-05-09T...",
  "completed_at": "2026-05-09T..." | null,
  "duration_ms": 201230 | null,
  "output_message_id": "..." | null,
  "total_tokens": 156000 | null,
  "cost_usd": 0.0 | null,
  "error": null
}
```

Tenant-isolated. Returns 404 for unknown runs or wrong-tenant runs.

### POST /v1/workflows/runs/{run_id}/cancel

User-initiated soft cancel. Marks the run cancelled in the DB and signals
the pipeline (via Redis) to wind down at the next round boundary.

- 200 with the updated run state on success
- 404 if the run doesn't exist or belongs to another tenant
- 409 if the run is already in a terminal state — the FE should refresh
  the status display rather than retry

The conversation remains visible to the user with whatever content the
agent produced before the cancel landed (visible-truncated; FE may want to
overlay an "Interrupted" banner on the final message).

### GET /v1/chat/completions/{stream_id}/state

Already exists — JSON snapshot of an in-flight or recently-completed turn.
Use this for boot-time recovery or whenever the FE has lost SSE
connectivity and just wants the latest text without re-establishing a
stream. No workflow-specific endpoint needed.

## What the FE removes

- The temp-conversation hack on the workflow run path
- Any blocking-on-POST UX (loading spinner that hangs for 3 minutes)
- Any custom workflow-streaming hook — the chat SSE hook covers it

## What the FE adds

Minor:
- Translate the 202 response into navigation: `conversation_id → route to
  Session/{conversation_id}` then attach to chat SSE via stream_id
- Cancel button on Sessions when the active turn is a workflow run
  (call `POST /v1/workflows/runs/{run_id}/cancel`)
- Optional: status-polling fallback for environments where SSE is blocked
  (poll `GET /v1/workflows/runs/{run_id}` every 2-3 seconds; switch to SSE
  when status flips from "queued" to "running")

## Backwards compatibility

`stream: false` keeps the legacy synchronous JSON-response path. Tests and
internal callers that mock the pipeline pass `stream: false` to opt into
that path. Production FE callers should use the default (omitted or
`stream: true`).

## Reload + reconnect — works for free

The FE's existing `recoverActiveStream` boot-time recovery picks up
workflow runs identically to chat turns. The `stream_id` is durable in
Redis with a 60-min TTL; on tab reload the FE reads the last-seen event ID
from local storage, calls `/v1/chat/completions/{stream_id}/resume` with
`Last-Event-ID`, and the pipeline resumes streaming from the next event.
Background task keeps running on the server regardless of client state.

## Cancel semantics — visible truncation

When the user cancels:

1. Backend marks `WorkflowRunRow.status = "cancelled"` and writes a Redis
   cancel flag
2. Pipeline observes the flag at the next ~100ms check, finalizes the
   current step, persists what it has, and emits a final `message_stop`
3. FE sees the stream close normally — no error event
4. The conversation remains visible. The final assistant message contains
   whatever streamed before cancel
5. FE polls `GET /v1/workflows/runs/{run_id}` once after `message_stop` to
   confirm `status: "cancelled"` and surface an "Interrupted by user" tag

This mirrors how chat handles user-disconnect mid-stream — same UX, same
contract.

## Test coverage locking the contract

[tests/test_workflows_unified.py](../../tests/test_workflows_unified.py):

- `test_catalog_run_returns_202_with_streaming_default`
- `test_get_run_status_endpoint`
- `test_get_run_status_404_on_unknown_run`
- `test_get_run_status_tenant_isolation`
- `test_cancel_run_flips_status`
- `test_cancel_terminal_run_returns_409`
- `test_catalog_run_text_inputs_optional_under_plan_mode`
- `test_catalog_run_vault_file_still_hard_required`

132 tests across the workflow + plan-mode suites pass; 0 regressions.

## Estimated FE work

- ~1 day for a senior FE: route the 202 response, drop the temp-conversation
  hack, hook up cancel button, add interrupted-banner styling
- All other functionality (rendering, plan-card, checkpoint chips,
  citations, artifacts, reconnect, scroll-to-bottom) is the existing chat
  infrastructure — zero changes there

## Why this is the right architecture

- **One conversation model.** Chat sessions and workflow runs are now the
  same kind of conversation. Same data shape, same SSE protocol, same FE
  components.
- **Survives client disconnect.** The pipeline runs server-side regardless
  of what happens to the FE.
- **No new endpoints in the streaming critical path.** Reuses
  `/v1/chat/completions/{stream_id}/resume` which has been hardened over
  Phase A1+.
- **Cancellation is real.** Soft cancel via Redis flag picked up on the
  pipeline's existing 100ms check.
- **Lifecycle is explicit.** Status endpoint + cancel endpoint give the FE
  a clean state machine: `queued → running → completed / failed / cancelled`.
