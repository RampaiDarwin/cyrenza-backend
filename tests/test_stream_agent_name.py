"""Agent identity in stream + handoff narration directive.

Two contracts locked here:

1. ``message_start`` carries ``agent_name`` (human-readable) alongside
   ``agent_id`` (routing key). Pre-2026-05 the FE only had ``agent_id``,
   which produced bureaucratic UI labels like "cy_finance_credit_memo_v3"
   instead of "Cy Finance Credit Memo Agent."

2. The delegation narration directive lands in every agent prompt that
   has ``delegate_to_agent`` in its tools list — and is absent when the
   agent has no delegation capability (no false directive, no noise).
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
# Delegation narration directive — only when agent has delegate_to_agent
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


def test_delegation_prose_narration_block_removed() -> None:
    """2026-05 cleanup — the ``## CONSULTING ANOTHER AGENT`` block was
    removed because it told the model to narrate delegate_to_agent
    calls in prose, contradicting Phase H.8's "DO NOT narrate your
    tool calls in prose" contract. With one tool exempted, the model
    generalised the exemption and bled prose narration back into
    other tools.

    The consultation chip + the ``## Consultations`` appendix carry
    the user-visible signal now; the [CONSULT:...] marker still
    carries the citation. No prose narration is mandated for any
    tool, ever.
    """
    out = build_system_prompt(_spec(tools=["delegate_to_agent", "vault_search"]))
    assert "## CONSULTING ANOTHER AGENT" not in out
    # Specific instructions from the old block must also be gone.
    assert "acknowledge the consultation" not in out
    assert "natural professional prose" not in out


def test_delegation_block_absent_when_tool_not_in_scope() -> None:
    """Pinning the obvious: an agent without delegate_to_agent doesn't
    see the (now-removed) block either. Belt + suspenders for the
    cleanup."""
    out = build_system_prompt(_spec(tools=["vault_search", "create_artifact"]))
    assert "## CONSULTING ANOTHER AGENT" not in out


def test_consult_marker_registered_in_provenance_registry() -> None:
    """The [CONSULT:...] marker contract lives in
    ``MARKER_REGISTRY`` (the source of truth for all six citation
    marker types) and the plan-mode-executing block teaches it in
    prompt form when plan mode is active. The (now-removed)
    ``## CONSULTING ANOTHER AGENT`` block was a prose-narration
    mandate, NOT a citation-contract teach. Pin that the marker
    type itself is still registered."""
    from cyrenza.tools.artifact_synthesis.provenance import MARKER_REGISTRY
    assert MARKER_REGISTRY.get("consultation") is not None or any(
        m.source_type == "consultation"
        or "consult" in m.source_type.lower()
        for m in MARKER_REGISTRY
    ), "MARKER_REGISTRY must still register the CONSULT marker type"


def test_delegation_block_absent_with_dict_tools() -> None:
    """The tools list can carry dicts or strings; in either shape the
    (now-removed) prose-narration block must NOT appear. Pinning the
    cleanup against both YAML shapes."""
    out = build_system_prompt(_spec(tools=[
        {"tool_id": "delegate_to_agent"},
        {"tool_id": "vault_search"},
    ]))
    assert "## CONSULTING ANOTHER AGENT" not in out


def test_voice_block_intact_after_delegation_cleanup() -> None:
    """The voice block was independent of the delegation directive —
    pin that it still ships when the agent has delegate_to_agent so
    we know we removed only the prose-narration mandate, not other
    blocks adjacent to it."""
    from cyrenza.pipeline.prompt import VOICE_BLOCK
    out = build_system_prompt(_spec(tools=["delegate_to_agent"]))
    assert VOICE_BLOCK in out
