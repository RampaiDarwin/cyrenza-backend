"""The Assistant has one typed boundary for reserved user actions."""

from types import SimpleNamespace

import pytest

from cyrenza.tools.base import ErrorCode
from cyrenza.tools.dialogue_tools import DIRECTIVE_KEY, RequestUserActionTool
from cyrenza.tools.registry import init_tool_registry

pytestmark = pytest.mark.asyncio


def _ctx() -> SimpleNamespace:
    return SimpleNamespace(
        tenant_id="tenant", user_id="user", workspace_id="workspace",
        db=None, redis=None, enforce_authorization=False,
    )


async def test_one_user_action_tool_is_registered_and_silent() -> None:
    registry = init_tool_registry()
    assert registry.get("request_user_action") is not None
    assert registry.is_user_visible("request_user_action") is False
    assert not {
        "ask_user", "present_options", "pause_at_checkpoint",
        "propose_next_step", "request_vault_upload",
    }.intersection(tool.name for tool in registry.list_all())


async def test_answer_action_allows_freeform() -> None:
    result = await RequestUserActionTool().safe_execute({
        "action_kind": "answer",
        "reason": "missing_evidence",
        "prompt": "What is the reporting cut-off date?",
    }, _ctx())
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["kind"] == "request_user_action"
    assert directive["action_kind"] == "answer"
    assert directive["allow_freeform"] is True


async def test_confirmation_gets_confirm_and_cancel_options() -> None:
    result = await RequestUserActionTool().safe_execute({
        "action_kind": "confirmation",
        "reason": "material_choice",
        "prompt": "Use the lender's stressed NOI?",
    }, _ctx())
    assert not result.is_error
    assert {item["id"] for item in result.data[DIRECTIVE_KEY]["options"]} == {
        "confirm", "cancel",
    }


async def test_choice_requires_valid_options() -> None:
    result = await RequestUserActionTool().safe_execute({
        "action_kind": "choice",
        "reason": "material_choice",
        "prompt": "Which rent roll controls?",
    }, _ctx())
    assert result.is_error
    assert result.error_code == ErrorCode.VALIDATION


async def test_upload_preserves_cre_evidence_requirements() -> None:
    result = await RequestUserActionTool().safe_execute({
        "action_kind": "upload",
        "reason": "missing_evidence",
        "prompt": "Add the current rent roll.",
        "required_document_kinds": ["rent_roll"],
        "accepted_extensions": ["xlsx", "csv"],
        "multiple": False,
    }, _ctx())
    assert not result.is_error
    directive = result.data[DIRECTIVE_KEY]
    assert directive["required_document_kinds"] == ["rent_roll"]
    assert directive["multiple"] is False


async def test_empty_prompt_is_rejected() -> None:
    result = await RequestUserActionTool().safe_execute({
        "action_kind": "answer",
        "reason": "clarification",
        "prompt": "   ",
    }, _ctx())
    assert result.is_error
    assert result.error_code == ErrorCode.VALIDATION
