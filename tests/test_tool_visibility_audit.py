"""Every authoritative Assistant action has an intentional working-log policy."""

from cyrenza.tools.registry import get_tool_registry

EXPECTED_VISIBLE = frozenset({
    "deal_intake",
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
})

EXPECTED_SILENT = frozenset({
    "deal_state",          # context read, not performative work
    "request_user_action", # the frontend affordance is the surface
})


def test_every_registered_tool_has_an_intentional_visibility() -> None:
    registry = get_tool_registry()
    assert set(registry._tools) == EXPECTED_VISIBLE | EXPECTED_SILENT
    assert all(registry.is_user_visible(name) for name in EXPECTED_VISIBLE)
    assert all(not registry.is_user_visible(name) for name in EXPECTED_SILENT)


def test_unknown_tool_fails_closed_as_internal() -> None:
    assert get_tool_registry().is_user_visible("unknown_domain_action") is False
