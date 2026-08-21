"""Firm context is available when relevant without becoming a reflexive tax."""

from cyrenza.pipeline.prompt import VOICE_BLOCK, build_system_prompt


def _spec() -> dict:
    return {
        "agent_id": "cre-firm-intelligence",
        "name": "Firm Intelligence",
        "system_prompt": "Apply institutional CRE judgement.",
        "tools": ["firm_intelligence", "deal_state"],
    }


def test_firm_intelligence_block_is_conditional_and_authoritative() -> None:
    absent = build_system_prompt(_spec(), firm_knowledge_enabled=False)
    present = build_system_prompt(_spec(), firm_knowledge_enabled=True)
    assert "## FIRM INTELLIGENCE" not in absent
    assert "## FIRM INTELLIGENCE" in present
    assert "firm_intelligence" in present
    assert "Do not search Firm Intelligence reflexively" in present
    assert "[FIRM:" in present


def test_house_style_renders_only_distinguishing_content() -> None:
    default = build_system_prompt(_spec(), firm_house_style={
        "preferred_voice": "third_person_formal",
        "drafting_conventions": {}, "preferred_positions": [],
    })
    assert "## HOUSE STYLE" not in default

    custom = build_system_prompt(_spec(), firm_house_style={
        "preferred_voice": "first_person_collegial",
        "drafting_conventions": {"currency": "ZAR millions"},
        "preferred_positions": [{
            "topic": "exit cap", "position": "minimum 50 bps expansion",
            "rationale": "committee convention",
        }],
    })
    assert "## HOUSE STYLE" in custom
    assert "first-person collegial" in custom
    assert "ZAR millions" in custom
    assert "minimum 50 bps expansion" in custom
    assert "override generic conventions" in custom


def test_firm_layers_coexist_with_voice_and_recalled_corrections() -> None:
    prompt = build_system_prompt(
        _spec(), firm_knowledge_enabled=True,
        firm_house_style={
            "preferred_voice": "first_person_collegial",
            "drafting_conventions": {}, "preferred_positions": [],
        },
        memory_context="- The reviewer corrected occupancy to 89.2%.",
    )
    assert VOICE_BLOCK in prompt
    assert "## FIRM INTELLIGENCE" in prompt
    assert "## HOUSE STYLE" in prompt
    assert "## RELEVANT CORRECTIONS AND CONTEXT" in prompt
