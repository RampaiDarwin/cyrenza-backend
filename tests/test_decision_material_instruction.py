"""The Assistant prepares decision material without exercising authority."""

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.base import ToolContext, ToolResult
from cyrenza.tools.decision_material import DecisionMaterialTool


def _context() -> ToolContext:
    return ToolContext(
        tenant_id="tenant",
        workspace_id="workspace",
        user_id="user",
        db=AsyncMock(),
        redis=AsyncMock(),
        deal_id="deal",
        enforce_authorization=False,
    )


def test_model_contract_contains_no_decision_authority_or_crud() -> None:
    properties = DecisionMaterialTool().parameters["properties"]
    assert "action" not in properties
    assert "decision" not in properties
    assert "approval" not in properties
    assert "finalize" not in properties


@pytest.mark.asyncio
async def test_instruction_prepares_but_does_not_decide() -> None:
    tool = DecisionMaterialTool()
    with patch.object(
        tool._operations,
        "safe_execute",
        AsyncMock(return_value=ToolResult.success({"package_id": "package"})),
    ) as execute:
        result = await tool.safe_execute(
            {
                "instruction": "Prepare the acquisition recommendation.",
                "recommendation": "conditional",
                "conditions": ["Resolve the anchor lease discrepancy."],
            },
            _context(),
        )
    assert result.is_error is False
    request = execute.await_args.args[0]
    assert request["action"] == "prepare"
    assert request["recommendation"] == "conditional"
    assert "decision" not in request
    assert "finalize" not in request
