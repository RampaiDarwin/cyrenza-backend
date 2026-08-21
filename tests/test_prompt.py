"""Contract tests for Cyrenza's compact CRE operating prompt."""

from __future__ import annotations

from cyrenza.pipeline.prompt import build_system_prompt


def _spec(**overrides: object) -> dict[str, object]:
    value: dict[str, object] = {
        "agent_id": "cre-acquisitions",
        "name": "Acquisitions",
        "system_prompt": "Screen and underwrite CRE acquisitions.",
        "tools": ["deal_state", "vault_evidence", "deal_review", "deal_analysis"],
    }
    value.update(overrides)
    return value


def test_prompt_is_cre_first_and_hides_backend_mechanics() -> None:
    prompt = build_system_prompt(_spec())
    assert prompt.startswith("You are Cyrenza")
    assert "commercial real estate professional" in prompt
    assert "smallest authoritative domain action" in prompt
    assert "Do not expose skills, agents, tool arguments" in prompt
    assert "## DOMAIN ACTIONS" in prompt
    assert "## EVIDENCE MARKERS" in prompt


def test_current_capability_and_purpose_are_bounded() -> None:
    prompt = build_system_prompt(_spec(mission="Reach an acquisition recommendation."))
    assert "## CURRENT CRE CAPABILITY" in prompt
    assert "Screen and underwrite CRE acquisitions." in prompt
    assert "## CURRENT PURPOSE" in prompt
    assert "Reach an acquisition recommendation." in prompt


def test_vault_context_uses_names_and_never_exposes_ids() -> None:
    prompt = build_system_prompt(
        _spec(),
        vault_files=[
            {"filename": "June Rent Roll.xlsx", "file_id": "secret-file-id", "document_type": "rent_roll"},
        ],
        vault_overview=[{"name": "Leases", "file_count": 18}],
    )
    assert "## ATTACHED CRE EVIDENCE" in prompt
    assert "June Rent Roll.xlsx (rent_roll)" in prompt
    assert "## VAULT OVERVIEW" in prompt
    assert "Leases: 18 file(s)" in prompt
    assert "secret-file-id" not in prompt


def test_workspace_and_firm_intelligence_are_contextual() -> None:
    prompt = build_system_prompt(
        _spec(),
        workspace_context={"name": "Cape CRE Fund", "industry": "commercial real estate"},
        firm_knowledge_enabled=True,
    )
    assert "## WORKSPACE" in prompt
    assert "Cape CRE Fund · commercial real estate" in prompt
    assert "## FIRM INTELLIGENCE" in prompt
    assert "Do not search Firm Intelligence reflexively" in prompt


def test_professional_production_is_governed_not_placeholder_artifact_creation() -> None:
    prompt = build_system_prompt(_spec(tools=["professional_production"]))
    assert "## PROFESSIONAL PRODUCTION" in prompt
    assert "scope and acceptance requirements" in prompt
    assert "Never create placeholder work products" in prompt
    assert "create_artifact" not in prompt


def test_static_few_shot_examples_are_not_runtime_context() -> None:
    prompt = build_system_prompt(_spec(few_shot_examples=[
        {"user": "Screen this OM", "response": "Legacy static answer"},
    ]))
    assert "Legacy static answer" not in prompt
