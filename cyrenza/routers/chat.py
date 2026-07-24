"""Chat completions — the core endpoint.

Phase A1 — the streaming response is now wrapped in the SSE
accumulator so every event also lands in a Redis Stream. A client
whose network drops mid-response reconnects with
``Last-Event-ID: <redis_id>`` against ``GET /v1/chat/completions/
{stream_id}/resume`` and either replays the tail or attaches live.
"""
from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request

from cyrenza.agents.registry import CRE_CONCIERGE_AGENT_ID, AgentRegistry
from cyrenza.app_deps import AuthContext, get_current_user, get_redis, get_session
from cyrenza.app_utils import SSEResponse, log_activity, require_workspace_member
from cyrenza.config import get_settings
from cyrenza.models import ChatRequest
from cyrenza.pipeline.events import safety_warning
from cyrenza.pipeline.sse_accumulator import (
    accumulate_stream,
    fetch_stream_meta,
    is_terminal_event,
    read_events_after,
    read_events_block,
    sse_frame,
)
from cyrenza.pipeline.stream import run_pipeline
from cyrenza.security.prompt_guard import (
    detect_injection_attempt,
    sanitize_user_input,
)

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

    if body.agent_id:
        if body.agent_id != CRE_CONCIERGE_AGENT_ID:
            raise HTTPException(
                403,
                "CRE specialists are internal skills; select cyrenza-concierge",
            )
        # The Concierge is the public identity. Internal routing still selects
        # the best CRE skill for each turn.
        body = body.model_copy(update={"agent_id": None})

    if body.workspace_id:
        # Chat completions create messages + artifacts in the workspace —
        # require EDITOR (above VIEWER read-only). Tenant admins bypass.
        await require_workspace_member(
            body.workspace_id, auth, session, min_role="editor",
        )

        # Per-workspace agent allowlist enforcement. If the caller named
        # a specific agent, ensure it's not disabled at the workspace
        # tier (workspace settings.disabled_agents) or the tenant tier.
        # Autonomous routing inside run_pipeline already filters via
        # registry.get_for_tenant — this guard catches direct agent_id
        # invocations.
        if body.agent_id:
            from cyrenza.routers.agents import _resolve_agent_allowlist
            disabled = await _resolve_agent_allowlist(
                auth, session, body.workspace_id,
            )
            allowed_ids = {
                a.agent_id for a in registry.get_for_tenant(disabled)
            }
            if body.agent_id not in allowed_ids:
                raise HTTPException(
                    403,
                    f"Agent {body.agent_id!r} is disabled in this workspace",
                )

        if body.deal_id:
            from cyrenza.models import DealRow

            deal = await session.get(DealRow, body.deal_id)
            if (
                deal is None
                or deal.tenant_id != auth.tenant_id
                or deal.workspace_id != body.workspace_id
            ):
                raise HTTPException(404, "Deal not found")

        if body.conversation_id:
            from cyrenza.models import ConversationRow

            conversation = await session.get(
                ConversationRow, body.conversation_id,
            )
            if conversation is not None:
                if (
                    conversation.tenant_id != auth.tenant_id
                    or conversation.workspace_id != body.workspace_id
                    or conversation.user_id != auth.user_id
                ):
                    raise HTTPException(404, "Conversation not found")
                if (
                    body.deal_id is not None
                    and conversation.deal_id != body.deal_id
                ):
                    raise HTTPException(
                        409,
                        "Conversation is already linked to a different deal",
                    )
                if body.deal_id is None and conversation.deal_id is not None:
                    body = body.model_copy(
                        update={"deal_id": conversation.deal_id},
                    )

    # PR-I2: prompt-injection guard. Sanitises delimiter-like sequences
    # in the user message and audits any pattern hit. Defense-in-depth —
    # the request still runs; the warning surfaces on the SSE stream
    # (streaming path) and in the activity log (both paths).
    original_message = body.message or ""
    injection_detected = detect_injection_attempt(original_message)
    sanitized_message = sanitize_user_input(original_message)
    if sanitized_message != original_message:
        body = body.model_copy(update={"message": sanitized_message})
    if injection_detected:
        await log_activity(
            auth, "prompt_injection_detected", "chat_message",
            resource_id=body.conversation_id,
            details={
                "preview": original_message[:200],
                "length": len(original_message),
            },
            db=session,
        )

    if body.stream:
        # Phase A1 — stream_id is generated here (not inside
        # run_pipeline) so we can (a) surface it to the client via
        # the X-Stream-ID header before any event flushes and
        # (b) set up the Redis accumulator keyed on the same id.
        stream_id = str(uuid.uuid4())
        redis = get_redis()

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

        pipeline_gen = run_pipeline(
            request=body,
            auth=auth,
            registry=registry,
            db=session,
            redis=redis,
            http_request=request,
            stream_id=stream_id,
        )
        if injection_detected:
            warning_evt = safety_warning(
                stream_id,
                "prompt_injection_detected",
                "Your message contained a pattern commonly used for prompt-injection "
                "attempts. The request is being processed normally; this notice is "
                "informational.",
            )
            pipeline_gen = _prepend_safety_warning(warning_evt.to_sse(), pipeline_gen)
        accumulated = accumulate_stream(
            pipeline_gen,
            stream_id=stream_id,
            redis=redis,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=body.conversation_id,
        )

        async def _bounded(gen):
            try:
                async for frame in gen:
                    yield frame
            finally:
                try:
                    await redis.decr(counter_key)
                # rationale: router-level guard; degrade to typed error response rather than 500
                except Exception:
                    pass

        return SSEResponse(
            _bounded(accumulated),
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
        # rationale: router-level guard; degrade to typed error response rather than 500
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


@router.get("/chat/completions/{stream_id}/state")
async def chat_completions_state(
    stream_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """JSON snapshot of an in-flight or recently-completed turn.

    The streaming-resume endpoint replays SSE events; this endpoint
    returns the current accumulated state as JSON. Useful when the FE
    has lost SSE connectivity (page reload, mobile background) and just
    wants the latest text + tool calls + status without re-establishing
    a stream.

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
    from cyrenza.pipeline.stream_persistence import fetch_snapshot

    snap = await fetch_snapshot(
        session=session,
        stream_id=stream_id,
        tenant_id=auth.tenant_id,
    )
    if snap is None:
        raise HTTPException(404, "Stream state not found")

    return {
        "stream_id": snap["stream_id"],
        "conversation_id": snap["conversation_id"],
        "message_id": snap["message_id"],
        "agent_id": snap["agent_id"],
        "model": snap["model"],
        "status": snap["status"],
        "content": snap["content"],
        "tool_calls": snap["tool_calls"],
        "thinking_content": snap["thinking_content"],
        "started_at": snap["started_at"],
        "updated_at": snap["updated_at"],
        "final_committed_at": snap["final_committed_at"],
    }


async def _prepend_safety_warning(
    warning_bytes: bytes,
    inner: AsyncIterator[bytes],
) -> AsyncIterator[bytes]:
    """Yield a single warning SSE frame, then forward every frame from
    ``inner``. Persisted to Redis like any other event because the wrap
    happens before :func:`accumulate_stream`.
    """
    yield warning_bytes
    async for frame in inner:
        yield frame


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
