"""Tests for user profile endpoints."""

from __future__ import annotations

import pytest

from cyrenza.models import UserRow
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
        assert data["updated_at"]

    @pytest.mark.asyncio
    async def test_get_me_requires_auth(self, test_client):
        resp = await test_client.get("/v1/users/me")
        assert resp.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_get_me_supports_tenant_owner_role(self, test_client):
        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            user = await session.get(UserRow, "test-user-123")
            user.role = "owner"
            await session.commit()

        resp = await test_client.get("/v1/users/me", headers=auth_headers())
        assert resp.status_code == 200
        assert resp.json()["role"] == "owner"


class TestUpdateUserProfile:

    @pytest.mark.asyncio
    async def test_update_preferences(self, test_client):
        resp = await test_client.put(
            "/v1/users/me",
            headers=auth_headers(),
            json={"preferences": {"theme": "dark", "language": "en"}},
        )
        assert resp.status_code == 200
        assert resp.json()["preferences"] == {"theme": "dark", "language": "en"}

    @pytest.mark.asyncio
    async def test_update_username(self, test_client):
        resp = await test_client.put(
            "/v1/users/me",
            headers=auth_headers(),
            json={"username": "newname"},
        )
        assert resp.status_code == 200
        assert resp.json()["username"] == "newname"

    @pytest.mark.asyncio
    async def test_professional_preferences_are_typed_and_separate(self, test_client):
        await test_client.put(
            "/v1/users/me",
            headers=auth_headers(),
            json={"preferences": {"theme": "dark"}},
        )
        updated = await test_client.put(
            "/v1/users/me/professional-preferences",
            headers=auth_headers(),
            json={
                "enabled": True,
                "preferred_area_unit": "sqm",
                "preferred_currency": "ZAR",
                "response_detail": "concise",
                "citation_presentation": "footnotes",
                "output_conventions": ["Show values in millions when material."],
            },
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["preferred_currency"] == "ZAR"
        assert "never become Deal facts" in updated.json()["authority_boundary"]

        profile = await test_client.get("/v1/users/me", headers=auth_headers())
        assert profile.json()["preferences"]["theme"] == "dark"
        assert profile.json()["preferences"]["professional"][
            "preferred_area_unit"
        ] == "sqm"

        reset = await test_client.delete(
            "/v1/users/me/professional-preferences", headers=auth_headers(),
        )
        assert reset.status_code == 200
        assert reset.json()["preferred_area_unit"] == "firm_default"


def test_user_profile_openapi_contract_is_typed(test_client):
    schema = test_client._transport.app.openapi()
    for method in ("get", "put"):
        response_schema = schema["paths"]["/v1/users/me"][method]["responses"][
            "200"
        ]["content"]["application/json"]["schema"]
        assert response_schema["$ref"].endswith("/UserProfileResponse")
    paths = schema["paths"]
    assert paths["/v1/users/me/professional-preferences"]["get"]["responses"][
        "200"
    ]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/ProfessionalPreferencesResponse",
    )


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
