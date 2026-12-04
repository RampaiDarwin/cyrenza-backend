"""Tests for organization management endpoints."""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers, make_test_token

pytestmark = pytest.mark.usefixtures("firm_admin_actor")


@pytest.mark.asyncio
async def test_member_list_preserves_pending_account_deletion(test_client):
    from datetime import UTC, datetime

    from cyrenza.models import UserRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(UserRow(id="departing-member", tenant_id="test-tenant-456", email="departing@example.test",
            role="user", status="deletion_pending", deletion_requested_at=datetime.now(UTC)))
        await db.commit()
    response = await test_client.get("/v1/org/users", headers=auth_headers(role="admin"))
    assert response.status_code == 200, response.text
    member = next(user for user in response.json() if user["user_id"] == "departing-member")
    assert member["status"] == "deletion_pending" and member["role"] == "member"


@pytest.mark.asyncio
@pytest.mark.parametrize("status,started", [("deletion_pending", False), ("deletion_pending", True), ("active", True)])
@pytest.mark.parametrize("operation,payload", [
    ("status", {"status": "active"}),
    ("status", {"status": "suspended"}),
    ("role", {"role": "admin"}),
    ("remove", None),
    ("ownership", {"target_user_id": "departing-member"}),
])
async def test_firm_admin_cannot_override_target_account_cleanup(test_client, status, started, operation, payload):
    from datetime import UTC, datetime

    from cyrenza.models import UserRow

    factory = test_client._transport.app.state.session_factory_test
    requested = datetime(2026, 1, 1, tzinfo=UTC)
    async with factory() as db:
        owner = await db.get(UserRow, "test-user-123")
        owner.role = "owner"
        db.add(UserRow(id="departing-member", tenant_id="test-tenant-456", email="departing@example.test",
            role="user", status=status, deletion_requested_at=requested,
            deletion_started_at=datetime.now(UTC) if started else None, profile={"marker": "retained"}))
        await db.commit()
    headers = auth_headers(role="owner")
    if operation == "remove":
        response = await test_client.delete("/v1/org/users/departing-member", headers=headers)
    elif operation == "ownership":
        response = await test_client.post("/v1/org/ownership-transfer", headers=headers, json=payload)
    else:
        response = await test_client.patch(f"/v1/org/users/departing-member/{operation}", headers=headers, json=payload)
    assert response.status_code == 409, response.text
    async with factory() as db:
        member = await db.get(UserRow, "departing-member")
        assert member.status == status and member.role == "user"
        assert member.profile == {"marker": "retained"}
        assert member.deletion_requested_at.replace(tzinfo=UTC) == requested
        assert (member.deletion_started_at is not None) == started
        assert (await db.get(UserRow, "test-user-123")).role == "owner"


class TestInvitations:

    @pytest.mark.asyncio
    async def test_invite_user(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations",
            headers=auth_headers(role="admin"),
            json={"email": "newuser@example.com", "role": "member"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["email"] == "newuser@example.com"
        assert "token" not in data
        assert "invitation_id" in data
        assert "workspace_assignments" not in data

    @pytest.mark.asyncio
    @pytest.mark.parametrize("path,payload", [
        ("/v1/org/invitations", {"email":"colleague@example.test"}),
        ("/v1/org/invitations/bulk", {"emails":["colleague@example.test"]}),
    ])
    async def test_firm_invitation_rejects_retired_shared_space_grants(self, test_client, path, payload):
        response = await test_client.post(path, headers=auth_headers(role="admin"), json={
            **payload, "role":"member", "workspace_assignments":[{"workspace_id":"old-shared", "role":"editor"}],
        })
        assert response.status_code == 422
        listed = await test_client.get("/v1/org/invitations", headers=auth_headers(role="admin"))
        assert "colleague@example.test" not in listed.text

    @pytest.mark.asyncio
    async def test_invite_rejects_personal_workspace_assignment(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations",
            headers=auth_headers(role="admin"),
            json={
                "email": "personal-workspace-invite@example.com",
                "role": "member",
                "workspace_assignments": [{
                    "workspace_id": "test-ws-001",
                    "role": "viewer",
                }],
            },
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_invite_requires_email(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations",
            headers=auth_headers(role="admin"),
            json={"role": "member"},
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_invite_invalid_role(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations",
            headers=auth_headers(role="admin"),
            json={"email": "test@example.com", "role": "superuser"},
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_invite_requires_admin(self, test_client):
        """Non-admin users cannot invite."""
        token = make_test_token(role="user")  # Regular user, not admin
        resp = await test_client.post(
            "/v1/org/invitations",
            headers={"Authorization": f"Bearer {token}"},
            json={"email": "test@example.com", "role": "member"},
        )
        assert resp.status_code == 403

    @pytest.mark.asyncio
    async def test_list_invitations(self, test_client):
        # Create one first
        await test_client.post(
            "/v1/org/invitations",
            headers=auth_headers(role="admin"),
            json={"email": "list@example.com", "role": "member"},
        )
        resp = await test_client.get(
            "/v1/org/invitations",
            headers=auth_headers(role="admin"),
        )
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) >= 1


class TestBulkInvite:

    @pytest.mark.asyncio
    async def test_bulk_invite(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations/bulk",
            headers=auth_headers(role="admin"),
            json={"emails": ["a@example.com", "b@example.com"], "role": "member"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["total_invited"] == 2

    @pytest.mark.asyncio
    async def test_bulk_invite_empty(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations/bulk",
            headers=auth_headers(role="admin"),
            json={"emails": [], "role": "member"},
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_bulk_invite_deduplicates(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations/bulk",
            headers=auth_headers(role="admin"),
            json={"emails": ["dup@example.com", "dup@example.com"], "role": "member"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["total_invited"] == 1  # Deduped
