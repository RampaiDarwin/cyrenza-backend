"""SSE stream accumulation + reconnect — Phase A1.

Tests the accumulator + resume endpoint in isolation with a minimal
in-memory Redis Streams fake. The fake supports just the primitives
the accumulator / resume code touches (XADD, XRANGE, XREAD with
BLOCK, HSET, HGETALL, EXPIRE). Nothing Redis-ish; nothing else.

The test surface:

* accumulate_stream persists every event with a monotonic id, rewrites
  the SSE ``id:`` line with that id, stamps the meta hash on start +
  end, and fails open on persistence errors.
* The resume endpoint replays events after Last-Event-ID when the
  stream completed, 404s on missing / wrong-tenant streams, attaches
  live to in-flight streams and delivers new events as they land.
"""
from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator

import pytest

from cyrenza.pipeline.sse_accumulator import (
    accumulate_stream,
    fetch_stream_meta,
    is_terminal_event,
    meta_key,
    read_events_after,
    read_events_block,
    sse_frame,
    stream_key,
)

# ---------------------------------------------------------------------------
# In-memory Redis Streams fake
# ---------------------------------------------------------------------------


class FakeRedisStreams:
    """Minimal async stand-in for aioredis supporting just the surface
    the accumulator + resume endpoint require."""

    def __init__(self) -> None:
        # key -> list[(id_str, dict[str, str])]
        self._streams: dict[str, list[tuple[str, dict[str, str]]]] = {}
        # key -> dict[str, str]
        self._hashes: dict[str, dict[str, str]] = {}
        # key -> expiry ts
        self._expiry: dict[str, float] = {}
        # Wakes pending XREAD BLOCK callers when new events arrive.
        self._notify: dict[str, asyncio.Event] = {}
        self._counter = 0
        # If True, operations raise to simulate Redis outage.
        self.fail_ops = False
        # Capture calls for assertions.
        self.xadd_calls: list[tuple[str, dict[str, str]]] = []

    def _notify_waiters(self, key: str) -> None:
        ev = self._notify.get(key)
        if ev is not None:
            ev.set()
            # Reset immediately so subsequent waiters have a fresh event.
            self._notify[key] = asyncio.Event()

    def _waiter(self, key: str) -> asyncio.Event:
        ev = self._notify.get(key)
        if ev is None:
            ev = asyncio.Event()
            self._notify[key] = ev
        return ev

    async def hset(self, key: str, mapping: dict[str, str]) -> int:
        if self.fail_ops:
            raise RuntimeError("simulated redis outage (hset)")
        store = self._hashes.setdefault(key, {})
        added = 0
        for k, v in mapping.items():
            if k not in store:
                added += 1
            store[k] = str(v)
        return added

    async def hgetall(self, key: str) -> dict[str, str]:
        if self.fail_ops:
            raise RuntimeError("simulated redis outage (hgetall)")
        return dict(self._hashes.get(key, {}))

    async def expire(self, key: str, seconds: int) -> int:
        if self.fail_ops:
            return 0
        self._expiry[key] = time.time() + seconds
        return 1

    async def xadd(
        self,
        key: str,
        fields: dict[str, str],
        *,
        maxlen: int | None = None,
        approximate: bool = True,
    ) -> str:
        if self.fail_ops:
            raise RuntimeError("simulated redis outage (xadd)")
        self._counter += 1
        # ms-sequence format the resume code understands (lexical +
        # numeric ordering both work for the tests).
        entry_id = f"{int(time.time() * 1000)}-{self._counter}"
        stream = self._streams.setdefault(key, [])
        stream.append((entry_id, dict(fields)))
        if maxlen is not None and len(stream) > maxlen:
            # Approximate trim ≈ exact trim for our purposes.
            del stream[:-maxlen]
        self.xadd_calls.append((key, dict(fields)))
        self._notify_waiters(key)
        return entry_id

    async def xrange(
        self,
        key: str,
        start: str,
        end: str,
        *,
        count: int | None = None,
    ) -> list[tuple[str, dict[str, str]]]:
        if self.fail_ops:
            raise RuntimeError("simulated redis outage (xrange)")
        stream = self._streams.get(key, [])
        exclusive_start = start.startswith("(")
        start_raw = start[1:] if exclusive_start else start

        def _after(entry_id: str) -> bool:
            if start_raw == "-":
                return True
            if exclusive_start:
                return _id_gt(entry_id, start_raw)
            return _id_gte(entry_id, start_raw)

        def _before(entry_id: str) -> bool:
            if end == "+":
                return True
            return _id_lte(entry_id, end)

        out: list[tuple[str, dict[str, str]]] = []
        for entry_id, fields in stream:
            if _after(entry_id) and _before(entry_id):
                out.append((entry_id, dict(fields)))
                if count is not None and len(out) >= count:
                    break
        return out

    async def xread(
        self,
        streams: dict[str, str],
        *,
        count: int | None = None,
        block: int | None = None,
    ) -> list[tuple[str, list[tuple[str, dict[str, str]]]]]:
        """XREAD with optional BLOCK. Matches real Redis return shape:
        list of (stream_key, [(entry_id, {fields}), ...])."""
        if self.fail_ops:
            raise RuntimeError("simulated redis outage (xread)")
        # First try non-blocking.
        snapshot: dict[str, list[tuple[str, dict[str, str]]]] = {}
        for k, after_id in streams.items():
            entries = await self.xrange(k, f"({after_id}", "+", count=count)
            if entries:
                snapshot[k] = entries
        if snapshot or not block:
            return [(k, v) for k, v in snapshot.items()]

        # Blocking path — wait for any of the streams to get a new entry
        # or the timeout to elapse.
        waiters = [self._waiter(k) for k in streams]
        try:
            await asyncio.wait_for(
                asyncio.wait(
                    [asyncio.create_task(w.wait()) for w in waiters],
                    return_when=asyncio.FIRST_COMPLETED,
                ),
                timeout=block / 1000.0,
            )
        except TimeoutError:
            return []

        snapshot = {}
        for k, after_id in streams.items():
            entries = await self.xrange(k, f"({after_id}", "+", count=count)
            if entries:
                snapshot[k] = entries
        return [(k, v) for k, v in snapshot.items()]


