"""Cyrenza exposes a small authoritative CRE capability surface."""

from cyrenza.tools.registry import ToolRegistry, init_tool_registry

EXPECTED_TOOL_NAMES = [
    "deal_intake",
    "deal_state",
    "vault_evidence",
    "document_intelligence",
    "evidence_review",
    "tabular_review",
    "deal_analysis",
    "deal_valuation",
    "deal_decision",
    "professional_work",
    "professional_production",
    "property_surveillance",
    "firm_intelligence",
    "market_data",
    "request_user_action",
]


def test_registry_is_exactly_the_authoritative_domain_surface() -> None:
    registry = init_tool_registry()
    assert [tool.name for tool in registry.list_all()] == EXPECTED_TOOL_NAMES


def test_every_registered_tool_has_an_anthropic_schema() -> None:
    registry = init_tool_registry()
    schemas = registry.get_anthropic_tools(EXPECTED_TOOL_NAMES)
    assert [schema["name"] for schema in schemas] == EXPECTED_TOOL_NAMES
    for schema in schemas:
        assert schema["description"]
        assert schema["input_schema"]["type"] == "object"


def test_unknown_tool_is_not_returned() -> None:
    registry = init_tool_registry()
    assert registry.get("generic_workflow") is None
    assert registry.get_anthropic_tools(["generic_workflow"]) == []


def test_registry_can_register_one_domain_tool() -> None:
    registry = ToolRegistry()
    tool = init_tool_registry().get("deal_state")
    assert tool is not None
    registry.register(tool)
    assert registry.get("deal_state") is tool
