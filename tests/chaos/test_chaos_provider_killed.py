"""Chaos test: provider killed mid-stream."""

from __future__ import annotations

import pytest

import cyrenza.models  # noqa: F401

from .faults import ProviderKilledError, kill_provider_midstream


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_provider_kill_surfaces_cleanly():
    """The injected ProviderKilledError must surface as a catchable
    exception, not a hang and not a process crash."""
    with pytest.raises(ProviderKilledError):
        async with kill_provider_midstream(after_chunks=2):
            from cyrenza.llm.providers import stream_completion
            stream = await stream_completion(
                model="claude-haiku-4-5-20251001",
                messages=[{"role": "user", "content": "hi"}],
            )
            async for _chunk in stream:
                pass


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_provider_kill_partial_chunks_delivered():
    """Chunks yielded BEFORE the kill must still reach the consumer —
    partial output is better than nothing for the user."""
    collected: list = []
    with pytest.raises(ProviderKilledError):
        async with kill_provider_midstream(after_chunks=3):
            from cyrenza.llm.providers import stream_completion
            stream = await stream_completion(
                model="claude-haiku-4-5-20251001",
                messages=[{"role": "user", "content": "hi"}],
            )
            async for chunk in stream:
                collected.append(chunk)

    assert len(collected) == 3, (
        "Expected exactly 3 chunks before the kill injector fired"
    )
