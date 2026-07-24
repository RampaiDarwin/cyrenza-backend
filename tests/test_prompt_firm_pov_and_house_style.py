"""Tier 2 / workstream 1+2 — firm POV reflex + house-style fingerprint.

Two contracts locked here:

1. The firm-knowledge directive is now a REFLEX, not a discretionary call.
   When `firm_knowledge_enabled=True`, the block must direct the agent
   to call `firm_knowledge_check` as its FIRST tool call on substantive
   turns and lead with "## What we've done on this" before the analysis.

2. House-style fingerprint — when a tenant has a FirmHouseStyleRow with
   non-default voice, drafting conventions, or preferred_positions, the
   system prompt carries a `## HOUSE STYLE` block listing those signals
   so the firm's voice shapes every output, not just synthesis.
"""
from __future__ import annotations

from cyrenza.pipeline.prompt import build_system_prompt


def _spec(**overrides) -> dict:
    base = {
        "agent_id": "test-agent",
        "name": "Test Agent",
        "system_prompt": "You are a test agent.",
        "tools": ["firm_knowledge_check", "vault_search"],
    }
    base.update(overrides)
    return base


# =============================================================================
# Workstream 1 — firm POV reflex
# =============================================================================


def test_firm_knowledge_block_present_when_enabled() -> None:
    out = build_system_prompt(_spec(), firm_knowledge_enabled=True)
    assert "## FIRM KNOWLEDGE" in out


def test_firm_knowledge_block_marked_as_reflex() -> None:
    """The block must explicitly mark itself as REFLEX so a future
    refactor doesn't soften it back to a discretionary call."""
    out = build_system_prompt(_spec(), firm_knowledge_enabled=True)
    assert "REFLEX" in out
    assert "not optional" in out.lower()


def test_firm_knowledge_block_directs_first_tool_call() -> None:
    """The directive must instruct the agent to call firm_knowledge_check
    as the FIRST tool call on substantive turns."""
    out = build_system_prompt(_spec(), firm_knowledge_enabled=True)
    assert "firm_knowledge_check" in out
    assert "FIRST tool call" in out


def test_firm_knowledge_block_directs_prose_incorporation() -> None:
    """The directive must instruct the agent to INCORPORATE the firm's
    prior position into the prose answer — not under a labelled section
    heading like `## What we've done on this`. May 2026 cleanup removed
    the heading-pattern; this guard prevents reintroduction."""
    out = build_system_prompt(_spec(), firm_knowledge_enabled=True)
    assert "INCORPORATE the firm's prior position INTO" in out
    assert "the way a senior CRE professional would" in out
    # Hard guard on the chatbot-shaped heading pattern.
    assert "Do NOT open with a labelled section like `## What we've done on this`" in out


def test_firm_knowledge_block_specifies_no_prior_work_phrasing() -> None:
    """When firm_knowledge_check returns nothing, the agent must say so
    plainly in one sentence at the relevant point — not as a heading."""
    out = build_system_prompt(_spec(), firm_knowledge_enabled=True)
    assert "first principles" in out
    assert "Do not make it a section heading" in out


def test_firm_knowledge_block_absent_when_disabled() -> None:
    out = build_system_prompt(_spec(), firm_knowledge_enabled=False)
    assert "## FIRM KNOWLEDGE" not in out


def test_firm_knowledge_block_carries_firm_marker_format() -> None:
    """The agent must know to cite firm-prior hits with [FIRM:...]."""
    out = build_system_prompt(_spec(), firm_knowledge_enabled=True)
    assert "[FIRM:" in out


# =============================================================================
# Workstream 2 — house-style fingerprint
# =============================================================================


def test_house_style_block_present_with_preferred_positions() -> None:
    out = build_system_prompt(
        _spec(),
        firm_house_style={
            "preferred_voice": "third_person_formal",
            "drafting_conventions": {},
            "preferred_positions": [
                {
                    "topic": "indemnity caps",
                    "position": "1× purchase price for SaaS deals",
                    "rationale": "matches market for our deal sizes",
                },
            ],
        },
    )
    assert "## HOUSE STYLE" in out
    assert "indemnity caps" in out
    assert "1× purchase price for SaaS deals" in out
    assert "matches market" in out


