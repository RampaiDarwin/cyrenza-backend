"""Failure narration directive — when a tool returns nothing, the agent
narrates the gap in 4 sentences: what was checked / what was found /
most likely reason / next move. Plain prose, no decoration.

This used to live in test_prompt_confidence_and_failure_narration.py but
the confidence half of that file was removed (the [CONFIDENCE:...] markup
pattern was deleted because it polluted professional output — quality
belongs in the prose, not in machine-readable badges).
"""
from __future__ import annotations

import pytest

from cyrenza.pipeline.prompt import (
    FAILURE_NARRATION_BLOCK,
    build_system_prompt,
)


def _spec(**overrides) -> dict:
    base = {
        "agent_id": "test-agent",
        "name": "Test Agent",
        "system_prompt": "You are a test agent.",
    }
    base.update(overrides)
    return base


def test_failure_block_directs_prose_not_template() -> None:
    """May 2026 cleanup: the block now directs prose accounting at the
    relevant point in the answer, NOT a labelled four-step template that
    the agent could echo as a section header. These guards prevent the
    chatbot 'Failure narration' label from leaking into output."""
    # Must direct against the labelled-section regression
    assert "never under a labelled section called \"Failure" in FAILURE_NARRATION_BLOCK
    # Must direct against generic apology
    assert "I couldn't find" in FAILURE_NARRATION_BLOCK
    assert "free-form apology" in FAILURE_NARRATION_BLOCK
    # Must direct toward flowing prose
    assert "flowing prose" in FAILURE_NARRATION_BLOCK
    assert "embedded in the response" in FAILURE_NARRATION_BLOCK
    # Must NOT carry the rigid all-caps four-step labels that the
    # earlier draft used (which the model echoed as headers).
    assert "WHAT YOU CHECKED" not in FAILURE_NARRATION_BLOCK
    assert "MOST LIKELY REASON" not in FAILURE_NARRATION_BLOCK


def test_failure_block_carries_concrete_example() -> None:
    """A worked example gives the model a template of what good prose
    accounting looks like (vs telling it abstractly to write prose)."""
    assert "Aurora Holdings" in FAILURE_NARRATION_BLOCK
    assert "two-to-four sentences" in FAILURE_NARRATION_BLOCK


def test_failure_block_present_in_every_prompt() -> None:
    out = build_system_prompt(_spec())
    assert FAILURE_NARRATION_BLOCK in out
