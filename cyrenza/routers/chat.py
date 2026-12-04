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
from collections.abc import AsyncGenerator
from contextlib import aclosing

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from cyrenza.agents.registry import AgentRegistry
from cyrenza.app_deps import AuthContext, get_current_user, get_redis, get_session
from cyrenza.app_utils import SSEResponse
from cyrenza.assistant.instructions import admit_instruction, execute_instruction
from cyrenza.config import get_settings
from cyrenza.models import (
    AssistantStreamStateOut,
    ChatRequest,
    ChatResponse,
)
from cyrenza.pipeline.events import safety_warning
from cyrenza.pipeline.sse_accumulator import (
    fetch_stream_meta,
    is_terminal_event,
    read_events_after,
    read_events_block,
    sse_frame,
)
from cyrenza.pipeline.stream import run_pipeline

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["chat"])


@router.post(
    "/chat/completions", response_model=ChatResponse,
    response_model_exclude_none=True, response_model_exclude_unset=True,
)
async def chat_completions(
    body: ChatRequest,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    registry: AgentRegistry = request.app.state.agent_registry
    if not body.stream:
        return await execute_instruction(
            request=body, auth=auth, registry=registry, db=session, redis_factory=get_redis,
        )
    body, injection_detected = await admit_instruction(body, auth=auth, session=session)

    if body.stream:
        # Phase A1 — stream_id is generated here (not inside
        # run_pipeline) so we can (a) surface it to the client via
        # the X-Stream-ID header before any event flushes and
        # (b) set up the Redis accumulator keyed on the same id.
        stream_id = str(uuid.uuid4())
        redis = get_redis()

        from sqlalchemy.ext.asyncio import async_sessionmaker

        from cyrenza.db import get_worker_session_factory
        from cyrenza.pipeline.stream_execution import StreamExecution, produce_stream
        from cyrenza.security.derived_access import guard_stream_output

        request_id = getattr(request.state, "request_id", None)

        # Phase 8 — per-tenant concurrent-stream limit. INCR a counter
        # keyed on tenant; reject with 429 if we'd exceed the ceiling.
        # The DECR lives inside the generator's finally block so a
        # crashed producer still releases its slot (plus the Redis
        # EXPIRE is a backstop).
        settings = get_settings()
        max_streams = int(settings.max_concurrent_streams_per_tenant)
        counter_key = f"cyrenza:stream:{auth.tenant_id}"
        expire_s = int(settings.streaming_timeout_seconds) + 30
        try:
            count = await redis.incr(counter_key)
            await redis.expire(counter_key, expire_s)
        # rationale: router-level guard; degrade to typed error response rather than 500
        except Exception:
            # Redis outage — don't block traffic on an observability
            # control. Treat as uncounted.
            count = 0
        if count and count > max_streams:
            try:
                await redis.decr(counter_key)
            # rationale: router-level guard; degrade to typed error response rather than 500
            except Exception:
                pass
            try:
                from cyrenza.observability.metrics import (
                    record_stream_rate_limited,
                )
                record_stream_rate_limited(tenant_id=auth.tenant_id)
            # rationale: router-level guard; degrade to typed error response rather than 500
            except Exception:
                pass
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Concurrent stream limit ({max_streams}) exceeded "
                    "for this tenant. Wait for an in-flight request to "
                    "complete."
                ),
            )


        try:
            # Admission owns this transaction; production owns a new session.
            # Do not prepare execution when the concurrency guard rejects it.
            await session.commit()
            reader_factory = async_sessionmaker(session.bind, expire_on_commit=False)
            worker_factory = (
                reader_factory if session.get_bind().dialect.name == "sqlite"
                else get_worker_session_factory()
            )
        except BaseException:
            if count:
                try:
                    await redis.decr(counter_key)
                # rationale: slot-release failure must not hide admission failure
                except Exception:
                    logger.warning("stream_slot_release_failed", stream_id=stream_id)
            raise

        async def produce():
            try:
                warning = safety_warning(
                    stream_id, "prompt_injection_detected",
                    "Your message contained a pattern commonly used for prompt-injection "
                    "attempts. The request is being processed normally; this notice is informational.",
                ).to_sse() if injection_detected else None
                async with aclosing(produce_stream(
                    body=body, auth=auth, registry=registry,
                    worker_factory=worker_factory, reader_factory=reader_factory,
                    redis=redis, stream_id=stream_id, pipeline=run_pipeline,
                    request_id=request_id, warning=warning, slot_reserved=bool(count),
                )) as stream:
                    async for frame in stream:
                        yield frame
            finally:
                if count:
                    try:
                        await redis.decr(counter_key)
                    # rationale: slot release must not hide execution failure
                    except Exception:
                        logger.warning("stream_slot_release_failed", stream_id=stream_id)

        execution = StreamExecution(
            stream_id=stream_id, tenant_id=auth.tenant_id, user_id=auth.user_id,
            source=produce,
        )
        # Recheck at delivery too: already-queued bytes can outlive an access
        # revocation. Closing this reader never closes the producer.
        delivery = guard_stream_output(
            execution.frames(), auth=auth, session_factory=reader_factory,
            stream_id=stream_id, conversation_id=body.conversation_id,
            workspace_id=body.workspace_id,
        )
        return SSEResponse(
            delivery,
            extra_headers=[(b"x-stream-id", stream_id.encode("utf-8"))],
        )


