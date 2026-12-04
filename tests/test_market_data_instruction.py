"""Current research is one evidence instruction, not search/fetch CRUD."""

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.base import ToolContext, ToolResult
from cyrenza.tools.market_data import MarketDataTool


def _context() -> ToolContext:
    return ToolContext(
        tenant_id="tenant",
        workspace_id="workspace",
        user_id="user",
        db=AsyncMock(),
        redis=AsyncMock(),
        enforce_authorization=False,
    )


def test_model_contract_contains_no_provider_actions() -> None:
    properties = MarketDataTool().parameters["properties"]
    assert "action" not in properties
    assert "max_chars" not in properties
    assert set(properties) == {
        "instruction",
        "query",
        "url",
        "limit",
        "source_type",
        "licensed",
    }


@pytest.mark.asyncio
async def test_public_research_uses_the_instruction_as_query() -> None:
    tool = MarketDataTool()
    with patch(
        "cyrenza.tools.market_data.WebSearchTool.safe_execute",
        AsyncMock(return_value=ToolResult.success({"results": []})),
    ) as execute:
        result = await tool.safe_execute(
            {"instruction": "Research the current 10-year Treasury yield."},
            _context(),
        )
    assert result.is_error is False
    assert execute.await_args.args[0]["query"] == (
        "Research the current 10-year Treasury yield."
    )
