"""Phase H Week 5 — initiative decider.

The single most important new component in Phase H. After every async
work cycle, this decides what the agent does with the result:

  * ``surfaced_now``      — interrupt the user; this matters now
  * ``queued_for_brief``  — useful but not urgent; daily brief
  * ``silent_update``     — workplan changed; nothing for the user
  * ``escalated``         — needs human or another agent's attention
  * ``parked``            — re-evaluate later (quiet hours, cap hit)

The decision is made by an LLM (standard-tier Haiku-class) reading the
matter's workplan + the trigger + the work-done summary + recent
initiative history, against a "high bar" prompt that defaults to
quiet. Spam (over-surfacing) is the default failure mode of any
proactive system; the decider is biased toward silence.

Hard rules run first (quiet hours, daily cap, async disabled, matter
paused) — when any apply, we short-circuit to ``parked`` without
spending an LLM call. Soft signals (materiality, blocker resolution,
deadline proximity) go to the LLM.

Cost target: ~$0.005 per call. With ≤ 5 cycles per matter per day on
a busy matter, this is ~$0.03/matter/day. Within the per-tenant
async-work budget envelope.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    AgentInitiativeDecisionRow,
    MatterRow,
    MatterWorkplanRow,
)

logger = structlog.get_logger(__name__)


InitiativeAction = Literal[
    "surfaced_now",
    "queued_for_brief",
    "silent_update",
    "escalated",
    "parked",
]
SurfaceChannel = Literal[
    "in_app",
    "email",
    "slack",
    "next_conversation",
]


@dataclass
class InitiativeDecision:
    """Output of :func:`decide_initiative`. The async worker uses this
    to know what to do with the work cycle's result."""

    action: InitiativeAction
    reason: str  # one-sentence rationale; goes into the audit log
    channel: SurfaceChannel | None = None
    message: str | None = None  # the user-facing message if surfaced
    confidence: float = 0.0  # 0..1, for tuning later


@dataclass
class _SubTaskResult:
    """The minimum shape the work loop passes to ``decide_initiative``.
    Mirrors what the sub-task runner produces — a structured summary of
    what it did, not the full LLM trace."""
    work_done_summary: str
    workplan_changed: bool
    blocker_resolved: bool = False
    new_blocker_added: bool = False
    new_decision: bool = False
    deadline_within_48h: bool = False
    proposed_user_message: str | None = None