@router.post("/chat/completions/{stream_id}/cancel", status_code=204, response_class=Response)
async def cancel_chat_completion(
    stream_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Request cancellation, not deletion or rollback of completed tool effects."""
    from cyrenza.pipeline.stream_execution import cancel_execution
    from cyrenza.pipeline.stream_persistence import fetch_snapshot

    task = cancel_execution(stream_id, tenant_id=auth.tenant_id, user_id=auth.user_id)
    if task is not None:
        # Acknowledgement means the producer released its transaction. Do not
        # let a new instruction race the cancelled turn's final persistence.
        done, _ = await asyncio.wait({task}, timeout=5)
        if not done:
            raise HTTPException(409, "Stop requested; the response is still finishing cleanup. Retry shortly.")
        return Response(status_code=204)
    # Idempotent after completion; never expose another principal's stream.
    snapshot = await fetch_snapshot(
        session=session, stream_id=stream_id, tenant_id=auth.tenant_id, user_id=auth.user_id,
    )
    meta = await fetch_stream_meta(get_redis(), stream_id=stream_id) if snapshot is None else None
    if snapshot is None and not (
        meta and meta.get("tenant_id") == auth.tenant_id and meta.get("user_id") == auth.user_id
    ):
        raise HTTPException(404, "Stream not found")
    if snapshot is not None and snapshot["status"] == "streaming":
        from cyrenza.pipeline.stream_persistence import mark_snapshot_interrupted

        # Stop also wins the narrow admitted-but-not-dispatched restart window.
        await mark_snapshot_interrupted(session=session, stream_id=stream_id)
        await session.commit()
    return Response(status_code=204)


@router.get("/chat/completions/{stream_id}/resume")
async def chat_completions_resume(
    stream_id: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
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
    if (
        meta is None
        or meta.get("tenant_id") != auth.tenant_id
        or meta.get("user_id") != auth.user_id
    ):
        try:
            from cyrenza.observability.metrics import record_sse_resume_request
            record_sse_resume_request(outcome="not_found")
        # rationale: router-level guard; degrade to typed error response rather than 500
        except Exception:
            pass
        raise HTTPException(status_code=404, detail="Stream not found")

    from cyrenza.routers.conversations import _owned_conversation_or_404
    if not meta.get("conversation_id"):
        from cyrenza.pipeline.stream_persistence import fetch_snapshot

        snapshot = await fetch_snapshot(session=session, stream_id=stream_id, tenant_id=auth.tenant_id, user_id=auth.user_id)
        if snapshot:
            meta = {**meta, "conversation_id": snapshot["conversation_id"]}
    conversation_id = meta.get("conversation_id")
    if not conversation_id:
        raise HTTPException(status_code=404, detail="Stream not found")
    await _owned_conversation_or_404(conversation_id, auth, session)

    logger.info(
        "sse_resume_requested",
        stream_id=stream_id,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        last_event_id=last_event_id,
        status=meta.get("status"),
    )

    return SSEResponse(
        _guard_resumed_stream(
            auth=auth, session=session,
            redis=redis,
            stream_id=stream_id,
            meta=meta,
            last_event_id=last_event_id,
        ),
        extra_headers=[
            (b"x-stream-id", stream_id.encode("utf-8")),
        ],
    )


async def _guard_resumed_stream(*, auth, session, **kwargs):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from cyrenza.security.derived_access import guard_stream_output

    guarded = guard_stream_output(
        _resume_generator(**kwargs), auth=auth,
        session_factory=async_sessionmaker(session.bind, expire_on_commit=False),
        stream_id=kwargs["stream_id"], conversation_id=kwargs["meta"].get("conversation_id"),
    )
    async with aclosing(guarded):
        async for frame in guarded:
            yield frame


@router.get(
    "/chat/completions/{stream_id}/state",
    response_model=AssistantStreamStateOut,
    response_model_exclude_none=True,
    response_model_exclude_unset=True,
)
async def chat_completions_state(
    stream_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """JSON snapshot of an in-flight or recently-completed turn.

    The streaming-resume endpoint replays SSE events; this endpoint
    returns the current accumulated state as JSON. Useful when the FE
    has lost SSE connectivity (page reload, mobile background) and just
    wants the latest text, customer-facing results, and status without
    re-establishing a stream. Private tool execution and model state are
    intentionally not part of this response.

    Behaviour:
      * Stream not found / wrong tenant → 404
      * Streaming → returns partial content (status='streaming')
      * Completed → returns final content (status='completed')
      * Interrupted → returns last-seen content (status='interrupted')

    Backed by ``streaming_message_snapshots`` (incrementally persisted
    on every text delta, throttled to ~5s/~500-char). For completed
    turns the canonical ``MessageRow`` is the eventual source of truth;
    the snapshot mirrors the final content for fast reads.
    """
    from cyrenza.pipeline.presentation import project_assistant_results, project_assistant_row_metadata
    from cyrenza.pipeline.stream_persistence import fetch_snapshot

    snap = await fetch_snapshot(
        session=session,
        stream_id=stream_id,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    if snap is None:
        raise HTTPException(404, "Stream state not found")
    from cyrenza.routers.conversations import _owned_conversation_or_404
    from cyrenza.security.derived_access import evidence_references, require_material_access

    await _owned_conversation_or_404(snap["conversation_id"], auth, session)
    await require_material_access(references=evidence_references(snap["tool_calls"]), auth=auth, session=session)

    from cyrenza.models import MessageRow
    message = await session.get(MessageRow, snap["message_id"])
    metadata = project_assistant_row_metadata(message) if message and message.tenant_id == auth.tenant_id else {}

    return {
        "stream_id": snap["stream_id"],
        "conversation_id": snap["conversation_id"],
        "message_id": snap["message_id"],
        "status": snap["status"],
        "content": snap["content"],
        "results": project_assistant_results(snap["tool_calls"]),
        "started_at": snap["started_at"],
        "updated_at": snap["updated_at"],
        "final_committed_at": snap["final_committed_at"],
        "metadata": metadata or None,
    }


async def _prepend_safety_warning(
    warning_bytes: bytes,
    inner: AsyncGenerator[bytes, None],
) -> AsyncGenerator[bytes, None]:
    """Yield a single warning SSE frame, then forward every frame from
    ``inner``. Persisted to Redis like any other event because the wrap
    happens before :func:`accumulate_stream`.
    """
    yield warning_bytes
    async with aclosing(inner):
        async for frame in inner:
            yield frame


async def _resume_generator(
    *,
    redis,
    stream_id: str,
    meta: dict[str, str],
    last_event_id: str | None,
) -> AsyncGenerator[bytes, None]:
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
        if event_type == "activity":
            last_seen = entry_id
            continue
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
                record_sse_resume_events_delivered,
                record_sse_resume_request,
            )
            record_sse_resume_request(outcome="replayed")
            record_sse_resume_events_delivered(events_sent)
        # rationale: router-level guard; degrade to typed error response rather than 500
        except Exception:
            pass
        return

    # Stage 3 — the stream was in flight when the meta hash was read.
    # Loop on XREAD BLOCK. We poll the meta hash between blocks so a
    # producer that crashes (status flipping to ``interrupted``)
    # doesn't leave this generator blocked forever.
    started_wait = time.monotonic()
    attached = False
    last_yield_at = time.monotonic()
    # Phase 8 — resume-endpoint heartbeat. If an XREAD BLOCK returns
    # empty and >5s has passed since the last byte we flushed,
    # emit a ``ping`` frame so proxies + clients know the connection
    # is alive. Ping frames have no id so the client's Last-Event-ID
    # doesn't drift.
    heartbeat_gap_s = 5.0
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
                if event_type == "activity":
                    last_seen = entry_id
                    continue
                yield sse_frame(event_type, entry_id, data)
                events_sent += 1
                last_seen = entry_id
                last_yield_at = time.monotonic()
                if is_terminal_event(event_type):
                    terminal_seen = True
            if terminal_seen:
                break
        else:
            if time.monotonic() - last_yield_at >= heartbeat_gap_s:
                yield b"event: ping\ndata: {}\n\n"
                last_yield_at = time.monotonic()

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
                    if event_type == "activity":
                        last_seen = entry_id
                        continue
                    yield sse_frame(event_type, entry_id, data)
                    events_sent += 1
                    last_seen = entry_id
                    if is_terminal_event(event_type):
                        terminal_seen = True
                break

    try:
        from cyrenza.observability.metrics import (
            record_sse_resume_events_delivered,
            record_sse_resume_request,
        )
        record_sse_resume_request(
            outcome="attached" if attached else "replayed",
        )
        record_sse_resume_events_delivered(events_sent)
    # rationale: router-level guard; degrade to typed error response rather than 500
    except Exception:
        pass
