"""Tests for organization management endpoints."""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers, make_test_token


class TestInvitations:

    @pytest.mark.asyncio
    async def test_invite_user(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations",
            headers=auth_headers(),
            json={"email": "newuser@example.com", "role": "member"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["email"] == "newuser@example.com"
        assert "token" not in data
        assert "invitation_id" in data

    @pytest.mark.asyncio
    async def test_invite_requires_email(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations",
            headers=auth_headers(),
            json={"role": "member"},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_invite_invalid_role(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations",
            headers=auth_headers(),
            json={"email": "test@example.com", "role": "superuser"},
        )
        assert resp.status_code == 400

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
            headers=auth_headers(),
            json={"email": "list@example.com", "role": "member"},
        )
        resp = await test_client.get(
            "/v1/org/invitations",
            headers=auth_headers(),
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
            headers=auth_headers(),
            json={"emails": ["a@example.com", "b@example.com"], "role": "member"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["total_invited"] == 2

    @pytest.mark.asyncio
    async def test_bulk_invite_empty(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations/bulk",
            headers=auth_headers(),
            json={"emails": [], "role": "member"},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_bulk_invite_deduplicates(self, test_client):
        resp = await test_client.post(
            "/v1/org/invitations/bulk",
            headers=auth_headers(),
            json={"emails": ["dup@example.com", "dup@example.com"], "role": "member"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["total_invited"] == 1  # Deduped
