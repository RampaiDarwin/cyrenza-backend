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

    response = await test_client.post(
        "/v1/workspaces/test-ws-001/members",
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
