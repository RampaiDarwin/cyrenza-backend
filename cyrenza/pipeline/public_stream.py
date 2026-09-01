"""Customer-facing projection of the Assistant's internal event stream.

The agent loop needs provider blocks, tool identities, reasoning, timings and
review telemetry to execute and diagnose work.  The Cyrenza product does not.
This module is the single boundary between that private execution protocol and
the SSE contract persisted for, and delivered to, the workspace frontend.

The public stream deliberately contains only:

* message identity and streamed prose;
* exact citations;
* quiet, human-readable activity while substantial work runs;
* deliberate professional results (Tabular, documents and resources);
* authenticated user actions;
* conversation titles, warnings, errors and completion.

Projection happens before Redis accumulation.  A reconnect therefore replays
the same safe events as a live connection and can never expose an internal
event that the initial browser did not receive.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import AsyncIterator
from typing import Any

PUBLIC_EVENT_TYPES = frozenset(
    {
        "message_start",
        "text_delta",
        "citation",
        "activity",
        "result",
        "user_action",
        "conversation_title",
        "warning",
        "stream_error",
        "message_stop",
        "ping",
    }
)

_FRAME_RE = re.compile(
    rb"(?s)^event:\s*(?P<event>[^\n]+)\n"
    rb"id:\s*(?P<id>[^\n]+)\n"
    rb"data:\s*(?P<data>.*?)\n\n$"
)


def _parse_frame(frame: bytes) -> tuple[str, str, dict[str, Any]] | None:
    match = _FRAME_RE.match(frame)
    if match is None:
        return None
    try:
        event_type = match.group("event").decode().strip()
        event_id = match.group("id").decode().strip()
        data = json.loads(match.group("data").decode())
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return event_type, event_id, data if isinstance(data, dict) else {}


def _frame(event_type: str, event_id: str, data: dict[str, Any]) -> bytes:
    return (f"event: {event_type}\nid: {event_id}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n").encode()


def _next_id(base: str, suffix: str) -> str:
    return f"{base}-{suffix}" if base else str(uuid.uuid4())


def _citation_key(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    marker_id = str(value.get("marker_id") or "").strip()
    if marker_id:
        return marker_id
    kind = str(value.get("kind") or "").strip()
    ordinal = value.get("ordinal")
    if kind and ordinal is not None:
        return f"{kind}:{ordinal}"
    return str(value.get("citation_id") or "").strip()


def _public_citation(value: Any) -> dict[str, Any] | None:
    """Return only the source fields understood by the workspace."""

    if not isinstance(value, dict):
        return None
    kind = value.get("kind")
    ordinal = value.get("ordinal")
    marker_id = str(value.get("marker_id") or "").strip()
    source_type = str(value.get("source_type") or "").strip()
    if kind not in {"prov", "web", "fact"} or not isinstance(ordinal, int):
        return None
    if not marker_id or not source_type:
        return None
    allowed = {
        "ordinal",
        "marker_id",
        "kind",
        "source_type",
        "handle",
        "page",
        "filename",
        "section_path",
        "preview",
        "url",
        "url_hash",
        "domain",
        "title",
        "accessed_date",
        "published_at",
        "trust_tier",
        "fact_id",
        "source_id",
        "kind_subtype",
        "orphan",
    }
    return {key: value[key] for key in allowed if key in value}


async def project_public_stream(
    inner: AsyncIterator[bytes],
) -> AsyncIterator[bytes]:
    """Project private pipeline frames into the stable workspace contract."""

    activity_labels: dict[str, str] = {}
    public_activity_ids: dict[str, str] = {}
    seen_citations: set[str] = set()
    stop_reason = "end_turn"

    async for raw_frame in inner:
        parsed = _parse_frame(raw_frame)
        if parsed is None:
            # Fail closed: malformed private frames are logged by the pipeline
            # and never become an accidental public payload.
            continue
        event_type, event_id, data = parsed
        stream_id = str(data.get("stream_id") or "")

        if event_type == "message_start":
            raw_message = data.get("message")
            message: dict[str, Any] = raw_message if isinstance(raw_message, dict) else {}
            yield _frame(
                "message_start",
                event_id,
                {
                    "stream_id": stream_id,
                    "message": {
                        "id": str(message.get("id") or ""),
                        "role": "assistant",
                        "conversation_id": str(message.get("conversation_id") or ""),
                    },
                },
            )
            continue

        if event_type == "content_block_start":
            continue

        if event_type == "content_block_delta":
            raw_delta = data.get("delta")
            delta: dict[str, Any] = raw_delta if isinstance(raw_delta, dict) else {}
            delta_type = str(delta.get("type") or "")
            if delta_type == "text_delta":
                text = str(delta.get("text") or "")
                if text:
                    yield _frame(
                        "text_delta",
                        event_id,
                        {"stream_id": stream_id, "text": text},
                    )
            elif delta_type == "citation_delta":
                citation = _public_citation(delta.get("citation"))
                if citation is None:
                    continue
                key = _citation_key(citation)
                if key and key not in seen_citations:
                    seen_citations.add(key)
                    yield _frame(
                        "citation",
                        event_id,
                        {"stream_id": stream_id, "citation": citation},
                    )
            continue

        if event_type == "content_block_stop":
            continue

        if event_type == "tool_executing":
            private_activity_id = str(data.get("tool_use_id") or "")
            label = str(data.get("display_label") or "Cyrenza is working")[:240]
            if private_activity_id:
                activity_id = public_activity_ids.setdefault(
                    private_activity_id,
                    f"activity-{uuid.uuid4()}",
                )
                activity_labels[private_activity_id] = label
                yield _frame(
                    "activity",
                    event_id,
                    {
                        "stream_id": stream_id,
                        "activity_id": activity_id,
                        "status": "running",
                        "label": label,
                    },
                )
            continue

        if event_type == "tool_progress":
            private_activity_id = str(data.get("tool_use_id") or "")
            if not private_activity_id:
                continue
            activity_id = public_activity_ids.setdefault(
                private_activity_id,
                f"activity-{uuid.uuid4()}",
            )
            progress: dict[str, Any] = {
                "stream_id": stream_id,
                "activity_id": activity_id,
                "status": "running",
                "label": activity_labels.get(private_activity_id, "Cyrenza is working"),
            }
            percent = data.get("percent")
            if isinstance(percent, (int, float)) and not isinstance(percent, bool):
                progress["progress"] = max(0.0, min(100.0, float(percent)))
            yield _frame("activity", event_id, progress)
            continue

        if event_type == "tool_result":
            private_activity_id = str(data.get("tool_use_id") or "")
            activity_id = public_activity_ids.get(private_activity_id, "")
            label = str(
                data.get("display_label") or activity_labels.get(private_activity_id) or "Cyrenza completed the work"
            )[:240]
            if activity_id:
                yield _frame(
                    "activity",
                    event_id,
                    {
                        "stream_id": stream_id,
                        "activity_id": activity_id,
                        "status": "failed" if bool(data.get("is_error")) else "completed",
                        "label": label,
                    },
                )
                activity_labels.pop(private_activity_id, None)
                public_activity_ids.pop(private_activity_id, None)

            from cyrenza.pipeline.presentation import (
                normalize_assistant_document,
                normalize_assistant_presentation,
                public_assistant_result_id,
            )

            presentation = normalize_assistant_presentation(
                data.get("presentation"),
            )
            if presentation:
                result_id = public_assistant_result_id(data, presentation)
                if result_id is None:
                    continue
                yield _frame(
                    "result",
                    _next_id(event_id, "result"),
                    {
                        "stream_id": stream_id,
                        "result_id": result_id,
                        "kind": "presentation",
                        "presentation": presentation,
                    },
                )

            document = normalize_assistant_document(data.get("artifact"))
            if document:
                yield _frame(
                    "result",
                    _next_id(event_id, "document"),
                    {
                        "stream_id": stream_id,
                        "result_id": str(document["artifact_id"]),
                        "kind": "document",
                        "document": document,
                    },
                )
            continue

        if event_type == "choice":
            action: dict[str, Any] = {
                key: data[key]
                for key in (
                    "choice_id",
                    "prompt_text",
                    "options",
                    "default_option_id",
                    "allow_freeform",
                    "timeout_seconds",
                    "action_kind",
                    "reason",
                    "required_document_kinds",
                    "accepted_extensions",
                    "multiple",
                    "target",
                )
                if key in data
            }
            yield _frame(
                "user_action",
                event_id,
                {"stream_id": stream_id, **action},
            )
            continue

        if event_type == "message_delta":
            raw_delta = data.get("delta")
            delta = raw_delta if isinstance(raw_delta, dict) else {}
            stop_reason = str(delta.get("stop_reason") or stop_reason)
            citations = delta.get("citations") or data.get("citations") or []
            if isinstance(citations, list):
                for position, citation in enumerate(citations):
                    citation = _public_citation(citation)
                    if citation is None:
                        continue
                    key = _citation_key(citation)
                    if not key or key in seen_citations:
                        continue
                    seen_citations.add(key)
                    yield _frame(
                        "citation",
                        _next_id(event_id, f"citation-{position}"),
                        {"stream_id": stream_id, "citation": citation},
                    )
            continue

        if event_type == "conversation_title":
            yield _frame(
                "conversation_title",
                event_id,
                {
                    "stream_id": stream_id,
                    "conversation_id": str(data.get("conversation_id") or ""),
                    "title": str(data.get("title") or "")[:200],
                },
            )
            continue

        if event_type == "safety_warning":
            raw_warning = data.get("warning")
            warning: dict[str, Any] = raw_warning if isinstance(raw_warning, dict) else {}
            raw_warnings = data.get("warnings")
            warnings: list[Any] = raw_warnings if isinstance(raw_warnings, list) else []
            if warning:
                warnings = [warning]
            for position, item in enumerate(warnings):
                if not isinstance(item, dict):
                    continue
                yield _frame(
                    "warning",
                    _next_id(event_id, str(position)),
                    {
                        "stream_id": stream_id,
                        "code": str(item.get("type") or "warning")[:80],
                        "message": str(item.get("message") or "Cyrenza requires your attention.")[:500],
                    },
                )
            continue

        if event_type in {"stream_error", "error"}:
            yield _frame(
                "stream_error",
                event_id,
                {
                    "stream_id": stream_id,
                    "error_code": str(data.get("error_code") or "STREAM_ERROR")[:80],
                    "error_message": str(data.get("error_message") or "The response was interrupted.")[:500],
                    "recoverable": bool(data.get("recoverable")),
                    "partial_content": bool(data.get("partial_content")),
                    **(
                        {"retry_after_ms": data["retry_after_ms"]}
                        if isinstance(data.get("retry_after_ms"), int)
                        else {}
                    ),
                },
            )
            continue

        if event_type == "message_stop":
            yield _frame(
                "message_stop",
                event_id,
                {"stream_id": stream_id, "stop_reason": stop_reason},
            )
            continue

        if event_type == "ping":
            yield _frame("ping", event_id, {"stream_id": stream_id})


__all__ = ["PUBLIC_EVENT_TYPES", "project_public_stream"]
