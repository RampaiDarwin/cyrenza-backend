"""Entity-continuity directive — when memories are pre-loaded and the
turn references a specific entity (matter / deal / property), the agent's
first move is a "## Where we left this" narration drawn from those
memories.

This is the difference between "an LLM with memory" and "a teammate who
remembers what was decided last week." Drift on the directive turns the
infrastructure invisible to the user.
"""
from __future__ import annotations

from cyrenza.pipeline.prompt import build_system_prompt


def _spec(**overrides) -> dict:
    base = {
        "agent_id": "test-agent",
        "name": "Test",
        "system_prompt": "You are a test agent.",
    }
    base.update(overrides)
    return base


def test_directive_present_when_memory_context_supplied() -> None:
    """When memories are pre-loaded, the directive instructing prose
    continuity must be present so the agent acknowledges prior work
    on entity-scoped turns — in the WRITING, not under a heading."""
    out = build_system_prompt(
        _spec(),
        memory_context="- User decided indemnity cap of 1x purchase price for Project Triton on 2026-05-01.",
    )
    # The directive must present continuity as prose-driven, not heading-driven.
    assert "narrative continuity, not a structural section" in out
    assert "Picking up from where we left this" in out


def test_directive_explicitly_forbids_a_continuity_heading() -> None:
    """The May 2026 cleanup removed the `## Where we left this` heading
    pattern. The directive must now explicitly instruct against it so a
    future regression that re-introduces the chatbot heading style fails
    to slip in unnoticed."""
    out = build_system_prompt(
        _spec(),
        memory_context="- Some memory.",
    )
    assert "Do NOT label this with a heading like `## Where we left this`" in out


def test_directive_absent_when_no_memory_context() -> None:
    """No memories → no directive. Continuity prose only makes sense when
    memories are actually available to draw from."""
    out = build_system_prompt(_spec())
    assert "narrative continuity, not a structural section" not in out
    assert "Picking up from where we left this" not in out


def test_directive_absent_for_blank_memory_context() -> None:
    """Empty/whitespace memory context counts as 'no memories'."""
    out = build_system_prompt(_spec(), memory_context="   ")
    assert "narrative continuity, not a structural section" not in out


def test_directive_skips_when_not_entity_scoped() -> None:
    """When memories don't cover the matter at hand, the agent should
    just incorporate what's relevant without narrating the memory layer."""
    out = build_system_prompt(
        _spec(),
        memory_context="- Some memory.",
    )
    assert "incorporate what is relevant" in out


def test_voice_block_still_present_with_memory_directive() -> None:
    """The directive must coexist with the voice block — they shape
    different layers of the response."""
    from cyrenza.pipeline.prompt import VOICE_BLOCK
    out = build_system_prompt(
        _spec(),
        memory_context="- Something.",
    )
    assert VOICE_BLOCK in out
    assert "narrative continuity, not a structural section" in out
