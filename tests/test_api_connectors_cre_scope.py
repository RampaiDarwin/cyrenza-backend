"""The product exposes exactly Cyrenza's five CRE-relevant sources."""
from __future__ import annotations

import pytest

from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_available_connections_are_closed_to_five_cre_sources(test_client) -> None:
    response = await test_client.get(
        "/v1/connectors/available",
        headers=auth_headers(),
    )
    assert response.status_code == 200, response.text
    sources = {
        row["connector_type"]: row for row in response.json()["connectors"]
    }
    assert set(sources) == {
        "gmail", "outlook", "google_drive", "onedrive", "costar",
    }
    assert sources["costar"]["capability"] == "runtime_cre_data"
    assert all(
        sources[source]["capability"] == "deal_evidence"
        for source in {"gmail", "outlook", "google_drive", "onedrive"}
    )


@pytest.mark.asyncio
async def test_workspace_admin_can_start_oauth_without_tenant_admin_role(
    test_client, monkeypatch,
) -> None:
    from cyrenza.config import get_settings
    from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow

    monkeypatch.setattr(get_settings(), "google_oauth_client_id", "controlled-client")
    monkeypatch.setattr(get_settings(), "google_oauth_client_secret", "controlled-secret")

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add_all([
            UserRow(
                id="workspace-admin",
                tenant_id="test-tenant-456",
                email="workspace-admin@cyrenza.com",
                username="workspace-admin",
                role="user",
                status="active",
            ),
            WorkspaceRow(
                id="shared-source-ws",
                tenant_id="test-tenant-456",
                name="Shared source workspace",
                slug="shared-source-workspace",
                owner_id="test-user-123",
            ),
            WorkspaceMemberRow(
                tenant_id="test-tenant-456",
                workspace_id="shared-source-ws",
                user_id="workspace-admin",
                role="admin",
            ),
        ])
        await session.commit()

    async def fake_state(**_kwargs):
        return "signed-state"

    monkeypatch.setattr(
        "cyrenza.connectors.oauth.generate_oauth_state",
        fake_state,
    )
    response = await test_client.get(
        "/v1/connectors/google_drive/oauth/authorize",
        params={"workspace_id": "shared-source-ws", "response": "json"},
        headers=auth_headers(user_id="workspace-admin", role="user"),
    )
    assert response.status_code == 200, response.text
    assert response.json()["authorize_url"].startswith(
        "https://accounts.google.com/o/oauth2/v2/auth?",
    )


def test_connector_oauth_json_response_is_typed(test_client) -> None:
    schema = test_client._transport.app.openapi()
    operation = schema["paths"][
        "/v1/connectors/{connector_type}/oauth/authorize"
    ]["get"]
    assert operation["responses"]["200"]["content"]["application/json"][
        "schema"
    ]["$ref"].endswith("/ConnectorOAuthAuthorizeResponse")
