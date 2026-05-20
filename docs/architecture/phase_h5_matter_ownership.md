# Phase H.5 — Matter Ownership

**Companion document to** `phase_h_dynamic_workers.md`. **Date** 2026-05-10. **Status** shipped.

## Why Phase H.5 exists

Phase H delivered the matter primitive, persistent state, async-work loop, initiative decider, proactive delivery, drift dashboards, authoritative cost tagging, runbooks. What it did **not** deliver was the contract that **a matter has a single owning specialist**, and that specialist is consistent across every surface — chat, async sub-task, surfacing decision.

Without that contract:

* Chat routing on a matter still went per-message — Aurora might be answered by `legal_litigation` on Monday and `legal_corporate` on Tuesday based on phrasing.
* The async sub-task ran with a generic *"You are an async maintainer"* prompt — not the specialist's voice.
* The initiative decider used a generic bias-toward-silence prompt — no domain awareness.

This is the "AI chatbot" failure mode: every turn cold, no continuity of identity. Phase H.5 fixes it.

## The contract

> **Every matter has exactly one primary agent (`MatterRow.assigned_agent_id`). That agent is the same identity across:**
> 1. **chat** — every turn on a matter-scoped conversation routes to the assigned agent;
> 2. **async sub-task** — every async cycle's LLM call uses the assigned agent's `system_prompt`;
> 3. **initiative decision** — the surface/silent call is made *as that specialist*, with that specialist's domain bar.
>
> **Cross-domain work happens via `delegate_agent`, not by switching matter ownership.** The customer interacts with one identity per matter; specialists get pulled in for specific questions and appear as `[CONSULT:...]` citations.

## How the model scales across 8 verticals × 195 agents

The mapping from matter to agent is three layers:

1. **Entity type narrows to vertical.** `entity_type` on `MatterRow` (`matter | deal | property | claim | engagement | campaign | project`) maps to industry on the agent spec.
2. **Sub-archetype narrows to specialist class.** Within a vertical, `archetype` on the agent spec (litigation, corporate, regulatory, IP for legal; credit, markets, valuation, M&A for finance; etc.) narrows the candidate set.
3. **Routing picks the specific agent within that class.** The existing `cyrenza/agents/router.py` (embedding cosine similarity + LLM tiebreak) makes the final pick.

The 35 reviewer agents are not matter owners — reviewers are selected per-artifact by the reviewer-tier map, independent of matter ownership.

## How assignment happens

Three paths into a matter, three resolution rules:

* **Path A — Explicit creation.** Connector or admin API creates the matter with `assigned_agent_id` set. Pinned from t=0.
* **Path B — First chat.** User starts a chat scoped to a new matter. The first turn goes through the standard router; the winning agent gets stamped on `MatterRow.assigned_agent_id`. From turn 2 onward, every turn pins to that agent.
* **Path C — Trigger before chat.** A document lands in a vault folder for a matter that has no chat history yet. The async loop falls back to a vertical-default agent until a chat anchors a more specific assignment.

## What changes at runtime — the three enforcement points

### 1. Chat routing override (`cyrenza/pipeline/stream.py::_resolve_agent`)

The resolver cascade now has four steps instead of three:

1. Explicit `request.agent_id` — tenant-validated escape hatch.
2. Conversation continuation — sticks to the conversation's existing agent.
3. **Matter-assigned ownership** — when `entity_type` + `entity_id` resolve to a matter with `assigned_agent_id`, route there. `RouteDecision.source = "matter_pinned"`.
4. Auto-route via `route_to_agent` — fallback for unanchored chats.

Bypassable via `request.override_routing=True` for the per-turn "actually, give me the corporate view" pattern.

The override fails open: if the matter resolver hiccups, or the assigned agent isn't tenant-allowed, the cascade falls through to step 4 — never 500s, never returns a non-entitled agent.

### 2. Sub-task runner uses the agent's system prompt (`cyrenza/workers/sub_task_runner.py`)

`_build_subtask_system_prompt(matter)` produces the system prompt for the cycle's LLM call:

* Loads the assigned agent from the registry singleton.
* Concatenates `agent.spec["system_prompt"]` with an `## ASYNC MAINTENANCE TASK` block (return JSON, bias minimal change, etc.).
* Falls back to the legacy generic prompt when the matter has no assigned agent or the agent isn't loadable.

The agent's domain expertise informs *what to write to the workplan* — closing items the specialist would close, flagging blockers the specialist would flag, recording decisions the specialist would record.

### 3. Initiative decider uses the agent's system prompt (`cyrenza/workers/initiative_decider.py`)

Same pattern. `_build_decider_system_prompt(matter)` prepends the agent's `system_prompt` and appends an `## INITIATIVE DECISION TASK` block.

