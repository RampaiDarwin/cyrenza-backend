"""Server-side SSE accumulation + reconnect (Phase A1).

Every byte that the chat endpoint streams to the client also lands in
a Redis Stream keyed by ``stream_id``. If the client's network blips
mid-response, it reconnects with the standard RFC 8895 ``Last-Event-ID``
header pointed at ``GET /v1/chat/completions/{stream_id}/resume`` and
the server either:

  * (a) replays the events the client missed (``status == completed``),
  * (b) attaches live to the in-flight producer via ``XREAD BLOCK``
    (``status == in_progress``), or
  * (c) returns 404 when the window has expired or the caller isn't
    the stream's owner.

Disconnects become UX hiccups, not data loss. The producer runs
regardless of client state — if the user never reconnects, the
accumulator still buffers the complete response for the TTL window,
and the conversation's ``MessageRow`` captures the final content as
before.

Design notes:

* **Storage shape** — each event is one ``XADD`` entry with two
  fields: ``event_type`` and ``data`` (the raw JSON payload). We do
  NOT store the original UUID ``event_id`` — instead, we REWRITE the
  outgoing SSE ``id:`` line with the Redis Stream id (format
  ``{ms}-{seq}``). That id IS monotonic, globally unique within the
  stream, and what clients echo in ``Last-Event-ID`` on reconnect.
  O(1) lookup via ``XRANGE id+``.
* **Meta key** — a small hash at ``sse:meta:{stream_id}`` holds
  ``{status, tenant_id, user_id, conversation_id, started_at,
  completed_at}``. The resume endpoint uses this to gate access +
  decide between replay and live-attach.
* **TTL** — both keys expire after ``settings.sse_stream_ttl_seconds``
  (default 3600s / 1h). Long enough to cover a commute-length
  network outage, short enough to bound Redis memory.
* **MAXLEN** — ``XADD`` uses approximate trimming
  (``maxlen=settings.sse_stream_max_events``, default 5000). A long
  conversation with heavy thinking deltas can easily emit 500–2000
  events per turn; 5000 gives headroom without requiring Redis to
  store arbitrarily large streams.
* **Failure tolerance** — Redis outage during persistence MUST NOT
  break the live stream. Every write is wrapped; on failure we log
  once per stream and stop trying, but continue yielding to the
  client. The resume endpoint simply returns 404 for streams that
  weren't persisted.
"""
from __future__ import annotations

import json
import re
import time
from collections.abc import AsyncIterator
from typing import Any

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


# Keyspace conventions. Kept in one place so the resume endpoint and
# the tests can agree.
META_KEY_PREFIX = "sse:meta:"
STREAM_KEY_PREFIX = "sse:stream:"


# Terminal event types — presence of one of these in the stream
# means "the producer is done; resume replays + closes". The
# accumulator uses this flag to decide ``completed`` vs ``interrupted``
# in the meta hash.
#
# Tier E4 extension: corpus runs use their own stream_id separate
# from the chat stream. They emit ``corpus_completed`` / ``corpus_failed``
# as their terminal markers so the SSE resume endpoint knows when to
# stop waiting on XREAD BLOCK.
_TERMINAL_EVENT_TYPES = frozenset({
    "message_stop", "stream_error",
    "corpus_completed", "corpus_failed",
})


def meta_key(stream_id: str) -> str:
    return f"{META_KEY_PREFIX}{stream_id}"


def stream_key(stream_id: str) -> str:
    return f"{STREAM_KEY_PREFIX}{stream_id}"


# One SSE frame = "event: X\nid: Y\ndata: Z\n\n". We only need
# event_type + data; id gets regenerated as the Redis Stream id.
# Tolerant of extra whitespace — the producer's emit path is
# stable, but this parser doesn't assume it.
_SSE_RE = re.compile(
    rb"(?s)^event:\s*(?P<event>[^\n]+)\n"
    rb"id:\s*(?P<id>[^\n]+)\n"
    rb"data:\s*(?P<data>.*?)\n\n$"
)


def _parse_sse_frame(frame: bytes) -> tuple[str, str, str] | None:
    """Return ``(event_type, original_id, data_json_str)`` or None if
    the frame doesn't match our emit shape (defensive — we control
    both ends so mismatches shouldn't happen in practice)."""
    m = _SSE_RE.match(frame)
    if not m:
        return None
    try:
        event_type = m.group("event").decode("utf-8", errors="replace").strip()
        original_id = m.group("id").decode("utf-8", errors="replace").strip()
        data = m.group("data").decode("utf-8", errors="replace")
    # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
    except Exception:
        return None
    return event_type, original_id, data


