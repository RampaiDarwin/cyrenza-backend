"""The working log describes CRE actions without exposing backend plumbing."""

import json

import pytest

from cyrenza.pipeline.events import tool_executing_event, tool_result_event
from cyrenza.pipeline.tool_display import make_tool_display_label


@pytest.mark.parametrize("name,args,expected", [
    ("deal_intake", {"action": "prepare"}, "Prepare Deal intake"),
    ("deal_state", {"action": "status"}, "Reading active Deal state"),
    ("vault_evidence", {"action": "search", "query": "anchor lease"}, "Searching Vault"),
    ("document_intelligence", {"action": "interpret"}, "Interpret document evidence"),
    ("evidence_review", {"action": "list_variances"}, "List variances evidence review"),
    ("tabular_review", {"action": "run"}, "Run tabular review"),
    ("deal_analysis", {"action": "run"}, "Run Deal Analysis"),
    ("deal_valuation", {"action": "run"}, "Run valuation"),
    ("deal_decision", {"action": "prepare"}, "Prepare Deal Decision"),
    ("professional_work", {"action": "create"}, "Create professional work"),
    ("professional_production", {"action": "produce"}, "Produce professional deliverable"),
    ("property_surveillance", {"action": "run"}, "Run Property surveillance"),
    ("firm_intelligence", {"action": "search"}, "Search Firm Intelligence"),
    ("market_data", {"action": "costar", "query": "Cape Town retail"}, "Searching CoStar"),
    ("request_user_action", {"action_kind": "approval"}, "Waiting for required user action"),
])
def test_authoritative_domain_labels(name: str, args: dict, expected: str) -> None:
    assert expected in make_tool_display_label(name, args)


def test_unknown_action_degrades_without_exposing_arguments() -> None:
    label = make_tool_display_label("unknown_plumbing", {"secret_id": "abc"})
    assert label == "Unknown plumbing"
    assert "abc" not in label


def _payload(blob: bytes) -> dict:
    line = next(line for line in blob.decode().splitlines() if line.startswith("data: "))
    return json.loads(line[6:])


def test_running_and_result_use_the_same_label() -> None:
    args = {"action": "search", "query": "renewal option"}
    running = _payload(tool_executing_event(
        stream_id="s", tool_use_id="t", tool_name="vault_evidence", input_args=args,
    ).to_sse())
    completed = _payload(tool_result_event(
        stream_id="s", tool_use_id="t", tool_name="vault_evidence", input_args=args,
        output="ok", is_error=False, execution_time_ms=2.0,
    ).to_sse())
    assert running["display_label"] == completed["display_label"]
    assert "renewal option" in running["display_label"]


def test_capability_packs_cannot_override_product_copy() -> None:
    label = make_tool_display_label("deal_analysis", {"action": "run"})
    assert label == "Run Deal Analysis"
