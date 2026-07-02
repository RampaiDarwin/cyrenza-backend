"""Entity-continuity directive — when memories are pre-loaded and the
turn references a specific entity (matter / deal / property), the agent
weaves the recalled decision into its answer the way a teammate who
remembers just *knows*.

Product Rethink (2026-06-07): memory is DEMONSTRATED, not displayed. The
old "## Where we left this" / "picking up from last time" narration was
removed — it was the prose equivalent of the per-message memory panel the
FE dropped. The current contract is weave-don't-announce: continuity shows
through HOW the prior decision is referenced, never a stock opener or a
labelled section. These tests lock that contract (the RELEVANT MEMORIES
block in cyrenza/pipeline/prompt.py); drift that re-introduces the chatbot
heading style must fail here.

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
    on entity-scoped turns — in the WRITING, not under a heading.

    2026-07: the assertions below were rewritten from the pre-2026-06 draft
    (which asserted the literal "narrative continuity, not a structural
    section" / "Picking up from where we left this" phrasings). That copy no
    longer exists — the block was rewritten to the weave-don't-announce
    contract (Product Rethink 2026-06-07). The current load-bearing signals
    are the RELEVANT MEMORIES heading, the weave-naturally directive, and the
    entity-scoped brief-acknowledgment allowance. Asserting those keeps the
    original intent (continuity is prose-driven, entity-scoped) strict.
    """
    out = build_system_prompt(
        _spec(),
        memory_context="- User decided indemnity cap of 1x purchase price for Project Triton on 2026-05-01.",
    )
    # The recalled-memory block must be present…
    assert "## RELEVANT MEMORIES" in out
    # …and it must present continuity as prose-driven (weave), not heading-driven.
    assert "weave it into your answer naturally" in out
    # …and it must permit a brief same-matter continuity acknowledgment.
    assert "briefly acknowledge that continuity" in out


def test_directive_explicitly_forbids_a_continuity_heading() -> None:
    """The May 2026 cleanup removed the `## Where we left this` heading
    pattern. The directive must now explicitly instruct against a stock
    continuity opener so a future regression that re-introduces the chatbot
    heading/opener style fails to slip in unnoticed.

    2026-07: the block was rewritten (weave-don't-announce, 2026-06-07) and
    no longer names the `## Where we left this` heading verbatim; it instead
    forbids the stock OPENING PHRASES that heading style produced. Assert on
    the explicit prohibition + the named forbidden openers that the pipeline
    also strips in _visible_surgery.py — this is the strict regression guard.
    """
    out = build_system_prompt(
        _spec(),
        memory_context="- Some memory.",
    )
    assert "Do NOT use a stock opening phrase to acknowledge continuity." in out
    # The specific forbidden openers the heading-style regression produced.
    assert "picking up from where we left off" in out
    assert "as we discussed" in out


def test_directive_absent_when_no_memory_context() -> None:
    """No memories → no directive. Continuity prose only makes sense when
    memories are actually available to draw from.

    2026-07: re-anchored on the current block markers (## RELEVANT MEMORIES
    / weave directive) so the absent-when-empty guard stays meaningful — the
    old literal phrasings it asserted no longer exist in the block at all,
    which would make the negatives pass vacuously.
    """
    out = build_system_prompt(_spec())
    assert "## RELEVANT MEMORIES" not in out
    assert "weave it into your answer naturally" not in out


def test_directive_absent_for_blank_memory_context() -> None:
    """Empty/whitespace memory context counts as 'no memories'."""
    out = build_system_prompt(_spec(), memory_context="   ")
    # Re-anchored on the current block marker (see sibling test).
    assert "## RELEVANT MEMORIES" not in out


def test_directive_skips_when_not_entity_scoped() -> None:
    """When memories don't cover the matter at hand, the agent should
    just incorporate what's relevant without narrating the memory layer.

    2026-07: the block no longer carries the literal "incorporate what is
    relevant"; the current copy expresses the same skip-when-not-scoped
    behavior as "Otherwise, just answer." (paired with the conditional
    weave-if-relevant directive). Assert that instead.
    """
    out = build_system_prompt(
        _spec(),
        memory_context="- Some memory.",
    )
    assert "Otherwise, just answer." in out
    assert "If a memory is" in out and "weave it into your answer naturally" in out


def test_voice_block_still_present_with_memory_directive() -> None:
    """The directive must coexist with the voice block — they shape
    different layers of the response."""
    from cyrenza.pipeline.prompt import VOICE_BLOCK
    out = build_system_prompt(
        _spec(),
        memory_context="- Something.",
    )
    assert VOICE_BLOCK in out
    # 2026-07: current weave-don't-announce anchor (was the removed
    # "narrative continuity, not a structural section" phrasing).
    assert "weave it into your answer naturally" in out