def _id_gt(a: str, b: str) -> bool:
    return _id_tuple(a) > _id_tuple(b)


def _id_gte(a: str, b: str) -> bool:
    return _id_tuple(a) >= _id_tuple(b)


def _id_lte(a: str, b: str) -> bool:
    return _id_tuple(a) <= _id_tuple(b)


def _id_tuple(entry_id: str) -> tuple[int, int]:
    try:
        ms, seq = entry_id.split("-", 1)
        return int(ms), int(seq)
    except Exception:
        return (0, 0)


# ---------------------------------------------------------------------------
# Helpers to build mock pipeline output
# ---------------------------------------------------------------------------


def _sse_bytes(event_type: str, data: str = "{}", event_id: str = "uuid-xyz") -> bytes:
    return f"event: {event_type}\nid: {event_id}\ndata: {data}\n\n".encode()


async def _mock_pipeline(events: list[tuple[str, str]]) -> AsyncIterator[bytes]:
    """Yield ``len(events)`` frames in order, matching the real producer's
    emit shape."""
    for event_type, data in events:
        yield _sse_bytes(event_type, data)


# ---------------------------------------------------------------------------
# Accumulator — producer side
# ---------------------------------------------------------------------------


class TestAccumulator:
    @pytest.mark.asyncio
    async def test_persists_every_event_and_rewrites_id(self):
        redis = FakeRedisStreams()
        out: list[bytes] = []
        async for frame in accumulate_stream(
            _mock_pipeline([
                ("message_start", '{"message":{}}'),
                ("content_block_delta", '{"text":"hi"}'),
                ("message_stop", "{}"),
            ]),
            stream_id="s-1",
            redis=redis,
            tenant_id="t-1",
            user_id="u-1",
            conversation_id="c-1",
        ):
            out.append(frame)

        assert len(out) == 3
        # Each outgoing frame has an id: line that is the Redis entry id,
        # not the original UUID "uuid-xyz".
        for frame in out:
            assert b"id: uuid-xyz" not in frame
            assert b"id: " in frame

        # All three events landed in the Redis Stream under sse:stream:s-1.
        stored = redis._streams[stream_key("s-1")]
        assert [fields["event_type"] for _, fields in stored] == [
            "message_start", "content_block_delta", "message_stop",
        ]

        # Meta hash stamped ``completed`` because message_stop was seen.
        meta = await fetch_stream_meta(redis, stream_id="s-1")
        assert meta is not None
        assert meta["status"] == "completed"
        assert meta["tenant_id"] == "t-1"
        assert meta["conversation_id"] == "c-1"
        assert int(meta["event_count"]) == 3

    @pytest.mark.asyncio
    async def test_interrupted_when_no_terminal_event(self):
        redis = FakeRedisStreams()
        async for _ in accumulate_stream(
            _mock_pipeline([
                ("message_start", "{}"),
                ("content_block_delta", '{"text":"partial"}'),
            ]),
            stream_id="s-2",
            redis=redis,
            tenant_id="t-1",
            user_id="u-1",
            conversation_id=None,
        ):
            pass
        meta = await fetch_stream_meta(redis, stream_id="s-2")
        assert meta is not None
        assert meta["status"] == "interrupted"

    @pytest.mark.asyncio
    async def test_new_conversation_identity_is_bound_before_recovery(self):
        redis = FakeRedisStreams()
        async for _ in accumulate_stream(
            _mock_pipeline([
                ("message_start", '{"message":{"conversation_id":"new-conversation"}}'),
                ("message_stop", '{}'),
            ]), stream_id="new-conversation-stream", redis=redis,
            tenant_id="t-1", user_id="u-1", conversation_id=None,
        ):
            pass
        meta = await fetch_stream_meta(redis, stream_id="new-conversation-stream")
        assert meta["conversation_id"] == "new-conversation"

    @pytest.mark.asyncio
    async def test_fails_open_when_xadd_raises(self):
        """Redis outage mid-stream must NOT break client delivery."""
        redis = FakeRedisStreams()
        redis.fail_ops = False  # allow meta hset + first xadd
        # Flip fail_ops to True just before the second event arrives.

        async def _toggling_pipeline():
            yield _sse_bytes("message_start", "{}", "uuid-1")
            redis.fail_ops = True
            yield _sse_bytes("content_block_delta", '{"t":"x"}', "uuid-2")
            yield _sse_bytes("message_stop", "{}", "uuid-3")

        out: list[bytes] = []
        async for frame in accumulate_stream(
            _toggling_pipeline(),
            stream_id="s-3",
            redis=redis,
            tenant_id="t-1",
            user_id="u-1",
            conversation_id=None,
        ):
            out.append(frame)
        # Client got all three frames (outage didn't block the stream).
        assert len(out) == 3

    @pytest.mark.asyncio
    async def test_meta_hset_failure_falls_open(self):
        """Meta-hash failure on startup disables persistence but still
        delivers the stream to the client."""
        redis = FakeRedisStreams()
        redis.fail_ops = True
        out: list[bytes] = []
        async for frame in accumulate_stream(
            _mock_pipeline([("message_start", "{}"), ("message_stop", "{}")]),
            stream_id="s-4",
            redis=redis,
            tenant_id="t-1",
            user_id="u-1",
            conversation_id=None,
        ):
            out.append(frame)
        assert len(out) == 2


