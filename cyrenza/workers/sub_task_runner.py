"""Phase H Week 6 — bounded sub-task runner.

When a trigger fires for a matter, the async-work loop calls this
runner. The runner makes ONE bounded LLM call (Haiku-class, JSON
output, ≤ 60s wall, ≤ 1500 tokens) that reads the matter context +
the trigger and decides what (if anything) to update on the workplan,
and what (if anything) to surface to the user.

This is NOT a full agent loop. The agent doesn't run tools here. The
sub-task is *deciding what to write to the workplan*, not *doing the
work itself*. That's a deliberate scope choice for Phase H Week 6:

  * Heavy work (drafting, deep analysis, writing artifacts) belongs
    in the chat-turn surface, not in async cycles. Async cycles are
    for keeping the matter's state fresh between user touches.
  * Bounded LLM calls keep the cost envelope small (~$0.005/call) so
    the per-tenant async-work budget stays predictable.
  * The agent's "writing to the workplan" pattern is the same one the
    chat pipeline uses (via the ``update_matter_workplan`` tool), so
    one mental model, one write surface.

The structured output the runner expects:

```json
{
  "workplan_summary": "...",          // optional; replaces summary if set
  "workplan_next_move": "...",        // optional; replaces next_planned_move
  "decisions_to_add": [{...}],        // append-only
  "open_items_to_add_or_update": [...],
  "open_items_to_close": [...],
  "blockers_to_add_or_update": [...],
  "blockers_to_resolve": [...],
  "upcoming_deadlines_to_add_or_update": [...],
  "deadlines_to_remove": [...],
  "signals": {
    "blocker_resolved": false,
    "new_blocker_added": false,
    "new_decision": false,
    "deadline_within_48h": false
  },
  "proposed_user_message": null,      // null OR text for surfaced_now path
  "work_done_summary": "..."          // 1-2 sentences for the audit log
}
```

On any LLM failure (provider outage, JSON parse error, schema
mismatch), the runner returns a "no-op" :class:`_SubTaskResult` and
the initiative decider lands on ``silent_update``. Same fail-open
posture as the rest of the pipeline.
"""
from __future__ import annotations

import json
import re
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.matters import (
    WorkplanConflictError,
    WorkplanUpdate,
    load_or_create_workplan,
    load_workplan,
    update_workplan,
)
from cyrenza.matters.view import load_matter_view
from cyrenza.models import (
    AsyncWorkQueueRow,
    MatterRow,
    MatterWorkplanRow,
)
from cyrenza.workers.initiative_decider import _SubTaskResult

logger = structlog.get_logger(__name__)


_SUBTASK_MAINTENANCE_BLOCK = """\
## ASYNC MAINTENANCE TASK

You are running an async work cycle on the matter you own. A trigger
has fired (a vault upload, a connector sync, a watcher, a deadline
approaching, a delegation completing, etc). Read the trigger and the
matter's current state, and decide what (if anything) to update on
the workplan.

You are NOT doing the substantive work itself (drafting, analysis,
recommendations). That belongs in the chat surface. You are
**maintaining state**: closing items that are now done, adding
blockers that have appeared, recording decisions that have been
made, surfacing deadlines that have moved into proximity.

Bias toward minimal change. The default is to do nothing. Most
triggers do not require a workplan update.

Your output is JSON only — no commentary, no markdown fence, just
the JSON object. Schema:

```
{
  "workplan_summary":         null OR string,    // replaces summary
  "workplan_next_move":       null OR string,    // replaces next_planned_move
  "decisions_to_add":         [],                // append-only
  "open_items_to_add_or_update": [],
  "open_items_to_close":      [],                // list of item_ids
  "blockers_to_add_or_update":   [],
  "blockers_to_resolve":      [],                // list of blocker_ids
  "upcoming_deadlines_to_add_or_update": [],
  "deadlines_to_remove":      [],
  "signals": {
    "blocker_resolved":       false,
    "new_blocker_added":      false,
    "new_decision":           false,
    "deadline_within_48h":    false
  },
  "proposed_user_message":    null OR string,
  "work_done_summary":        string             // 1-2 sentences for audit
}
```

Each entry shape:
  decision:    {"decision_id": "...", "decision": "...", "rationale": "...", "made_at": "..."}
  open_item:   {"item_id": "...", "description": "...", "status": "open|blocked|in_progress|done|parked", ...}
  blocker:     {"blocker_id": "...", "description": "...", "since": "...", "source": "..."}
  deadline:    {"deadline_id": "...", "what": "...", "when_utc": "...", "source": "..."}

The signals are HOW you tell the initiative decider what kind of
update this is. Set them honestly:
  - blocker_resolved      → True only when this trigger genuinely unblocks something
  - new_blocker_added     → True only when this trigger introduces a new blocker
  - new_decision          → True only when this trigger reflects a genuine new decision
  - deadline_within_48h   → True only when an active deadline is within 48 hours

proposed_user_message is set ONLY when the trigger represents
something the user genuinely needs to know now. The decider has its
own bias-toward-silence rules; you only fill this when there's a
real reason. If unsure, leave it null.

work_done_summary is one or two sentences for the audit log. Be
specific: "Closed open item i_42 (deal-team brief delivered);
deadline 2026-05-28 still open" not "did stuff".

When the trigger doesn't warrant any workplan change, return all
fields empty / null / false and a one-line work_done_summary
explaining that no action was warranted.
"""


