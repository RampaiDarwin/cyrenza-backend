"""Chaos test: tool call hangs past its timeout."""

from __future__ import annotations

import asyncio

import pytest

import cyrenza.models  # noqa: F401

from .faults import ToolTimeoutError, tool_timeout


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_tool_timeout_surfaces_as_timeout_error():
    """A tool that hangs should surface an asyncio-style timeout, not
    leak stack traces or wedge the pipeline."""
    async with tool_timeout(tool_name="vault_search", hang_seconds=0.05):
        from cyrenza.tools.vault_search import execute
        with pytest.raises((ToolTimeoutError, asyncio.TimeoutError)):
            await asyncio.wait_for(execute(), timeout=0.02)


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_tool_timeout_does_not_wedge_event_loop():
    """After a tool timeout, the event loop must still respond to
    other coroutines. Regression guard for pre-2024 bug where a
    timed-out tool could starve the loop."""
    async with tool_timeout(tool_name="vault_search", hang_seconds=0.05):
        from cyrenza.tools.vault_search import execute

        async def _ticker():
            await asyncio.sleep(0)
            return "ok"

        try:
            await asyncio.wait_for(execute(), timeout=0.01)
        except Exception:
            pass

        # Loop is still responsive.
        result = await _ticker()
        assert result == "ok"
