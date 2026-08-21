"""Home Assistant actions enforce the same human workspace authority as APIs."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cyrenza.tools.authorization import ToolAuthorizationRequirement
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class _WriteTool(BaseTool):
    @property
    def name(self):
        return "write_test"

    @property
    def description(self):
        return "Test a governed write."

    @property
    def parameters(self):
        return {"type": "object", "properties": {}, "required": []}

    def authorization_requirement(self, args):
        return ToolAuthorizationRequirement("editor", "edit")

    async def execute(self, args, ctx):
        return ToolResult.success({"written": True})


def _context(*, workspace_role: str | None, tenant_role: str = "user"):
    db = AsyncMock()
    db.get.return_value = SimpleNamespace(
        id="workspace-1",
        tenant_id="tenant-1",
        owner_id="someone-else",
        is_personal=False,
    )
    db.scalar.return_value = (
        SimpleNamespace(role=workspace_role) if workspace_role else None
    )
    return ToolContext(
        tenant_id="tenant-1",
        user_id="user-1",
        workspace_id="workspace-1",
        db=db,
        redis=AsyncMock(),
        tenant_role=tenant_role,
        enforce_authorization=True,
    )


@pytest.mark.asyncio
async def test_viewer_cannot_mutate_through_assistant_tool() -> None:
    result = await _WriteTool().safe_execute({}, _context(workspace_role="viewer"))

    assert result.is_error
    assert result.error_code == ErrorCode.PERMISSION
    assert "need editor" in result.error_message


@pytest.mark.asyncio
async def test_editor_can_run_governed_assistant_write() -> None:
    result = await _WriteTool().safe_execute({}, _context(workspace_role="editor"))

    assert not result.is_error
    assert result.data == {"written": True}


@pytest.mark.asyncio
async def test_tenant_admin_has_effective_owner_authority() -> None:
    ctx = _context(workspace_role=None, tenant_role="admin")
    result = await _WriteTool().safe_execute({}, ctx)

    assert not result.is_error
    assert ctx.workspace_role == "owner"
    ctx.db.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_workspace_membership_fails_closed() -> None:
    result = await _WriteTool().safe_execute({}, _context(workspace_role=None))

    assert result.is_error
    assert result.error_code == ErrorCode.PERMISSION
    assert "Not a member" in result.error_message
