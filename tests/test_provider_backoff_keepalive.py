"""Provider-backoff keepalive — no more silent dead-air on 429.

The deep audit flagged a 45-135s SILENT asyncio.sleep on Azure throttling
that froze the stream (the "demo looks hung" failure). The wait is now
capped at one Azure window and emits periodic ping keepalives so the
stream stays visibly alive. asyncio.sleep is patched to a no-op so the
test runs instantly rather than actually sleeping.
"""
from __future__ import annotations

import pytest

import cyrenza.pipeline.stream as stream


def _has_ping(frame) -> bool:
    """``to_sse()`` returns bytes; tolerate bytes or str."""
    s = frame.decode() if isinstance(frame, (bytes, bytearray)) else frame
    return "ping" in s


@pytest.fixture(autouse=True)
def _instant_sleep(monkeypatch):
    async def _nosleep(_seconds):
        return None
    monkeypatch.setattr(stream.asyncio, "sleep", _nosleep)


@pytest.mark.asyncio
async def test_emits_a_ping_per_tick():
    frames = [f async for f in stream._sleep_with_keepalive("sid", 6, tick=2.0)]
    assert len(frames) == 3  # 6s / 2s tick
    assert all(_has_ping(f) for f in frames), frames


@pytest.mark.asyncio
async def test_wait_is_capped_at_one_window():
    # A pathological 1000s backoff is capped, so it can't freeze for minutes.
    frames = [
        f async for f in stream._sleep_with_keepalive("sid", 1000, tick=2.0)
    ]
    assert len(frames) == stream.PROVIDER_THROTTLE_MAX_WAIT_SECONDS // 2  # 30


@pytest.mark.asyncio
async def test_zero_or_negative_wait_yields_nothing():
    assert [f async for f in stream._sleep_with_keepalive("sid", 0)] == []
    assert [f async for f in stream._sleep_with_keepalive("sid", -5)] == []
