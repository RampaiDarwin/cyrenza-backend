"""Home Assistant actions enforce the same human workspace authority as APIs."""

from unittest.mock import AsyncMock

import pytest

from cyrenza.models import UserRow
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


async def _context(test_client, *, workspace_role: str | None, tenant_role: str = "user"):
    from cyrenza.models import WorkspaceMemberRow, WorkspaceRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        user = await db.get(UserRow, "test-user-123")
        user.role = tenant_role
        db.add(UserRow(id="other-owner", tenant_id=user.tenant_id, email="owner@example.test", status="active"))
        await db.flush()
        db.add(WorkspaceRow(id="authority-workspace", tenant_id=user.tenant_id, name="Authority",
            slug="authority", owner_id="other-owner", is_personal=False))
        await db.flush()
        if workspace_role:
            db.add(WorkspaceMemberRow(tenant_id=user.tenant_id, workspace_id="authority-workspace",
                user_id=user.id, role=workspace_role))
        await db.commit()
    return factory, dict(tenant_id="test-tenant-456", user_id="test-user-123", workspace_id="authority-workspace",
        redis=AsyncMock(), tenant_role=tenant_role, enforce_authorization=True)


@pytest.mark.asyncio
async def test_viewer_cannot_mutate_through_assistant_tool(test_client) -> None:
    factory, values = await _context(test_client, workspace_role="viewer")
    async with factory() as db:
        result = await _WriteTool().safe_execute({}, ToolContext(db=db, **values))

    assert result.is_error
    assert result.error_code == ErrorCode.PERMISSION
    assert "need editor" in result.error_message


@pytest.mark.asyncio
async def test_editor_can_run_governed_assistant_write(test_client) -> None:
    factory, values = await _context(test_client, workspace_role="editor")
    async with factory() as db:
        result = await _WriteTool().safe_execute({}, ToolContext(db=db, **values))

    assert not result.is_error
    assert result.data == {"written": True}


@pytest.mark.asyncio
async def test_tenant_admin_has_effective_owner_authority(test_client) -> None:
    factory, values = await _context(test_client, workspace_role=None, tenant_role="admin")
    async with factory() as db:
        ctx = ToolContext(db=db, **values)
        result = await _WriteTool().safe_execute({}, ctx)

    assert not result.is_error
    assert ctx.workspace_role == "owner"


@pytest.mark.asyncio
async def test_missing_workspace_membership_fails_closed(test_client) -> None:
    factory, values = await _context(test_client, workspace_role=None)
    async with factory() as db:
        result = await _WriteTool().safe_execute({}, ToolContext(db=db, **values))

    assert result.is_error
    assert result.error_code == ErrorCode.PERMISSION
    assert "access denied" in result.error_message