# Phase H.5 fallback prompt — used when a matter has no assigned agent,
# or when the assigned agent's spec can't be loaded. Pre-Phase-H.5 matters
# (and matters in tenants where the assigned agent has been disabled) keep
# working through this generic maintainer voice.
_SUBTASK_SYSTEM_PROMPT_FALLBACK = (
    "You are an async maintainer for a matter's workplan. "
    + _SUBTASK_MAINTENANCE_BLOCK
)


def _build_subtask_system_prompt(matter: MatterRow) -> str:
    """Phase H.5 — assemble the system prompt for a sub-task cycle.

    When the matter has an ``assigned_agent_id`` and that agent is loaded
    in the registry, prepend the agent's own ``system_prompt`` so the
    cycle runs with the specialist's voice + domain framing. The
    maintenance contract (return JSON, bias minimal change, etc.) is
    appended as a clearly-marked block so it never collides with the
    agent's own instructions.

    Falls back to the generic maintainer prompt when:
      * the matter has no assigned agent (legacy matter), or
      * the registry doesn't have the assigned agent loaded (the agent
        was disabled tenant-wide between assignment and this cycle).

    Both paths are durable: the cycle never crashes on a missing-agent
    case; quality just gracefully degrades to the generic voice.
    """
    if not matter.assigned_agent_id:
        return _SUBTASK_SYSTEM_PROMPT_FALLBACK
    try:
        from cyrenza.agents.registry import get_registry
        registry = get_registry()
        agent = registry.get(matter.assigned_agent_id)
    # rationale: best-effort agent load; sub-task must run even when
    # registry/spec lookup fails so the matter doesn't get stuck
    except Exception:
        agent = None
    if agent is None:
        return _SUBTASK_SYSTEM_PROMPT_FALLBACK

    agent_prompt = (agent.spec.get("system_prompt") or "").strip()
    if not agent_prompt:
        return _SUBTASK_SYSTEM_PROMPT_FALLBACK

    return agent_prompt + "\n\n" + _SUBTASK_MAINTENANCE_BLOCK


# Bound the LLM output so a runaway response doesn't blow the budget.
_SUBTASK_MAX_TOKENS = 1500


