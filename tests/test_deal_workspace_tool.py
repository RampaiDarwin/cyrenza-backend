"""Direct Home assistant actions against the active CRE deal."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.deal_workspace import DealStateTool


def _context(*, deal_id: str | None = "deal-1") -> SimpleNamespace:
    return SimpleNamespace(
        tenant_id="tenant-1",
        workspace_id="workspace-1",
        user_id="user-1",
        deal_id=deal_id,
        db=AsyncMock(),
    )


def test_schema_exposes_workspace_deal_resolution_without_guessing_ids() -> None:
    tool = DealStateTool()
    actions = tool.parameters["properties"]["action"]["enum"]

    assert actions == ["status", "list", "resolve", "compare"]
    assert tool.parameters["properties"]["deal_ids"]["maxItems"] == 8
    assert "never invent" in tool.description.lower()


@pytest.mark.asyncio
async def test_requires_an_active_deal() -> None:
    result = await DealStateTool().execute(
        {"action": "status"}, _context(deal_id=None),
    )

    assert result.is_error
    assert "No active deal" in result.error_message


@pytest.mark.asyncio
async def test_status_returns_authoritative_deal_context() -> None:
    context = _context()
    deal = SimpleNamespace(
        id="deal-1",
        tenant_id=context.tenant_id,
        workspace_id=context.workspace_id,
        name="20 Main Street",
    )
    context.db.get.return_value = deal
    compiled = "ACTIVE CRE DEAL CONTEXT\n{\"deal\":{\"id\":\"deal-1\"},\"readiness\":{}}"

    with patch(
        "cyrenza.cre.context.build_deal_context",
        new=AsyncMock(return_value=compiled),
    ):
        result = await DealStateTool().execute({"action": "status"}, context)

    assert not result.is_error
    assert result.data["deal"]["id"] == "deal-1"
