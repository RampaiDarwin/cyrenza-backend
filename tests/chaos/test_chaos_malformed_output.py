"""Chaos test: LLM returns malformed JSON on a structured call."""

from __future__ import annotations

import pytest

import cyrenza.models  # noqa: F401

from .faults import MalformedOutputError, malformed_model_output


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_malformed_output_surfaces_sentinel():
    """The first structured call raises MalformedOutputError — the
    test verifies the injector fires on the nth call only."""
    with malformed_model_output(call_index=1) as state:
        from cyrenza.llm.providers import complete_structured
        with pytest.raises(MalformedOutputError):
            await complete_structured(
                model="claude-sonnet-4-20250514",
                messages=[{"role": "user", "content": "return {}"}],
            )
        assert state["calls"] == 1


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_malformed_output_second_call_succeeds():
    """With ``call_index=2`` the first call must succeed and only the
    second raise. Models the real-world retry scenario where the
    first attempt succeeds and only a later structured-call misses."""
    with malformed_model_output(call_index=2) as state:
        from cyrenza.llm.providers import complete_structured

        # First call succeeds.
        first = await complete_structured(
            model="claude-sonnet-4-20250514",
            messages=[{"role": "user", "content": "first"}],
        )
        assert first["ok"] is True

        # Second call raises.
        with pytest.raises(MalformedOutputError):
            await complete_structured(
                model="claude-sonnet-4-20250514",
                messages=[{"role": "user", "content": "second"}],
            )
        assert state["calls"] == 2