async def run_sub_task(
    *,
    item: AsyncWorkQueueRow,
    matter: MatterRow,
    workplan: MatterWorkplanRow | None,
    db: AsyncSession,
) -> _SubTaskResult:
    """One async work cycle's sub-task.

    1. Build the user-message context bundle.
    2. Call the standard-tier LLM with structured-output prompt.
    3. Parse + validate.
    4. Apply workplan updates (if any) via update_workplan with
       optimistic locking.
    5. Compute the :class:`_SubTaskResult` for the initiative decider.

    Failures degrade to a no-op result + silent_update downstream.
    """
    # 1. Build context.
    user_msg = await _build_subtask_user_message(
        item=item, matter=matter, workplan=workplan, db=db,
    )

    # 2. Call LLM. On failure, return no-op so downstream lands on silent_update.
    # Phase H.5 — system prompt comes from the matter's assigned agent
    # so the async cycle runs with the specialist's voice + domain framing.
    system_prompt = _build_subtask_system_prompt(matter)
    raw = await _call_subtask_llm(
        user_msg,
        system_prompt=system_prompt,
        tenant_id=matter.tenant_id,
        matter_id=matter.id,
        db=db,
    )
    if raw is None:
        return _SubTaskResult(
            work_done_summary=(
                "Async sub-task LLM unavailable; matter state unchanged."
            ),
            workplan_changed=False,
        )

    # 3. Parse + validate.
    parsed = _parse_subtask_response(raw)
    if parsed is None:
        return _SubTaskResult(
            work_done_summary=(
                "Async sub-task response failed schema validation; "
                "matter state unchanged."
            ),
            workplan_changed=False,
        )

    # 4. Apply workplan updates (if any).
    workplan_changed = await _apply_workplan_updates(
        matter=matter, parsed=parsed, db=db,
    )

    # 5. Compute signals for the decider.
    signals = parsed.get("signals") or {}
    return _SubTaskResult(
        work_done_summary=str(
            parsed.get("work_done_summary") or
            f"Async sub-task processed trigger {item.trigger_kind}."
        )[:600],
        workplan_changed=workplan_changed,
        blocker_resolved=bool(signals.get("blocker_resolved")),
        new_blocker_added=bool(signals.get("new_blocker_added")),
        new_decision=bool(signals.get("new_decision")),
        deadline_within_48h=bool(signals.get("deadline_within_48h")),
        proposed_user_message=parsed.get("proposed_user_message") or None,
    )


# =============================================================================
# Context bundle
# =============================================================================


async def _build_subtask_user_message(
    *,
    item: AsyncWorkQueueRow,
    matter: MatterRow,
    workplan: MatterWorkplanRow | None,
    db: AsyncSession,
) -> str:
    """Compact context bundle for the sub-task LLM. Short — the
    decider gets called separately and reads its own context."""
    view = await load_matter_view(matter=matter, db=db)
    lines = [
        f"## Matter\n{matter.name} ({matter.entity_type}: {matter.entity_id})",
        f"Status: {matter.status}, priority: {matter.priority}",
        f"\n## Trigger\nkind: {item.trigger_kind}",
    ]
    if item.trigger_payload:
        lines.append(f"payload: {json.dumps(item.trigger_payload)[:600]}")

    if workplan and workplan.summary:
        lines.append(f"\n## Current workplan summary\n{workplan.summary[:800]}")
    if workplan and workplan.next_planned_move:
        lines.append(
            f"\n## Next planned move\n{workplan.next_planned_move[:400]}"
        )
    if workplan and workplan.open_items:
        lines.append("\n## Open items")
        for oi in workplan.open_items[:10]:
            if isinstance(oi, dict):
                lines.append(
                    f"  - [{oi.get('item_id', '?')}] "
                    f"{(oi.get('description') or '')[:120]} "
                    f"({oi.get('status', 'open')})"
                )
    if workplan and workplan.blockers:
        lines.append("\n## Blockers")
        for b in workplan.blockers[:5]:
            if isinstance(b, dict):
                lines.append(
                    f"  - [{b.get('blocker_id', '?')}] "
                    f"{(b.get('description') or '')[:120]}"
                )
    if workplan and workplan.upcoming_deadlines:
        lines.append("\n## Upcoming deadlines")
        for d in workplan.upcoming_deadlines[:5]:
            if isinstance(d, dict):
                lines.append(
                    f"  - [{d.get('deadline_id', '?')}] "
                    f"{(d.get('what') or '')[:120]} "
                    f"({d.get('when_utc', '')})"
                )

    if view.recent_artifacts:
        lines.append(f"\n## Recent artifacts ({len(view.recent_artifacts)})")
        for a in view.recent_artifacts[:5]:
            lines.append(f"  - [{a.artifact_id}] {a.title} ({a.format})")

    lines.append(
        "\nReturn the JSON object now. No commentary, no markdown fence."
    )
    return "\n".join(lines)


# =============================================================================
# LLM call + parsing
# =============================================================================