# ---------------------------------------------------------------------------
# Resume read helpers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_old_saved_activity_narration_is_not_replayed():
    from cyrenza.routers.chat import _resume_generator

    redis = FakeRedisStreams()
    for kind, payload in [
        ("activity", '{"label":"Producing the document"}'),
        ("text_delta", '{"text":"The Assistant explanation."}'),
        ("message_stop", '{}'),
    ]:
        await redis.xadd(stream_key("old-narration"), {"event_type": kind, "data": payload})
    data = b"".join([frame async for frame in _resume_generator(redis=redis, stream_id="old-narration",
        meta={"status": "completed"}, last_event_id=None)])
    assert b"activity" not in data and b"Producing the document" not in data
    assert b"The Assistant explanation." in data and b"message_stop" in data


class TestReadHelpers:
    @pytest.mark.asyncio
    async def test_read_events_after_returns_only_newer(self):
        redis = FakeRedisStreams()
        async for _ in accumulate_stream(
            _mock_pipeline([
                ("message_start", "{}"),
                ("content_block_delta", '{"t":"a"}'),
                ("content_block_delta", '{"t":"b"}'),
                ("message_stop", "{}"),
            ]),
            stream_id="s-replay",
            redis=redis,
            tenant_id="t-1",
            user_id="u-1",
            conversation_id=None,
        ):
            pass
        ids = [eid for eid, _ in redis._streams[stream_key("s-replay")]]
        # Resume pointing at the 2nd id → 3rd and 4th returned.
        tail = await read_events_after(
            redis, stream_id="s-replay", after_id=ids[1],
        )
        assert len(tail) == 2
        assert tail[0][1] == "content_block_delta"
        assert tail[-1][1] == "message_stop"

    @pytest.mark.asyncio
    async def test_read_events_after_no_id_replays_all(self):
        redis = FakeRedisStreams()
        async for _ in accumulate_stream(
            _mock_pipeline([
                ("message_start", "{}"),
                ("message_stop", "{}"),
            ]),
            stream_id="s-full",
            redis=redis,
            tenant_id="t-1",
            user_id="u-1",
            conversation_id=None,
        ):
            pass
        full = await read_events_after(
            redis, stream_id="s-full", after_id=None,
        )
        assert [et for _, et, _ in full] == ["message_start", "message_stop"]

    @pytest.mark.asyncio
    async def test_block_returns_events_as_they_arrive(self):
        """An XREAD BLOCK call sitting on an empty stream wakes when a
        producer XADDs a new event."""
        redis = FakeRedisStreams()
        # Pre-seed a first event so read_events_block has an after_id to
        # pivot on.
        first_id = await redis.xadd(
            stream_key("s-live"),
            {"event_type": "message_start", "data": "{}"},
        )

        async def _producer():
            # Small delay then emit a live event.
            await asyncio.sleep(0.05)
            await redis.xadd(
                stream_key("s-live"),
                {"event_type": "content_block_delta", "data": '{"t":"live"}'},
            )

        # Start the producer concurrently with the blocking read.
        producer_task = asyncio.create_task(_producer())
        result = await read_events_block(
            redis, stream_id="s-live", after_id=first_id, block_ms=1000,
        )
        await producer_task
        assert len(result) >= 1
        assert result[0][1] == "content_block_delta"

    @pytest.mark.asyncio
    async def test_block_times_out_on_quiet_stream(self):
        """BLOCK returns [] (empty) on timeout; the caller loops."""
        redis = FakeRedisStreams()
        seed_id = await redis.xadd(
            stream_key("s-quiet"),
            {"event_type": "message_start", "data": "{}"},
        )
        # Use the seeded id as after_id so BLOCK only returns events
        # strictly newer — none exist, so this must time out.
        result = await read_events_block(
            redis, stream_id="s-quiet", after_id=seed_id,
            block_ms=50,
        )
        assert result == []