async def decide_initiative(
    *,
    matter: MatterRow,
    workplan: MatterWorkplanRow | None,
    trigger_kind: str,
    trigger_payload: dict[str, Any],
    sub_task_result: _SubTaskResult,
    db: AsyncSession,
    now: datetime | None = None,
) -> InitiativeDecision:
    """Run the full initiative-decision pipeline.

    Order:
      1. Hard rules (no LLM call):
         - matter.async_work_enabled is False        → parked
         - matter.proactive_surfacing_enabled is False  → silent_update
         - matter is paused / closed                 → parked
         - quiet hours active for this tenant + not urgent → parked
         - daily message cap hit for this matter     → queued_for_brief
      2. Trivial outcomes (no LLM call):
         - sub_task didn't change the workplan AND trigger isn't
           materially blocker-resolving / deadline-related → silent_update
      3. Soft rules — when the soft signals strongly indicate
         surface_now without ambiguity (e.g. blocker resolved AND
         deadline within 48h), short-circuit to surface_now without
         the LLM. Saves cost on the most common positive case.
      4. Otherwise: LLM call (standard tier) reads the full context
         and decides. The LLM is instructed to bias toward silence.
    """
    now = now or datetime.now(timezone.utc)

    # ------- 1. Hard rules ----------------------------------------------
    if not matter.async_work_enabled:
        return InitiativeDecision(
            action="parked",
            reason="matter.async_work_enabled is False",
        )
    if matter.status not in ("active",):
        return InitiativeDecision(
            action="parked",
            reason=f"matter.status is {matter.status!r} (not active)",
        )

    # Daily message cap — count surfaces in the last 24h for this matter.
    if matter.proactive_surfacing_enabled:
        cap_hit = await _is_daily_cap_hit(
            matter=matter, db=db, now=now,
        )
        if cap_hit:
            return InitiativeDecision(
                action="queued_for_brief",
                reason=(
                    f"daily proactive-message cap "
                    f"({matter.max_proactive_messages_per_day}) hit"
                ),
            )
    else:
        # Surfacing globally disabled for this matter — silent update.
        return InitiativeDecision(
            action="silent_update",
            reason="matter.proactive_surfacing_enabled is False",
        )

    # Quiet hours — only block surfacing when no urgent signal applies.
    if _in_quiet_hours(matter=matter, now=now):
        if not (
            sub_task_result.deadline_within_48h
            or sub_task_result.new_blocker_added
        ):
            return InitiativeDecision(
                action="parked",
                reason=(
                    "in quiet hours and no urgent signal "
                    "(deadline / new blocker)"
                ),
            )

    # ------- 2. Trivial outcomes ---------------------------------------
    if (
        not sub_task_result.workplan_changed
        and not sub_task_result.blocker_resolved
        and not sub_task_result.deadline_within_48h
        and trigger_kind not in {"deadline_proximity", "delegation_complete"}
    ):
        return InitiativeDecision(
            action="silent_update",
            reason=(
                "sub-task did not change the workplan and trigger is "
                "not material"
            ),
        )

    # ------- 3. Soft-rule shortcut -------------------------------------
    # Strong positive signal: a blocker resolved AND a deadline is near
    # — high-value surface, no ambiguity.
    if (
        sub_task_result.blocker_resolved
        and sub_task_result.deadline_within_48h
    ):
        return InitiativeDecision(
            action="surfaced_now",
            reason=(
                "blocker resolved with a deadline within 48h — "
                "high-value, time-sensitive update"
            ),
            channel="in_app",
            message=sub_task_result.proposed_user_message,
            confidence=0.95,
        )

    # Strong negative signal: only a new decision was recorded with no
    # other change — informational, queue for brief.
    if (
        sub_task_result.new_decision
        and not sub_task_result.blocker_resolved
        and not sub_task_result.new_blocker_added
        and not sub_task_result.deadline_within_48h
    ):
        return InitiativeDecision(
            action="queued_for_brief",
            reason="new decision recorded with no other change",
        )

    # ------- 4. LLM decider (the judgment call) -------------------------
    return await _llm_decide(
        matter=matter,
        workplan=workplan,
        trigger_kind=trigger_kind,
        trigger_payload=trigger_payload,
        sub_task_result=sub_task_result,
        db=db,
    )


# =============================================================================
# Hard-rule helpers
# =============================================================================


async def _is_daily_cap_hit(
    *, matter: MatterRow, db: AsyncSession, now: datetime,
) -> bool:
    """Returns True if the matter has surfaced ``max_proactive_messages_per_day``
    times in the rolling 24h window ending now."""
    cutoff = now - timedelta(hours=24)
    stmt = (
        select(func.count())
        .select_from(AgentInitiativeDecisionRow)
        .where(AgentInitiativeDecisionRow.matter_id == matter.id)
        .where(AgentInitiativeDecisionRow.tenant_id == matter.tenant_id)
        .where(AgentInitiativeDecisionRow.decision == "surfaced_now")
        .where(AgentInitiativeDecisionRow.created_at >= cutoff)
    )
    result = await db.execute(stmt)
    count = int(result.scalar() or 0)
    return count >= int(matter.max_proactive_messages_per_day or 0)


def _in_quiet_hours(*, matter: MatterRow, now: datetime) -> bool:
    """Returns True if the current UTC hour falls inside the matter's
    configured quiet-hours window. ``start`` is inclusive; ``end`` is
    exclusive. Wraps midnight cleanly (start=22, end=6 covers 22-23 +
    0-5)."""
    start = matter.quiet_hours_start_utc
    end = matter.quiet_hours_end_utc
    if start is None or end is None:
        return False
    h = now.hour
    if start == end:
        return False
    if start < end:
        return start <= h < end
    # Wrap-around: e.g., 22 → 6
    return h >= start or h < end


# =============================================================================
# LLM decider
# =============================================================================


