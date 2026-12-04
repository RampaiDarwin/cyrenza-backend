"""Evidence gaps are expressed as professional limitations, not failure theatre."""

from cyrenza.pipeline.prompt import FAILURE_NARRATION_BLOCK, build_system_prompt


def test_gap_contract_names_material_blockers_and_remaining_scope() -> None:
    assert "missing document" in FAILURE_NARRATION_BLOCK
    assert "permission" in FAILURE_NARRATION_BLOCK
    assert "unresolved conflict" in FAILURE_NARRATION_BLOCK
    assert "reserved authority" in FAILURE_NARRATION_BLOCK
    assert "State what can still be concluded" in FAILURE_NARRATION_BLOCK


def test_gap_contract_requires_firm_intelligence_check_before_denial() -> None:
    assert "Firm Intelligence has been checked" in FAILURE_NARRATION_BLOCK
    prompt = build_system_prompt({"agent_id": "cre", "system_prompt": "Do CRE work."})
    assert FAILURE_NARRATION_BLOCK.strip() in prompt
