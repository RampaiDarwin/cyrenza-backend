"""Phase D — dialogue-control tools regression suite.

Locks the contract for the five tools introduced in Phase D
(2026-05-15) and the ``agent_handoff`` SSE event surface:

  * ``ask_user`` — clarification with text / yes_no / choice
  * ``present_options`` — structured A/B/N branching decision
  * ``pause_at_checkpoint`` — mid-execution pause for confirmation
  * ``propose_next_step`` — one-click affordance for a proposed step
  * ``request_vault_upload`` — structured file-upload affordance
  * ``agent_handoff_event`` — first-class consultation SSE event

Each dialogue tool must:
  * Reject malformed input with a typed ``VALIDATION`` error
  * Return a ``_dialogue_directive`` payload shaped for the
    ``choice_event`` factory
  * Carry the correct ``kind`` discriminator
  * Be registered in the global tool registry as ``user_visible=False``

The pipeline's dialogue-bridge hook in ``_tool_execution`` consumes
the directive and emits a ``choice`` SSE event. End-to-end pipeline
wiring is exercised via ``test_pipeline.py``; this suite focuses on
the tool-level contract.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cyrenza.pipeline.events import EventType, agent_handoff_event
from cyrenza.tools.base import ErrorCode
from cyrenza.tools.dialogue_tools import (
    DIRECTIVE_ASK,
    DIRECTIVE_CHECKPOINT,
    DIRECTIVE_KEY,
    DIRECTIVE_NEXT_STEP,
    DIRECTIVE_OPTIONS,
    DIRECTIVE_UPLOAD,
    AskUserTool,
    PauseAtCheckpointTool,
    PresentOptionsTool,
    ProposeNextStepTool,
    RequestVaultUploadTool,
)
from cyrenza.tools.registry import init_tool_registry

pytestmark = pytest.mark.asyncio


def _ctx() -> SimpleNamespace:
    """Dialogue tools touch no DB / no Redis / no context state — a
    plain namespace is enough to satisfy the ``ToolContext`` shape
    these tools read from (they only consume args)."""
    return SimpleNamespace(
        tenant_id="t-d",
        user_id="u-d",
        workspace_id="w-d",
        db=None,
        redis=None,
    )


# ---------------------------------------------------------------------------
# Registry shape — all five tools registered, all silent
# ---------------------------------------------------------------------------


async def test_all_dialogue_tools_registered_and_silent():
    registry = init_tool_registry()
    names = {t.name for t in registry.list_all()}
    for tool_name in (
        "ask_user",
        "present_options",
        "pause_at_checkpoint",
        "propose_next_step",
        "request_vault_upload",
    ):
        assert tool_name in names, f"{tool_name} missing from registry"
        assert registry.is_user_visible(tool_name) is False, (
            f"{tool_name} must be user_visible=False — the affordance is the surface"
        )


# ---------------------------------------------------------------------------
# ask_user
# ---------------------------------------------------------------------------


async def test_ask_user_text_kind_yields_freeform_option():
    tool = AskUserTool()
    result = await tool.execute(
        {
            "question": "What jurisdiction governs the agreement?",
            "expected_answer_kind": "text",
        },
        _ctx(),
    )
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["kind"] == DIRECTIVE_ASK
    assert directive["allow_freeform"] is True
    # text kind exposes a single "answer" option as a label hint
    assert len(directive["options"]) == 1
    assert directive["options"][0]["id"] == "answer"


async def test_ask_user_yes_no_kind_emits_binary_chips():
    tool = AskUserTool()
    result = await tool.execute(
        {
            "question": "Is this an asset deal?",
            "expected_answer_kind": "yes_no",
        },
        _ctx(),
    )
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    ids = {o["id"] for o in directive["options"]}
    assert ids == {"yes", "no"}
    assert directive["allow_freeform"] is False


async def test_ask_user_choice_kind_requires_options():
    tool = AskUserTool()
    result = await tool.execute(
        {
            "question": "Buy-side or sell-side?",
            "expected_answer_kind": "choice",
        },
        _ctx(),
    )
    assert result.is_error
    assert result.error_code == ErrorCode.VALIDATION

    # With options, accepted.
    result = await tool.execute(
        {
            "question": "Buy-side or sell-side?",
            "expected_answer_kind": "choice",
            "options": [
                {"id": "buy", "label": "Buy-side", "description": "Acquirer"},
                {"id": "sell", "label": "Sell-side", "description": "Target"},
            ],
        },
        _ctx(),
    )
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    ids = {o["id"] for o in directive["options"]}
    assert ids == {"buy", "sell"}


async def test_ask_user_rejects_empty_question():
    tool = AskUserTool()
    result = await tool.execute(
        {"question": "   ", "expected_answer_kind": "text"},
        _ctx(),
    )
    assert result.is_error
    assert result.error_code == ErrorCode.VALIDATION


async def test_ask_user_rejects_invalid_kind():
    tool = AskUserTool()
    result = await tool.execute(
        {"question": "x?", "expected_answer_kind": "telepathy"},
        _ctx(),
    )
    assert result.is_error
    assert result.error_code == ErrorCode.VALIDATION


# ---------------------------------------------------------------------------
# present_options
# ---------------------------------------------------------------------------


async def test_present_options_requires_at_least_two_options():
    tool = PresentOptionsTool()
    result = await tool.execute(
        {
            "question": "How to draft the NDA?",
            "options": [
                {
                    "label": "Seller-protective",
                    "body": "Tight scope, narrow definitions.",
                    "action_id": "seller",
                },
            ],
        },
        _ctx(),
    )
    assert result.is_error


async def test_present_options_well_formed():
    tool = PresentOptionsTool()
    result = await tool.execute(
        {
            "question": "How to draft the NDA?",
            "options": [
                {
                    "label": "Seller-protective",
                    "body": "Tight scope, narrow definitions.",
                    "action_id": "seller_protective",
                },
                {
                    "label": "Balanced",
                    "body": "Symmetric obligations.",
                    "action_id": "balanced",
                },
            ],
            "default_action_id": "balanced",
        },
        _ctx(),
    )
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["kind"] == DIRECTIVE_OPTIONS
    assert directive["default_option_id"] == "balanced"
    assert {o["id"] for o in directive["options"]} == {
        "seller_protective", "balanced",
    }


async def test_present_options_drops_malformed_entries():
    tool = PresentOptionsTool()
    result = await tool.execute(
        {
            "question": "Pick one",
            "options": [
                {"label": "A", "body": "first", "action_id": "a"},
                {"label": "", "body": "missing label", "action_id": "b"},
                "not a dict",
                {"label": "C", "body": "third", "action_id": "c"},
            ],
        },
        _ctx(),
    )
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    ids = {o["id"] for o in directive["options"]}
    assert ids == {"a", "c"}


# ---------------------------------------------------------------------------
# pause_at_checkpoint
# ---------------------------------------------------------------------------


async def test_pause_at_checkpoint_defaults_to_continue_redirect_abort():
    tool = PauseAtCheckpointTool()
    result = await tool.execute(
        {
            "reason": "Comparable set finalised at 6 deals.",
            "next_step_preview": "Run the underwriting grid and draft the valuation.",
        },
        _ctx(),
    )
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["kind"] == DIRECTIVE_CHECKPOINT
    ids = [o["id"] for o in directive["options"]]
    assert ids == ["continue", "redirect", "abort"]
    assert directive["default_option_id"] == "continue"


async def test_pause_at_checkpoint_allows_custom_options():
    tool = PauseAtCheckpointTool()
    result = await tool.execute(
        {
            "reason": "Diligence pack ingested.",
            "next_step_preview": "Begin LBO modelling.",
            "options": [
                {"label": "Run LBO at 5.5x", "action_id": "lbo_55x"},
                {"label": "Run LBO at 6.0x", "action_id": "lbo_60x"},
            ],
        },
        _ctx(),
    )
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    ids = [o["id"] for o in directive["options"]]
    assert ids == ["lbo_55x", "lbo_60x"]


async def test_pause_at_checkpoint_rejects_missing_fields():
    tool = PauseAtCheckpointTool()
    result = await tool.execute(
        {"reason": "", "next_step_preview": "x"}, _ctx(),
    )
    assert result.is_error


# ---------------------------------------------------------------------------
# propose_next_step
# ---------------------------------------------------------------------------


async def test_propose_next_step_single_option():
    tool = ProposeNextStepTool()
    result = await tool.execute(
        {
            "label": "Draft the term sheet",
            "body": "Write the term-sheet artifact for Project Aurora.",
            "action_id": "draft_term_sheet",
            "eta_seconds": 240,
        },
        _ctx(),
    )
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["kind"] == DIRECTIVE_NEXT_STEP
    assert len(directive["options"]) == 1
    assert directive["options"][0]["id"] == "draft_term_sheet"
    assert directive["eta_seconds"] == 240


async def test_propose_next_step_handles_invalid_eta_gracefully():
    tool = ProposeNextStepTool()
    result = await tool.execute(
        {
            "label": "Continue",
            "body": "Run the next step.",
            "action_id": "next",
            "eta_seconds": "not a number",
        },
        _ctx(),
    )
    # ``eta_seconds`` mis-typed is dropped, not rejected — keeps the
    # affordance shipping with a degraded preview rather than blocking.
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["eta_seconds"] is None


async def test_propose_next_step_requires_all_three_fields():
    tool = ProposeNextStepTool()
    for missing in ("label", "body", "action_id"):
        args = {
            "label": "L", "body": "B", "action_id": "A",
            "eta_seconds": None,
        }
        args[missing] = ""
        result = await tool.execute(args, _ctx())
        assert result.is_error, f"empty {missing} should reject"


# ---------------------------------------------------------------------------
# request_vault_upload
# ---------------------------------------------------------------------------


async def test_request_vault_upload_emits_upload_then_skip():
    tool = RequestVaultUploadTool()
    result = await tool.execute(
        {
            "reason": "I need the FY24 audited financials to complete the LBO model.",
            "expected_filetype": "pdf",
        },
        _ctx(),
    )
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["kind"] == DIRECTIVE_UPLOAD
    ids = [o["id"] for o in directive["options"]]
    assert ids == ["upload", "skip"]
    assert directive["default_option_id"] == "upload"
    assert directive["expected_filetype"] == "pdf"


async def test_request_vault_upload_works_without_filetype():
    tool = RequestVaultUploadTool()
    result = await tool.execute(
        {"reason": "Drop the cap table when you can."}, _ctx(),
    )
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["expected_filetype"] is None


async def test_request_vault_upload_rejects_empty_reason():
    tool = RequestVaultUploadTool()
    result = await tool.execute({"reason": ""}, _ctx())
    assert result.is_error


# ---------------------------------------------------------------------------
# agent_handoff event factory
# ---------------------------------------------------------------------------


async def test_agent_handoff_event_carries_consultation_metadata():
    evt = agent_handoff_event(
        stream_id="stream-1",
        consultation_id="abc123",
        from_agent_id="cre-investment-memo",
        to_agent_id="credit-risk",
        from_agent_name="CRE Investment Memo",
        to_agent_name="Credit Risk",
        sub_question="Is the DSCR sweep active at 1.25x?",
        answer_summary="Yes — sweep triggers cash blocking.",
        confidence=0.85,
        caveats=["Lender-specific"],
        evidence_marker_ids=["WEB:abc", "PROV:def"],
        tokens_used=420,
        status="completed",
    )
    assert evt.event_type == EventType.AGENT_HANDOFF
    assert evt.data["consultation_id"] == "abc123"
    assert evt.data["from_agent_id"] == "cre-investment-memo"
    assert evt.data["to_agent_id"] == "credit-risk"
    assert evt.data["confidence"] == 0.85
    assert evt.data["caveats"] == ["Lender-specific"]
    assert evt.data["evidence_marker_ids"] == ["WEB:abc", "PROV:def"]
    assert evt.data["tokens_used"] == 420
    assert evt.data["status"] == "completed"


async def test_agent_handoff_event_sse_round_trip():
    evt = agent_handoff_event(
        stream_id="s2",
        consultation_id="c2",
        from_agent_id="from-x",
        to_agent_id="to-y",
    )
    raw = evt.to_sse()
    decoded = raw.decode()
    assert decoded.startswith("event: agent_handoff\n")
    assert "\"consultation_id\": \"c2\"" in decoded
