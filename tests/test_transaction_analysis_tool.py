"""The Assistant sees one professional analysis capability, not run CRUD."""

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.base import ToolContext, ToolResult
from cyrenza.tools.transaction_analysis import TransactionAnalysisTool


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


def test_model_contract_has_no_run_crud() -> None:
    properties = TransactionAnalysisTool().parameters["properties"]
    assert "action" not in properties
    assert set(properties) == {
        "instruction",
        "kind",
        "inputs",
        "result_id",
        "valuation_date",
        "currency",
    }


@pytest.mark.asyncio
async def test_economics_instruction_delegates_to_deterministic_engine() -> None:
    tool = TransactionAnalysisTool()
    with patch.object(
        tool._economics,
        "safe_execute",
        AsyncMock(return_value=ToolResult.success({"status": "completed"})),
    ) as execute:
        result = await tool.safe_execute(
            {
                "instruction": "Establish the downside debt yield.",
                "kind": "economics",
                "inputs": {"occupancy": 0.85},
            },
            _context(),
        )
    assert result.is_error is False
    assert execute.await_args.args[0] == {
        "action": "run",
        "inputs": {"occupancy": 0.85},
    }


@pytest.mark.asyncio
async def test_missing_inputs_returns_requirements_instead_of_defaults() -> None:
    tool = TransactionAnalysisTool()
    with patch.object(
        tool._valuation,
        "safe_execute",
        AsyncMock(return_value=ToolResult.success({"required": ["noi_field_id"]})),
    ) as execute:
        result = await tool.safe_execute(
            {
                "instruction": "Value this Deal.",
                "kind": "valuation",
            },
            _context(),
        )
    assert result.is_error is False
    assert execute.await_args.args[0] == {"action": "input_schema"}
