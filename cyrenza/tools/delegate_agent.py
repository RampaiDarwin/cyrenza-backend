"""Agent-to-agent consultation tool (network-effects PR-2).

Replaces the Tranche-7 single-shot ``delegate_to_agent`` primitive with a
structured consultation protocol:

  * **Input contract** — caller supplies a focused ``sub_question``,
    an optional ``context_summary`` (distilled, not a dump), an
    ``expected_answer_shape`` hint, and an optional ``deadline_seconds``
    soft budget.
  * **Receiver context** — before the receiver runs, we fetch the last
    N consultations for this (from_agent → to_agent) pair plus a
    semantic recall of prior consultation memories and prepend them as
    a ``## PRIOR CONSULTATIONS`` block. Repeat consultations compound
    — that is the network effect.
  * **Structured return** — the receiver is instructed to end its text
    with a JSON object: ``{answer, confidence, sources, caveats}``.
    Parse failure falls back to ``(answer=full_text, confidence=0.5,
    caveats=['structured_return_unavailable'])`` so the caller always
    gets something useful.
  * **Persistence** — every call writes an ``AgentConsultationRow``
    plus a scope='consultation' ``MemoryRow`` so the next call can
    recall it. ``consultation_id`` is deterministic over
    (tenant, from, to, sub_question, created_at) so upstream markers
    can address it.
  * **Deadline** — the inner mini-agentic loop runs under
    ``asyncio.wait_for(deadline_seconds)``; overruns produce a
    ``status='timeout'`` row with whatever partial answer accumulated.

Depth ceiling + audit plumbing carry over unchanged from the previous
incarnation. The tool name stays ``delegate_to_agent`` because 10+
agent YAMLs reference it; the schema change is a clean break
(Core Principle #6 — no backward-compat shim).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Iterator

import structlog

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# A/B kill-switch (T-AE Phase 0 P0.6).
#
# ContextVar lets the eval harness run the same prompt twice — once
# with delegation enabled, once with it disabled — to measure whether
# agent-to-agent consultation actually improves artifact quality vs a
# single-agent + long-context baseline. Harvey explicitly rejected
# sub-agent architectures; our CONSULT-marker design is architecturally
# clever but unvalidated. Without data, default-on across all verticals
# is speculative.
#
# Semantics:
#   * Default True — production behaviour unchanged.
#   * When False, ``execute()`` short-circuits with an ok result carrying
#     ``status="delegation_disabled"`` and an empty answer. The caller
#     handles the sub-question inline. No DB row, no consultation memory,
#     no LLM call.
#   * ContextVars propagate through asyncio tasks, so setting this on the
#     eval-runner thread applies to all delegated calls spawned during
#     the agent's turn.
# ---------------------------------------------------------------------------
_DELEGATION_ENABLED: ContextVar[bool] = ContextVar(
    "cyrenza.delegation_enabled", default=True,
)


def is_delegation_enabled() -> bool:
    """Return the current thread/task's delegation-enabled flag.

    Production code reads True; the eval harness may read False
    during the disabled-branch of an A/B run.
    """
    return _DELEGATION_ENABLED.get()


@contextmanager
def delegation_disabled() -> Iterator[None]:
    """Context manager that disables agent-to-agent delegation for the
    lifetime of the block. Used by the eval runner when producing the
    ``use_delegation=False`` branch of an A/B run.

    Nesting is safe — the previous value is restored on exit via the
    ContextVar token mechanism.
    """
    token = _DELEGATION_ENABLED.set(False)
    try:
        yield
    finally:
        _DELEGATION_ENABLED.reset(token)


@contextmanager
def delegation_enabled() -> Iterator[None]:
    """Symmetric helper — explicitly enable delegation inside a block.

    Rarely needed (the default is True) but useful when re-enabling
    inside a test that previously disabled it globally.
    """
    token = _DELEGATION_ENABLED.set(True)
    try:
        yield
    finally:
        _DELEGATION_ENABLED.reset(token)

# Round ceiling stays a module constant — one delegate call's runtime
# behaviour, not a tenant policy knob.
MAX_RESPONSE_TOKENS = 4096

# Valid values for the ``expected_answer_shape`` parameter. Advisory
# only — we pass the string through to the receiver's prompt but don't
# enforce the shape; callers use this to nudge the receiver toward the
# right output density.
_ANSWER_SHAPES: tuple[str, ...] = (
    "verdict",
    "number",
    "document_reference",
    "analysis",
    "list",
)

# Sentinel caveat when we had to fall back to unstructured return.
_CAVEAT_FALLBACK = "structured_return_unavailable"


@dataclass
class AgentConsultation:
    """Structured envelope returned by every delegate_to_agent call.

    Mirrors ``AgentConsultationRow`` fields that callers care about —
    full row (ids, timings, etc.) lives in the DB for audit.
    """

    answer: str
    confidence: float = 0.5          # [0.0, 1.0]
    sources: list[str] = field(default_factory=list)   # receiver's marker_ids
    caveats: list[str] = field(default_factory=list)


class DelegateAgentTool(BaseTool):
    # Silent — agent-to-agent consultation. The user-facing surface
    # is the [CONSULT:...] citation in the visible response and the
    # ``## Consultations`` appendix in rendered artifacts. The
    # mid-flight tool chip would announce "Consulting <agent>…"
    # which is plumbing the user shouldn't see.
    user_visible: bool = False

    @property
    def name(self) -> str:
        return "delegate_to_agent"

    @property
    def description(self) -> str:
        return (
            "Consult a specialist agent for a focused sub-question outside your domain. "
            "Supply a *focused* sub_question (not a whole task dump), a brief "
            "context_summary, and an expected_answer_shape. The specialist sees the last "
            "N exchanges between your pair so repeat consultations get smarter over time. "
            "The return is structured: {answer, confidence, sources, caveats}. Use ONLY "
            "when genuinely different domain expertise is required — never for style "
            "preferences or tasks you can handle yourself."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "agent_id": {
                    "type": "string",
                    "description": (
                        "The ID of the specialist agent to consult. "
                        "Examples: 'contract-review', 'credit-risk', 'cre-valuation', "
                        "'actuarial-modeling', 'compliance-advisory'."
                    ),
                },
                "sub_question": {
                    "type": "string",
                    "description": (
                        "The focused question this consultation must answer. Keep it "
                        "tight — a single specialist decision, not a full task."
                    ),
                },
                "context_summary": {
                    "type": "string",
                    "description": (
                        "Caller's distilled context (NOT a context dump): the facts, "
                        "constraints, and deal-shape the specialist needs to answer "
                        "accurately. Two or three paragraphs at most."
                    ),
                },
                "expected_answer_shape": {
                    "type": "string",
                    "enum": list(_ANSWER_SHAPES),
                    "description": (
                        "What kind of answer to optimise for: verdict (go/no-go), "
                        "number (scalar + unit), document_reference (point at a "
                        "source), analysis (reasoned paragraph), list (enumerated "
                        "items). Defaults to 'analysis'."
                    ),
                },
                "deadline_seconds": {
                    "type": "integer",
                    "description": (
                        "Soft wall-clock budget for this consultation. Defaults to "
                        "consultation_default_deadline_s (45s). Overruns return a "
                        "partial answer with status='timeout'."
                    ),
                },
            },
            "required": ["agent_id", "sub_question"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.config import get_settings
        from cyrenza.tools.tool_audit import (
            OUTCOME_DELEGATION_DEPTH_EXCEEDED, OUTCOME_HARD_FAIL, OUTCOME_OK,
            record_invocation,
        )

        # T-AE Phase 0 P0.6 — ContextVar kill-switch. The eval harness
        # uses this to run the no-delegation branch of an A/B comparison
        # without touching production call sites. Short-circuits with
        # an ok result carrying status="delegation_disabled" so the
        # calling agent knows the consultation was bypassed and can
        # handle the sub-question inline.
        if not is_delegation_enabled():
            return ToolResult.success(
                data={
                    "status": "delegation_disabled",
                    "reason": (
                        "Delegation disabled by context — caller should "
                        "handle the sub-question directly."
                    ),
                    "answer": "",
                    "confidence": 0.0,
                    "sources": [],
                    "caveats": ["delegation_disabled_by_context"],
                },
            )

        agent_id = args.get("agent_id") or ""
        sub_question = (args.get("sub_question") or "").strip()
        context_summary = (args.get("context_summary") or "").strip()
        expected_shape = args.get("expected_answer_shape") or "analysis"
        if expected_shape not in _ANSWER_SHAPES:
            expected_shape = "analysis"

        settings = get_settings()
        deadline_s = args.get("deadline_seconds")
        try:
            deadline_s = int(deadline_s) if deadline_s is not None else int(
                settings.consultation_default_deadline_s
            )
        except (TypeError, ValueError):
            deadline_s = int(settings.consultation_default_deadline_s)
        if deadline_s <= 0:
            deadline_s = int(settings.consultation_default_deadline_s)

        if not agent_id:
            return ToolResult.error(
                "Missing required parameter: agent_id",
                code=ErrorCode.VALIDATION,
            )
        if not sub_question:
            return ToolResult.error(
                "Missing required parameter: sub_question (focused question to consult on)",
                code=ErrorCode.VALIDATION,
            )

        start = perf_counter()

        # --- Depth ceiling (unchanged semantics from Tranche 7). -----
        max_depth = await _resolve_max_depth(ctx)
        from_agent = getattr(ctx, "_current_agent_id", None) or getattr(
            ctx, "agent_name", None,
        ) or "unknown"
        depth = ctx.delegation_depth

        if depth >= max_depth:
            chain = f"{from_agent} → {agent_id}"
            error_msg = (
                f"Delegation depth limit reached ({max_depth}). Chain: {chain}. "
                f"Cannot consult further — handle the sub-question directly."
            )
            await _safe_record(
                record_invocation, ctx=ctx, tool_name="delegate_to_agent",
                input_summary={
                    "from_agent": from_agent, "to_agent": agent_id,
                    "depth": depth, "max_depth": max_depth, "chain": chain,
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_DELEGATION_DEPTH_EXCEEDED,
            )
            _safe_metric_depth_exceeded(from_agent, agent_id, ctx.tenant_id)
            return ToolResult.error(error_msg, code=ErrorCode.VALIDATION)

        # --- R7 — per-request cost preflight. ------------------------
        # Deep delegation chains can burn through a tenant's daily
        # cap within a single HTTP request; the post-hoc 402 only
        # fires after the spend lands. Project the cost of this one
        # delegate call at the default tier and refuse if admitting
        # would breach the rolling-24h cap.
        try:
            from cyrenza.billing.preflight import (
                check_preflight_admission, estimate_request_cost,
            )
            projected = estimate_request_cost(
                tier="advanced",
                input_tokens=int(
                    settings.preflight_delegation_estimated_input_tokens,
                ),
                output_tokens=int(
                    settings.preflight_delegation_estimated_output_tokens,
                ),
            )
            preflight = await check_preflight_admission(
                tenant_id=ctx.tenant_id,
                projected_usd=projected,
                db=ctx.db,
                site="delegate",
            )
        # rationale: preflight is a cost guardrail — a broken check must fail open,
        # because the authoritative post-hoc 402 still runs after the spend lands.
        except Exception as exc:
            logger.debug(
                "delegate_preflight_check_failed",
                tenant_id=ctx.tenant_id, error=str(exc)[:200],
            )
            preflight = None

        if preflight is not None and not preflight.ok:
            await _safe_record(
                record_invocation, ctx=ctx, tool_name="delegate_to_agent",
                input_summary={
                    "from_agent": from_agent, "to_agent": agent_id,
                    "depth": depth,
                    "projected_usd": preflight.projected_usd,
                    "current_spend_usd": preflight.current_spend_usd,
                    "limit_usd": preflight.limit_usd,
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL,
                error=preflight.reason or "preflight_blocked",
            )
            return ToolResult.error(
                preflight.message or "Delegation refused by cost preflight.",
                code=ErrorCode.QUOTA_EXCEEDED,
            )

        # --- Resolve target agent. -----------------------------------
        registry = ctx.agent_registry
        if not registry:
            from cyrenza.agents.registry import get_registry
            try:
                registry = get_registry()
            except AssertionError:
                return ToolResult.error(
                    "Agent registry not available for delegation",
                    code=ErrorCode.INTERNAL,
                )

        target = registry.get(agent_id)
        if not target:
            available = [a.agent_id for a in registry.list_all()[:20]]
            return ToolResult.error(
                f"Agent '{agent_id}' not found. Available agents include: "
                f"{', '.join(available)}"
            )

        # --- Prior consultations block (the network-effect hook). ----
        prior_block = ""
        try:
            prior_block = await build_consultation_context(
                from_agent=from_agent,
                to_agent=agent_id,
                tenant_id=ctx.tenant_id,
                sub_question=sub_question,
                db=ctx.db,
                limit=int(settings.consultation_history_max_items),
            )
        # rationale: consultation context is best-effort; a cold first call must still succeed
        except Exception as exc:
            logger.debug("consultation_context_build_failed", error=str(exc))

        # --- Receiver system prompt + user message. ------------------
        from cyrenza.pipeline.prompt import build_system_prompt

        system_prompt = build_system_prompt(target.spec, [], {})

        user_message_parts = []
        if prior_block:
            user_message_parts.append(
                "## PRIOR CONSULTATIONS\n"
                "These are prior exchanges between us (the caller) and you (the specialist) "
                "for this pair. Treat them as context you already know; do not repeat them "
                "in your answer.\n\n" + prior_block
            )
        user_message_parts.append(f"## SUB-QUESTION\n{sub_question}")
        if context_summary:
            user_message_parts.append(f"## CONTEXT SUMMARY\n{context_summary}")
        user_message_parts.append(
            "## RETURN CONTRACT\n"
            f"Respond in your natural voice with a {expected_shape}-shaped answer. "
            "Preserve any citation markers you use — PROV / WEB / FACT — verbatim; "
            "they carry evidence forward.\n\n"
            "Then, on the final line, emit EXACTLY ONE JSON object (no markdown fence):\n"
            '{"answer": "<one-paragraph summary suitable for the caller>", '
            '"confidence": <float in [0,1]>, '
            '"sources": [<marker_ids you cited: "PROV:abc...", "WEB:hash...", "FACT:id...">], '
            '"caveats": [<short strings for limitations/assumptions>]}'
        )
        user_message = "\n\n".join(user_message_parts)

        messages = [{"role": "user", "content": user_message}]

        # --- Tool wiring for the delegated agent. --------------------
        from cyrenza.tools.registry import get_tool_registry
        tool_registry = get_tool_registry()
        target_tool_ids = [
            t["tool_id"] if isinstance(t, dict) else t
            for t in (target.spec.get("tools") or [])
        ]
        # Delegation chains are capped by depth; also scrub the tool
        # from the receiver's allowlist as a defense-in-depth belt.
        target_tool_ids = [tid for tid in target_tool_ids if tid != "delegate_to_agent"]
        delegated_tools = (
            tool_registry.get_anthropic_tools(target_tool_ids)
            if target_tool_ids else None
        )

        # --- Capability 6 — compute consultation_id BEFORE the loop
        # so the FE can render the nested sub-bubble while the
        # specialist is still drafting. The id is deterministic over
        # (tenant, from, to, sub_question, created_at); we freeze
        # created_at here and reuse it at persistence time so the
        # streamed id matches the persisted row.
        created_at = datetime.now(timezone.utc)
        consultation_id = _compute_consultation_id(
            tenant_id=ctx.tenant_id,
            from_agent=from_agent,
            to_agent=agent_id,
            sub_question=sub_question,
            created_at=created_at,
        )
        # rationale: emit best-effort — stream-side failure never halts the consultation itself
        try:
            await ctx.emit_consultation_start(
                consultation_id=consultation_id,
                from_agent=from_agent,
                to_agent=agent_id,
                sub_question=sub_question,
                expected_answer_shape=expected_shape,
            )
        # rationale: emit best-effort — stream-side failure never halts the consultation itself
        except Exception:
            pass

        # Capability 6 follow-up — streaming delta emission. The loop
        # calls this every ~80 chars of specialist-generated text so
        # the FE can render a live sub-bubble. All emissions go
        # through the progress queue (overflow-safe) and ride the
        # same _kind-discriminated drain as consultation_start /
        # consultation_stop.
        async def _emit_delta(chunk: str) -> None:
            await ctx.emit_consultation_delta(
                consultation_id=consultation_id,
                answer_delta=chunk,
            )

        # --- Mini-agentic loop wrapped in a deadline. ----------------
        try:
            loop_result = await asyncio.wait_for(
                _run_delegated_loop(
                    ctx=ctx,
                    target=target,
                    registry=registry,
                    tool_registry=tool_registry,
                    delegated_tools=delegated_tools,
                    system_prompt=system_prompt,
                    messages=messages,
                    settings=settings,
                    on_text_chunk=_emit_delta,
                ),
                timeout=deadline_s,
            )
            status = "completed"
        except asyncio.TimeoutError:
            loop_result = _TimeoutLoopResult(
                response_text="",
                input_tokens=0,
                output_tokens=0,
            )
            status = "timeout"
        # rationale: hard fail below records the audit + returns ToolResult.error
        except Exception as exc:
            logger.error("delegation_failed", target_agent=agent_id, error=str(exc))
            await _safe_record(
                record_invocation, ctx=ctx, tool_name="delegate_to_agent",
                input_summary={
                    "from_agent": from_agent, "to_agent": agent_id, "depth": depth,
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error=str(exc)[:2000],
            )
            return ToolResult.error(f"Consultation with '{agent_id}' failed: {exc}")

        # --- Parse structured tail JSON + fallbacks. ----------------
        consultation = _parse_structured_return(loop_result.response_text)
        if status == "timeout":
            # Timeout path: whatever accumulated is the answer; mark
            # status + caveat.
            consultation.caveats = list(consultation.caveats) + ["deadline_exceeded"]
            if not consultation.answer:
                consultation.answer = (
                    f"[Consultation with '{agent_id}' did not complete within "
                    f"{deadline_s}s deadline]"
                )
                consultation.confidence = 0.0

        if status == "completed" and not consultation.answer:
            await _safe_record(
                record_invocation, ctx=ctx, tool_name="delegate_to_agent",
                input_summary={
                    "from_agent": from_agent, "to_agent": agent_id, "depth": depth,
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error="empty_delegated_response",
            )
            return ToolResult.error(
                f"Consulted agent '{agent_id}' returned empty response"
            )

        # ``consultation_id`` was computed pre-loop so the streamed
        # consultation_start carries the same id the persisted row
        # will get. No recomputation here.
        duration_ms = int((perf_counter() - start) * 1000)
        tokens_used = int(loop_result.input_tokens + loop_result.output_tokens)

        # Capability 6 — emit stop event with the final envelope.
        # rationale: emit best-effort — stream-side failure never halts the consultation itself
        try:
            await ctx.emit_consultation_stop(
                consultation_id=consultation_id,
                answer_summary=consultation.answer[:2000],
                confidence=consultation.confidence,
                caveats=list(consultation.caveats) if consultation.caveats else None,
                status=status,
                duration_ms=duration_ms,
            # rationale: emit best-effort — stream-side failure never halts the consultation itself
            )
        except Exception:
            pass

        # --- Persist row + consultation-scoped memory. ---------------
        await _persist_consultation(
            ctx=ctx,
            consultation_id=consultation_id,
            from_agent=from_agent,
            to_agent=agent_id,
            sub_question=sub_question,
            context_summary=context_summary or None,
            expected_shape=expected_shape,
            deadline_seconds=deadline_s,
            answer_text=consultation.answer,
            confidence=consultation.confidence,
            caveats=consultation.caveats,
            sources=consultation.sources,
            tokens_used=tokens_used,
            duration_ms=duration_ms,
            status=status,
            created_at=created_at,
        )

        # --- Phase H — fire delegation_complete trigger on the matter. -
        # When this delegation belongs to a matter-anchored chat, enqueue
        # a delegation_complete trigger so the async loop can roll the
        # answer into the workplan + decide whether to surface it. The
        # hook fail-opens — a missing matter / DB hiccup never breaks the
        # consultation itself.
        try:
            _ent_type = getattr(ctx, "_phase_h_entity_type", None)
            _ent_id = getattr(ctx, "_phase_h_entity_id", None)
            if _ent_type and _ent_id and status == "completed":
                from cyrenza.matters.event_hooks import (
                    maybe_enqueue_for_delegation_complete,
                )
                await maybe_enqueue_for_delegation_complete(
                    tenant_id=ctx.tenant_id,
                    entity_type=_ent_type,
                    entity_id=_ent_id,
                    delegation_id=consultation_id,
                    from_agent=from_agent,
                    to_agent=agent_id,
                    db=ctx.db,
                )
        # rationale: hook is best-effort — consultation must complete
        # even if matter-trigger enqueue fails
        except Exception as _hook_err:
            logger.debug(
                "phase_h_delegation_complete_hook_failed",
                error=str(_hook_err)[:200],
            )

        # Thread into tool_results_this_turn under the
        # "agent_consultation" key so the artifact persistence layer
        # (_build_consultation_detail) and the renderer-metadata join
        # (_build_consultation_metadata) can pull the rich payload by
        # consultation_id. Kept separate from the "delegate_to_agent"
        # compact projector surface (see
        # _compact_tool_result_for_turn_log) so the compact turn-log
        # projection and the rich persistence join don't collide.
        try:
            ctx.tool_results_this_turn.setdefault("agent_consultation", []).append({
                "consultation_id": consultation_id,
                "from_agent": from_agent,
                "to_agent": agent_id,
                "sub_question": sub_question,
                "answer_summary": consultation.answer[:500],
                "confidence": consultation.confidence,
                "caveats": consultation.caveats,
                "receiver_sources": consultation.sources,
                "expected_answer_shape": expected_shape,
                "duration_ms": duration_ms,
                "tokens_used": tokens_used,
                "status": status,
            })
        # rationale: turn-log threading is best-effort; upstream artifact join still degrades gracefully
        except Exception as exc:
            logger.debug("consultation_turn_log_threading_failed", error=str(exc))

        # --- Audit. --------------------------------------------------
        await _safe_record(
            record_invocation, ctx=ctx, tool_name="delegate_to_agent",
            input_summary={
                "from_agent": from_agent, "to_agent": agent_id,
                "depth": depth, "max_depth": max_depth,
                "consultation_id": consultation_id,
                "sub_question_len": len(sub_question),
                "confidence": consultation.confidence,
                "sources_count": len(consultation.sources),
                "caveats_count": len(consultation.caveats),
                "tokens_used": tokens_used,
                "status": status,
            },
            duration_ms=duration_ms,
            outcome=OUTCOME_OK if status == "completed" else OUTCOME_HARD_FAIL,
        )
        logger.info(
            "agent_consulted",
            from_agent=from_agent, to_agent=agent_id, depth=depth,
            consultation_id=consultation_id,
            confidence=consultation.confidence,
            sources_count=len(consultation.sources),
            status=status,
            duration_ms=duration_ms,
            tokens_used=tokens_used,
        )

        # --- Return envelope. ----------------------------------------
        marker = f"[CONSULT:{consultation_id}:{from_agent}:{agent_id}]"
        # Phase D (2026-05-15) — emit a structured ``agent_handoff``
        # payload alongside the standard return shape. The dialogue-
        # bridge hook in ``_tool_execution`` reads ``_agent_handoff``
        # and emits an ``agent_handoff`` SSE event so the FE renders
        # the consultation as a nested sub-thread under the calling
        # assistant message rather than a plain "another tool ran"
        # bullet. Failure to emit is non-fatal — the persisted
        # AgentConsultationRow remains the durable record.
        return ToolResult.success({
            "agent_id": agent_id,
            "agent_name": target.name,
            "consultation_id": consultation_id,
            "marker": marker,
            "answer": consultation.answer,
            "confidence": consultation.confidence,
            "sources": consultation.sources,
            "caveats": consultation.caveats,
            "tokens_used": tokens_used,
            "status": status,
            "_agent_handoff": {
                "consultation_id": consultation_id,
                "from_agent_id": from_agent,
                "to_agent_id": agent_id,
                "from_agent_name": from_agent,
                "to_agent_name": target.name or agent_id,
                "sub_question": sub_question,
                "answer_summary": consultation.answer or "",
                "confidence": consultation.confidence,
                "caveats": list(consultation.caveats or []),
                "evidence_marker_ids": list(consultation.sources or []),
                "tokens_used": tokens_used,
                "status": status,
            },
        })


# ---------------------------------------------------------------------------
# Loop runner, parsing, persistence helpers
# ---------------------------------------------------------------------------

@dataclass
class _LoopResult:
    response_text: str
    input_tokens: int
    output_tokens: int


class _TimeoutLoopResult(_LoopResult):
    """Marker type so the caller can distinguish wait_for overruns."""


async def _run_delegated_loop(
    *,
    ctx: ToolContext,
    target: Any,
    registry: Any,
    tool_registry: Any,
    delegated_tools: list | None,
    system_prompt: str,
    messages: list[dict[str, Any]],
    settings: Any,
    on_text_chunk: Any = None,
) -> _LoopResult:
    """Run the delegated agent's mini-agentic loop. Mirrors Tranche 7 semantics —
    text + tool_use blocks, tool execution with incremented delegation_depth,
    bounded by settings.delegation_max_rounds.

    Capability 6 follow-up — when ``on_text_chunk`` is provided, we
    batch text_delta events into ~80-char chunks and feed them to the
    callback. The caller (``delegate_agent.execute``) uses this to
    emit ``consultation_delta`` events so the FE can render a
    streaming sub-bubble as the specialist drafts. Callback errors
    are swallowed — consultation delta emission is a UX nicety, not
    a correctness contract."""
    from cyrenza.llm.providers import (
        BlockDelta, BlockStart, BlockStop, MessageEnd, stream_with_fallback,
    )
    from cyrenza.llm.registry import resolve_model

    max_rounds = int(settings.delegation_max_rounds)
    model = resolve_model("standard")

    response_text = ""
    input_tokens = 0
    output_tokens = 0
    _llm_temp = target.spec.get("model", {}).get("temperature", 0.2)
    # Capability 6 — sentence-granularity batch size. Small enough to
    # feel live in the FE; large enough that we aren't flooding the
    # overflow-safe progress queue with single-token deltas.
    _CHUNK_BATCH_CHARS = 80

    async def _flush_chunk(buf: str) -> str:
        """Emit a batched chunk if the caller wired a callback. Returns
        the residual buffer (empty after a successful flush)."""
        if not on_text_chunk or not buf:
            return buf
        try:
            await on_text_chunk(buf)
        # rationale: streaming delta emission best-effort; never halt the consultation
        except Exception:
            pass
        return ""

    for _round in range(max_rounds):
        round_text = ""
        round_tool_calls: list[dict[str, Any]] = []
        current_tool_id: str | None = None
        current_tool_name: str | None = None
        current_tool_input: str = ""
        pending_chunk = ""

        # Provider failover (Anthropic→OpenAI→Google) so an agent-to-agent
        # consultation doesn't fail just because the pinned provider is down.
        _stream, _active_model, _active_provider = await stream_with_fallback(
            model=model,
            system_prompt=system_prompt,
            messages=messages,
            tools=delegated_tools,
            temperature=_llm_temp,
            max_tokens=MAX_RESPONSE_TOKENS,
        )
        async for event in _stream:
            if isinstance(event, BlockStart) and event.block_type == "tool_use":
                current_tool_id = event.block_id
                current_tool_name = event.tool_name
                current_tool_input = ""
            elif isinstance(event, BlockDelta):
                if event.delta_type == "text_delta":
                    round_text += event.text
                    pending_chunk += event.text
                    if len(pending_chunk) >= _CHUNK_BATCH_CHARS:
                        pending_chunk = await _flush_chunk(pending_chunk)
                elif event.delta_type == "input_json_delta":
                    current_tool_input += event.partial_json
            elif isinstance(event, BlockStop):
                if current_tool_id and current_tool_name:
                    try:
                        tool_input = json.loads(current_tool_input) if current_tool_input else {}
                    except json.JSONDecodeError:
                        tool_input = {}
                    round_tool_calls.append({
                        "id": current_tool_id,
                        "name": current_tool_name,
                        "input": tool_input,
                    })
                    current_tool_id = None
                    current_tool_name = None
                    current_tool_input = ""
            elif isinstance(event, MessageEnd):
                input_tokens += event.input_tokens
                output_tokens += event.output_tokens

        # Flush any trailing text that didn't hit the batch size.
        pending_chunk = await _flush_chunk(pending_chunk)
        response_text += round_text

        if not round_tool_calls:
            break

        assistant_content: list[dict[str, Any]] = []
        if round_text:
            assistant_content.append({"type": "text", "text": round_text})
        for tc in round_tool_calls:
            assistant_content.append({
                "type": "tool_use",
                "id": tc["id"],
                "name": tc["name"],
                "input": tc["input"],
            })
        messages.append({"role": "assistant", "content": assistant_content})

        tool_results: list[dict[str, Any]] = []
        for tc in round_tool_calls:
            result = await tool_registry.execute(
                tool_id=tc["name"],
                args=tc["input"],
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                workspace_id=ctx.workspace_id,
                db=ctx.db,
                redis=ctx.redis,
                delegation_depth=ctx.delegation_depth + 1,
                conversation_id=ctx.conversation_id,
                message_id=ctx.message_id,
                agent_prompt=system_prompt,
                agent_registry=registry,
                accumulated_text=response_text,
            )
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tc["id"],
                "content": result.to_content_string(),
                "is_error": result.is_error,
            })

        messages.append({"role": "user", "content": tool_results})

    return _LoopResult(
        response_text=response_text,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )


# Tail-JSON parser. Handles the well-formed case (JSON on the last
# non-empty line) and a moderate recovery case (JSON anywhere in the
# final 2KB). Anything else → fallback envelope.
_TAIL_JSON_SCAN_WINDOW = 4096


def _parse_structured_return(full_text: str) -> AgentConsultation:
    """Extract the trailing JSON envelope from the receiver's response.

    The receiver is instructed to end with a single JSON object; we
    tolerate light formatting slop (markdown fences, trailing commentary
    under ~2KB). Any parse failure falls back to the full text as the
    answer with ``confidence=0.5`` and a ``structured_return_unavailable``
    caveat so the caller can see the failure but still has content.
    """
    text = (full_text or "").strip()
    if not text:
        return AgentConsultation(
            answer="", confidence=0.0, caveats=[_CAVEAT_FALLBACK],
        )

    # Try a clean tail-first scan: look for the last '{' balanced up to EOF.
    tail = text[-_TAIL_JSON_SCAN_WINDOW:]
    candidate = _extract_last_json_object(tail)
    parsed: dict | None = None
    if candidate:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            parsed = None

    if not isinstance(parsed, dict):
        return AgentConsultation(
            answer=text, confidence=0.5, caveats=[_CAVEAT_FALLBACK],
        )

    answer = (parsed.get("answer") or "").strip()
    if not answer:
        # JSON was present but answer field missing — still fall back so
        # the caller has content. The other fields may still be useful.
        answer = _strip_trailing_json(text)
    try:
        confidence = float(parsed.get("confidence", 0.5))
    except (TypeError, ValueError):
        confidence = 0.5
    confidence = max(0.0, min(1.0, confidence))

    sources_raw = parsed.get("sources") or []
    sources = [str(s) for s in sources_raw if s] if isinstance(sources_raw, list) else []

    caveats_raw = parsed.get("caveats") or []
    caveats = [str(c) for c in caveats_raw if c] if isinstance(caveats_raw, list) else []

    return AgentConsultation(
        answer=answer or text,
        confidence=confidence,
        sources=sources,
        caveats=caveats,
    )


def _extract_last_json_object(text: str) -> str | None:
    """Find the last brace-balanced {...} substring in `text`."""
    # Strip trailing markdown fence if present.
    cleaned = text.strip()
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3].rstrip()

    last_close = cleaned.rfind("}")
    if last_close == -1:
        return None

    depth = 0
    for i in range(last_close, -1, -1):
        ch = cleaned[i]
        if ch == "}":
            depth += 1
        elif ch == "{":
            depth -= 1
            if depth == 0:
                return cleaned[i:last_close + 1]
    return None


def _strip_trailing_json(text: str) -> str:
    """Return `text` with the trailing JSON envelope removed, if present.

    Used when structured parse partially succeeded (JSON object present
    but `answer` key was missing or empty) — we use the non-JSON prefix
    as the answer so the caller sees the reasoning, not the envelope.
    """
    tail = text[-_TAIL_JSON_SCAN_WINDOW:]
    candidate = _extract_last_json_object(tail)
    if not candidate:
        return text.strip()
    idx = text.rfind(candidate)
    if idx == -1:
        return text.strip()
    return text[:idx].strip()


def _compute_consultation_id(
    *,
    tenant_id: str,
    from_agent: str,
    to_agent: str,
    sub_question: str,
    created_at: datetime,
) -> str:
    """Deterministic 12-char hex id: sha256(tenant|from|to|sub|iso_ts)[:12].

    The iso timestamp is included so two identical (pair, sub_question)
    consultations (legal in our world — repetition is the point) get
    distinct IDs. 12 hex chars = ~48 bits; collision probability is
    negligible for the lifetime of a single tenant's consultation log.
    """
    payload = "|".join([
        tenant_id or "",
        from_agent or "",
        to_agent or "",
        sub_question or "",
        created_at.isoformat(),
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


async def _persist_consultation(
    *,
    ctx: ToolContext,
    consultation_id: str,
    from_agent: str,
    to_agent: str,
    sub_question: str,
    context_summary: str | None,
    expected_shape: str,
    deadline_seconds: int,
    answer_text: str,
    confidence: float,
    caveats: list[str],
    sources: list[str],
    tokens_used: int,
    duration_ms: int,
    status: str,
    created_at: datetime,
) -> None:
    """Write AgentConsultationRow + consultation-scoped MemoryRow.

    Both writes are best-effort: the caller has the structured envelope
    already, so a DB hiccup here degrades the network effect (no memory
    to recall next time) but doesn't break the current consultation.
    """
    from cyrenza.models import AgentConsultationRow

    try:
        row = AgentConsultationRow(
            id=str(uuid.uuid4()),
            tenant_id=ctx.tenant_id,
            conversation_id=ctx.conversation_id,
            message_id=ctx.message_id,
            user_id=ctx.user_id,
            workspace_id=ctx.workspace_id,
            from_agent=from_agent,
            to_agent=to_agent,
            sub_question=sub_question,
            context_summary=context_summary,
            expected_answer_shape=expected_shape,
            deadline_seconds=deadline_seconds,
            answer_text=answer_text,
            confidence=confidence,
            caveats_json=list(caveats or []),
            sources_json=list(sources or []),
            tokens_used=tokens_used,
            duration_ms=duration_ms,
            status=status,
            created_at=created_at,
        )
        ctx.db.add(row)
        await ctx.db.flush()
    # rationale: persistence best-effort; consultation already returned to caller
    except Exception as exc:
        logger.warning("consultation_row_persist_failed", error=str(exc))
        return

    try:
        from cyrenza.memory.store import store_memory

        pair_key = f"{from_agent}:{to_agent}"
        summary = _summarise_for_memory(
            sub_question=sub_question,
            answer=answer_text,
            confidence=confidence,
            status=status,
        )
        await store_memory(
            tenant_id=ctx.tenant_id,
            user_id=ctx.user_id,
            workspace_id=ctx.workspace_id,
            content=summary,
            memory_type="fact",
            importance=min(1.0, 0.4 + 0.4 * confidence),
            agent_id=from_agent,
            conversation_id=ctx.conversation_id,
            db=ctx.db,
            scope="consultation",
            trigger="consultation",
            auto_generated=True,
            consultation_id=consultation_id,
            consultation_pair_key=pair_key,
        )
    # rationale: memory write best-effort; recall degrades to structured-row-only on failure
    except Exception as exc:
        logger.warning("consultation_memory_persist_failed", error=str(exc))


def _summarise_for_memory(
    *,
    sub_question: str,
    answer: str,
    confidence: float,
    status: str,
) -> str:
    """Compact summary stored on the scope='consultation' MemoryRow."""
    sq = (sub_question or "").strip().replace("\n", " ")
    ans = (answer or "").strip().replace("\n", " ")
    # Generous caps — recall uses this verbatim; vector embedding handles
    # the heavy lifting.
    return (
        f"Q: {sq[:500]} | "
        f"A ({status}, conf {confidence:.2f}): {ans[:1500]}"
    )


async def build_consultation_context(
    *,
    from_agent: str,
    to_agent: str,
    tenant_id: str,
    sub_question: str,
    db: Any,
    limit: int = 5,
) -> str:
    """Assemble the ``## PRIOR CONSULTATIONS`` block for the receiver.

    Reads the last N consultations for the pair + a semantic recall of
    consultation-scoped memories, dedups by consultation_id, and
    formats each entry as one markdown bullet:

        - [<iso-ts>] Q: <sub_question> → A (conf X.XX): <answer_summary>
          [caveats: ...]

    Returns the empty string on cold first consultation — the caller
    skips prepending the block.
    """
    if not db:
        return ""

    from cyrenza.memory.recall import recall_consultation_history

    try:
        rows, memories = await recall_consultation_history(
            tenant_id=tenant_id,
            from_agent=from_agent,
            to_agent=to_agent,
            sub_question=sub_question,
            db=db,
            limit=limit,
        )
    # rationale: cold-start consultations must still succeed; treat recall failure as empty history
    except Exception as exc:
        logger.debug("consultation_context_recall_failed", error=str(exc))
        return ""

    entries: list[tuple[datetime, str]] = []
    seen_ids: set[str] = set()

    for row in rows:
        cid = getattr(row, "id", "") or ""
        if cid in seen_ids:
            continue
        seen_ids.add(cid)
        when = getattr(row, "created_at", None) or datetime.now(timezone.utc)
        answer_summary = _truncate((row.answer_text or "").replace("\n", " "), 400)
        caveats = row.caveats_json or []
        cav_str = f" [caveats: {', '.join(caveats[:3])}]" if caveats else ""
        entries.append((
            when,
            f"- [{when.isoformat(timespec='seconds')}] "
            f"Q: {_truncate(row.sub_question, 200)} → "
            f"A (conf {float(row.confidence):.2f}): {answer_summary}{cav_str}",
        ))

    # Memories enrich when they reference a consultation we haven't
    # already listed. Memory content already carries the Q/A summary,
    # so we just append it verbatim (trimmed).
    for mem in memories:
        cid = getattr(mem, "consultation_id", None) or ""
        if cid and cid in seen_ids:
            continue
        if cid:
            seen_ids.add(cid)
        when = getattr(mem, "created_at", None) or datetime.now(timezone.utc)
        entries.append((when, f"- [{when.isoformat(timespec='seconds')}] {_truncate(mem.content, 600)}"))

    if not entries:
        return ""

    # Newest first for recency bias.
    entries.sort(key=lambda e: e[0], reverse=True)
    return "\n".join(entry for _, entry in entries[:limit])


def _truncate(text: str, limit: int) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------------------
# Depth + audit helpers (carried over from Tranche 7)
# ---------------------------------------------------------------------------

async def _resolve_max_depth(ctx: ToolContext) -> int:
    """Return the effective delegation-depth ceiling for this tenant.

    Order of precedence: ``tenant_quotas.delegation_max_depth_override``
    (if set and positive) > ``settings.delegation_max_depth``.
    """
    from cyrenza.config import get_settings
    settings = get_settings()
    base = int(settings.delegation_max_depth)
    try:
        from sqlalchemy import select
        from cyrenza.models import TenantQuotaRow
        stmt = select(TenantQuotaRow).where(
            TenantQuotaRow.tenant_id == ctx.tenant_id,
        )
        row = (await ctx.db.execute(stmt)).scalar_one_or_none()
        if row and getattr(row, "delegation_max_depth_override", None):
            override = int(row.delegation_max_depth_override)
            if override > 0:
                return override
    # rationale: delegation depth lookup falls back to global setting when quota row absent
    except Exception:
        pass
    return base


async def _safe_record(fn, *args, **kwargs) -> None:
    """Fire-and-forget wrapper — telemetry failures never block the call."""
    try:
        await fn(*args, **kwargs)
    # rationale: telemetry never blocks the user-visible consultation
    except Exception:
        pass


def _safe_metric_depth_exceeded(
    from_agent: str, to_agent: str, tenant_id: str | None,
) -> None:
    try:
        from cyrenza.observability.metrics import (
            record_delegation_depth_exceeded,
        )
        record_delegation_depth_exceeded(
            from_agent=from_agent, to_agent=to_agent, tenant_id=tenant_id,
        )
    # rationale: metric emit best-effort
    except Exception:
        pass