# ---------------------------------------------------------------------------
# SSE frame reassembly
# ---------------------------------------------------------------------------


class TestSSEFrame:
    def test_reassembled_frame_matches_expected_shape(self):
        frame = sse_frame("message_start", "1718-0", '{"foo": "bar"}')
        assert frame == (
            b"event: message_start\nid: 1718-0\ndata: {\"foo\": \"bar\"}\n\n"
        )

    def test_terminal_event_detection(self):
        assert is_terminal_event("message_stop") is True
        assert is_terminal_event("stream_error") is True
        assert is_terminal_event("content_block_delta") is False
        assert is_terminal_event("ping") is False


# ---------------------------------------------------------------------------
# Resume endpoint generator — end-to-end-ish
# ---------------------------------------------------------------------------


class TestResumeGenerator:
    @pytest.mark.asyncio
    async def test_replay_after_completion(self):
        """A completed stream replays events strictly after Last-Event-ID."""
        from cyrenza.routers.chat import _resume_generator

        redis = FakeRedisStreams()
        # Fill the stream as if a pipeline had just completed.
        async for _ in accumulate_stream(
            _mock_pipeline([
                ("message_start", "{}"),
                ("content_block_delta", '{"t":"a"}'),
                ("content_block_delta", '{"t":"b"}'),
                ("message_stop", "{}"),
            ]),
            stream_id="s-done",
            redis=redis,
            tenant_id="t-1",
            user_id="u-1",
            conversation_id=None,
        ):
            pass

        ids = [eid for eid, _ in redis._streams[stream_key("s-done")]]
        meta = await fetch_stream_meta(redis, stream_id="s-done")

        # Caller says they last saw event #1 (message_start).
        out: list[bytes] = []
        async for frame in _resume_generator(
            redis=redis,
            stream_id="s-done",
            meta=meta,
            last_event_id=ids[0],
        ):
            out.append(frame)
        # Three frames left: two deltas + terminal message_stop.
        assert len(out) == 3
        assert b"message_stop" in out[-1]

    @pytest.mark.asyncio
    async def test_replay_from_beginning_when_no_last_event_id(self):
        from cyrenza.routers.chat import _resume_generator

        redis = FakeRedisStreams()
        async for _ in accumulate_stream(
            _mock_pipeline([
                ("message_start", "{}"),
                ("message_stop", "{}"),
            ]),
            stream_id="s-full",
            redis=redis,
            tenant_id="t-1",
            user_id="u-1",
            conversation_id=None,
        ):
            pass
        meta = await fetch_stream_meta(redis, stream_id="s-full")

        out: list[bytes] = []
        async for frame in _resume_generator(
            redis=redis,
            stream_id="s-full",
            meta=meta,
            last_event_id=None,
        ):
            out.append(frame)
        assert len(out) == 2

    @pytest.mark.asyncio
    async def test_live_attach_delivers_events_as_they_arrive(self):
        """When the stream is still in-flight, the resume generator
        blocks on XREAD and delivers new events as the producer emits
        them."""
        from cyrenza.routers.chat import _resume_generator

        redis = FakeRedisStreams()
        # Seed the meta as if a pipeline just started.
        await redis.hset(
            meta_key("s-live"),
            mapping={
                "status": "in_progress",
                "tenant_id": "t-1",
                "user_id": "u-1",
                "conversation_id": "",
                "started_at": str(time.time()),
            },
        )
        first_id = await redis.xadd(
            stream_key("s-live"),
            {"event_type": "message_start", "data": "{}"},
        )

        async def _producer():
            # Produce two events over ~100ms, then the terminal.
            await asyncio.sleep(0.05)
            await redis.xadd(
                stream_key("s-live"),
                {"event_type": "content_block_delta", "data": '{"t":"a"}'},
            )
            await asyncio.sleep(0.05)
            await redis.xadd(
                stream_key("s-live"),
                {"event_type": "message_stop", "data": "{}"},
            )
            # Flip meta to completed so the resume generator exits.
            await redis.hset(
                meta_key("s-live"),
                mapping={"status": "completed"},
            )

        # Use a tiny max_wait via monkeypatch so the test can't hang
        # on a real 180s ceiling if something goes wrong.
        from cyrenza.config import get_settings
        settings = get_settings()
        original_wait = settings.sse_resume_max_wait_seconds
        original_block = settings.sse_resume_block_ms
        settings.sse_resume_max_wait_seconds = 5
        settings.sse_resume_block_ms = 200
        try:
            producer_task = asyncio.create_task(_producer())
            meta_snapshot = await fetch_stream_meta(
                redis, stream_id="s-live",
            )
            out: list[bytes] = []
            async for frame in _resume_generator(
                redis=redis,
                stream_id="s-live",
                meta=meta_snapshot,
                last_event_id=first_id,
            ):
                out.append(frame)
            await producer_task
        finally:
            settings.sse_resume_max_wait_seconds = original_wait
            settings.sse_resume_block_ms = original_block

        assert len(out) >= 2  # delta + terminal
        # Terminal event is the final frame; resume generator stopped.
        assert b"message_stop" in out[-1]


