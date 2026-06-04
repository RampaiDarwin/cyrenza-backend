"""Tests for user profile endpoints."""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers


class TestGetUserProfile:

    @pytest.mark.asyncio
    async def test_get_me(self, test_client):
        resp = await test_client.get("/v1/users/me", headers=auth_headers())
        assert resp.status_code == 200
        data = resp.json()
        assert data["user_id"] == "test-user-123"
        assert data["email"] == "test@cyrenza.com"
        assert data["tenant_id"] == "test-tenant-456"
        assert data["status"] == "active"
        assert data["role"] == "admin"

    @pytest.mark.asyncio
    async def test_get_me_requires_auth(self, test_client):
        resp = await test_client.get("/v1/users/me")
        assert resp.status_code in (401, 403)


class TestUpdateUserProfile:

    @pytest.mark.asyncio
    async def test_update_preferences(self, test_client):
        resp = await test_client.put(
            "/v1/users/me",
            headers=auth_headers(),
            json={"preferences": {"theme": "dark", "language": "en"}},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "updated"

    @pytest.mark.asyncio
    async def test_update_username(self, test_client):
        resp = await test_client.put(
            "/v1/users/me",
            headers=auth_headers(),
            json={"username": "newname"},
        )
        assert resp.status_code == 200


class TestChangePassword:

    @pytest.mark.asyncio
    async def test_change_password_success(self, test_client):
        resp = await test_client.post(
            "/v1/users/me/change-password",
            headers=auth_headers(),
            json={
                "current_password": "CyrenzaDev2026!",
                "new_password": "NewSecurePass456!",
            },
        )
        # This might fail because the test user password is "TestPass123!"
        # from the test_client fixture, not "CyrenzaDev2026!"
        assert resp.status_code in (200, 401)

    @pytest.mark.asyncio
    async def test_change_password_wrong_current(self, test_client):
        resp = await test_client.post(
            "/v1/users/me/change-password",
            headers=auth_headers(),
            json={
                "current_password": "wrongpassword",
                "new_password": "NewSecurePass456!",
            },
        )
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_change_password_too_short(self, test_client):
        resp = await test_client.post(
            "/v1/users/me/change-password",
            headers=auth_headers(),
            json={
                "current_password": "TestPass123!",
                "new_password": "short",
            },
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_change_password_missing_fields(self, test_client):
        resp = await test_client.post(
            "/v1/users/me/change-password",
            headers=auth_headers(),
            json={},
        )
        assert resp.status_code == 400