def _reassemble_sse_frame(event_type: str, entry_id: str, data: str) -> bytes:
    """Build an SSE frame using the Redis Stream id so resumption by
    ``Last-Event-ID`` works off a single authoritative sequence."""
    return (
        f"event: {event_type}\nid: {entry_id}\ndata: {data}\n\n"
    ).encode()


# ---------------------------------------------------------------------------
# Producer side — wraps run_pipeline's output
# ---------------------------------------------------------------------------


async def accumulate_stream(
    inner: AsyncIterator[bytes],
    *,
    stream_id: str,
    redis: Any,
    tenant_id: str,
    user_id: str,
    conversation_id: str | None,
) -> AsyncIterator[bytes]:
    """Wrap ``inner`` so every yielded SSE frame is also persisted to
    Redis. Yields the rewritten frame (``id:`` replaced with the Redis
    Stream id) to the ASGI transport.

    Caller contract: ``stream_id`` MUST already be known to the caller
    (so they can return it in ``X-Stream-ID``). ``tenant_id`` +
    ``user_id`` + ``conversation_id`` feed the meta hash so the
    resume endpoint can gate access.
    """
    settings = get_settings()
    ttl = int(getattr(settings, "sse_stream_ttl_seconds", 3600))
    maxlen = int(getattr(settings, "sse_stream_max_events", 5000))

    mkey = meta_key(stream_id)
    skey = stream_key(stream_id)

    # Mark the stream as started. Fire-and-forget: even if Redis is
    # down the pipeline still runs.
    meta_write_failed = False
    try:
        await redis.hset(
            mkey,
            mapping={
                "status": "in_progress",
                "tenant_id": tenant_id or "",
                "user_id": user_id or "",
                "conversation_id": conversation_id or "",
                "started_at": str(time.time()),
            },
        )
        await redis.expire(mkey, ttl)
    # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
    except Exception as exc:
        meta_write_failed = True
        logger.warning(
            "sse_accumulator_meta_write_failed",
            error=str(exc)[:200], stream_id=stream_id,
        )

    # Trackers (used in the finally block to stamp a final status).
    terminal_seen = False
    persisted_events = 0
    # Once one XADD fails we stop attempting further writes — the
    # stream can still ship to the client but resume won't work for
    # whatever came after the break.
    persistence_broken = meta_write_failed

    # Record "accumulator engaged" so the metrics dashboard can tell
    # how many streams are eligible for resume at all.
    try:
        from cyrenza.observability.metrics import (
            record_sse_stream_started,
        )
        record_sse_stream_started()
    # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
    except Exception:
        pass

    try:
        async for frame in inner:
            if not persistence_broken:
                parsed = _parse_sse_frame(frame)
                if parsed is None:
                    # Malformed frame (shouldn't happen given the
                    # emit path). Pass through unchanged; skip
                    # persistence so we don't corrupt the stream.
                    yield frame
                    continue
                event_type, _original_id, data_json = parsed
                try:
                    entry_id_raw = await redis.xadd(
                        skey,
                        {"event_type": event_type, "data": data_json},
                        maxlen=maxlen,
                        approximate=True,
                    )
                    entry_id = (
                        entry_id_raw.decode()
                        if isinstance(entry_id_raw, (bytes, bytearray))
                        else str(entry_id_raw)
                    )
                # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
                except Exception as exc:
                    # One failure kills persistence for this stream;
                    # downgrade cleanly rather than whack-a-mole.
                    persistence_broken = True
                    logger.warning(
                        "sse_accumulator_xadd_failed",
                        error=str(exc)[:200],
                        stream_id=stream_id,
                        events_persisted=persisted_events,
                    )
                    yield frame
                    continue

                persisted_events += 1
                if event_type in _TERMINAL_EVENT_TYPES:
                    terminal_seen = True

                yield _reassemble_sse_frame(event_type, entry_id, data_json)
            else:
                yield frame
    finally:
        # Stamp the final status so the resume endpoint knows whether
        # to replay-and-close or attach-and-follow.
        status = (
            "completed" if terminal_seen
            else ("interrupted" if not persistence_broken else "broken")
        )
        if not meta_write_failed:
            try:
                await redis.hset(
                    mkey,
                    mapping={
                        "status": status,
                        "completed_at": str(time.time()),
                        "event_count": str(persisted_events),
                    },
                )
                await redis.expire(mkey, ttl)
                await redis.expire(skey, ttl)
            # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
            except Exception as exc:
                logger.debug(
                    "sse_accumulator_finalise_failed",
                    error=str(exc)[:200], stream_id=stream_id,
                )

        try:
            from cyrenza.observability.metrics import (
                record_sse_stream_finalised,
            )
            record_sse_stream_finalised(status=status)
        # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Consumer side — helpers the resume endpoint uses
