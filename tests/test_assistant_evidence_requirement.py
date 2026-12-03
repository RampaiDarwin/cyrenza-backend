"""One Assistant must obtain evidence when the instruction expressly requires it."""

import pytest

from cyrenza.pipeline.stream import _required_instruction_tool


@pytest.mark.parametrize(
    ("instruction", "expected"),
    [
        (
            "Research the current United States 10-year Treasury yield.",
            "market_data",
        ),
        ("Search the web for current industrial vacancy.", "market_data"),
        ("Search Vault for the anchor lease.", "vault_evidence"),
        ("Apply our acquisition Standard.", "firm_intelligence"),
        ("Have we encountered this in a prior firm decision?", "firm_intelligence"),
        ("Explain debt yield.", None),
        ("What is the current rent in this lease?", None),
    ],
)
def test_only_explicit_evidence_instructions_require_a_capability(
    instruction: str,
    expected: str | None,
) -> None:
    assert _required_instruction_tool(
        instruction,
        has_attached_evidence=False,
        has_deal_context=False,
    ) == expected


def test_supplied_evidence_requires_authoritative_reading() -> None:
    assert _required_instruction_tool(
        "Tell me what matters.",
        has_attached_evidence=True,
        has_deal_context=False,
    ) == "vault_evidence"


def test_deal_resolution_is_required_only_without_active_deal_context() -> None:
    assert _required_instruction_tool(
        "Find the Northbank Deal.",
        has_attached_evidence=False,
        has_deal_context=False,
    ) == "deal_context"
    assert _required_instruction_tool(
        "Continue this Deal.",
        has_attached_evidence=False,
        has_deal_context=True,
    ) is None