def test_house_style_block_present_with_drafting_conventions() -> None:
    out = build_system_prompt(
        _spec(),
        firm_house_style={
            "preferred_voice": "third_person_formal",
            "drafting_conventions": {
                "numeric_format": "three (3) business days",
                "defined_term": "Contract",
            },
            "preferred_positions": [],
        },
    )
    assert "## HOUSE STYLE" in out
    assert "numeric_format" in out
    assert "three (3) business days" in out


def test_house_style_block_present_with_non_default_voice() -> None:
    out = build_system_prompt(
        _spec(),
        firm_house_style={
            "preferred_voice": "first_person_collegial",
            "drafting_conventions": {},
            "preferred_positions": [],
        },
    )
    assert "## HOUSE STYLE" in out
    assert "first-person collegial" in out


def test_house_style_block_absent_when_all_default_and_empty() -> None:
    """A tenant with the default voice and no firm-distinguishing data
    contributes no signal — render no block (saves prompt budget)."""
    out = build_system_prompt(
        _spec(),
        firm_house_style={
            "preferred_voice": "third_person_formal",
            "drafting_conventions": {},
            "preferred_positions": [],
        },
    )
    assert "## HOUSE STYLE" not in out


def test_house_style_block_absent_when_no_style_supplied() -> None:
    """No style arg → no block. Backwards-compatible default."""
    out = build_system_prompt(_spec())
    assert "## HOUSE STYLE" not in out


def test_house_style_block_skips_malformed_position_entries() -> None:
    """A position entry without a topic or position must be skipped silently
    rather than producing a malformed bullet."""
    out = build_system_prompt(
        _spec(),
        firm_house_style={
            "preferred_voice": "third_person_formal",
            "drafting_conventions": {},
            "preferred_positions": [
                {"topic": "", "position": "should be skipped"},
                {"position": "no topic"},
                {"topic": "indemnity", "position": "1× purchase price"},
                "not even a dict — skipped",
            ],
        },
    )
    assert "## HOUSE STYLE" in out
    assert "indemnity" in out
    assert "should be skipped" not in out
    assert "no topic" not in out


def test_house_style_block_carries_override_directive() -> None:
    """The block must explicitly state house style overrides generic
    conventions when they conflict."""
    out = build_system_prompt(
        _spec(),
        firm_house_style={
            "preferred_voice": "first_person_collegial",
            "drafting_conventions": {},
            "preferred_positions": [],
        },
    )
    assert "override generic conventions" in out


# =============================================================================
# Coexistence with Tier 1 work
# =============================================================================


def test_house_style_coexists_with_voice_block_and_firm_knowledge() -> None:
    """All three layers (Tier 1 voice, Tier 2 firm knowledge reflex,
    Tier 2 house style) must coexist without one stomping another."""
    from cyrenza.pipeline.prompt import VOICE_BLOCK
    out = build_system_prompt(
        _spec(),
        firm_knowledge_enabled=True,
        firm_house_style={
            "preferred_voice": "first_person_collegial",
            "drafting_conventions": {"defined_term": "Contract"},
            "preferred_positions": [
                {"topic": "indemnity", "position": "1× purchase price"},
            ],
        },
        memory_context="- Some memory.",
    )
    assert VOICE_BLOCK in out
    assert "## FIRM KNOWLEDGE" in out
    assert "## HOUSE STYLE" in out
    # Continuity directive (post May 2026 cleanup — prose-driven, no
    # ENTITY CONTINUITY heading and no `## Where we left this` section).
    # 2026-07: assert the current weave-don't-announce anchor; the literal
    # "narrative continuity, not a structural section" copy was removed when
    # the RELEVANT MEMORIES block was rewritten (Product Rethink 2026-06-07).
    assert "weave it into your answer naturally" in out