The decider contract block now includes the line: *"Apply your own domain bar. A 48-hour deadline in your domain has specific stakes — use them."* That instruction is what makes the decision agent-aware. A litigation deadline within 48h is a different stake from a marketing-launch deadline within 48h, and the same generic decider can't reason about that. The specialist can.

## Reassignment

Three ways the assignment changes:

### Manual via PATCH endpoint

```
PATCH /v1/matters/{matter_id}
{
  "assigned_agent_id": "legal_corporate",
  "reason": "matter shifted from litigation posture to settlement and closing"
}
```

Validates the target agent exists in the registry and is enabled for the tenant; rejects 400 otherwise. Audit-logged via `ActivityLogRow` with action `matter_reassigned` and full prior/new/reason metadata.

### Drift suggestion

`cyrenza/matters/reassignment.py::suggest_matter_reassignment` walks recent `AgentConsultationRow` rows for the matter and flags when one secondary specialist dominates the delegation pattern.

Defaults: `window_days=7`, `min_consultations=5`, `dominance_threshold=0.60`. The signal returns a structured `ReassignmentSuggestion` (or `None` when no clean signal applies) which the matter detail endpoint surfaces as `reassignment_suggestion` in the response body. FE can render a soft prompt; the operator confirms via the PATCH endpoint.

The signal is **read-only** — it never reassigns automatically. Reassignment is always an explicit signal.

### Type-change-triggered

When a matter's nature evolves (a "litigation" matter becomes a settlement-and-closing exercise), the type can change on the `MatterRow` and the assigned agent re-resolves. Rare, manual operator action.

## What the tests lock

`tests/test_phase_h5_matter_ownership.py` (18 tests):

* Sub-task system prompt **uses** assigned agent's spec when present, **falls back** when no assignment, **falls back** when registry can't load the agent.
* Decider system prompt **uses** assigned agent's spec, includes the *"apply your own domain bar"* instruction, **falls back** for unassigned matters.
* Reassignment suggestion **silent below** min volume, **fires above** dominance threshold, **silent when no specialist dominates**, **excludes** consultations outside the window, **skips** self-consultations.
* PATCH endpoint **reassigns** to allowed agent, **rejects 400** for unknown agent, **404** for cross-tenant matter, **surfaces suggestion** on the matter detail.
* Resolver **pins** to matter's assigned agent, **honors explicit agent_id** as override, **honors `override_routing=True`** for per-turn switches, **falls through** when assigned agent is disabled tenant-wide.

## Migration story

No new migrations required — `MatterRow.assigned_agent_id` was already on the schema (Phase H Week 2, migration 074). H.5 is pure code: enforcement of a field that was previously stored-but-unenforced.

Pre-H.5 matters with `assigned_agent_id = NULL` keep working — the resolver falls through to the standard router; the sub-task runner uses the generic maintainer prompt; the decider uses the generic prompt. No backfill required. Ownership becomes durable on the next chat turn that resolves the matter (the existing first-touch flow at `pipeline/stream.py` line 827 sets `assigned_agent_id` on creation when null).

## What this changes for customers

Per the customer guide (`docs/customer/how-dynamic-agents-work.md`):

> "Aurora is `legal_litigation`'s matter."
>
> - You ask "where are we" — `legal_litigation` answers, reading the matter state, with its full system prompt and litigation-specific tool set.
> - A document lands in Aurora's vault — `legal_litigation` runs the async cycle, with its own prompt, deciding what (if anything) to update on the workplan.
> - The decider runs as `legal_litigation` too — the question becomes "as the litigation specialist owning this matter, is this worth surfacing now?" not "as a generic decider, should this be surfaced?"
> - If the document is actually a contract clause that wants corporate review, `legal_litigation` calls `delegate_agent("legal_corporate", ...)` like any agent can. The customer still sees one identity for the matter; the consultation appears as a `[CONSULT:...]` citation in the response.

## Operational notes

* The matter-pinned override is one of three reasons a routing decision can have `source="matter_pinned"` — it's distinguishable in audit and in `RouteDecision.source` distribution dashboards. A spike in `matter_pinned` routes is the healthy signal that customers are engaging matter-scoped chats.
* Reassignment suggestions surface on `GET /v1/matters/{id}` as `reassignment_suggestion: {...} | null`. FE should render this as a soft prompt only — never auto-confirm.
* The drift signal thresholds (`window_days=7`, `min_consultations=5`, `dominance_threshold=0.60`) are tunable per tenant via future config. Default is conservative — better to under-suggest than to over-suggest reassignment.
* The fallback paths (no assignment, agent not loadable, registry hiccup) are all tested and durable. A matter never gets stuck because of an ownership-resolution issue.
