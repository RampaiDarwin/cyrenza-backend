"""Backend fixes supporting the existing frontend's continuity and settings."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from cyrenza.models import ConversationRow, ProfessionalWorkRow, TabularTableRow, TenantRow, UserRow
from tests.conftest import auth_headers


async def _seed_table_conversation(factory, identifier, *, user_id="test-user-123", workspace_id="test-ws-001"):
    async with factory() as db:
        work = ProfessionalWorkRow(
            id=f"{identifier}-work", tenant_id="test-tenant-456", workspace_id=workspace_id,
            created_by_user_id=user_id, assignment_type="lease_review", title="Lease comparison",
            purpose="Compare the supplied leases", status="in_progress",
        )
        table = TabularTableRow(
            id=f"{identifier}-table", tenant_id=work.tenant_id, workspace_id=workspace_id,
            professional_work_id=work.id, title="Lease comparison", table_kind="flexible",
            row_subject_type="lease", status="draft", owner_user_id=user_id, created_by_user_id=user_id,
        )
        conversation = ConversationRow(
            id=identifier, tenant_id=work.tenant_id, workspace_id=workspace_id, user_id=user_id,
            title="Lease comparison", metadata_={
                "active_tabular_context": {"tabular_id": table.id, "selection": {"kind": "tabular_cell", "ids": ["private-cell-id"]}},
                "internal_context": "not public",
            },
        )
        db.add_all([work, table, conversation])
        await db.commit()
    return table.id


@pytest.mark.asyncio
async def test_history_exposes_authorized_table_identity_and_can_find_older_table_conversation(test_client):
    factory = test_client._transport.app.state.session_factory_test
    table = await _seed_table_conversation(factory, "older-table-conversation")
    await _seed_table_conversation(factory, "different-table-conversation")
    await _seed_table_conversation(factory, "other-person-conversation", user_id="other-user")
    response = await test_client.get("/v1/conversations", params={
        "workspace_id": "test-ws-001", "tabular_id": table, "limit": 1,
    }, headers=auth_headers())
    assert response.status_code == 200, response.text
    assert [item["conversation_id"] for item in response.json()] == ["older-table-conversation"]
    assert response.json()[0]["tabular_id"] == table
    assert "private-cell-id" not in response.text
    assert "internal_context" not in response.text
    detail = await test_client.get("/v1/conversations/older-table-conversation", headers=auth_headers())
    assert detail.status_code == 200, detail.text
    assert detail.json()["tabular_id"] == table
    assert "selection" not in detail.text
    other = await test_client.get("/v1/conversations/other-person-conversation", headers=auth_headers())
    assert other.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [403, 404, 409])
async def test_history_does_not_disclose_revoked_table_identity(test_client, monkeypatch, status):
    factory = test_client._transport.app.state.session_factory_test
    table = await _seed_table_conversation(factory, "revoked-table-conversation")
    monkeypatch.setattr("cyrenza.security.tabular_access.require_tabular_access", AsyncMock(side_effect=HTTPException(status, "unavailable")))
    listing = await test_client.get("/v1/conversations", params={"workspace_id": "test-ws-001"}, headers=auth_headers())
    assert listing.status_code == 200
    assert listing.json()[0]["tabular_id"] is None
    detail = await test_client.get("/v1/conversations/revoked-table-conversation", headers=auth_headers())
    assert detail.status_code == 200
    assert "tabular_id" not in detail.json()
    filtered = await test_client.get("/v1/conversations", params={"workspace_id": "test-ws-001", "tabular_id": table}, headers=auth_headers())
    assert filtered.status_code == status


@pytest.mark.asyncio
async def test_invalid_historical_table_metadata_does_not_break_conversation_reload(test_client):
    factory = test_client._transport.app.state.session_factory_test
    await _seed_table_conversation(factory, "legacy-table-conversation")
    async with factory() as db:
        conversation = await db.get(ConversationRow, "legacy-table-conversation")
        conversation.metadata_ = {"active_tabular_context": {"tabular_id": ["not-an-id"]}}
        await db.commit()
    detail = await test_client.get("/v1/conversations/legacy-table-conversation", headers=auth_headers())
    assert detail.status_code == 200, detail.text
    assert "tabular_id" not in detail.json()


@pytest.mark.asyncio
async def test_history_cannot_bind_a_table_from_another_workspace(test_client):
    from cyrenza.models import WorkspaceRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(WorkspaceRow(id="other-workspace", tenant_id="test-tenant-456", name="Other", slug="other", owner_id="test-user-123", is_personal=False))
        await db.commit()
    table = await _seed_table_conversation(factory, "other-workspace-conversation", workspace_id="other-workspace")
    await _seed_table_conversation(factory, "wrong-workspace-binding")
    async with factory() as db:
        conversation = await db.get(ConversationRow, "wrong-workspace-binding")
        conversation.metadata_ = {"active_tabular_context": {"tabular_id": table}}
        await db.commit()
    response = await test_client.get("/v1/conversations/wrong-workspace-binding", headers=auth_headers())
    assert response.status_code == 200, response.text
    assert "tabular_id" not in response.json()
    filtered = await test_client.get("/v1/conversations", params={"workspace_id": "test-ws-001", "tabular_id": table}, headers=auth_headers())
    assert filtered.status_code == 404


@pytest.mark.asyncio
async def test_firm_settings_partial_patch_persists_without_erasing_other_settings(test_client, firm_admin_actor):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        tenant = await db.get(TenantRow, "test-tenant-456")
        tenant.settings = {"branding": {"company_name": "Example Firm", "header_text": "Existing header"}, "private_config": "keep private", "onboarding": {"dismissed": True}}
        await db.commit()
    response = await test_client.patch("/v1/org/settings", headers=auth_headers(role="admin"), json={
        "branding": {"footer_text": "New footer"}, "default_model_tier": "standard",
    })
    assert response.status_code == 200, response.text
    reloaded = await test_client.get("/v1/org/settings", headers=auth_headers(role="admin"))
    assert reloaded.status_code == 200, reloaded.text
    settings = reloaded.json()["settings"]
    assert settings["branding"]["header_text"] == "Existing header"
    assert settings["branding"]["footer_text"] == "New footer"
    assert settings["default_model_tier"] == "standard"
    assert "private_config" not in reloaded.text
    assert "disabled_agents" not in reloaded.text
    assert "enabled_industries" not in reloaded.text
    async with factory() as db:
        tenant = await db.get(TenantRow, "test-tenant-456")
        assert tenant.settings["private_config"] == "keep private"
        assert tenant.settings["onboarding"] == {"dismissed": True}


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [{"disabled_agents": []}, {"enabled_industries": []}, {"name": None}, {"name": " "}, {"default_model_tier": "unknown"}, {"branding": None}, {"branding": {"unknown": True}}])
async def test_invalid_firm_settings_are_rejected_instead_of_silently_ignored(test_client, firm_admin_actor, payload):
    result = await test_client.patch("/v1/org/settings", headers=auth_headers(role="admin"), json=payload)
    assert result.status_code == 422, result.text


@pytest.mark.asyncio
async def test_onboarding_boolean_and_admin_authority_are_explicit(test_client, firm_admin_actor):
    invalid = await test_client.patch("/v1/org/onboarding", headers=auth_headers(role="admin"), json={"dismissed": "false"})
    assert invalid.status_code == 422
    denied = await test_client.patch("/v1/org/onboarding", headers=auth_headers(role="user"), json={"dismissed": True})
    assert denied.status_code == 403
    updated = await test_client.patch("/v1/org/onboarding", headers=auth_headers(role="admin"), json={"dismissed": True})
    assert updated.status_code == 200
    assert (await test_client.get("/v1/org/onboarding", headers=auth_headers(role="admin"))).json() == {"dismissed": True}


@pytest.mark.asyncio
async def test_pending_deletion_does_not_break_profile_contract(test_client):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        user = await db.get(UserRow, "test-user-123")
        user.status = "deletion_pending"
        await db.commit()
    response = await test_client.get("/v1/users/me", headers=auth_headers())
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "deletion_pending"


@pytest.mark.asyncio
async def test_account_deletion_request_reload_and_cancel_use_the_published_statuses(test_client):
    requested = await test_client.post("/v1/users/me/request-deletion", headers=auth_headers())
    assert requested.status_code == 200, requested.text
    assert requested.json()["status"] == "deletion_scheduled"
    repeated = await test_client.post("/v1/users/me/request-deletion", headers=auth_headers())
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["status"] == "already_pending"
    status = await test_client.get("/v1/users/me/deletion-status", headers=auth_headers())
    assert status.json()["status"] == "deletion_pending"
    assert status.json()["purge_date"] == requested.json()["purge_date"]
    profile = await test_client.get("/v1/users/me", headers=auth_headers())
    assert profile.status_code == 200, profile.text
    cancelled = await test_client.post("/v1/users/me/cancel-deletion", headers=auth_headers())
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "deletion_cancelled"
    status = await test_client.get("/v1/users/me/deletion-status", headers=auth_headers())
    assert status.json()["status"] == "active"
    assert status.json()["purge_date"] is None


@pytest.mark.asyncio
async def test_user_profile_partial_update_preserves_timezone_and_other_preferences(test_client):
    first = await test_client.put("/v1/users/me", headers=auth_headers(), json={
        "profile": {"first_name": "Sam", "last_name": "Case", "timezone": "America/New_York"},
        "preferences": {"theme": "dark", "language": "en"},
    })
    assert first.status_code == 200, first.text
    changed = await test_client.put("/v1/users/me", headers=auth_headers(), json={"profile": {"first_name": "Alex"}, "preferences": {"theme": "light"}})
    assert changed.status_code == 200, changed.text
    reloaded = (await test_client.get("/v1/users/me", headers=auth_headers())).json()
    assert reloaded["profile"]["timezone"] == "America/New_York"
    assert reloaded["profile"]["last_name"] == "Case"
    assert reloaded["profile"]["first_name"] == "Alex"
    assert reloaded["preferences"] == {"theme": "light", "language": "en"}


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [{"preferences": None}, {"profile": None}, {"role": "owner"}, {"preferences": {"professional": {"preferred_currency": "invalid"}}}])
async def test_invalid_profile_updates_return_validation_not_server_failure(test_client, payload):
    response = await test_client.put("/v1/users/me", headers=auth_headers(), json=payload)
    assert response.status_code == 422, response.text


def test_settings_and_history_contracts_are_generated(test_client):
    spec = test_client._transport.app.openapi()
    expected = {
        ("/v1/org/settings", "get"): "FirmSettingsResponse",
        ("/v1/org/settings", "patch"): "FirmSettingsUpdatedResponse",
        ("/v1/org/profile", "get"): "FirmProfileResponse",
        ("/v1/org/onboarding", "get"): "FirmOnboardingState",
        ("/v1/org/onboarding", "patch"): "FirmOnboardingState",
        ("/v1/org/billing", "get"): "FirmBillingResponse",
        ("/v1/users/me/deletion-status", "get"): "AccountDeletionStatusResponse",
        ("/v1/users/me/request-deletion", "post"): "AccountDeletionRequestResponse",
        ("/v1/users/me/cancel-deletion", "post"): "AccountDeletionCancelResponse",
    }
    for (path, method), schema in expected.items():
        assert spec["paths"][path][method]["responses"]["200"]["content"]["application/json"]["schema"] == {"$ref": f"#/components/schemas/{schema}"}
    for schema in ("ConversationSummary", "ConversationDetail"):
        assert "tabular_id" in spec["components"]["schemas"][schema]["properties"]
