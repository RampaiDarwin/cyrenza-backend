"""Tier A2 + Tier E4 — batch-run status + SSE resume endpoints.

Two shapes:

* ``GET /v1/batches/{batch_run_id}`` — polling fallback. Returns the
  BatchRunRow's status + ``result_data`` (when complete). Used by
  the agent-loop result handoff when the caller wants a single
  point-in-time read.

* ``GET /v1/batches/{stream_id}/events`` (Tier E4, lifts A2.5) —
  SSE resume endpoint. Mirrors ``chat_completions_resume`` byte-for-
  byte: replay missed events via ``Last-Event-ID``, live-attach via
  XREAD BLOCK while the producer is in flight, close on terminal
  events (``corpus_completed`` / ``corpus_failed``) or server-side
  wait ceiling.

The two endpoints share nothing except the router — different
identifiers (batch_run_id vs stream_id), different back-ends (DB vs
Redis Stream), different lifecycles. Keeping them in one file is
purely an operational convenience.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import SSEResponse
from cyrenza.config import get_settings
from cyrenza.db import get_redis
from cyrenza.pipeline.sse_accumulator import (
    fetch_stream_meta,
    is_terminal_event,
    read_events_after,
    read_events_block,
    sse_frame,
)

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["batches"])


@router.get("/batches/{batch_run_id}")
async def get_batch_run_status(
    batch_run_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return status + (when complete) result_data for one batch run.

    Multi-tenant: the row's ``tenant_id`` must match the
    authenticated tenant; otherwise 404 (not 403 — we don't want to
    confirm the row exists under a different tenant).
    """
    from cyrenza.models import BatchRunRow

    row = await session.get(BatchRunRow, batch_run_id)
    if not row or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Batch run not found")

    body: dict = {
        "batch_run_id": row.id,
        "status": row.status,
        "attempts": row.attempts,
        "max_attempts": row.max_attempts,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "last_error": row.last_error,
    }
    if row.status == "retrying" and row.next_retry_at:
        body["next_retry_at"] = row.next_retry_at.isoformat()
    if row.status == "completed" and row.result_data is not None:
        body["result"] = row.result_data
    return body


@router.get("/batches/{stream_id}/events")
async def batches_events_resume(
    stream_id: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
):
    """Reconnect to a corpus-run SSE stream (Tier E4, lifts A2.5).

    Mirrors ``chat_completions_resume`` — same Redis Stream back-end,
    same ``Last-Event-ID`` replay semantics, same XREAD BLOCK
    live-attach. The only difference is the producer: the chat
    pipeline wraps its own byte stream via ``accumulate_stream``;
    corpus runs write events directly via
    ``xadd_external_event`` from the hierarchical orchestrator.

    Behaviour:

    * Stream not found / expired  → HTTP 404.
    * Wrong tenant                → HTTP 404 (don't leak existence).
    * Completed stream            → replay after ``Last-Event-ID``, close.
    * In-flight stream            → attach live via XREAD BLOCK,
      yield until a terminal event (``corpus_completed`` /
      ``corpus_failed``) or the server-side wait ceiling fires.
    """
    redis = get_redis()
    last_event_id = request.headers.get("last-event-id") or None

    meta = await fetch_stream_meta(redis, stream_id=stream_id)
    if meta is None or meta.get("tenant_id") != auth.tenant_id:
        raise HTTPException(status_code=404, detail="Stream not found")

    logger.info(
        "batches_sse_resume_requested",
        stream_id=stream_id,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        last_event_id=last_event_id,
        status=meta.get("status"),
    )

    return SSEResponse(
        _corpus_resume_generator(
            redis=redis,
            stream_id=stream_id,
            meta=meta,
            last_event_id=last_event_id,
        ),
        extra_headers=[
            (b"x-stream-id", stream_id.encode("utf-8")),
        ],
    )


async def _corpus_resume_generator(
    *,
    redis,
    stream_id: str,
    meta: dict[str, str],
    last_event_id: str | None,
) -> AsyncIterator[bytes]:
    """Produce SSE bytes for a corpus-run resume request.

    Behaviour mirrors ``chat._resume_generator`` exactly — factored
    separately here so the chat-specific observability metrics don't
    fire on corpus resumes.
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

    # Stage 2 — completed/interrupted before we started → close.
    if terminal_seen or status in (
        "completed", "interrupted", "broken", "failed",
    ):
        return

    # Stage 3 — in-flight. Loop on XREAD BLOCK with a ping heartbeat
    # so proxies + clients know the connection is alive between
    # cluster-done events (which arrive every few minutes on a
    # long run, not every few seconds).
    started_wait = time.monotonic()
    last_yield_at = time.monotonic()
    heartbeat_gap_s = 5.0
    while True:
        if time.monotonic() - started_wait > max_wait:
            break

        new_events = await read_events_block(
            redis,
            stream_id=stream_id,
            after_id=last_seen or "0-0",
            block_ms=block_ms,
        )
        if new_events:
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

        # If the producer flipped meta status off in-progress while
        # we were blocking, stop. Prevents zombie reconnects on
        # interrupted producers.
        try:
            fresh = await fetch_stream_meta(redis, stream_id=stream_id)
        # rationale: batch SSE streaming — best-effort frame; never break the response stream
        except Exception:
            fresh = meta
        if fresh and fresh.get("status") != "in_progress":
            break

    logger.info(
        "batches_sse_resume_completed",
        stream_id=stream_id,
        events_sent=events_sent,
        terminal_seen=terminal_seen,
    )