# ---------------------------------------------------------------------------


async def fetch_stream_meta(
    redis: Any, *, stream_id: str,
) -> dict[str, str] | None:
    """Return the meta hash as a dict[str,str], or None if missing."""
    try:
        raw = await redis.hgetall(meta_key(stream_id))
    # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
    except Exception as exc:
        logger.warning("sse_meta_hgetall_failed", error=str(exc)[:200])
        return None
    if not raw:
        return None
    # aioredis (decode_responses=True in this codebase) returns str keys
    # and values already; handle both paths defensively.
    out: dict[str, str] = {}
    for k, v in raw.items():
        k_s = k.decode() if isinstance(k, (bytes, bytearray)) else str(k)
        v_s = v.decode() if isinstance(v, (bytes, bytearray)) else str(v)
        out[k_s] = v_s
    return out


def _coerce_entry(entry: Any) -> tuple[str, dict[str, str]] | None:
    """Normalise an XRANGE/XREAD entry to ``(id, {field: value})``.

    aioredis returns different shapes depending on the client
    version — some emit ``(id_str, {field: value})``, some emit
    ``(id_bytes, {field_bytes: value_bytes})``, some wrap in a
    namedtuple-ish object. This helper tolerates all of them.
    """
    try:
        if isinstance(entry, (list, tuple)) and len(entry) == 2:
            entry_id = entry[0]
            fields = entry[1]
        elif hasattr(entry, "id") and hasattr(entry, "values"):
            entry_id = entry.id
            fields = entry.values
        else:
            return None
        if isinstance(entry_id, (bytes, bytearray)):
            entry_id = entry_id.decode()
        norm: dict[str, str] = {}
        if isinstance(fields, dict):
            for k, v in fields.items():
                k_s = k.decode() if isinstance(k, (bytes, bytearray)) else str(k)
                v_s = v.decode() if isinstance(v, (bytes, bytearray)) else str(v)
                norm[k_s] = v_s
        return str(entry_id), norm
    # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
    except Exception:
        return None


async def read_events_after(
    redis: Any,
    *,
    stream_id: str,
    after_id: str | None,
    count: int = 500,
) -> list[tuple[str, str, str]]:
    """Read events with id strictly > ``after_id`` (or from the start
    if ``after_id`` is None). Returns ``[(entry_id, event_type, data), ...]``.

    Non-blocking. Returns an empty list when there's nothing to
    replay yet — the caller decides whether to block on XREAD or
    close.
    """
    try:
        # XRANGE uses inclusive ids; to get strictly AFTER, use the
        # "(" exclusive-range prefix Redis supports for XRANGE/XREVRANGE.
        start = f"({after_id}" if after_id else "-"
        entries = await redis.xrange(stream_key(stream_id), start, "+", count=count)
    # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
    except Exception as exc:
        logger.warning("sse_xrange_failed", error=str(exc)[:200])
        return []

    out: list[tuple[str, str, str]] = []
    for entry in entries or []:
        normalised = _coerce_entry(entry)
        if normalised is None:
            continue
        entry_id, fields = normalised
        out.append((
            entry_id,
            fields.get("event_type", "unknown"),
            fields.get("data", "{}"),
        ))
    return out


async def read_events_block(
    redis: Any,
    *,
    stream_id: str,
    after_id: str,
    block_ms: int = 5000,
    count: int = 500,
) -> list[tuple[str, str, str]]:
    """``XREAD BLOCK`` for new events arriving AFTER ``after_id``.

    Used by the resume endpoint when the stream is ``in_progress`` —
    we sit and wait up to ``block_ms`` for the producer to emit new
    events, then return whatever arrived. The caller loops until a
    terminal event is seen or the meta status flips.
    """
    try:
        streams = {stream_key(stream_id): after_id}
        result = await redis.xread(streams, count=count, block=block_ms)
    # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
    except Exception as exc:
        logger.debug("sse_xread_block_failed", error=str(exc)[:200])
        return []

    if not result:
        return []

    # XREAD result shape: [(stream_key, [(id, {fields}), ...])].
    out: list[tuple[str, str, str]] = []
    for stream_entry in result:
        try:
            _, entries = stream_entry
        # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
        except Exception:
            continue
        for entry in entries or []:
            normalised = _coerce_entry(entry)
            if normalised is None:
                continue
            entry_id, fields = normalised
            out.append((
                entry_id,
                fields.get("event_type", "unknown"),
                fields.get("data", "{}"),
            ))
    return out


