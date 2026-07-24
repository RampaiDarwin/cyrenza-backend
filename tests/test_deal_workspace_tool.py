"""Direct Home assistant actions against the active CRE deal."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.deal_workspace import DealWorkspaceTool


def _context(*, deal_id: str | None = "deal-1") -> SimpleNamespace:
    return SimpleNamespace(
        tenant_id="tenant-1",
        workspace_id="workspace-1",
        user_id="user-1",
        deal_id=deal_id,
        db=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_requires_an_active_deal() -> None:
    result = await DealWorkspaceTool().execute(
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
        result = await DealWorkspaceTool().execute({"action": "status"}, context)

    assert not result.is_error
    assert result.data["deal"]["id"] == "deal-1"


@pytest.mark.asyncio
async def test_sync_diligence_commits_register_changes() -> None:
    context = _context()
    deal = SimpleNamespace(
        id="deal-1",
        tenant_id=context.tenant_id,
        workspace_id=context.workspace_id,
        name="20 Main Street",
    )
    context.db.get.return_value = deal

    with patch(
        "cyrenza.cre.diligence.sync_material_variance_issues",
        new=AsyncMock(return_value=3),
    ) as sync:
        result = await DealWorkspaceTool().execute(
            {"action": "sync_diligence"}, context,
        )

    assert not result.is_error
    assert result.data == {"deal_id": "deal-1", "changed": 3}
    sync.assert_awaited_once()
    context.db.commit.assert_awaited_once()
