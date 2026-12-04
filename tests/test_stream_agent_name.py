"""Public Cyrenza identity and absence of internal-action narration.

Two contracts locked here:

1. ``message_start`` carries ``agent_name`` (human-readable) alongside
   ``agent_id`` (routing key). Pre-2026-05 the FE only had ``agent_id``,
   which produced bureaucratic UI labels like "cy_finance_credit_memo_v3"
   instead of "Cy Finance Credit Memo Agent."

2. Capability prompts never ask the model to narrate backend actions.
"""
from __future__ import annotations

import json

from cyrenza.pipeline.events import message_start
from cyrenza.pipeline.prompt import build_system_prompt

# =============================================================================
# message_start carries agent_name
# =============================================================================


def _decode(blob: bytes) -> dict:
    for line in blob.decode().splitlines():
        if line.startswith("data: "):
            return json.loads(line.removeprefix("data: "))
    raise AssertionError(f"no data line: {blob!r}")


def test_message_start_carries_agent_name() -> None:
    ev = message_start(
        stream_id="s1", message_id="m1",
        agent_id="cy_finance_credit_memo_v3",
        model="claude-sonnet-4-6",
        agent_name="Cy Finance Credit Memo Agent",
    )
    payload = _decode(ev.to_sse())
    assert payload["message"]["agent_name"] == "Cy Finance Credit Memo Agent"
    assert payload["message"]["agent_id"] == "cy_finance_credit_memo_v3"


def test_message_start_falls_back_to_agent_id_when_no_name_provided() -> None:
    """Backwards compat: callers that don't pass agent_name (older code,
    tests) still produce a usable agent_name field."""
    ev = message_start(
        stream_id="s1", message_id="m1",
        agent_id="some_agent_id", model="claude-sonnet-4-6",
    )
    payload = _decode(ev.to_sse())
    assert payload["message"]["agent_name"] == "some_agent_id"


# =============================================================================
# Internal actions are not narrated
# =============================================================================


def _spec(tools: list, **overrides) -> dict:
    base = {
        "agent_id": "test-agent",
        "name": "Test Agent",
        "system_prompt": "You are a test agent.",
        "tools": tools,
    }
    base.update(overrides)
    return base


def test_internal_action_narration_block_is_absent() -> None:
    out = build_system_prompt(_spec(tools=["deal_state", "vault_evidence"]))
    assert "## CONSULTING ANOTHER AGENT" not in out
    assert "acknowledge the consultation" not in out
    assert "natural professional prose" not in out


def test_internal_action_narration_absent_for_production_capability() -> None:
    out = build_system_prompt(_spec(tools=["deal_decision", "professional_production"]))
    assert "## CONSULTING ANOTHER AGENT" not in out


def test_consult_marker_registered_in_provenance_registry() -> None:
    """Historical CONSULT markers remain renderable provenance."""
    from cyrenza.tools.artifact_synthesis.provenance import MARKER_REGISTRY
    assert MARKER_REGISTRY.get("consultation") is not None or any(
        m.source_type == "consultation"
        or "consult" in m.source_type.lower()
        for m in MARKER_REGISTRY
    ), "MARKER_REGISTRY must still register the CONSULT marker type"


def test_internal_action_narration_absent_with_dict_tools() -> None:
    out = build_system_prompt(_spec(tools=[
        {"tool_id": "deal_review"},
        {"tool_id": "vault_evidence"},
    ]))
    assert "## CONSULTING ANOTHER AGENT" not in out


def test_voice_block_intact_for_domain_capability() -> None:
    from cyrenza.pipeline.prompt import VOICE_BLOCK
    out = build_system_prompt(_spec(tools=["deal_analysis"]))
    assert VOICE_BLOCK in out
