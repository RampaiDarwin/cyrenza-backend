"""Workspace read-model and membership contract tests."""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers


async def _session_factory(test_client):
    return test_client._transport.app.state.session_factory_test


@pytest.mark.asyncio
async def test_workspace_contract_is_complete_and_owner_is_listed(test_client):
    response = await test_client.get("/v1/workspaces", headers=auth_headers())
    assert response.status_code == 200, response.text
    assert len(response.json()) == 1

    workspace = response.json()[0]
    assert workspace == {
        "workspace_id": "test-ws-001",
        "name": "Test Workspace",
        "slug": "test-workspace",
        "description": None,
        "shared": False,
        "is_personal": True,
        "owner_id": "test-user-123",
        "owner_email": "test@cyrenza.com",
        "member_count": 1,
        "document_count": 0,
        "artifact_count": 0,
        "is_archived": False,
        "user_role": "owner",
        "settings": {},
        "created_at": workspace["created_at"],
        "updated_at": workspace["updated_at"],
    }

    members = await test_client.get(
        "/v1/workspaces/test-ws-001/members",
        headers=auth_headers(),
    )
    assert members.status_code == 200, members.text
    assert members.json()[0] == {
        "user_id": "test-user-123",
        "email": "test@cyrenza.com",
        "name": "testuser",
        "role": "owner",
        "status": "active",
        "is_active": True,
        "joined_at": members.json()[0]["joined_at"],
    }


@pytest.mark.asyncio
async def test_non_admin_lists_only_permitted_workspaces(test_client):
    from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow

    factory = await _session_factory(test_client)
    async with factory() as session:
        session.add_all(
            [
                UserRow(
                    id="workspace-user",
                    tenant_id="test-tenant-456",
                    email="workspace-user@cyrenza.com",
                    username="workspace-user",
                    role="user",
                    status="active",
                ),
                WorkspaceRow(
                    id="permitted-ws",
                    tenant_id="test-tenant-456",
                    name="Permitted",
                    slug="permitted",
                    owner_id="test-user-123",
                ),
                WorkspaceRow(
                    id="hidden-ws",
                    tenant_id="test-tenant-456",
                    name="Hidden",
                    slug="hidden",
                    owner_id="test-user-123",
                ),
            ]
        )
        await session.flush()
        session.add(
            WorkspaceMemberRow(
                tenant_id="test-tenant-456",
                workspace_id="permitted-ws",
                user_id="workspace-user",
                role="viewer",
            )
        )
        await session.commit()

    response = await test_client.get(
        "/v1/workspaces",
        headers=auth_headers(user_id="workspace-user", role="user"),
    )
    assert response.status_code == 200, response.text
    assert [workspace["workspace_id"] for workspace in response.json()] == [
        "permitted-ws",
    ]
    assert response.json()[0]["user_role"] == "viewer"


@pytest.mark.asyncio
async def test_member_creation_returns_the_real_member_contract(test_client):
    from cyrenza.models import UserRow

    factory = await _session_factory(test_client)
    async with factory() as session:
        session.add(
            UserRow(
                id="approver-user",
                tenant_id="test-tenant-456",
                email="Approver@Cyrenza.com",
                username="Approver",
                role="user",
                status="active",
            )
        )
        await session.commit()

    shared = await test_client.post(
        "/v1/workspaces",
        headers=auth_headers(),
        json={"name": "Acquisitions"},
    )
    assert shared.status_code == 201, shared.text
    workspace_id = shared.json()["workspace_id"]

    response = await test_client.post(
        f"/v1/workspaces/{workspace_id}/members",
        headers=auth_headers(),
        json={"email": "approver@cyrenza.com", "role": "editor"},
    )
    assert response.status_code == 201, response.text
    member = response.json()
    assert member == {
        "user_id": "approver-user",
        "email": "Approver@Cyrenza.com",
        "name": "Approver",
        "role": "editor",
        "status": "active",
        "is_active": True,
        "joined_at": member["joined_at"],
    }


@pytest.mark.asyncio
async def test_personal_workspace_is_single_user_even_for_firm_admin(test_client):
    from cyrenza.models import UserRow, WorkspaceRow

    factory = await _session_factory(test_client)
    async with factory() as session:
        session.add_all([
            UserRow(
                id="other-person",
                tenant_id="test-tenant-456",
                email="other@cyrenza.com",
                username="Other",
                role="user",
                status="active",
            ),
            WorkspaceRow(
                id="other-personal",
                tenant_id="test-tenant-456",
                name="Other's Workspace",
                slug="other-personal",
                owner_id="other-person",
                is_personal=True,
            ),
        ])
        await session.commit()

    add = await test_client.post(
        "/v1/workspaces/test-ws-001/members",
        headers=auth_headers(),
        json={"email": "other@cyrenza.com", "role": "editor"},
    )
    assert add.status_code == 409
    assert add.json()["detail"] == "A personal workspace cannot have members"

    other_personal = await test_client.get(
        "/v1/workspaces/other-personal",
        headers=auth_headers(),
    )
    assert other_personal.status_code == 403

    visible = await test_client.get("/v1/workspaces", headers=auth_headers())
    assert visible.status_code == 200
    assert "other-personal" not in {
        row["workspace_id"] for row in visible.json()
    }


