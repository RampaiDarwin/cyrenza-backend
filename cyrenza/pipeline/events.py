"""
SSE event types. 9 event types following Anthropic's content-block model.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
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
    APPROVAL_REQUESTED = "approval_requested"
    APPROVAL_RESUMED = "approval_resumed"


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
) -> StreamEvent:
    message_payload: dict[str, Any] = {
        "id": message_id,
        "type": "message",
        "role": "assistant",
        "agent_id": agent_id,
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
) -> StreamEvent:
    """Final message metadata frame.

    Phase E2: carries the aggregated inline-citation list when the
    assistant emitted ``[PROV:...]`` markers in its visible text. Each
    citation in the list matches one ``[^N]`` superscript in the text
    deltas so the client can render a source drawer.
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


def artifact_block_start(
    stream_id: str, index: int, title: str, format: str,
    artifact_id: str = "",
) -> StreamEvent:
    """Emit when artifact creation begins — frontend shows loading indicator."""
    return StreamEvent(
        event_type=EventType.CONTENT_BLOCK_START,
        stream_id=stream_id,
        data={
            "index": index,
            "content_block": {
                "type": ContentBlockType.ARTIFACT.value,
                "artifact_id": artifact_id,
                "title": title,
                "format": format,
            },
        },
    )


def artifact_block_stop(
    stream_id: str, index: int, artifact_id: str, title: str,
    format: str, size_bytes: int, download_url: str, filename: str,
) -> StreamEvent:
    """Emit when artifact is ready — frontend renders download card."""
    return StreamEvent(
        event_type=EventType.CONTENT_BLOCK_STOP,
        stream_id=stream_id,
        data={
            "index": index,
            "metadata": {
                "type": ContentBlockType.ARTIFACT.value,
                "artifact_id": artifact_id,
                "title": title,
                "format": format,
                "size_bytes": size_bytes,
                "download_url": download_url,
                "filename": filename,
            },
        },
    )


def tool_executing_event(
    stream_id: str,
    tool_use_id: str,
    tool_name: str,
    input_args: dict[str, Any],
) -> StreamEvent:
    """Emit the moment a tool actually begins execution.

    The ``content_block_start`` for a ``tool_use`` block is emitted when the LLM
    first signals the block — before the input JSON has finished streaming, and
    potentially seconds before we actually invoke the tool. Frontends rely on
    this event to show a meaningful "running …" indicator during long tool calls
    (artifact generation, web search, document extraction) instead of a frozen
    stream.
    """
    return StreamEvent(
        event_type=EventType.TOOL_EXECUTING,
        stream_id=stream_id,
        data={
            "tool_use_id": tool_use_id,
            "tool_name": tool_name,
            "input": input_args,
            "started_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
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
    rag_query's multi-step reranking) put events on a bounded queue;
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
) -> StreamEvent:
    """Emit tool result so the frontend can show it in a collapsible dropdown."""
    # Truncate large outputs to avoid blowing up the SSE payload
    full_size = len(output)
    display_output = output if full_size <= 4000 else output[:4000] + "\n... [truncated]"
    return StreamEvent(
        event_type=EventType.TOOL_RESULT,
        stream_id=stream_id,
        data={
            "tool_use_id": tool_use_id,
            "tool_name": tool_name,
            "input": input_args,
            "output": display_output,
            "is_error": is_error,
            "execution_time_ms": round(execution_time_ms, 1),
            "full_size_bytes": full_size,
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

    Payload carries BOTH a flat form (``error_code`` / ``error_message``)
    and a nested ``error.{type,message}`` object. The nested form is
    DEPRECATED — kept only so older frontend builds that read
    ``data.error.type`` / ``data.error.message`` keep rendering. New
    consumers should read the flat ``error_code`` / ``error_message``
    fields directly.

    The nested ``error`` block will be removed in a future release once
    FE telemetry confirms no client still reads it. Do not add new
    fields there.
    """
    return StreamEvent(
        event_type=EventType.ERROR,
        stream_id=stream_id,
        data={
            "error_code": code,
            "error_message": message,
            "recoverable": recoverable,
            "partial_content": partial_content,
            # DEPRECATED — nested legacy shape. See docstring.
            "error": {"type": code, "message": message},
        },
    )
