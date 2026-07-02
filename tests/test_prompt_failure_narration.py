"""Failure narration directive — when a tool returns nothing, the agent
narrates the gap in 4 sentences: what was checked / what was found /
most likely reason / next move. Plain prose, no decoration.

This used to live in test_prompt_confidence_and_failure_narration.py but
the confidence half of that file was removed (the [CONFIDENCE:...] markup
pattern was deleted because it polluted professional output — quality
belongs in the prose, not in machine-readable badges).
"""
from __future__ import annotations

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
    """The block directs prose accounting at the relevant point in the
    answer, NOT a labelled four-step template that the agent could echo as
    a section header. These guards prevent the chatbot 'Failure narration'
    label from leaking into output.

    2026-07: the block was tightened to a terser form. It still forbids the
    labelled "Failure" section, the generic apology, and the "I couldn't
    find that" opener, and still steers toward flowing prose embedded in the
    answer — but the exact phrasings changed ("no labelled \"Failure\"
    section" / "no apology" / "Embed it in the response as flowing prose").
    Assert against the current copy; the intent (anti-template, prose-driven)
    is unchanged.
    """
    # Must direct against the labelled-section regression
    assert 'no labelled "Failure"' in FAILURE_NARRATION_BLOCK
    # Must direct against the generic apology / "couldn't find it" opener
    assert "no apology" in FAILURE_NARRATION_BLOCK
    assert "I couldn't find that" in FAILURE_NARRATION_BLOCK
    # Must direct toward flowing prose embedded in the response
    assert "flowing prose" in FAILURE_NARRATION_BLOCK
    assert "Embed it in the response" in FAILURE_NARRATION_BLOCK
    # Must NOT carry the rigid all-caps four-step labels that the
    # earlier draft used (which the model echoed as headers).
    assert "WHAT YOU CHECKED" not in FAILURE_NARRATION_BLOCK
    assert "MOST LIKELY REASON" not in FAILURE_NARRATION_BLOCK


def test_failure_block_covers_the_four_accounting_beats() -> None:
    """The block must still instruct the model to cover the four beats of a
    good gap account — what was checked, what wasn't there, the likely
    reason, the next step — even though it no longer ships a rigid all-caps
    template or a worked "Aurora Holdings" example.

    2026-07: was ``test_failure_block_carries_concrete_example`` asserting a
    literal "Aurora Holdings" worked example + "two-to-four sentences". The
    tightened block dropped the worked example and renders the count as
    "2–4 prose sentences". Re-anchor on the substance the block must retain:
    the sentence budget and the four accounting beats, all as prose guidance.
    """
    assert "2–4 prose" in FAILURE_NARRATION_BLOCK
    assert "what you" in FAILURE_NARRATION_BLOCK and "checked" in FAILURE_NARRATION_BLOCK
    assert "wasn't there" in FAILURE_NARRATION_BLOCK
    assert "most likely reason" in FAILURE_NARRATION_BLOCK
    assert "next step" in FAILURE_NARRATION_BLOCK


def test_failure_block_present_in_every_prompt() -> None:
    out = build_system_prompt(_spec())
    assert FAILURE_NARRATION_BLOCK in out