@pytest.mark.asyncio
async def test_shared_workspace_membership_does_not_move_personal_work(test_client):
    from cyrenza.models import UserRow, WorkspaceRow

    factory = await _session_factory(test_client)
    async with factory() as session:
        session.add_all([
            UserRow(
                id="collaborator",
                tenant_id="test-tenant-456",
                email="collaborator@cyrenza.com",
                username="Collaborator",
                role="user",
                status="active",
            ),
            WorkspaceRow(
                id="collaborator-personal",
                tenant_id="test-tenant-456",
                name="Collaborator's Workspace",
                slug="collaborator-personal",
                owner_id="collaborator",
                is_personal=True,
            ),
        ])
        await session.commit()

    shared = await test_client.post(
        "/v1/workspaces",
        headers=auth_headers(),
        json={"name": "Capital Markets"},
    )
    workspace_id = shared.json()["workspace_id"]
    added = await test_client.post(
        f"/v1/workspaces/{workspace_id}/members",
        headers=auth_headers(),
        json={"email": "collaborator@cyrenza.com", "role": "viewer"},
    )
    assert added.status_code == 201, added.text

    visible = await test_client.get(
        "/v1/workspaces",
        headers=auth_headers(user_id="collaborator", role="user"),
    )
    assert visible.status_code == 200
    assert {row["workspace_id"] for row in visible.json()} == {
        "collaborator-personal",
        workspace_id,
    }

    changed = await test_client.patch(
        f"/v1/workspaces/{workspace_id}/members/collaborator",
        headers=auth_headers(),
        json={"role": "editor"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["role"] == "editor"

    removed = await test_client.delete(
        f"/v1/workspaces/{workspace_id}/members/collaborator",
        headers=auth_headers(),
    )
    assert removed.status_code == 204, removed.text
    visible_after = await test_client.get(
        "/v1/workspaces",
        headers=auth_headers(user_id="collaborator", role="user"),
    )
    assert [row["workspace_id"] for row in visible_after.json()] == [
        "collaborator-personal",
    ]


@pytest.mark.asyncio
async def test_shared_workspace_ownership_archive_and_restore(test_client):
    from cyrenza.models import UserRow

    factory = await _session_factory(test_client)
    async with factory() as session:
        session.add(UserRow(
            id="workspace-successor",
            tenant_id="test-tenant-456",
            email="successor@cyrenza.com",
            username="Successor",
            role="user",
            status="active",
        ))
        await session.commit()

    shared = await test_client.post(
        "/v1/workspaces",
        headers=auth_headers(),
        json={"name": "Asset Management"},
    )
    workspace_id = shared.json()["workspace_id"]
    transfer = await test_client.post(
        f"/v1/workspaces/{workspace_id}/transfer-ownership",
        headers=auth_headers(),
        json={"user_id": "workspace-successor"},
    )
    assert transfer.status_code == 200, transfer.text
    assert transfer.json()["owner_id"] == "workspace-successor"

    archived = await test_client.post(
        f"/v1/workspaces/{workspace_id}/archive",
        headers=auth_headers(),
    )
    assert archived.status_code == 200, archived.text
    assert workspace_id not in {
        row["workspace_id"]
        for row in (await test_client.get(
            "/v1/workspaces", headers=auth_headers(),
        )).json()
    }
    archived_list = await test_client.get(
        "/v1/workspaces?include_archived=true",
        headers=auth_headers(),
    )
    archived_workspace = next(
        row for row in archived_list.json()
        if row["workspace_id"] == workspace_id
    )
    assert archived_workspace["is_archived"] is True

    restored = await test_client.post(
        f"/v1/workspaces/{workspace_id}/restore",
        headers=auth_headers(),
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "restored"


def test_workspace_openapi_responses_are_typed(test_client):
    schema = test_client._transport.app.openapi()
    paths = schema["paths"]
    assert paths["/v1/workspaces"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["items"]["$ref"].endswith("/WorkspaceResponse")
    assert paths["/v1/workspaces/{workspace_id}/members"]["get"]["responses"][
        "200"
    ]["content"]["application/json"]["schema"]["items"]["$ref"].endswith(
        "/WorkspaceMemberResponse"
    )
