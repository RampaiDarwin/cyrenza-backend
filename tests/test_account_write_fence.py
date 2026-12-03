"""Active request/capability caches cannot authorize writes during account cleanup."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cyrenza.models import UserRow, VaultFileRow
from tests.conftest import auth_headers


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["demote_member", "remove_member", "private_space", "deactivate_user"])
async def test_assistant_rechecks_workspace_and_account_between_tool_calls(test_client, change):
    from sqlalchemy import delete, select

    from cyrenza.models import WorkspaceMemberRow, WorkspaceRow
    from cyrenza.tools.authorization import ToolAuthorizationRequirement, require_tool_authority
    from cyrenza.tools.base import ToolContext

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(UserRow(id="colleague-space-owner", tenant_id="test-tenant-456", email="space@example.test", status="active"))
        await db.flush()
        db.add(WorkspaceRow(id="authority-space", tenant_id="test-tenant-456", name="Shared",
            slug="authority-space", is_personal=False, owner_id="colleague-space-owner"))
        await db.flush()
        db.add(WorkspaceMemberRow(tenant_id="test-tenant-456", workspace_id="authority-space",
            user_id="test-user-123", role="editor"))
        await db.commit()
    async with factory() as caller:
        ctx = ToolContext(tenant_id="test-tenant-456", user_id="test-user-123", workspace_id="authority-space",
            tenant_role="user", db=caller, redis=AsyncMock(), enforce_authorization=True)
        await require_tool_authority(ctx, ToolAuthorizationRequirement("editor", "edit"))
        assert ctx.workspace_role == "editor"
        await caller.commit()  # The previous tool finished; preserve its ORM cache.
        async with factory() as writer:
            if change == "deactivate_user":
                user = await writer.get(UserRow, ctx.user_id)
                user.status = "suspended"
            elif change == "private_space":
                workspace = await writer.get(WorkspaceRow, ctx.workspace_id)
                workspace.is_personal = True
            else:
                member = await writer.scalar(select(WorkspaceMemberRow).where(
                    WorkspaceMemberRow.workspace_id == ctx.workspace_id,
                    WorkspaceMemberRow.user_id == ctx.user_id))
                if change == "remove_member":
                    await writer.execute(delete(WorkspaceMemberRow).where(WorkspaceMemberRow.id == member.id))
                else:
                    member.role = "viewer"
            await writer.commit()
        with pytest.raises(PermissionError):
            await require_tool_authority(ctx, ToolAuthorizationRequirement("editor", "edit"))


@pytest.mark.asyncio
async def test_assistant_firm_admin_cannot_enter_another_personal_workspace(test_client, firm_admin_actor):
    from cyrenza.models import WorkspaceRow
    from cyrenza.tools.authorization import resolve_actor_workspace_role

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(UserRow(id="private-colleague", tenant_id="test-tenant-456", email="private-colleague@example.test", status="active"))
        await db.flush()
        db.add(WorkspaceRow(id="private-colleague-space", tenant_id="test-tenant-456", name="Private",
            slug="private-colleague", owner_id="private-colleague", is_personal=True))
        await db.commit()
        with pytest.raises(PermissionError):
            await resolve_actor_workspace_role(db, tenant_id="test-tenant-456", user_id="test-user-123",
                workspace_id="private-colleague-space", tenant_role="admin")


@pytest.mark.asyncio
@pytest.mark.parametrize("revocation", ["demoted", "suspended", "deletion_pending", "cleanup_started"])
@pytest.mark.parametrize("operation", ["invite", "settings", "onboarding"])
async def test_old_administrator_authorization_cannot_finish_firm_mutation(test_client, firm_admin_actor, revocation, operation):
    from fastapi import HTTPException

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.models import InvitationRow, TenantRow
    from cyrenza.routers import org

    factory = test_client._transport.app.state.session_factory_test
    auth = AuthContext(tenant_id="test-tenant-456", user_id="test-user-123", role="admin")
    async with factory() as caller:
        actor = await caller.get(UserRow, auth.user_id)
        assert actor.role == "admin"
        async with factory() as revoker:
            current = await revoker.get(UserRow, auth.user_id)
            if revocation == "demoted":
                current.role = "user"
            elif revocation == "cleanup_started":
                current.deletion_started_at = datetime.now(UTC)
            else:
                current.status = revocation
            await revoker.commit()
        with pytest.raises(HTTPException) as error:
            if operation == "invite":
                await org.invite_user(org.FirmInvitationCreate(email="late@example.test", role="member"), auth, caller)
            elif operation == "settings":
                await org.update_org_settings(org.FirmSettingsUpdate(name="Must not save"), auth, caller)
            else:
                await org.update_org_onboarding(org.FirmOnboardingUpdate(dismissed=True), auth, caller)
        assert error.value.status_code == 403
        await caller.rollback()
    from sqlalchemy import func, select

    async with factory() as observer:
        assert await observer.scalar(select(func.count()).select_from(InvitationRow)) == 0
        assert (await observer.get(TenantRow, auth.tenant_id)).name != "Must not save"


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["profile", "preferences", "reset"])
@pytest.mark.parametrize("blocked_by", ["suspended", "deletion_pending", "cleanup_started"])
async def test_settings_request_authorized_before_cleanup_cannot_write_after_it(test_client, action, blocked_by):
    from fastapi import HTTPException

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.routers import users

    factory = test_client._transport.app.state.session_factory_test
    auth = AuthContext(tenant_id="test-tenant-456", user_id="test-user-123", role="user")
    async with factory() as caller:
        cached = await caller.get(UserRow, auth.user_id)
        assert cached.status == "active"
        async with factory() as cleanup:
            current = await cleanup.get(UserRow, auth.user_id)
            if blocked_by == "cleanup_started":
                current.deletion_started_at = datetime.now(UTC)
            else:
                current.status = blocked_by
            await cleanup.commit()
        with pytest.raises(HTTPException) as denied:
            if action == "profile":
                await users.update_current_user(users.UserProfileUpdate(username="must-not-save"), auth, caller)
            elif action == "preferences":
                await users.update_professional_preferences(users.ProfessionalPreferences(response_detail="detailed"), auth, caller)
            else:
                await users.reset_professional_preferences(auth, caller)
        assert denied.value.status_code == 403
        await caller.rollback()
    async with factory() as observer:
        assert (await observer.get(UserRow, auth.user_id)).username != "must-not-save"


@pytest.mark.asyncio
async def test_legacy_self_deactivation_cannot_bypass_retention_deletion(test_client):
    result = await test_client.post("/v1/users/me/delete-account", headers=auth_headers(),
        json={"password": "TestPass123!"})
    assert result.status_code == 404
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        user = await db.get(UserRow, "test-user-123")
        assert user.status == "active" and user.deletion_started_at is None


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["deletion_pending", "suspended", "deactivated"])
async def test_workspace_mutation_requires_an_active_account(test_client, status):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        user = await db.get(UserRow,"test-user-123")
        user.status = status
        await db.commit()
    response = await test_client.post("/v1/vault/folders", headers=auth_headers(),
        json={"workspace_id":"test-ws-001","name":"Must not be created"})
    assert response.status_code == 403, response.text


@pytest.mark.asyncio
async def test_cached_tool_owner_does_not_bypass_account_cleanup(test_client):
    from cyrenza.tools.authorization import ToolAuthorizationRequirement, require_tool_authority
    from cyrenza.tools.base import ToolContext

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        user = await db.get(UserRow,"test-user-123")
        user.deletion_started_at = datetime.now(UTC)
        await db.commit()
        ctx = ToolContext(tenant_id="test-tenant-456",workspace_id="test-ws-001",user_id=user.id,
            db=db,redis=AsyncMock(),workspace_role="owner",enforce_authorization=True)
        with pytest.raises(PermissionError):
            await require_tool_authority(ctx,ToolAuthorizationRequirement("editor","edit"))


@pytest.mark.asyncio
async def test_direct_upload_reservation_checks_current_account_before_blob_write(test_client, monkeypatch):
    from cyrenza.vault.storage import store_staged_file

    factory = test_client._transport.app.state.session_factory_test
    write = AsyncMock()
    monkeypatch.setattr("cyrenza.vault.storage._store_local_file",write)
    async with factory() as db:
        user = await db.get(UserRow,"test-user-123")
        user.deletion_started_at = datetime.now(UTC)
        await db.commit()
        staged = SimpleNamespace(filename="late.txt",size_bytes=8,content_head=b"late data",content_hash="controlled",path="unused")
        with pytest.raises(PermissionError):
            await store_staged_file(staged,"test-tenant-456","test-ws-001",user.id,None,db)
    write.assert_not_awaited()


@pytest.mark.asyncio
async def test_background_import_cannot_add_files_or_folders_after_cleanup_starts(test_client, monkeypatch):
    from sqlalchemy import func, select

    from cyrenza.models import VaultFolderRow
    from cyrenza.vault.ingestion_task import store_and_ingest

    factory = test_client._transport.app.state.session_factory_test
    write = AsyncMock()
    monkeypatch.setattr("cyrenza.vault.storage.upload_bytes",write)
    async with factory() as db:
        user = await db.get(UserRow,"test-user-123")
        user.deletion_started_at = datetime.now(UTC)
        await db.commit()
        with pytest.raises(PermissionError):
            await store_and_ingest(filename="late.txt",content_bytes=b"late",doc_type="txt",
                tenant_id="test-tenant-456",workspace_id="test-ws-001",user_id=user.id,
                folder="Provider/Firm files",session=db)
        assert await db.scalar(select(func.count()).select_from(VaultFolderRow)) == 0
    write.assert_not_awaited()


@pytest.mark.asyncio
async def test_cleanup_cannot_be_bypassed_by_creating_a_new_workspace(test_client):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        user = await db.get(UserRow,"test-user-123")
        user.deletion_started_at = datetime.now(UTC)
        await db.commit()
    response = await test_client.post("/v1/workspaces",headers=auth_headers(),json={"name":"Bypass"})
    assert response.status_code == 405


@pytest.mark.asyncio
@pytest.mark.parametrize("status",["pending","quarantined"])
async def test_cleanup_defers_for_a_reserved_or_processing_upload(test_client, monkeypatch, status):
    from cyrenza.security.data_purge import PurgeDeferredError, execute_data_purge
    from tests.test_account_purge_retention import seed

    factory = test_client._transport.app.state.session_factory_test
    await seed(factory)
    async with factory() as db:
        file = await db.get(VaultFileRow,"preserve-file")
        file.status = status
        await db.commit()
    deletion = AsyncMock()
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob",deletion)
    async with factory() as db:
        with pytest.raises(PurgeDeferredError,match="upload"):
            await execute_data_purge("departing","purge-firm",db)
    deletion.assert_not_awaited()


@pytest.mark.asyncio
async def test_assistant_final_persistence_rechecks_account_after_long_execution(test_client):
    from sqlalchemy import func, select

    from cyrenza.models import MessageRow
    from cyrenza.pipeline.stream import _persist

    factory=test_client._transport.app.state.session_factory_test
    async with factory() as db:
        user=await db.get(UserRow,"test-user-123")
        user.status="deletion_pending"
        await db.commit()
        before=await db.scalar(select(func.count()).select_from(MessageRow))
        with pytest.raises(PermissionError):
            await _persist(db=db,auth=SimpleNamespace(user_id=user.id,tenant_id=user.tenant_id),
                request=None,agent=None,conv=None,message_id="blocked-final-message",
                user_message="Controlled",assistant_text="Must not be written",tool_calls=[],input_tokens=1,output_tokens=1)
        assert await db.scalar(select(func.count()).select_from(MessageRow))==before