_DECIDER_CONTRACT_BLOCK = """\
## INITIATIVE DECISION TASK

You just ran an async work cycle on a matter you own. Decide what
to do with the result. You have five choices, in roughly increasing
intrusiveness:

  silent_update    — the workplan changed but there's nothing for the
                     user to act on. Default for routine updates.
  queued_for_brief — useful but not urgent. Goes into the user's daily
                     brief alongside other matter updates.
  surfaced_now     — the user genuinely needs to know now. Use a high
                     bar: a blocker you flagged earlier just resolved
                     AND there's a downstream action; a deadline within
                     48h has new information that changes the path;
                     a material adverse change in the matter; a prior
                     decision needs revisiting based on new information.
  escalated        — you're stuck and need human or another agent's
                     attention (compliance issue, beyond license scope,
                     partner-level decision).
  parked           — defer the call (the hard-rule layer handles most
                     parked cases before you see the input; surface
                     this only if you specifically want to defer a
                     decision you could otherwise make).

Spam is the default failure mode of any proactive system. Bias toward
silence: when in doubt, prefer ``silent_update`` over
``queued_for_brief`` over ``surfaced_now``. Senior practitioners
notice when a tool wakes them up unnecessarily; they thank the tool
that doesn't.

Apply your own domain bar. A 48-hour deadline in your domain has
specific stakes — use them. The decision should reflect what a
senior practitioner in your specialty would consider worth a
client's attention right now, not a generic "update" threshold.

Return a JSON object with these keys:
  action          — one of the five above
  reason          — one sentence rationale (audit-trail material)
  channel         — null OR one of: in_app | email | slack | next_conversation
                    (only set when action == surfaced_now)
  message         — null OR the proactive message text to send the
                    user (only set when action == surfaced_now and
                    channel is set)
  confidence      — float 0..1, your read on how clearly the right
                    answer is the action you chose
"""


# Phase H.5 fallback — used when a matter has no assigned agent or
# the agent's spec can't be loaded. Keeps the decider working with
# the generic bias-toward-silence voice.
_LLM_SYSTEM_PROMPT_FALLBACK = (
    "You decide what an agent should do with the result of an async "
    "work cycle on a matter. " + _DECIDER_CONTRACT_BLOCK
)


def _build_decider_system_prompt(matter: MatterRow) -> str:
    """Phase H.5 — assemble the system prompt for the decider call.

    When the matter has an ``assigned_agent_id`` and that agent is loaded
    in the registry, prepend the agent's own ``system_prompt`` so the
    decision is made *as that specialist*, with that specialist's
    domain bar. The decider contract block is appended after, framing
    the structured-output task without colliding with the agent's
    instructions.

    Falls back to the generic decider prompt when:
      * the matter has no assigned agent (legacy matter), or
      * the registry doesn't have the assigned agent loaded.
    """
    if not matter.assigned_agent_id:
        return _LLM_SYSTEM_PROMPT_FALLBACK
    try:
        from cyrenza.agents.registry import get_registry
        registry = get_registry()
        agent = registry.get(matter.assigned_agent_id)
    # rationale: best-effort agent load; decider must run even when
    # registry lookup fails so the matter doesn't get stuck
    except Exception:
        agent = None
    if agent is None:
        return _LLM_SYSTEM_PROMPT_FALLBACK
    agent_prompt = (agent.spec.get("system_prompt") or "").strip()
    if not agent_prompt:
        return _LLM_SYSTEM_PROMPT_FALLBACK
    return agent_prompt + "\n\n" + _DECIDER_CONTRACT_BLOCK