async def _call_subtask_llm(
    user_msg: str,
    *,
    system_prompt: str,
    tenant_id: str,
    matter_id: str,
    db: AsyncSession,
) -> str | None:
    """Call the standard-tier LLM with the sub-task prompt. Returns
    the raw response text, or ``None`` on any failure (provider
    outage, import error, etc.).

    Phase H.5 — ``system_prompt`` is assembled by ``_build_subtask_system_prompt``;
    when the matter has an assigned agent, it carries that agent's
    full ``system_prompt`` followed by the maintenance contract block.
    The fallback (generic maintainer) is used only when no assigned
    agent is available.

    Phase H Week 10 — token usage from this call is tagged on
    UsageEventRow with ``source='async_work'`` so the per-tenant
    async-cost endpoint reports real billing. The tagging write is
    best-effort; a failure swallows + logs without breaking the cycle.
    """
    try:
        from cyrenza.billing.usage import record_async_work_usage
        from cyrenza.llm.providers import BlockDelta, MessageEnd, get_provider
        from cyrenza.llm.registry import resolve_model

        model = resolve_model("standard")
        provider = get_provider(model.provider)

        raw = ""
        input_tokens = 0
        output_tokens = 0
        async for ev in provider.stream_with_fallback(
            messages=[{"role": "user", "content": user_msg}],
            model=model.model_id,
            system=system_prompt,
            max_tokens=_SUBTASK_MAX_TOKENS,
            temperature=0.0,
        ):
            if isinstance(ev, BlockDelta) and ev.delta_type == "text_delta":
                raw += ev.text
            elif isinstance(ev, MessageEnd):
                input_tokens = int(getattr(ev, "input_tokens", 0) or 0)
                output_tokens = int(getattr(ev, "output_tokens", 0) or 0)

        # Tag usage to billing — async-work source.
        await record_async_work_usage(
            tenant_id=tenant_id,
            matter_id=matter_id,
            role="sub_task",
            model_id=model.model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            db=db,
        )
        return raw.strip() or None
    # rationale: async sub-task is bounded best-effort; LLM failures
    # must degrade to a no-op result so the matter doesn't get stuck
    except Exception as exc:
        logger.debug(
            "phase_h_subtask_llm_failed",
            error=str(exc)[:200],
        )
        return None


def _parse_subtask_response(raw: str) -> dict[str, Any] | None:
    """Parse the LLM's JSON response. Returns ``None`` on parse error
    or schema mismatch (caller treats as no-op)."""
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    return data


# =============================================================================
# Workplan write
# =============================================================================


async def _apply_workplan_updates(
    *, matter: MatterRow, parsed: dict[str, Any], db: AsyncSession,
) -> bool:
    """If the LLM emitted any workplan changes, write them via
    :func:`update_workplan` with optimistic locking. Returns True iff a
    workplan write actually happened (the LLM emitted at least one
    non-empty field)."""
    has_change = (
        parsed.get("workplan_summary") is not None
        or parsed.get("workplan_next_move") is not None
        or _nonempty(parsed.get("decisions_to_add"))
        or _nonempty(parsed.get("open_items_to_add_or_update"))
        or _nonempty(parsed.get("open_items_to_close"))
        or _nonempty(parsed.get("blockers_to_add_or_update"))
        or _nonempty(parsed.get("blockers_to_resolve"))
        or _nonempty(parsed.get("upcoming_deadlines_to_add_or_update"))
        or _nonempty(parsed.get("deadlines_to_remove"))
    )
    if not has_change:
        return False

    # Make sure the workplan row exists.
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id=matter.tenant_id, db=db,
    )

    update_payload = WorkplanUpdate(
        summary=parsed.get("workplan_summary"),
        next_planned_move=parsed.get("workplan_next_move"),
        decisions=parsed.get("decisions_to_add") or None,
        open_items=parsed.get("open_items_to_add_or_update") or None,
        blockers=parsed.get("blockers_to_add_or_update") or None,
        upcoming_deadlines=parsed.get("upcoming_deadlines_to_add_or_update") or None,
        remove_open_item_ids=parsed.get("open_items_to_close") or [],
        remove_blocker_ids=parsed.get("blockers_to_resolve") or [],
        remove_deadline_ids=parsed.get("deadlines_to_remove") or [],
    )

    # One retry on conflict. Second conflict surfaces as a soft-failure
    # (workplan stays at the prior revision; the audit row records that
    # the write didn't land).
    for attempt in (1, 2):
        current = await load_workplan(matter.id, db=db)
        if current is None:
            return False
        try:
            await update_workplan(
                matter_id=matter.id,
                expected_revision=current.revision,
                update_payload=update_payload,
                db=db,
            )
            return True
        except WorkplanConflictError:
            if attempt == 2:
                logger.warning(
                    "phase_h_subtask_workplan_double_conflict",
                    matter_id=matter.id,
                )
                return False
            continue
    return False


def _nonempty(value: Any) -> bool:
    return bool(value)


__all__ = ["run_sub_task"]
