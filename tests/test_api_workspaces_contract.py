"""Shared Spaces are retired; private account context remains isolated."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow
from tests.conftest import auth_headers
from tests.test_rls_production import real_db  # noqa: F401


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["user", "admin", "owner"])
async def test_private_context_never_lists_or_opens_shared_or_other_private_storage(test_client, role):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(UserRow(id="private-owner", tenant_id="test-tenant-456", email="private@example.test", status="active"))
        await db.flush()
        db.add_all([
            WorkspaceRow(id="other-private", tenant_id="test-tenant-456", name="Private", slug="other-private", owner_id="private-owner", is_personal=True),
            WorkspaceRow(id="old-shared", tenant_id="test-tenant-456", name="Historical", slug="old-shared", owner_id="test-user-123", is_personal=False),
        ])
        await db.flush()
        db.add(WorkspaceMemberRow(tenant_id="test-tenant-456", workspace_id="other-private", user_id="test-user-123", role="editor"))
        await db.commit()
    response = await test_client.get("/v1/workspaces", headers=auth_headers(role=role))
    assert response.status_code == 200, response.text
    assert [row["workspace_id"] for row in response.json()] == ["test-ws-001"]
    assert response.json()[0]["is_personal"]
    assert not {"shared", "member_count", "owner_email"} & response.json()[0].keys()
    for identifier in ("other-private", "old-shared"):
        denied = await test_client.get(f"/v1/workspaces/{identifier}", headers=auth_headers(role=role))
        assert denied.status_code == 404
    own = await test_client.get("/v1/workspaces/test-ws-001", headers=auth_headers(role=role))
    assert own.status_code == 200
    async with factory() as db:
        assert await db.get(WorkspaceRow, "old-shared") is not None  # no silent data deletion
        assert len((await db.scalars(select(WorkspaceMemberRow).where(WorkspaceMemberRow.workspace_id == "other-private"))).all()) == 1

@pytest.mark.asyncio
@pytest.mark.parametrize("method,path", [
    ("POST","/v1/workspaces"), ("PATCH","/v1/workspaces/test-ws-001"),
    ("POST","/v1/workspaces/test-ws-001/archive"), ("POST","/v1/workspaces/test-ws-001/restore"),
    ("GET","/v1/workspaces/test-ws-001/settings"), ("PUT","/v1/workspaces/test-ws-001/settings"),
    ("GET","/v1/workspaces/test-ws-001/members"), ("POST","/v1/workspaces/test-ws-001/members"),
    ("PATCH","/v1/workspaces/test-ws-001/members/other"), ("DELETE","/v1/workspaces/test-ws-001/members/other"),
    ("POST","/v1/workspaces/test-ws-001/transfer-ownership"),
])
async def test_shared_space_management_is_physically_unmounted(test_client, method, path):
    response = await test_client.request(method, path, headers=auth_headers(), json={})
    assert response.status_code in {404, 405}, response.text

def test_private_context_contract_has_no_shared_space_mutations(test_client):
    app = test_client._transport.app
    paths = app.openapi()["paths"]
    assert set(paths["/v1/workspaces"]) == {"get"}
    assert set(paths["/v1/workspaces/{workspace_id}"]) == {"get"}
    assert paths["/v1/workspaces"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["items"]["$ref"].endswith("/WorkspaceResponse")
    schemas = app.openapi()["components"]["schemas"]
    assert not {"WorkspaceCreate","WorkspaceMemberCreate","WorkspaceOwnershipTransfer","WorkspaceLifecycleResponse"} & schemas.keys()
    assert not any(getattr(route, "endpoint", None).__name__ == "create_workspace" for route in app.routes if getattr(route, "endpoint", None))


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_postgres_private_context_remains_owner_only_after_shared_space_retirement(real_db):  # noqa: F811
    import os
    import uuid

    from fastapi import HTTPException
    from sqlalchemy import delete
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.db import TenantWorkerSession, clear_current_tenant, set_current_tenant
    from cyrenza.models import InvitationRow, TenantRow
    from cyrenza.routers.workspaces import get_workspace, list_workspaces

    # Explicitly provision the migrated schema and restricted test roles. Do
    # not depend on a previous test's grants, which a schema reset removes.
    admin_url = os.environ.get("CYRENZA_TEST_DB_URL", "")
    worker_url = os.environ.get("CYRENZA_WORKER_TEST_DB_URL", "")
    if not admin_url or not worker_url:
        pytest.skip("Explicit isolated administrator and worker URLs are required")
    if "test" not in (make_url(admin_url).database or "") or make_url(worker_url).database != make_url(admin_url).database:
        pytest.fail("Only the same explicitly isolated test database is permitted")
    admin = create_async_engine(admin_url)
    worker = create_async_engine(worker_url)
    admin_factory = async_sessionmaker(admin, expire_on_commit=False)
    factory = async_sessionmaker(worker, class_=TenantWorkerSession, expire_on_commit=False)
    tenant = f"space-removal-{uuid.uuid4().hex[:10]}"
    owner, colleague = f"owner-{tenant}", f"other-{tenant}"
    try:
        async with admin_factory() as db:
            # The frozen baseline's column may retain historical data. No
            # runtime invitation model or access decision may use it.
            assert "workspace_assignments" not in InvitationRow.__table__.columns
            db.add(TenantRow(id=tenant, name="Controlled firm", slug=tenant))
            await db.flush()
            db.add_all([UserRow(id=uid, tenant_id=tenant, email=f"{uid}@example.test", role="user", status="active") for uid in (owner, colleague)])
            await db.flush()
            db.add_all([
                WorkspaceRow(id=f"p-{owner}", tenant_id=tenant, owner_id=owner, name="Private", slug="private", is_personal=True),
                WorkspaceRow(id=f"p-{colleague}", tenant_id=tenant, owner_id=colleague, name="Colleague", slug="colleague", is_personal=True),
                WorkspaceRow(id=f"s-{tenant}", tenant_id=tenant, owner_id=owner, name="Historical", slug="historical", is_personal=False),
            ])
            await db.flush()
            db.add(WorkspaceMemberRow(tenant_id=tenant, workspace_id=f"p-{owner}", user_id=colleague, role="admin"))
            await db.commit()
        set_current_tenant(tenant)
        async with factory() as db:
            for role in ("user", "admin", "owner"):
                auth = AuthContext(tenant_id=tenant, user_id=colleague, role=role)
                visible = await list_workspaces(auth=auth, session=db, limit=100, after=None)
                assert [row["workspace_id"] for row in visible] == [f"p-{colleague}"]
                for forbidden in (f"p-{owner}", f"s-{tenant}"):
                    with pytest.raises(HTTPException) as exc:
                        await get_workspace(workspace_id=forbidden, auth=auth, session=db)
                    assert exc.value.status_code == 404
            assert (await get_workspace(workspace_id=f"p-{colleague}", auth=auth, session=db))["is_personal"]
    finally:
        clear_current_tenant()
        async with admin_factory() as db:
            for model in (WorkspaceMemberRow, WorkspaceRow, UserRow):
                await db.execute(delete(model).where(model.tenant_id == tenant))
            await db.execute(delete(TenantRow).where(TenantRow.id == tenant))
            await db.commit()
        await worker.dispose()
        await admin.dispose()
