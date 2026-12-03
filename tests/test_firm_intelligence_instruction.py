"""The Assistant uses Firm Intelligence as governed knowledge, not policy CRUD."""

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.base import ToolContext, ToolResult
from cyrenza.tools.firm_intelligence import FirmIntelligenceTool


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


def test_model_contract_contains_no_policy_record_actions() -> None:
    properties = FirmIntelligenceTool().parameters["properties"]
    assert "action" not in properties
    assert "policy_version_id" not in properties
    assert "underwriting_run_id" not in properties
    assert "decision_package_id" not in properties


@pytest.mark.asyncio
async def test_apply_instruction_uses_active_standard_evaluation() -> None:
    tool = FirmIntelligenceTool()
    with patch.object(
        tool._operations,
        "safe_execute",
        AsyncMock(return_value=ToolResult.success({"evaluations": []})),
    ) as execute:
        result = await tool.safe_execute(
            {
                "instruction": "Apply our acquisition Standard.",
                "apply_to_active_deal": True,
                "basis": {"underwriting_run_id": "run"},
            },
            _context(),
        )
    assert result.is_error is False
    assert execute.await_args.args[0] == {
        "action": "evaluate_policy",
        "underwriting_run_id": "run",
    }


@pytest.mark.asyncio
async def test_search_instruction_uses_governed_library() -> None:
    tool = FirmIntelligenceTool()
    with patch.object(
        tool._operations,
        "safe_execute",
        AsyncMock(return_value=ToolResult.success({"records": []})),
    ) as execute:
        result = await tool.safe_execute(
            {
                "instruction": "Have we encountered this lease issue before?",
                "family": "precedent",
            },
            _context(),
        )
    assert result.is_error is False
    assert execute.await_args.args[0] == {
        "action": "search",
        "query": "Have we encountered this lease issue before?",
        "family": "precedent",
        "limit": 25,
    }
