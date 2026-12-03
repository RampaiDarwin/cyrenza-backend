"""The Assistant works with a Deal without operating intake or state CRUD."""

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.base import ToolContext, ToolResult
from cyrenza.tools.deal_context import DealContextTool


def _context(*, deal_id: str | None = None) -> ToolContext:
    return ToolContext(
        tenant_id="tenant",
        workspace_id="workspace",
        user_id="user",
        db=AsyncMock(),
        redis=AsyncMock(),
        conversation_id="conversation",
        deal_id=deal_id,
        enforce_authorization=False,
    )


def test_model_contract_contains_no_intake_or_state_actions() -> None:
    properties = DealContextTool().parameters["properties"]
    assert "action" not in properties
    assert "status" not in properties
    assert "stage" not in properties
    assert "professional_work_id" not in properties


@pytest.mark.asyncio
async def test_named_deal_instruction_resolves_it() -> None:
    tool = DealContextTool()
    with patch.object(
        tool._state,
        "safe_execute",
        AsyncMock(return_value=ToolResult.success({"deals": []})),
    ) as execute:
        result = await tool.safe_execute(
            {
                "instruction": "Find Northbank.",
                "query": "Northbank",
            },
            _context(),
        )
    assert result.is_error is False
    assert execute.await_args.args[0] == {
        "action": "resolve",
        "query": "Northbank",
        "limit": 20,
    }


@pytest.mark.asyncio
async def test_active_deal_instruction_reads_current_context() -> None:
    tool = DealContextTool()
    with patch.object(
        tool._state,
        "safe_execute",
        AsyncMock(return_value=ToolResult.success({"deal": "Northbank"})),
    ) as execute:
        result = await tool.safe_execute(
            {"instruction": "What has changed?"},
            _context(deal_id="deal"),
        )
    assert result.is_error is False
    assert execute.await_args.args[0] == {"action": "status"}
