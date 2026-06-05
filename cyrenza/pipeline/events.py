"""
SSE event types. 9 event types following Anthropic's content-block model.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any


class EventType(str, Enum):
    MESSAGE_START = "message_start"
    CONTENT_BLOCK_START = "content_block_start"
    CONTENT_BLOCK_DELTA = "content_block_delta"
    CONTENT_BLOCK_STOP = "content_block_stop"
    MESSAGE_DELTA = "message_delta"
    MESSAGE_STOP = "message_stop"
    PING = "ping"
    SAFETY_WARNING = "safety_warning"
    ERROR = "stream_error"
    AGENT_ROUTED = "agent_routed"
    ROUTING_AMBIGUOUS = "routing_ambiguous"
    TOOL_RESULT = "tool_result"
    TOOL_EXECUTING = "tool_executing"
    TOOL_PROGRESS = "tool_progress"
    CONVERSATION_TITLE = "conversation_title"
    TOKEN_BUDGET_WARNING = "token_budget_warning"
    PROVIDER_SWITCH = "provider_switch"
    # 2026-05-11 (chip-visibility audit + plan-mode redesign) — the
    # generic structured-decision event. Replaces prose-emitted
    # decisions ("should I draft this as seller-protective or
    # balanced?") with a FE-rendered button picker. See
    # :func:`choice_event` factory below.
    CHOICE = "choice"
    # 2026-05-11 — chat-path reviewer (Gate 9) verdict. Fired AFTER
    # message_stop when the post-stream reviewer completes within the
    # configured wait window. Carries the verdict so the FE can attach
    # a `chat_review` badge to the just-streamed message without
    # waiting for a conversation reload.
    CHAT_REVIEW_VERDICT = "chat_review_verdict"
    # Phase D (2026-05-15) — first-class consultation event.
    # ``delegate_to_agent`` consultations previously appeared as a
    # tool-call line in the working log; the audit flagged this as
    # under-marketing Cyrenza's biggest differentiator (multi-agent
    # collaboration). The new event carries the from/to agents plus
    # the receiver's structured payload (sub_question, answer_summary,
    # confidence, caveats) so the FE can render the consultation as a
    # nested sub-thread under the calling assistant message rather
    # than a plain "another tool ran" bullet.
    AGENT_HANDOFF = "agent_handoff"


class ContentBlockType(str, Enum):
    TEXT = "text"
    THINKING = "thinking"
    TOOL_USE = "tool_use"
    ARTIFACT = "artifact"


class StopReason(str, Enum):
    END_TURN = "end_turn"
    MAX_TOKENS = "max_tokens"
    TOOL_USE = "tool_use"
    ERROR = "error"              # Stream ended due to provider/pipeline error


@dataclass
class StreamEvent:
    event_type: EventType
    data: dict[str, Any]
    stream_id: str = ""
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def to_sse(self) -> bytes:
        """Format as RFC 8895 Server-Sent Event. Returns bytes for reliable ASGI flush."""
        payload = {"stream_id": self.stream_id, **self.data}
        return f"event: {self.event_type.value}\nid: {self.event_id}\ndata: {json.dumps(payload)}\n\n".encode()


# ---------------------------------------------------------------------------
# Factory functions for each event type
# ---------------------------------------------------------------------------

def message_start(
    stream_id: str, message_id: str, agent_id: str, model: str,
    conversation_id: str = "",
    thinking_enabled: bool = False,
    request_id: str | None = None,
    plan_mode: bool = False,
    plan_phase: str = "off",
    agent_name: str = "",
) -> StreamEvent:
    """``agent_name`` (2026-05) is the human-readable name surfaced in the
    UI chrome and in handoff narrations (e.g. "Cy Housing Market Intelligence
    & Ops Agent"). The FE displays this — agent_id remains the routing /
    persistence key but is no longer the user-facing label."""
    message_payload: dict[str, Any] = {
        "id": message_id,
        "type": "message",
        "role": "assistant",
        "agent_id": agent_id,
        "agent_name": agent_name or agent_id,
        "model": model,
        "conversation_id": conversation_id,
        "thinking_enabled": thinking_enabled,
        "content": [],
    }
    # Phase A2: HTTP-level request_id mirrored into the SSE envelope so
    # clients can display a single id in bug reports / error toasts.
    # Back-compat: optional, only emitted when the ASGI middleware
    # provided one (always true for real HTTP requests; None in tests).
    if request_id:
        message_payload["request_id"] = request_id
    # Phase G — Plan Mode flags. Always emitted so the FE can render the
    # mode badge from the very first event. plan_phase is one of
    # "off" / "planning" / "executing".
    message_payload["plan_mode"] = bool(plan_mode)
    message_payload["plan_phase"] = plan_phase if plan_phase in (
        "off", "planning", "executing",
    ) else "off"
    return StreamEvent(
        event_type=EventType.MESSAGE_START,
        stream_id=stream_id,
        data={"message": message_payload},
    )


def routing_ambiguous(
    stream_id: str,
    candidates: list[dict],
    suggested_prompt: str = "This request could be handled by multiple specialists. Which would you like?",
    timeout_seconds: int = 30,
    routing_version: str = "",
) -> StreamEvent:
    """Emit a routing ambiguity signal so the frontend can surface a
    disambiguation UI.

    Used when the decision gate lands in the noisy-and-tight region
    (e.g., top candidate below the accept threshold, multiple agents
    within the relative-margin band) AND the tenant has no workspace
    default agent configured. The frontend should:

      1. Render the candidate list as "which perspective do you want?"
      2. On user pick, re-submit the message with `agent_id` set explicitly
      3. On timeout (~30s), accept the top candidate anyway (treated as
         source="ambiguous_fallback" server-side)

    The candidates list is the SAME shape as the one on the agent_routed
    event, so the frontend can reuse the same renderer.
    """
    return StreamEvent(
        event_type=EventType.ROUTING_AMBIGUOUS,
        stream_id=stream_id,
        data={
            "candidates": candidates,
            "suggested_prompt": suggested_prompt,
            "timeout_seconds": timeout_seconds,
            "routing_version": routing_version[:12] if routing_version else "",
        },
    )


def choice_event(
    stream_id: str,
    choice_id: str,
    prompt_text: str,
    options: list[dict[str, Any]],
    *,
    default_option_id: str | None = None,
    allow_freeform: bool = False,
    timeout_seconds: int | None = None,
) -> StreamEvent:
    """Emit a structured-decision affordance to the FE.

    Replaces the prose-decision anti-pattern: the agent used to write
    "should I draft this as seller-protective or balanced?" and wait
    for the user to type a free-text answer the model then had to
    interpret. Now the BE emits a ``choice`` SSE; the FE renders a
    button picker; the user clicks; a structured answer flows back
    into the next user turn. Stop letting the model own flow.

    ``choice_id`` is a stable identifier the BE uses to correlate the
    user's pick with the in-flight decision (e.g.
    ``"aurora.cap_position"``). The FE echoes it back in the
    follow-up message metadata so the agent can branch on it.

    ``options`` is a list of dicts shaped:
        ``{"id": "seller_protective", "label": "Seller-protective",
           "description": "Optional one-line context"}``

    ``default_option_id`` (optional) marks one option as the
    recommended default; the FE highlights it but the user still
    must click. If ``None``, no default highlight.

    ``allow_freeform`` (default False): when True, the FE shows a
    "type a different answer" affordance below the buttons. Most
    decisions should be False — the buttons ARE the contract.

    ``timeout_seconds`` (optional): if set, the FE shows a countdown
    and auto-picks the default when it expires. Useful for
    automatable / scriptable flows; leave None for interactive use.

    Related events:
      * ``routing_ambiguous`` (line ~118) — the previous template
        for this pattern. Still fires from the routing layer; choice
        events are the generalisation.
      * Plan Mode checkpoints — binary approve/revise cases are
        represented in message content today; choice events handle
        structured N-way decisions.
    """
    return StreamEvent(
        event_type=EventType.CHOICE,
        stream_id=stream_id,
        data={
            "choice_id": choice_id,
            "prompt_text": prompt_text,
            "options": options,
            "default_option_id": default_option_id,
            "allow_freeform": bool(allow_freeform),
            "timeout_seconds": timeout_seconds,
        },
    )


def agent_routed(
    stream_id: str,
    agent_id: str,
    agent_name: str,
    industry: str,
    confidence: float,
    reason: str,
    source: str,
    confidence_tier: str = "",
    candidates: list[dict] | None = None,
    routing_version: str = "",
) -> StreamEvent:
    """Emit routing decision so the frontend knows why this agent was selected.

    Extended in the hardening rollout (April 2026) with:
      - `confidence_tier`: UI-facing label ("high" | "medium" | "low") —
        safer than exposing the raw cosine score for UX.
      - `candidates`: top-5 alternatives (agent_id, score, industry) for
        UX transparency and debugging.
      - `routing_version`: SHA256 prefix of the agent YAML routing-relevant
        fields at decision time; stale decisions can be detected after
        a hot reload.
    """
    return StreamEvent(
        event_type=EventType.AGENT_ROUTED,
        stream_id=stream_id,
        data={
            "agent_id": agent_id,
            "agent_name": agent_name,
            "industry": industry,
            "routing": {
                "confidence": round(confidence, 3),
                "confidence_tier": confidence_tier,
                "reason": reason,
                "source": source,
                "candidates": candidates or [],
                "routing_version": routing_version[:12] if routing_version else "",
            },
        },
    )


def content_block_start(
    stream_id: str,
    index: int,
    block_type: ContentBlockType,
    **kwargs: Any,
) -> StreamEvent:
    """Open a streaming content block.

    Block-type-specific kwargs:

    * ``thinking`` / ``text``                — no extra fields
    * ``tool_use``                            — ``id`` (tool_use_id),
                                                ``name`` (tool_name),
                                                ``display_label`` (the
                                                agent-specific bullet
                                                computed at block open
                                                so the FE has it before
                                                ``tool_executing`` fires
                                                — Phase H.8 follow-up,
                                                2026-05). The label is
                                                refined by the later
                                                ``tool_executing`` /
                                                ``tool_result`` events
                                                once the input JSON has
                                                streamed.
    * ``artifact``                            — artifact metadata
    """
    block: dict[str, Any] = {"type": block_type.value, **kwargs}
    return StreamEvent(
        event_type=EventType.CONTENT_BLOCK_START,
        stream_id=stream_id,
        data={"index": index, "content_block": block},
    )


def content_block_delta(
    stream_id: str,
    index: int,
    delta_type: str,
    **kwargs: Any,
) -> StreamEvent:
    delta: dict[str, Any] = {"type": delta_type, **kwargs}
    return StreamEvent(
        event_type=EventType.CONTENT_BLOCK_DELTA,
        stream_id=stream_id,
        data={"index": index, "delta": delta},
    )


def content_block_stop(
    stream_id: str,
    index: int,
    metadata: dict[str, Any] | None = None,
) -> StreamEvent:
    return StreamEvent(
        event_type=EventType.CONTENT_BLOCK_STOP,
        stream_id=stream_id,
        data={"index": index, "metadata": metadata or {}},
    )


def message_delta(
    stream_id: str,
    stop_reason: StopReason,
    input_tokens: int = 0,
    output_tokens: int = 0,
    citations: list[dict[str, Any]] | None = None,
    awaiting_checkpoint_confirmation: bool = False,
    model_used: str | None = None,
    provider_used: str | None = None,
    context_manifest: dict[str, Any] | None = None,
) -> StreamEvent:
    """Final message metadata frame.

    Phase E2: carries the aggregated inline-citation list when the
    assistant emitted ``[PROV:...]`` markers in its visible text. Each
    citation in the list matches one ``[^N]`` superscript in the text
    deltas so the client can render a source drawer.

    Phase G — Plan Mode: ``awaiting_checkpoint_confirmation`` flags the
    final turn frame when the assistant halted at a ``## CHECKPOINT``
    marker mid-execution. The FE renders a confirm/redirect affordance
    inline so the user can resume the plan with one click.

    2026-05-11 — ``model_used`` + ``provider_used`` are the ACTUAL model
    + provider that served the turn, post-fallback. The FE rebinds the
    message header to this value so users don't see a stale
    "claude-opus-4-6" label on a response that actually came from
    GPT-5.4 after an Anthropic credit-exhaustion fallback. The
    ``message_start`` event still emits the agent's CONFIGURED primary
    model for cache warm-up + display before the first provider call;
    ``message_delta`` overrides it with the truth.
    """
    payload: dict[str, Any] = {
        "delta": {"stop_reason": stop_reason.value},
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        },
    }
    if citations:
        payload["citations"] = citations
    # M3.4 — the memory-spine manifest rides the final frame so the FE can
    # render the "Memory used" card immediately on the live turn rather than
    # only after a conversation reload.
    if context_manifest:
        payload["context_manifest"] = context_manifest
    if awaiting_checkpoint_confirmation:
        payload["awaiting_checkpoint_confirmation"] = True
    if model_used:
        payload["model_used"] = model_used
    if provider_used:
        payload["provider_used"] = provider_used
    return StreamEvent(
        event_type=EventType.MESSAGE_DELTA,
        stream_id=stream_id,
        data=payload,
    )


def message_stop(stream_id: str) -> StreamEvent:
    return StreamEvent(
        event_type=EventType.MESSAGE_STOP,
        stream_id=stream_id,
        data={},
    )


def chat_review_verdict(
    stream_id: str,
    *,
    message_id: str,
    review_status: str,
    judge_model: str = "",
    issues: list[dict[str, Any]] | None = None,
) -> StreamEvent:
    """Gate 9 — emitted after the chat-path reviewer completes.

    Carries the verdict so the FE can attach a badge to the just-
    streamed message without waiting for the user to reload the
    conversation. Fires only when the reviewer completes within the
    pipeline's configured wait window (default ~1.5s); if the haiku
    call takes longer, the verdict still gets persisted to
    MessageRow.metadata_ but no live event is emitted (badge appears
    on next reload).

    Shape:
        {
          "stream_id": ...,
          "message_id": "abc-123",
          "review_status": "passed" | "failed" | "not_reviewed",
          "judge_model": "claude-haiku-4-5",
          "issues": [
              {"issue_class": "...", "severity": "...", "excerpt": "...", "rationale": "..."},
              ...
          ]
        }
    """
    return StreamEvent(
        event_type=EventType.CHAT_REVIEW_VERDICT,
        stream_id=stream_id,
        data={
            "message_id": message_id,
            "review_status": review_status,
            "judge_model": judge_model,
            "issues": issues or [],
        },
    )


def ping(stream_id: str) -> StreamEvent:
    return StreamEvent(
        event_type=EventType.PING,
        stream_id=stream_id,
        data={"type": "ping"},
    )


def safety_warning(stream_id: str, warning_type: str, message: str) -> StreamEvent:
    return StreamEvent(
        event_type=EventType.SAFETY_WARNING,
        stream_id=stream_id,
        data={"warning": {"type": warning_type, "message": message}},
    )


def _DELETED_artifact_block_factories_2026_05_10() -> None:
    """The ``artifact_block_start`` and ``artifact_block_stop`` factory
    functions were removed 2026-05-10 along with their emit sites in
    ``_tool_execution.py`` and their FE consumers in
    ``chatStore.ts``. They were a redundant second SSE channel for
    artifact metadata that was already carried in full on the
    ``tool_result`` event for the matching ``create_artifact`` call.
    Two channels meant two state paths; two state paths meant
    divergence. One channel now.

    The ``ContentBlockType.ARTIFACT`` enum value below is kept only
    for type-checker compatibility with any pre-existing persisted
    rows that referenced it. It is no longer emitted.
    """
    return None


def tool_executing_event(
    stream_id: str,
    tool_use_id: str,
    tool_name: str,
    input_args: dict[str, Any],
    narration_templates: dict[str, str] | None = None,
) -> StreamEvent:
    """Emit the moment a tool actually begins execution.

    The ``content_block_start`` for a ``tool_use`` block is emitted when the LLM
    first signals the block — before the input JSON has finished streaming, and
    potentially seconds before we actually invoke the tool. Frontends rely on
    this event to show a meaningful "running …" indicator during long tool calls
    (artifact generation, web search, document extraction) instead of a frozen
    stream.

    ``display_label`` is a pre-rendered, human-readable bullet string built
    from ``tool_name + input_args`` via :mod:`cyrenza.pipeline.tool_display``.
    The FE paints it directly as a working-log bullet (e.g. "Searching the
    vault for “closing conditions”") so it doesn't have to know per-tool
    input shapes.

    2026-05 wire change: ``input`` is NOT included in the payload. The
    ``display_label`` carries everything the FE needs to render. Raw input
    JSON used to be in the payload, and FEs were rendering it as debug
    dumps below their bullet, which polluted the working log. Power users
    who want the raw input can fetch the persisted tool-call record at
    ``GET /v1/conversations/{cid}/messages/{mid}/tool-results/{tu_id}``.
    """
    from cyrenza.pipeline.tool_display import make_tool_display_label
    return StreamEvent(
        event_type=EventType.TOOL_EXECUTING,
        stream_id=stream_id,
        data={
            "tool_use_id": tool_use_id,
            "tool_name": tool_name,
            "display_label": make_tool_display_label(
                tool_name, input_args, narration_templates,
            ),
            "started_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        },
    )


def tool_progress_event(
    stream_id: str,
    tool_use_id: str,
    tool_name: str,
    phase: str,
    percent: float | None = None,
    message: str | None = None,
) -> StreamEvent:
    """Phase 7 — intra-tool progress signal for long-running work.

    Tools that take > ~5s (batch_process, vault_analyze_folder,
    vault_search's multi-step reranking) put events on a bounded queue;
    the stream layer drains the queue alongside execution and yields
    each as a ``tool_progress`` SSE so the FE can swap the spinner for
    a staged progress indicator.

    ``phase`` is a short, stable string the FE branches on ("plan",
    "extract", "synthesize", "rerank", ...). ``percent`` is the
    fraction of the current phase (0..100) when known. ``message`` is
    optional free-form text for a one-liner like "12 of 47 documents".
    """
    data: dict[str, Any] = {
        "tool_use_id": tool_use_id,
        "tool_name": tool_name,
        "phase": phase,
    }
    if percent is not None:
        data["percent"] = max(0.0, min(100.0, float(percent)))
    if message is not None:
        data["message"] = str(message)[:200]
    return StreamEvent(
        event_type=EventType.TOOL_PROGRESS,
        stream_id=stream_id,
        data=data,
    )


def tool_result_event(
    stream_id: str,
    tool_use_id: str,
    tool_name: str,
    input_args: dict[str, Any],
    output: str,
    is_error: bool,
    execution_time_ms: float,
    output_data: dict[str, Any] | None = None,
    error_message: str | None = None,
    narration_templates: dict[str, str] | None = None,
    preview_text: str | None = None,
) -> StreamEvent:
    """Emit tool result so the frontend can render a compact bullet line.

    ``display_label`` mirrors the field on ``tool_executing_event`` — the FE
    paints a stable bullet through both the running and completed states.

    Phase H.8 wiring fix (2026-05): ``narration_templates`` MUST be
    threaded through here so the running-state and completed-state
    bullets render the SAME agent-specific text. The earlier shape
    propagated narration only on ``tool_executing_event``; when the
    tool finished, ``tool_result_event`` substituted the generic
    per-tool default and the FE swap-rendered "Searching the vault for
    'closing conditions'" → "Searching the vault" mid-flight. Worse,
    when the FE post-completion render path read ``MessageRow.tool_calls``
    (no ``display_label`` baked in) it fell all the way back to the
    humanised tool name (often just "Tool"). Both paths must carry the
    agent's voice.

    The FE working log is a quick scan of what the agent is doing — ONE
    line per tool, no results, no timing, no decoration. The agent's
    prose answer is where the substance lives; the working log just tells
    the user "here are the searches I ran." This matches the Harvey
    pattern: searches show up; outcomes show up in the agent's response.

    What is intentionally NOT on this event:
      * ``input`` / ``output`` — debug-shaped JSON dumps; persisted on
        ``MessageRow.tool_calls`` and reachable via ``GET /v1/conversations
        /{cid}/messages/{mid}/tool-results/{tu_id}`` for power-user disclosure.
      * ``output_summary`` — a one-line result summary. Removed because
        Harvey-grade working logs don't show outcomes for every tool;
        outcomes belong in the agent's prose answer. (The
        ``tool_output_summary`` module that built these was deleted
        2026-05-10 — it had no callers, just a "maybe future use"
        comment that never materialised.)

    Error path: ``is_error=true`` is enough — the FE renders the bullet
    in an error state (greyed out, strikethrough, or "(failed)" suffix).
    The agent's prose explains what went wrong if it matters.

    Phase D (2026-05-15) — ``preview_text`` is a ≤120-char one-line
    summary the FE renders as a muted sub-line under the chip, ONLY
    when the tool produced high-signal output that the user can't
    infer from the display_label alone (zero-hit vault searches, web
    search fallback to a different provider, CapIQ → EDGAR fallback,
    negative-cache short-circuit). Most tools leave it None and the
    chip stays the minimal Harvey-style bullet.
    """
    from cyrenza.pipeline.tool_display import make_tool_display_label
    full_size = len(output)
    data: dict[str, Any] = {
        "tool_use_id": tool_use_id,
        "tool_name": tool_name,
        "is_error": is_error,
        "execution_time_ms": round(execution_time_ms, 1),
        "full_size_bytes": full_size,
        "display_label": make_tool_display_label(
            tool_name, input_args, narration_templates,
        ),
    }
    if preview_text:
        # Hard-cap at 120 chars so a misbehaving tool can't poison the
        # working log with a giant result blob.
        data["preview_text"] = str(preview_text)[:120]
    return StreamEvent(
        event_type=EventType.TOOL_RESULT,
        stream_id=stream_id,
        data=data,
    )


def agent_handoff_event(
    stream_id: str,
    consultation_id: str,
    from_agent_id: str,
    to_agent_id: str,
    *,
    from_agent_name: str = "",
    to_agent_name: str = "",
    sub_question: str = "",
    answer_summary: str = "",
    confidence: float | None = None,
    caveats: list[str] | None = None,
    evidence_marker_ids: list[str] | None = None,
    duration_ms: float | None = None,
    tokens_used: int | None = None,
    status: str = "completed",
) -> StreamEvent:
    """Phase D (2026-05-15) — first-class consultation event.

    Emitted when a ``delegate_to_agent`` consultation completes. The
    FE renders this as a nested sub-thread under the calling
    assistant message so multi-agent collaboration shows up as
    structured handoff rather than "another tool ran". The marker
    text ``[CONSULT:consultation_id:from:to]`` still flows in the
    visible body for citation purposes — the event is the
    structured-affordance counterpart that lets the FE expand the
    receiver's reasoning chain inline.

    Mirrors ``AgentConsultationRow`` semantics — every field here
    also persists on the row, so the post-completion render path
    (conversation reload) can re-build the same sub-thread without
    re-running the consultation.
    """
    return StreamEvent(
        event_type=EventType.AGENT_HANDOFF,
        stream_id=stream_id,
        data={
            "consultation_id": consultation_id,
            "from_agent_id": from_agent_id,
            "to_agent_id": to_agent_id,
            "from_agent_name": from_agent_name or from_agent_id,
            "to_agent_name": to_agent_name or to_agent_id,
            "sub_question": sub_question[:1500],
            "answer_summary": answer_summary[:1500],
            "confidence": confidence,
            "caveats": list(caveats or []),
            "evidence_marker_ids": list(evidence_marker_ids or []),
            "duration_ms": duration_ms,
            "tokens_used": tokens_used,
            "status": status,
        },
    )


def conversation_title_event(
    stream_id: str, conversation_id: str, title: str,
) -> StreamEvent:
    """Emit generated title so the frontend can update the sidebar immediately."""
    return StreamEvent(
        event_type=EventType.CONVERSATION_TITLE,
        stream_id=stream_id,
        data={
            "conversation_id": conversation_id,
            "title": title,
        },
    )


def token_budget_warning(
    stream_id: str,
    used_tokens: int,
    budget: int,
    usage_pct: float,
) -> StreamEvent:
    """Warn the frontend when context usage approaches the limit."""
    return StreamEvent(
        event_type=EventType.TOKEN_BUDGET_WARNING,
        stream_id=stream_id,
        data={
            "used_tokens": used_tokens,
            "budget": budget,
            "usage_pct": round(usage_pct, 2),
        },
    )


def provider_switch(
    stream_id: str,
    from_provider: str,
    to_provider: str,
    to_model: str,
    reason: str,
) -> StreamEvent:
    """Inform the frontend that the LLM provider was switched (fallback)."""
    return StreamEvent(
        event_type=EventType.PROVIDER_SWITCH,
        stream_id=stream_id,
        data={
            "from_provider": from_provider,
            "to_provider": to_provider,
            "to_model": to_model,
            "reason": reason,
        },
    )


def error_event(
    stream_id: str,
    message: str,
    code: str = "internal_error",
    recoverable: bool = True,
    partial_content: bool = False,
) -> StreamEvent:
    """Emit a fatal stream error.

    Payload uses the flat wire contract only:
    ``error_code`` / ``error_message`` plus recovery metadata.
    """
    return StreamEvent(
        event_type=EventType.ERROR,
        stream_id=stream_id,
        data={
            "error_code": code,
            "error_message": message,
            "recoverable": recoverable,
            "partial_content": partial_content,
        },
    )
