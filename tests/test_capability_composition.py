"""One assignment may compose several internal CRE capabilities."""

from pathlib import Path

from cyrenza.agents.registry import AgentRegistry
from cyrenza.assistant.capability_composition import compose_capabilities

DEFINITIONS = Path(__file__).parents[1] / "cyrenza" / "agents" / "definitions"


def _registry() -> AgentRegistry:
    registry = AgentRegistry(str(DEFINITIONS))
    registry.load()
    return registry


def test_assignment_composes_evidence_analysis_and_production() -> None:
    registry = _registry()
    primary = registry.get("cre-evidence-review")
    assert primary is not None

    composition = compose_capabilities(
        primary=primary,
        registry=registry,
        message=(
            "Review the rent roll and T12, reconcile the variances, underwrite "
            "the acquisition and prepare the investment committee memo."
        ),
    )

    assert composition.primary_id == "cre-evidence-review"
    assert composition.capability_ids == (
        "cre-evidence-review",
        "cre-analysis-capital",
        "cre-professional-production",
    )
    assert {
        "professional_work",
        "document_intelligence",
        "evidence_review",
        "tabular_review",
        "deal_analysis",
        "professional_production",
    } <= set(composition.tool_ids)
    assert "cre-evidence-review" not in composition.agent_spec["system_prompt"]


def test_production_and_decision_governance_remain_separate() -> None:
    registry = _registry()
    primary = registry.get("cre-professional-production")
    assert primary is not None
    governance = registry.get("cre-decision-governance")
    assert governance is not None
    assert "professional_production" not in {
        item["tool_id"] for item in governance.tools
    }

    composition = compose_capabilities(
        primary=primary,
        registry=registry,
        message=(
            "Prepare the credit committee memo and the final decision gate, "
            "then route approval to the authorized user."
        ),
    )

    assert "cre-professional-production" in composition.capability_ids
    assert "cre-decision-governance" in composition.capability_ids
    assert "professional_production" in composition.tool_ids
    assert "deal_decision" in composition.tool_ids
    assert "request_user_action" in composition.tool_ids


def test_active_assignment_composes_capabilities_without_message_keywords() -> None:
    registry = _registry()
    primary = registry.get("cre-professional-production")
    assert primary is not None

    composition = compose_capabilities(
        primary=primary,
        registry=registry,
        message="Continue.",
        assignment_type="valuation_analysis",
    )

    assert composition.capability_ids == (
        "cre-professional-production",
        "cre-evidence-review",
        "cre-market-valuation",
    )
    assert "document_intelligence" in composition.tool_ids
    assert "deal_valuation" in composition.tool_ids


def test_disabled_capability_is_not_reintroduced_by_composition() -> None:
    registry = _registry()
    primary = registry.get("cre-evidence-review")
    assert primary is not None

    composition = compose_capabilities(
        primary=primary,
        registry=registry,
        message="Review the lease, run the DCF valuation and prepare a memo.",
        disabled_agents=["cre-market-valuation"],
    )

    assert "cre-market-valuation" not in composition.capability_ids
    assert "deal_valuation" not in composition.tool_ids
    assert "cre-professional-production" in composition.capability_ids
