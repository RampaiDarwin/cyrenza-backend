"""Voice rules — every assembled system prompt must carry the four
universal voice rules (lead-with-conclusion, no-hedging, pushback license,
in-chat Flags closer) regardless of agent or workflow.

Drift on these rules is a UX regression — they shape the felt difference
between "this is a sophisticated LLM" and "this is a senior associate."
Locked here so a future refactor cannot silently strip the rules from a
subset of agents.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from cyrenza.pipeline.prompt import VOICE_BLOCK, build_system_prompt

# =============================================================================
# Block constant invariants
# =============================================================================


def test_voice_block_contains_core_rules() -> None:
    """Drift-detection on the rule set. The block expresses voice in PROSE,
    not in markup — so the block itself directs against badges / annotations
    / scores. A future regression that softens the prohibition would have
    to first weaken this guard."""
    # Lead with the conclusion
    assert "Lead with the conclusion" in VOICE_BLOCK
    # No badges / annotations / scores in the work
    assert "NEVER emit markup" in VOICE_BLOCK
    assert "never carries machine-readable" in VOICE_BLOCK
    # Confidence in the prose itself
    assert "Convey confidence in the prose" in VOICE_BLOCK
    # Avoid filler hedges (named in the avoid-list)
    assert "could potentially" in VOICE_BLOCK
    assert "it's worth noting" in VOICE_BLOCK
    # Pushback license
    assert "you are conflating" in VOICE_BLOCK or "conflating" in VOICE_BLOCK
    # In-chat Flags closer (NOT in the artifact)
    assert "Flags" in VOICE_BLOCK
    assert "0–5 items" in VOICE_BLOCK or "0-5 items" in VOICE_BLOCK
    assert "Empty allowed" in VOICE_BLOCK
    assert "Do NOT put this section inside the artifact" in VOICE_BLOCK


def test_voice_block_explicitly_names_forbidden_decoration_patterns() -> None:
    """Hard guard: the voice block must NAME the specific decoration
    patterns the May 2026 cleanup removed, so the model has clear
    targets to avoid. The patterns appear inside an explicit
    "SPECIFICALLY FORBIDDEN" list in the directive — that's the
    correct shape (instructive, not lecturing).

    Drift on this guard would mean the prohibition got softened or the
    examples were dropped, which would lose the model-facing clarity
    that triggered the cleanup in the first place."""
    # The directive must call the patterns out by name as forbidden
    assert "SPECIFICALLY FORBIDDEN" in VOICE_BLOCK
    # Each pattern appears as a literal example of what NOT to emit
    assert "[CONFIDENCE:high:" in VOICE_BLOCK
    assert "[ESTIMATE]" in VOICE_BLOCK
    assert "[UNVERIFIED]" in VOICE_BLOCK
    assert "[VERIFY]" in VOICE_BLOCK
    assert "[SPECIALIST REVIEW]" in VOICE_BLOCK
    # The block must explain why these are forbidden
    assert "the platform strips these server-side" in VOICE_BLOCK
    assert "decorating instead of writing" in VOICE_BLOCK


def test_voice_block_has_section_header() -> None:
    """Renders as a markdown ## section so it doesn't merge with surrounding blocks."""
    assert VOICE_BLOCK.startswith("## VOICE")


# =============================================================================
# Assembly-time invariants — block lands in every prompt path
# =============================================================================


def _minimal_spec(**overrides) -> dict:
    base = {
        "agent_id": "test-agent",
        "name": "Test Agent",
        "system_prompt": "You are a test agent for unit testing.",
    }
    base.update(overrides)
    return base


def test_block_present_in_minimal_prompt() -> None:
    out = build_system_prompt(_minimal_spec())
    assert VOICE_BLOCK in out


def test_block_present_with_full_context() -> None:
    """All optional context blocks supplied — voice block must survive."""
    out = build_system_prompt(
        _minimal_spec(
            professional_stance={"title": "CRE professional review"},
            mission="Be helpful",
            tool_usage_guidance="Use tools wisely.",
            collaboration_rules=["Be direct.", "Cite sources."],
        ),
        vault_files=[{
            "filename": "doc.pdf", "file_id": "f-1",
            "document_type": "pdf", "size_bytes": 1024,
        }],
        workspace_context={"name": "Test WS", "industry": "finance"},
        firm_knowledge_enabled=True,
        memory_context="User prefers terse responses.",
    )
    assert VOICE_BLOCK in out


def test_block_present_in_planning_phase() -> None:
    out = build_system_prompt(_minimal_spec(), plan_mode_phase="planning")
    assert VOICE_BLOCK in out


def test_block_present_in_executing_phase() -> None:
    out = build_system_prompt(_minimal_spec(), plan_mode_phase="executing")
    assert VOICE_BLOCK in out


def test_block_lands_after_global_preamble() -> None:
    """Voice rules must come AFTER the preamble (so they refine it) but
    BEFORE the agent's system_prompt (so the agent sees them as a
    constraint that frames its specific instructions)."""
    out = build_system_prompt(_minimal_spec())
    preamble_idx = out.find("OPERATING PRINCIPLES")
    voice_idx = out.find("## VOICE")
    agent_prompt_idx = out.find("You are a test agent for unit testing.")
    assert preamble_idx >= 0 and voice_idx >= 0 and agent_prompt_idx >= 0
    assert preamble_idx < voice_idx < agent_prompt_idx, (
        "Voice block must sit between GLOBAL_PREAMBLE and the agent's "
        "own system_prompt; got order: "
        f"preamble={preamble_idx}, voice={voice_idx}, agent={agent_prompt_idx}"
    )


# =============================================================================
# Coverage across all 160 production agents — drift cannot exempt any agent
# =============================================================================


def _agent_yaml_paths() -> list[Path]:
    root = Path(__file__).parent.parent / "cyrenza" / "agents" / "definitions"
    if not root.exists():
        pytest.skip("agents/definitions directory not present")
    return sorted(
        p for p in root.rglob("*.yaml")
        if not any(part in {"_archive_history", "_archived", "_archetype_references", "_defaults"}
                   for part in p.parts)
    )


@pytest.mark.parametrize("yaml_path", _agent_yaml_paths(), ids=lambda p: p.stem)
def test_voice_block_present_for_every_production_agent(yaml_path: Path) -> None:
    """Every YAML under cyrenza/agents/definitions/ (excluding archived,
    archetype reference, defaults) must produce a system prompt that
    carries the voice block. If a future refactor introduces a code path
    that bypasses VOICE_BLOCK insertion, this parameterised sweep catches
    it on the first agent that misses it — across the whole roster."""
    with yaml_path.open() as f:
        spec = yaml.safe_load(f)
    if not isinstance(spec, dict) or not spec.get("agent_id"):
        pytest.skip(f"{yaml_path.name} is not a production agent spec")
    out = build_system_prompt(spec)
    assert VOICE_BLOCK in out, (
        f"voice block missing from {yaml_path.relative_to(yaml_path.parent.parent.parent.parent)}"
    )