async def _llm_decide(
    *,
    matter: MatterRow,
    workplan: MatterWorkplanRow | None,
    trigger_kind: str,
    trigger_payload: dict[str, Any],
    sub_task_result: _SubTaskResult,
    db: AsyncSession,
) -> InitiativeDecision:
    """Call the standard-tier LLM with the matter context + sub-task
    result; parse the response into an :class:`InitiativeDecision`.

    On any failure (provider outage, parse error), default to
    ``silent_update`` — the safe default. The audit log records the
    failure so we can see how often this happens.

    Phase H Week 10 — token usage from this call is tagged on
    UsageEventRow with ``source='async_work'`` and ``role='initiative_decider'``
    so the per-tenant async-cost endpoint reports real billing.
    """
    try:
        from cyrenza.llm.providers import BlockDelta, MessageEnd, get_provider
        from cyrenza.llm.registry import resolve_model
    # rationale: background worker best-effort; failure logged + the scheduler picks the work up on the next tick
    except Exception:
        logger.debug("phase_h_initiative_llm_unavailable")
        return InitiativeDecision(
            action="silent_update",
            reason="LLM provider not available; defaulted to silent_update",
        )

    user_msg = _build_decider_user_message(
        matter=matter, workplan=workplan,
        trigger_kind=trigger_kind, trigger_payload=trigger_payload,
        sub_task_result=sub_task_result,
    )
    # Phase H.5 — system prompt carries the assigned agent's voice +
    # domain framing so the decision applies the right specialist's bar.
    system_prompt = _build_decider_system_prompt(matter)
    input_tokens = 0
    output_tokens = 0
    model_id_used: str | None = None
    try:
        model = resolve_model("standard")
        model_id_used = model.model_id
        provider = get_provider(model.provider)
        raw = ""
        async for ev in provider.stream_with_fallback(
            messages=[{"role": "user", "content": user_msg}],
            model=model.model_id,
            system=system_prompt,
            max_tokens=300,
            temperature=0.0,
        ):
            if isinstance(ev, BlockDelta) and ev.delta_type == "text_delta":
                raw += ev.text
            elif isinstance(ev, MessageEnd):
                input_tokens = int(getattr(ev, "input_tokens", 0) or 0)
                output_tokens = int(getattr(ev, "output_tokens", 0) or 0)
        decision = _parse_decider_response(raw)
    # rationale: background worker best-effort; failure logged + the scheduler picks the work up on the next tick
    except Exception as exc:
        logger.warning(
            "phase_h_initiative_llm_failed",
            matter_id=matter.id,
            trigger_kind=trigger_kind,
            error=str(exc)[:200],
        )
        decision = InitiativeDecision(
            action="silent_update",
            reason=f"LLM decider failed: {str(exc)[:120]}",
        )

    # Tag billing if we got a successful stream (input/output tokens > 0).
    # Failures before the first token won't have a model_id — skip.
    if model_id_used and (input_tokens > 0 or output_tokens > 0):
        try:
            from cyrenza.billing.usage import record_async_work_usage
            await record_async_work_usage(
                tenant_id=matter.tenant_id,
                matter_id=matter.id,
                role="initiative_decider",
                model_id=model_id_used,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                db=db,
            )
        # rationale: billing best-effort; never break decider on usage write fail
        except Exception:
            pass

    return decision


def _build_decider_user_message(
    *,
    matter: MatterRow,
    workplan: MatterWorkplanRow | None,
    trigger_kind: str,
    trigger_payload: dict[str, Any],
    sub_task_result: _SubTaskResult,
) -> str:
    """Construct the user-message body for the decider LLM. Keep it
    short — bullet points + the most-recent state, not the full
    workplan."""
    parts: list[str] = [
        f"Matter: {matter.name} ({matter.entity_type}: {matter.entity_id})",
        f"Status: {matter.status}",
        f"Trigger: {trigger_kind}",
    ]
    if trigger_payload:
        parts.append(f"Trigger payload: {trigger_payload}")
    if workplan:
        if workplan.summary:
            parts.append(f"Current state: {workplan.summary[:400]}")
        if workplan.next_planned_move:
            parts.append(f"Next planned move: {workplan.next_planned_move[:300]}")
        if workplan.blockers:
            blocker_names = [
                b.get("description", "") for b in workplan.blockers[:5]
                if isinstance(b, dict)
            ]
            parts.append(f"Active blockers: {blocker_names}")

    parts.append(
        f"\nSub-task done this cycle: {sub_task_result.work_done_summary[:600]}"
    )
    parts.append(f"Workplan changed: {sub_task_result.workplan_changed}")
    parts.append(f"Blocker resolved this cycle: {sub_task_result.blocker_resolved}")
    parts.append(f"New blocker added this cycle: {sub_task_result.new_blocker_added}")
    parts.append(f"Deadline within 48h: {sub_task_result.deadline_within_48h}")
    if sub_task_result.proposed_user_message:
        parts.append(
            f"\nProposed user-facing message (if you choose surfaced_now): "
            f"{sub_task_result.proposed_user_message[:500]}"
        )
    parts.append("\nReturn the JSON object now.")
    return "\n".join(parts)


def _parse_decider_response(raw: str) -> InitiativeDecision:
    """Parse the LLM's JSON response. On any parse failure, default to
    silent_update — same fail-open posture as everywhere else in the
    pipeline."""
    import json
    import re

    text = raw.strip()
    # Strip an optional markdown fence.
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return InitiativeDecision(
            action="silent_update",
            reason="initiative decider response was not valid JSON",
        )

    action = data.get("action", "silent_update")
    if action not in (
        "silent_update", "queued_for_brief", "surfaced_now",
        "escalated", "parked",
    ):
        action = "silent_update"

    return InitiativeDecision(
        action=action,
        reason=str(data.get("reason") or "")[:500],
        channel=data.get("channel") or None,
        message=data.get("message") or None,
        confidence=float(data.get("confidence") or 0.0),
    )


__all__ = [
    "InitiativeAction",
    "InitiativeDecision",
    "SurfaceChannel",
    "decide_initiative",
]
