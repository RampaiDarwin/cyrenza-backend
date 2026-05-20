"""Phase H.6 — followup-message runner.

Three trigger kinds land here:

  * ``multi_stage_followup``   — Stage N (N >= 2) of a plan the agent
                                  declared inline as ``[PLAN:multi_stage:N]``.
  * ``incomplete_followup``    — the agent committed to deliver more
                                  once external data arrives
                                  (``[INCOMPLETE: waiting_on:...]``).
  * ``re_evaluate``            — the user / FE asked to re-run the
                                  parent agent against the *current*
                                  matter state (the staleness path).

All three produce one threaded assistant ``MessageRow`` in the same
conversation as the parent, with ``parent_message_id`` set + the
appropriate ``stage_index`` / ``audience`` / ``followup_status``.

The agent invocation runs as the matter's assigned agent (Phase H.5)
with the matter state block in the system prompt. The user-message
content is the original user turn (for re-evaluate) or the stage /
incomplete description (for plan / incomplete) so the agent has the
right framing.

Failures degrade to a brief explanatory follow-on rather than crashing
the worker — the user gets *something* even when the upstream call
fails, with the failure mode visible.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.matters import (
    load_matter_view,
    load_workplan,
    render_matter_state_block,
)
from cyrenza.models import (
    AsyncWorkQueueRow,
    ConversationRow,
    MatterRow,
    MessageRow,
)

logger = structlog.get_logger(__name__)


_FOLLOWUP_MAX_TOKENS = 2000


async def run_followup_message(
    *,
    item: AsyncWorkQueueRow,
    matter: MatterRow,
    db: AsyncSession,
) -> MessageRow | None:
    """Produce a threaded follow-on assistant message for one queued
    follow-on item. Returns the persisted ``MessageRow`` (or None on
    a hard failure that we couldn't recover from).

    The runner is best-effort: on LLM outage / parse failure / missing
    parent message, it writes a minimal "the follow-on couldn't be
    delivered, here's why" message rather than leaving the user with a
    permanently 'pending' badge."""
    payload = item.trigger_payload or {}
    parent_id = payload.get("parent_message_id")
    conversation_id = payload.get("conversation_id")
    if not parent_id or not conversation_id:
        logger.warning(
            "phase_h6_followup_missing_parent",
            queue_item_id=item.id,
            trigger_kind=item.trigger_kind,
        )
        return None

    parent = await db.get(MessageRow, parent_id)
    if parent is None or parent.tenant_id != item.tenant_id:
        logger.warning(
            "phase_h6_followup_parent_missing_or_wrong_tenant",
            queue_item_id=item.id,
            parent_id=parent_id,
        )
        return None

    conversation = await db.get(ConversationRow, conversation_id)
    if conversation is None or conversation.tenant_id != item.tenant_id:
        logger.warning(
            "phase_h6_followup_conversation_missing",
            queue_item_id=item.id,
            conversation_id=conversation_id,
        )
        return None

    # Build the user-message frame for the follow-on call.
    user_msg_text = _build_followup_user_message(
        item=item, parent=parent, payload=payload, matter=matter, db=db,
    )
    user_msg_text = await _maybe_await(user_msg_text)

    # Build the system prompt — assigned-agent voice + fresh matter state.
    system_prompt = await _build_followup_system_prompt(
        matter=matter, db=db,
    )

    # Call the LLM (best-effort — degrades to an explanatory note on
    # any failure so the user always sees an outcome).
    body, input_tokens, output_tokens, model_id = await _call_followup_llm(
        system_prompt=system_prompt,
        user_msg=user_msg_text,
    )

    # Tag billing — async-work source.
    if input_tokens > 0 or output_tokens > 0:
        try:
            from cyrenza.billing.usage import record_async_work_usage
            await record_async_work_usage(
                tenant_id=item.tenant_id,
                matter_id=matter.id,
                role=f"followup:{item.trigger_kind}",
                model_id=model_id or "unknown",
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                db=db,
            )
        # rationale: best-effort billing tag; never break followup
        # delivery on a usage write
        except Exception:
            pass

    # Stamp the matter's current revision so the follow-on inherits the
    # same staleness contract as a regular response.
    workplan = await load_workplan(matter.id, db=db)
    matter_revision = (
        int(workplan.revision) if workplan is not None else None
    )

    # Compute next sequence + idempotency for the follow-on row.
    next_seq = (conversation.message_count or 0) + 1
    audience = payload.get("audience")
    stage_index = payload.get("stage_index")

    followup_msg = MessageRow(
        id=str(uuid.uuid4()),
        conversation_id=conversation.id,
        tenant_id=item.tenant_id,
        role="assistant",
        content=body,
        agent_id=parent.agent_id,
        model=model_id,
        sequence=next_seq,
        token_count=output_tokens,
        parent_message_id=parent.id,
        stage_index=stage_index if isinstance(stage_index, int) else None,
        audience=audience,
        matter_revision_at_write=matter_revision,
        metadata_={
            "followup_trigger_kind": item.trigger_kind,
            "followup_queue_item_id": item.id,
            "agent_id": parent.agent_id,
            "agent_name": parent.metadata_.get("agent_name")
                if parent.metadata_ else None,
            "industry": parent.metadata_.get("industry")
                if parent.metadata_ else None,
        },
    )
    db.add(followup_msg)
    conversation.message_count = next_seq

    # Update the parent's followup_status. For multi-stage plans the
    # parent stays 'pending' until every promised stage has landed; for
    # re_evaluate / incomplete the single follow-on satisfies the
    # commitment.
    if item.trigger_kind in ("re_evaluate", "incomplete_followup"):
        await db.execute(
            update(MessageRow)
            .where(MessageRow.id == parent.id)
            .values(followup_status="delivered")
        )
    elif item.trigger_kind == "multi_stage_followup":
        # If no more queue items reference this parent, mark delivered.
        remaining_stmt = (
            select(AsyncWorkQueueRow)
            .where(AsyncWorkQueueRow.tenant_id == item.tenant_id)
            .where(AsyncWorkQueueRow.trigger_kind == "multi_stage_followup")
            .where(AsyncWorkQueueRow.status.in_(("queued", "claimed", "in_progress")))
            .where(AsyncWorkQueueRow.id != item.id)
        )
        remaining = (await db.execute(remaining_stmt)).scalars().all()
        still_pending_for_parent = any(
            (r.trigger_payload or {}).get("parent_message_id") == parent.id
            for r in remaining
        )
        if not still_pending_for_parent:
            await db.execute(
                update(MessageRow)
                .where(MessageRow.id == parent.id)
                .values(followup_status="delivered")
            )

    await db.flush()
    return followup_msg


# =============================================================================
# Prompt assembly
# =============================================================================


async def _build_followup_system_prompt(
    *, matter: MatterRow, db: AsyncSession,
) -> str:
    """Same shape as the chat system prompt — assigned agent's voice +
    fresh matter state block. The follow-on is in the same conversation
    so identity must match."""
    # Assigned-agent voice (Phase H.5).
    agent_prompt = ""
    if matter.assigned_agent_id:
        try:
            from cyrenza.agents.registry import get_registry
            agent = get_registry().get(matter.assigned_agent_id)
            if agent is not None:
                agent_prompt = (
                    agent.spec.get("system_prompt") or ""
                ).strip()
        # rationale: agent-spec lookup best-effort; followup must run
        # even when registry can't load the agent
        except Exception:
            pass
    if not agent_prompt:
        agent_prompt = (
            "You are the agent assigned to this matter. Continue the "
            "engagement with the same voice + domain framing your prior "
            "responses on this matter used."
        )

    # Fresh matter state.
    view = await load_matter_view(matter=matter, db=db)
    state_block = render_matter_state_block(view)

    return (
        f"{agent_prompt}\n\n"
        f"## FOLLOW-ON DELIVERY\n"
        f"You are producing a threaded follow-on to a prior response. "
        f"Read the FOLLOW-ON CONTEXT below for what you committed to "
        f"deliver. Read the CURRENT MATTER STATE for what's true now. "
        f"Be concise — one focused message, not a fresh full turn. "
        f"If circumstances changed since the parent response, name the "
        f"change at the top.\n\n"
        f"{state_block}"
    )


async def _build_followup_user_message(
    *,
    item: AsyncWorkQueueRow,
    parent: MessageRow,
    payload: dict[str, Any],
    matter: MatterRow,
    db: AsyncSession,
) -> str:
    """Frame the follow-on task as a user message so the LLM treats it
    as a continuation, not a fresh turn. Different framings per
    trigger kind keep the agent's intent crisp."""
    parent_excerpt = (parent.content or "")[:1500]
    if item.trigger_kind == "multi_stage_followup":
        stage_idx = payload.get("stage_index", "?")
        desc = payload.get("stage_description", "")
        eta_label = payload.get("eta_label", "")
        return (
            f"## FOLLOW-ON CONTEXT\n"
            f"This is Stage {stage_idx} of the multi-stage plan you "
            f"declared. The parent response said you'd deliver this "
            f"around {eta_label}.\n\n"
            f"Stage description: {desc}\n\n"
            f"Parent response (excerpt):\n{parent_excerpt}\n\n"
            f"Deliver Stage {stage_idx} now. Be specific. If a stage "
            f"is no longer needed because circumstances changed, say "
            f"so plainly and stop."
        )
    if item.trigger_kind == "incomplete_followup":
        waiting_on = payload.get("waiting_on", "")
        promise = payload.get("promised_delivery", "")
        return (
            f"## FOLLOW-ON CONTEXT\n"
            f"In the parent response you said you'd return once "
            f"{waiting_on!r} landed. Promise: {promise!r}\n\n"
            f"Parent response (excerpt):\n{parent_excerpt}\n\n"
            f"Deliver the promised follow-on now. If the data still "
            f"isn't there, say so plainly and propose what to do."
        )
    if item.trigger_kind == "re_evaluate":
        original_user_turn = payload.get("user_turn_content", "") or ""
        return (
            f"## FOLLOW-ON CONTEXT\n"
            f"The user asked you to re-evaluate the prior response "
            f"against the matter's *current* state. The matter has "
            f"moved since you wrote the original response.\n\n"
            f"Original user question:\n{original_user_turn[:2000]}\n\n"
            f"Original response (excerpt):\n{parent_excerpt}\n\n"
            f"Reassess against the CURRENT MATTER STATE. Lead with what "
            f"changed and whether the original guidance still holds. "
            f"Be specific about what's now different."
        )
    # Unknown trigger kind — defensive default.
    return (
        f"## FOLLOW-ON CONTEXT\n"
        f"Follow-on trigger ({item.trigger_kind}) on the prior response.\n\n"
        f"Parent response (excerpt):\n{parent_excerpt}\n\n"
        f"Deliver the appropriate follow-on now."
    )


async def _maybe_await(value: Any) -> str:
    """Async-aware string coercion for a helper that may or may not be
    async. Tightens the caller's flow."""
    if hasattr(value, "__await__"):
        value = await value
    return str(value or "")


# =============================================================================
# LLM call
# =============================================================================


async def _call_followup_llm(
    *, system_prompt: str, user_msg: str,
) -> tuple[str, int, int, str | None]:
    """Run the standard-tier LLM. Returns (body, input_tokens,
    output_tokens, model_id). On any failure, returns a degraded body
    that explains the failure mode without leaking stack traces."""
    try:
        from cyrenza.llm.providers import BlockDelta, MessageEnd, get_provider
        from cyrenza.llm.registry import resolve_model

        model = resolve_model("standard")
        provider = get_provider(model.provider)
        body = ""
        input_tokens = 0
        output_tokens = 0
        async for ev in provider.stream_with_fallback(
            messages=[{"role": "user", "content": user_msg}],
            model=model.model_id,
            system=system_prompt,
            max_tokens=_FOLLOWUP_MAX_TOKENS,
            temperature=0.2,
        ):
            if isinstance(ev, BlockDelta) and ev.delta_type == "text_delta":
                body += ev.text
            elif isinstance(ev, MessageEnd):
                input_tokens = int(getattr(ev, "input_tokens", 0) or 0)
                output_tokens = int(getattr(ev, "output_tokens", 0) or 0)
        body = body.strip()
        if not body:
            body = (
                "Follow-on delivery: the model returned an empty "
                "response. Re-running may help, or escalate to "
                "operator if this repeats."
            )
        return body, input_tokens, output_tokens, model.model_id
    # rationale: followup LLM is bounded best-effort — failure should
    # produce a visible degraded message, never crash the worker
    except Exception as exc:
        logger.warning(
            "phase_h6_followup_llm_failed",
            error=str(exc)[:200],
        )
        return (
            "Follow-on delivery temporarily unavailable. The agent "
            "couldn't reach the model to produce this update; the "
            "queue will retry. If this persists, contact your "
            "operator.",
            0, 0, None,
        )


__all__ = ["run_followup_message"]
