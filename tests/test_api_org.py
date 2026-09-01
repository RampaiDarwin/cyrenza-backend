"""Tests for organization management endpoints."""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers, make_test_token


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
        assert data["workspace_assignments"] == []

    @pytest.mark.asyncio
    async def test_invite_user_with_explicit_shared_workspace(self, test_client):
        from cyrenza.models import WorkspaceRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(WorkspaceRow(
                id="org-invite-shared-workspace",
                tenant_id="test-tenant-456",
                name="Acquisitions",
                slug="org-invite-acquisitions",
                owner_id="test-user-123",
                is_personal=False,
            ))
            await session.commit()

        resp = await test_client.post(
            "/v1/org/invitations",
            headers=auth_headers(role="admin"),
            json={
                "email": "workspace-invite@example.com",
                "role": "member",
                "workspace_assignments": [{
                    "workspace_id": "org-invite-shared-workspace",
                    "role": "viewer",
                }],
            },
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["workspace_assignments"] == [{
            "workspace_id": "org-invite-shared-workspace",
            "role": "viewer",
        }]

        listed = await test_client.get(
            "/v1/org/invitations",
            headers=auth_headers(role="admin"),
        )
        record = next(
            item for item in listed.json()
            if item["email"] == "workspace-invite@example.com"
        )
        assert record["workspace_assignments"] == [{
            "workspace_id": "org-invite-shared-workspace",
            "role": "viewer",
        }]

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
        assert resp.status_code == 409
        assert "personal" in resp.text.lower()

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