def sse_frame(event_type: str, entry_id: str, data: str) -> bytes:
    """Public helper for the resume endpoint — reassemble an SSE frame
    from (type, id, data) tuples returned by the read helpers."""
    return _reassemble_sse_frame(event_type, entry_id, data)


def is_terminal_event(event_type: str) -> bool:
    return event_type in _TERMINAL_EVENT_TYPES


# ---------------------------------------------------------------------------
# Tier E4 — external-writer helpers.
#
# ``accumulate_stream`` above wraps an existing byte-frame producer
# (the chat pipeline). The corpus orchestrator doesn't produce SSE
# bytes — it runs for hours and wants to emit a handful of progress
# events directly to the Redis Stream without going through the
# frame-parse dance. These helpers give it a minimal on-ramp:
#
#   * :func:`initialise_meta` — set up the meta hash so the resume
#     endpoint can gate access before the first event arrives.
#   * :func:`xadd_external_event` — atomic per-event writer.
#   * :func:`finalise_meta` — flip status to completed / failed.
#
# Same keyspace + TTL semantics as the chat accumulator, so the same
# ``/v1/batches/{stream_id}/events`` endpoint can read back either
# shape transparently.
# ---------------------------------------------------------------------------


async def initialise_meta(
    redis: Any,
    *,
    stream_id: str,
    tenant_id: str,
    user_id: str = "",
    conversation_id: str | None = None,
    status: str = "in_progress",
) -> bool:
    """Write the meta hash + TTL so the resume endpoint can ACL-gate
    the stream before the first event lands. Returns True on success,
    False on Redis outage (caller continues regardless — the stream is
    live even if resume won't work for it)."""
    settings = get_settings()
    ttl = int(getattr(settings, "sse_stream_ttl_seconds", 3600))
    try:
        await redis.hset(
            meta_key(stream_id),
            mapping={
                "status": status,
                "tenant_id": tenant_id or "",
                "user_id": user_id or "",
                "conversation_id": conversation_id or "",
                "started_at": str(time.time()),
            },
        )
        await redis.expire(meta_key(stream_id), ttl)
        return True
    # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
    except Exception as exc:
        logger.warning(
            "sse_initialise_meta_failed",
            error=str(exc)[:200], stream_id=stream_id,
        )
        return False


async def xadd_external_event(
    redis: Any,
    *,
    stream_id: str,
    event_type: str,
    data: dict[str, Any] | None = None,
) -> str | None:
    """Emit one event to an external-writer stream (Tier E4).

    Atomic from the writer's perspective. Multiple concurrent writers
    to the same stream are safe — Redis XADD orders events by arrival
    time and each gets a distinct entry id.

    Returns the Redis Stream entry id on success, None on failure.
    Failures are best-effort: the corpus orchestrator keeps running
    even if one event didn't persist.
    """
    settings = get_settings()
    maxlen = int(getattr(settings, "sse_stream_max_events", 5000))
    data_json = json.dumps(data or {}, default=str)
    try:
        entry_raw = await redis.xadd(
            stream_key(stream_id),
            {"event_type": event_type, "data": data_json},
            maxlen=maxlen,
            approximate=True,
        )
        return (
            entry_raw.decode()
            if isinstance(entry_raw, (bytes, bytearray))
            else str(entry_raw)
        )
    # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
    except Exception as exc:
        logger.debug(
            "sse_xadd_external_failed",
            event_type=event_type, stream_id=stream_id,
            error=str(exc)[:200],
        )
        return None


async def finalise_meta(
    redis: Any,
    *,
    stream_id: str,
    status: str,
    event_count: int | None = None,
) -> None:
    """Flip the meta hash to its terminal state so the resume endpoint
    knows to stop XREAD-blocking."""
    settings = get_settings()
    ttl = int(getattr(settings, "sse_stream_ttl_seconds", 3600))
    try:
        mapping: dict[str, str] = {
            "status": status,
            "completed_at": str(time.time()),
        }
        if event_count is not None:
            mapping["event_count"] = str(event_count)
        await redis.hset(meta_key(stream_id), mapping=mapping)
        await redis.expire(meta_key(stream_id), ttl)
        await redis.expire(stream_key(stream_id), ttl)
    # rationale: SSE persistence best-effort; Redis outage must not break the primary stream
    except Exception as exc:
        logger.debug(
            "sse_finalise_meta_failed",
            error=str(exc)[:200], stream_id=stream_id,
        )
