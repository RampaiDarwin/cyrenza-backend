"""The Assistant has one typed boundary for reserved user actions."""

import pytest

from cyrenza.assistant.user_actions import (
    UserActionResolutionError,
    resolve_user_action,
)
from cyrenza.models import ChoiceResponse, DealIntakeRow, UserActionRequestRow
from cyrenza.tools.base import ErrorCode, ToolContext
from cyrenza.tools.dialogue_tools import DIRECTIVE_KEY, RequestUserActionTool
from cyrenza.tools.registry import init_tool_registry

pytestmark = pytest.mark.asyncio


def _ctx(db_session) -> ToolContext:
    return ToolContext(
        tenant_id="tenant", user_id="user", workspace_id="workspace",
        db=db_session, redis=None, enforce_authorization=False,
        conversation_id="conversation",
        message_id="assistant-message",
    )


async def test_one_user_action_tool_is_registered_and_silent() -> None:
    registry = init_tool_registry()
    assert registry.get("request_user_action") is not None
    assert registry.is_user_visible("request_user_action") is False
    assert not {
        "ask_user", "present_options", "pause_at_checkpoint",
        "propose_next_step", "request_vault_upload",
    }.intersection(tool.name for tool in registry.list_all())


async def test_answer_action_allows_freeform(db_session) -> None:
    result = await RequestUserActionTool().safe_execute({
        "action_kind": "answer",
        "reason": "missing_evidence",
        "prompt": "What is the reporting cut-off date?",
    }, _ctx(db_session))
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["kind"] == "request_user_action"
    assert directive["action_kind"] == "answer"
    assert directive["allow_freeform"] is True
    row = await db_session.get(UserActionRequestRow, directive["choice_id"])
    assert row is not None
    assert row.status == "pending"


async def test_confirmation_gets_confirm_and_cancel_options(db_session) -> None:
    result = await RequestUserActionTool().safe_execute({
        "action_kind": "confirmation",
        "reason": "material_choice",
        "prompt": "Use the lender's stressed NOI?",
    }, _ctx(db_session))
    assert not result.is_error
    assert {item["id"] for item in result.data[DIRECTIVE_KEY]["options"]} == {
        "confirm", "cancel",
    }


async def test_deal_confirmation_is_bound_to_current_assistant_proposal(db_session) -> None:
    intake = DealIntakeRow(
        id="assistant-intake",
        tenant_id="tenant",
        workspace_id="workspace",
        conversation_id="conversation",
        status="ready_for_confirmation",
        evidence_mode="local",
        proposal_version=4,
        proposal={"name": "Northbank Acquisition"},
        idempotency_key="assistant-intake-key",
        created_by_user_id="user",
    )
    db_session.add(intake)
    await db_session.commit()

    result = await RequestUserActionTool().safe_execute({
        "action_kind": "confirmation",
        "reason": "reserved_authority",
        "prompt": "Create Northbank Acquisition?",
        "target": {
            "object_type": "deal_intake",
            "object_id": intake.id,
            "capability": "confirm_deal_context",
        },
    }, _ctx(db_session))

    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["target"]["proposal_version"] == 4
    assert directive["options"] == [
        {"id": "confirm", "label": "Bring Deal to Cyrenza", "description": ""},
        {"id": "cancel", "label": "Cancel", "description": ""},
    ]


async def test_choice_requires_valid_options(db_session) -> None:
    result = await RequestUserActionTool().safe_execute({
        "action_kind": "choice",
        "reason": "material_choice",
        "prompt": "Which rent roll controls?",
    }, _ctx(db_session))
    assert result.is_error
    assert result.error_code == ErrorCode.VALIDATION


async def test_upload_preserves_cre_evidence_requirements(db_session) -> None:
    result = await RequestUserActionTool().safe_execute({
        "action_kind": "upload",
        "reason": "missing_evidence",
        "prompt": "Add the current rent roll.",
        "required_document_kinds": ["rent_roll"],
        "accepted_extensions": ["xlsx", "csv"],
        "multiple": False,
    }, _ctx(db_session))
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["required_document_kinds"] == ["rent_roll"]
    assert directive["multiple"] is False
    assert directive["allow_freeform"] is True
    assert directive["options"] == [{
        "id": "evidence_attached",
        "label": "Evidence attached",
        "description": "Continue with the uploaded evidence.",
    }]

    row = await resolve_user_action(
        db_session,
        response=ChoiceResponse(
            choice_id=directive["choice_id"],
            option_id="evidence_attached",
            freeform_text='{"vault_file_ids":["file-1"]}',
        ),
        tenant_id="tenant",
        workspace_id="workspace",
        conversation_id="conversation",
        user_id="user",
    )
    assert row.status == "resolved"
    assert "file-1" in (row.response_text or "")


async def test_empty_prompt_is_rejected(db_session) -> None:
    result = await RequestUserActionTool().safe_execute({
        "action_kind": "answer",
        "reason": "clarification",
        "prompt": "   ",
    }, _ctx(db_session))
    assert result.is_error
    assert result.error_code == ErrorCode.VALIDATION


async def test_new_request_supersedes_prior_pending_action(db_session) -> None:
    first = await RequestUserActionTool().safe_execute({
        "action_kind": "answer",
        "reason": "clarification",
        "prompt": "Which reporting period controls?",
    }, _ctx(db_session))
    second = await RequestUserActionTool().safe_execute({
        "action_kind": "upload",
        "reason": "missing_evidence",
        "prompt": "Attach the controlling operating statement.",
    }, _ctx(db_session))

    first_row = await db_session.get(
        UserActionRequestRow,
        first.data[DIRECTIVE_KEY]["choice_id"],
    )
    second_row = await db_session.get(
        UserActionRequestRow,
        second.data[DIRECTIVE_KEY]["choice_id"],
    )
    assert first_row.status == "superseded"
    assert second_row.status == "pending"


async def test_authenticated_response_resolves_exact_pending_request(db_session) -> None:
    created = await RequestUserActionTool().safe_execute({
        "action_kind": "approval",
        "reason": "reserved_authority",
        "prompt": "Record your decision in the decision surface.",
        "options": [
            {"id": "open", "label": "Open decision"},
            {"id": "cancel", "label": "Cancel"},
        ],
    }, _ctx(db_session))
    request_id = created.data[DIRECTIVE_KEY]["choice_id"]
    row = await resolve_user_action(
        db_session,
        response=ChoiceResponse(choice_id=request_id, option_id="open"),
        tenant_id="tenant",
        workspace_id="workspace",
        conversation_id="conversation",
        user_id="user",
    )
    assert row.status == "resolved"
    assert row.selected_option_id == "open"
    with pytest.raises(UserActionResolutionError):
        await resolve_user_action(
            db_session,
            response=ChoiceResponse(choice_id=request_id, option_id="open"),
            tenant_id="tenant",
            workspace_id="workspace",
            conversation_id="conversation",
            user_id="user",
        )