# ---------------------------------------------------------------------------
# Resume endpoint — HTTPException / tenant isolation
# ---------------------------------------------------------------------------


class TestResumeEndpointAuth:
    @pytest.mark.asyncio
    async def test_returns_404_for_unknown_stream(self, mock_redis):
        from unittest.mock import MagicMock

        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.chat import chat_completions_resume

        # mock_redis from conftest is an AsyncMock; override hgetall
        # to return empty (stream doesn't exist).
        mock_redis.hgetall = _async_return({})

        with _patch_get_redis(mock_redis):
            req = MagicMock()
            req.headers = {}
            auth = AuthContext(
                user_id="u1", tenant_id="t1", role="admin",
            )
            with pytest.raises(HTTPException) as exc:
                await chat_completions_resume(
                    stream_id="nonexistent", request=req, auth=auth,
                )
            assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_returns_404_on_wrong_tenant(self, mock_redis):
        from unittest.mock import MagicMock

        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.chat import chat_completions_resume

        mock_redis.hgetall = _async_return({
            "status": "completed",
            "tenant_id": "tenant-A",
            "user_id": "u1",
            "conversation_id": "",
            "started_at": "0",
        })

        with _patch_get_redis(mock_redis):
            req = MagicMock()
            req.headers = {}
            auth = AuthContext(
                user_id="u1", tenant_id="tenant-B", role="admin",
            )
            with pytest.raises(HTTPException) as exc:
                await chat_completions_resume(
                    stream_id="s-x", request=req, auth=auth,
                )
            # 404, not 403 — we don't leak existence across tenants.
            assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_returns_404_for_another_user_in_same_tenant(self, mock_redis):
        from unittest.mock import MagicMock

        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.chat import chat_completions_resume

        mock_redis.hgetall = _async_return({
            "status": "completed",
            "tenant_id": "tenant-A",
            "user_id": "stream-owner",
            "conversation_id": "conversation-private",
            "started_at": "0",
        })

        with _patch_get_redis(mock_redis):
            request = MagicMock()
            request.headers = {}
            auth = AuthContext(
                user_id="another-user", tenant_id="tenant-A", role="user",
            )
            with pytest.raises(HTTPException) as exc:
                await chat_completions_resume(
                    stream_id="private-stream", request=request, auth=auth,
                )
            assert exc.value.status_code == 404


# ---------------------------------------------------------------------------
# Test-local helpers
# ---------------------------------------------------------------------------


def _async_return(value):
    from unittest.mock import AsyncMock
    return AsyncMock(return_value=value)


def _patch_get_redis(fake):
    """Context manager that makes ``cyrenza.app_deps.get_redis`` return
    our fake for the duration of the block."""
    from unittest.mock import patch
    return patch("cyrenza.routers.chat.get_redis", return_value=fake)
