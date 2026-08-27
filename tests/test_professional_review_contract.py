"""Contract tests for the automated CRE professional-output evaluator."""

from cyrenza.tools.artifact_synthesis.professional_review import (
    AUTHORITATIVE_CONTROL_OWNERS,
    PROFESSIONAL_REVIEW_SERVICE_ID,
    build_professional_review_prompt,
    rubric_name_for,
)


def test_review_service_is_not_an_agent() -> None:
    assert PROFESSIONAL_REVIEW_SERVICE_ID == "cre-professional-output-review"
    assert "agent" not in PROFESSIONAL_REVIEW_SERVICE_ID


def test_authoritative_controls_remain_outside_the_llm_review() -> None:
    assert AUTHORITATIVE_CONTROL_OWNERS == {
        "extraction_quality": "Vault document-intelligence pipeline",
        "evidence_resolution": "artifact provenance and citation services",
        "financial_model": "cyrenza.cre deterministic financial services",
        "deal_readiness": "CRE underwriting and decision-package services",
        "professional_output": PROFESSIONAL_REVIEW_SERVICE_ID,
    }


def test_artifact_types_select_narrow_cre_rubrics() -> None:
    assert rubric_name_for("underwriting_memo") == "underwriting"
    assert rubric_name_for("cre_debt_placement") == "debt"
    assert rubric_name_for("rent_roll_analysis") == "asset_operations"
    assert rubric_name_for("due_diligence_report") == "diligence"
    assert rubric_name_for("investment_committee_memo") == "decision"


def test_review_prompt_states_its_control_boundary() -> None:
    prompt = build_professional_review_prompt("underwriting_memo")
    assert "not a human reviewer, an internal CRE expert" in prompt
    assert "Customer professionals retain review and authority" in prompt
    assert "Do not claim to validate source existence" in prompt
    assert "deterministic domain services" in prompt
    assert "ARTIFACT RUBRIC (underwriting)" in prompt
    assert "Return only a fenced JSON object" in prompt
