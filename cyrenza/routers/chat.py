"""Chat completions — the core endpoint.

Phase A1 — the streaming response is now wrapped in the SSE
accumulator so every event also lands in a Redis Stream. A client
whose network drops mid-response reconnects with
``Last-Event-ID: <redis_id>`` against ``GET /v1/chat/completions/
{stream_id}/resume`` and either replays the tail or attaches live.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from typing import AsyncIterator

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request

from cyrenza.agents.registry import AgentRegistry
from cyrenza.app_deps import AuthContext, get_current_user, get_redis, get_session
from cyrenza.app_utils import SSEResponse, validate_workspace_access
from cyrenza.config import get_settings
from cyrenza.models import ChatRequest
from cyrenza.pipeline.sse_accumulator import (
    accumulate_stream,
    fetch_stream_meta,
    is_terminal_event,
    read_events_after,
    read_events_block,
    sse_frame,
)
from cyrenza.pipeline.stream import run_pipeline

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["chat"])


@router.post("/chat/completions")
async def chat_completions(
    body: ChatRequest,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    registry: AgentRegistry = request.app.state.agent_registry

    if body.workspace_id:
        await validate_workspace_access(body.workspace_id, auth.tenant_id, session)

    if body.stream:
        # Phase A1 — stream_id is generated here (not inside
        # run_pipeline) so we can (a) surface it to the client via
        # the X-Stream-ID header before any event flushes and
        # (b) set up the Redis accumulator keyed on the same id.
        stream_id = str(uuid.uuid4())
        redis = get_redis()

        pipeline_gen = run_pipeline(
            request=body,
            auth=auth,
            registry=registry,
            db=session,
            redis=redis,
            http_request=request,
            stream_id=stream_id,
        )
        accumulated = accumulate_stream(
            pipeline_gen,
            stream_id=stream_id,
            redis=redis,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=body.conversation_id,
        )
        return SSEResponse(
            accumulated,
            extra_headers=[
                (b"x-stream-id", stream_id.encode("utf-8")),
            ],
        )
    else:
        from cyrenza.pipeline.stream import run_pipeline_sync
        result = await run_pipeline_sync(
            request=body,
            auth=auth,
            registry=registry,
            db=session,
            redis=get_redis(),
        )
        return result


@router.get("/chat/completions/{stream_id}/resume")
async def chat_completions_resume(
    stream_id: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
):
    """Reconnect to an in-flight or just-completed SSE stream.

    Phase A1. The client sends its last-seen event id in
    ``Last-Event-ID`` (per RFC 8895). Behaviour:

      * Stream not found / expired  → HTTP 404 (not leaking existence
        across tenants).
      * Wrong tenant                → HTTP 404 (same reason).
      * Completed stream            → replay events after Last-Event-ID
        as SSE, close.
      * In-flight stream            → attach live via XREAD BLOCK,
        stream every new event until terminal.
      * Last-Event-ID absent        → replay the whole stream from
        start.

    Auth is the same JWT / API key flow as the primary chat endpoint
    — validated once at connection start; the long-lived response is
    bound to that identity for its lifetime.
    """
    redis = get_redis()
    last_event_id = request.headers.get("last-event-id") or None

    meta = await fetch_stream_meta(redis, stream_id=stream_id)
    if meta is None or meta.get("tenant_id") != auth.tenant_id:
        try:
            from cyrenza.observability.metrics import record_sse_resume_request
            record_sse_resume_request(outcome="not_found")
        except Exception:
            pass
        raise HTTPException(status_code=404, detail="Stream not found")

    # NB: we don't check user_id — another user on the same tenant who
    # has the stream_id (typically from URL sharing) can still observe
    # the same events. Conversation-level access control is handled by
    # existing endpoints; the resume endpoint mirrors the real stream's
    # readability.

    logger.info(
        "sse_resume_requested",
        stream_id=stream_id,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        last_event_id=last_event_id,
        status=meta.get("status"),
    )

    return SSEResponse(
        _resume_generator(
            redis=redis,
            stream_id=stream_id,
            meta=meta,
            last_event_id=last_event_id,
        ),
        extra_headers=[
            (b"x-stream-id", stream_id.encode("utf-8")),
        ],
    )


async def _resume_generator(
    *,
    redis,
    stream_id: str,
    meta: dict[str, str],
    last_event_id: str | None,
) -> AsyncIterator[bytes]:
    """Produce SSE bytes for a resume request.

    Replays events after ``last_event_id`` from Redis, then — if the
    stream is still in flight — loops on XREAD BLOCK until a terminal
    event arrives, the meta flips to ``interrupted``/``broken``, or
    the server-side wait ceiling fires.
    """
    settings = get_settings()
    block_ms = int(settings.sse_resume_block_ms)
    max_wait = float(settings.sse_resume_max_wait_seconds)

    # Stage 1 — replay everything persisted so far.
    replay = await read_events_after(
        redis, stream_id=stream_id, after_id=last_event_id,
    )
    events_sent = 0
    last_seen = last_event_id
    terminal_seen = False
    for entry_id, event_type, data in replay:
        yield sse_frame(event_type, entry_id, data)
        events_sent += 1
        last_seen = entry_id
        if is_terminal_event(event_type):
            terminal_seen = True
            break

    status = str(meta.get("status", "in_progress"))

    # Stage 2 — if the meta said "completed" before we started, we're
    # done. Any events that arrived AFTER we read the meta hash are
    # already covered by the XRANGE above (completed streams don't
    # grow).
    if terminal_seen or status in ("completed", "interrupted", "broken"):
        try:
            from cyrenza.observability.metrics import (
                record_sse_resume_request,
                record_sse_resume_events_delivered,
            )
            record_sse_resume_request(outcome="replayed")
            record_sse_resume_events_delivered(events_sent)
        except Exception:
            pass
        return

    # Stage 3 — the stream was in flight when the meta hash was read.
    # Loop on XREAD BLOCK. We poll the meta hash between blocks so a
    # producer that crashes (status flipping to ``interrupted``)
    # doesn't leave this generator blocked forever.
    started_wait = time.monotonic()
    attached = False
    while True:
        if time.monotonic() - started_wait > max_wait:
            break

        # Block for new events after last_seen (or "0-0" to mean
        # "anything at all" when the caller is resuming a not-yet-
        # started stream — unusual but safe).
        new_events = await read_events_block(
            redis,
            stream_id=stream_id,
            after_id=last_seen or "0-0",
            block_ms=block_ms,
        )
        if new_events:
            attached = True
            for entry_id, event_type, data in new_events:
                yield sse_frame(event_type, entry_id, data)
                events_sent += 1
                last_seen = entry_id
                if is_terminal_event(event_type):
                    terminal_seen = True
            if terminal_seen:
                break

        # If the producer side has already finished (we missed the
        # terminal event, or there wasn't one because the producer
        # crashed), stop waiting.
        fresh = await fetch_stream_meta(redis, stream_id=stream_id)
        if fresh is not None:
            fresh_status = str(fresh.get("status", "in_progress"))
            if fresh_status in ("completed", "interrupted", "broken"):
                # Drain anything remaining that the block missed.
                tail = await read_events_after(
                    redis, stream_id=stream_id, after_id=last_seen,
                )
                for entry_id, event_type, data in tail:
                    yield sse_frame(event_type, entry_id, data)
                    events_sent += 1
                    last_seen = entry_id
                    if is_terminal_event(event_type):
                        terminal_seen = True
                break

    try:
        from cyrenza.observability.metrics import (
            record_sse_resume_request,
            record_sse_resume_events_delivered,
        )
        record_sse_resume_request(
            outcome="attached" if attached else "replayed",
        )
        record_sse_resume_events_delivered(events_sent)
    except Exception:
        pass
