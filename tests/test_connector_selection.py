"""Connected-source browsing and credential-boundary tests."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cyrenza.connectors.base import ConnectorContext
from cyrenza.connectors.crypto import encrypt_credentials, generate_encryption_key
from cyrenza.connectors.runtime_credentials import get_decrypted_credentials
from cyrenza.connectors.selection import browse_connected_source
from cyrenza.exceptions import ConnectorError


class _Response:
    def __init__(self, payload: dict, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def json(self) -> dict:
        return self._payload


class _Client:
    def __init__(self, responses: list[_Response]):
        self.responses = responses
        self.requests: list[tuple[str, dict]] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def get(self, url: str, **kwargs):
        self.requests.append((url, kwargs))
        return self.responses.pop(0)


def _ctx(db=None, key: str = "key") -> ConnectorContext:
    return ConnectorContext(
        tenant_id="tenant-1",
        workspace_id="workspace-1",
        user_id="user-1",
        db=db or AsyncMock(),
        redis=AsyncMock(),
        encryption_key=key,
    )


@pytest.mark.asyncio
async def test_workspace_credential_loader_decrypts_active_connection(monkeypatch) -> None:
    key = generate_encryption_key()

    class _Settings:
        connector_encryption_key = key
        connector_encryption_keks_extra = []
        connector_encryption_active_version = 0

    monkeypatch.setattr("cyrenza.config.get_settings", lambda: _Settings)
    encrypted, wrapped, version = encrypt_credentials({"access_token": "token-1"}, key)
    row = SimpleNamespace(
        credentials_encrypted=encrypted,
        dek_wrapped=wrapped,
        key_version=version,
    )
    result = SimpleNamespace(scalar_one_or_none=lambda: row)
    db = AsyncMock()
    db.execute.return_value = result

    credentials = await get_decrypted_credentials(_ctx(db, key), "google_drive")

    assert credentials == {"access_token": "token-1"}
    db.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_workspace_credential_loader_rejects_missing_connection() -> None:
    result = SimpleNamespace(scalar_one_or_none=lambda: None)
    db = AsyncMock()
    db.execute.return_value = result

    with pytest.raises(ConnectorError, match="No active google_drive"):
        await get_decrypted_credentials(_ctx(db), "google_drive")


@pytest.mark.asyncio
async def test_active_import_refreshes_credentials_and_stops_after_disconnect(test_client, monkeypatch):
    import httpx

    from cyrenza.connectors.runtime_credentials import connector_request_authorization
    from cyrenza.models import ConnectorConfigRow

    key = generate_encryption_key()
    from cyrenza.config import get_settings
    monkeypatch.setattr(get_settings(), "connector_encryption_key", key)
    factory = test_client._transport.app.state.session_factory_test
    first, wrapped, version = encrypt_credentials({"access_token": "first-token"}, key)
    async with factory() as db:
        db.add(ConnectorConfigRow(id="rotating-import", tenant_id="test-tenant-456",
            workspace_id="test-ws-001", connector_type="google_drive", created_by="test-user-123",
            credentials_encrypted=first, dek_wrapped=wrapped, key_version=version))
        await db.commit()
    async with factory() as running:
        ctx = ConnectorContext(tenant_id="test-tenant-456", workspace_id="test-ws-001",
            user_id="test-user-123", connector_id="rotating-import", encryption_key=key,
            db=running, redis=AsyncMock())
        cached_row = await running.get(ConnectorConfigRow, ctx.connector_id)
        authorize = connector_request_authorization(ctx, "google_drive")
        request = httpx.Request("GET", "https://www.googleapis.com/drive/v3/files",
            headers={"Authorization": "Bearer stale-header"})
        await authorize(request)
        assert request.headers["authorization"] == "Bearer first-token"
        async with factory() as writer:
            row = await writer.get(ConnectorConfigRow, ctx.connector_id)
            row.credentials_encrypted, row.dek_wrapped, row.key_version = encrypt_credentials(
                {"access_token": "rotated-token"}, key)
            await writer.commit()
        await authorize(request)
        assert request.headers["authorization"] == "Bearer rotated-token"
        assert cached_row.credentials_encrypted != first
        signed = httpx.Request("GET", "https://download.test/file?sig=private")
        await authorize(signed)
        assert "authorization" not in signed.headers
        async with factory() as writer:
            row = await writer.get(ConnectorConfigRow, ctx.connector_id)
            row.is_active = False
            row.credentials_encrypted = None
            await writer.commit()
        with pytest.raises(ConnectorError):
            await authorize(request)
        with pytest.raises(ConnectorError):
            await authorize(signed)


@pytest.mark.asyncio
async def test_runtime_credentials_never_fall_back_to_another_workspace(db_session):
    from cyrenza.connectors.runtime_credentials import load_credentials_for_tenant

    with pytest.raises(ConnectorError, match="workspace"):
        await load_credentials_for_tenant(tenant_id="firm", connector_id="costar", db=db_session, workspace_id="")


@pytest.mark.asyncio
async def test_runtime_credentials_are_scoped_to_active_workspace_connection(
    db_session,
    monkeypatch,
) -> None:
    from cyrenza.connectors.runtime_credentials import load_credentials_for_tenant
    from cyrenza.models import ConnectorConfigRow, TenantRow, UserRow, WorkspaceRow

    key = generate_encryption_key()

    class _Settings:
        connector_encryption_key = key
        connector_encryption_keks_extra = []
        connector_encryption_active_version = 0

    monkeypatch.setattr("cyrenza.config.get_settings", lambda: _Settings)
    encrypted, wrapped, version = encrypt_credentials({"api_key": "costar-key"}, key)
    db_session.add_all([
        TenantRow(id="tenant-runtime", name="Runtime", slug="runtime"),
        UserRow(
            id="user-runtime", tenant_id="tenant-runtime",
            email="runtime@example.com", username="runtime-user",
            password_hash="test", role="admin", status="active",
        ),
        WorkspaceRow(
            id="workspace-runtime", tenant_id="tenant-runtime", name="Runtime",
            slug="runtime", owner_id="user-runtime",
        ),
        WorkspaceRow(
            id="workspace-other", tenant_id="tenant-runtime", name="Other",
            slug="runtime-other", owner_id="user-runtime",
        ),
        ConnectorConfigRow(
            id="costar-runtime", tenant_id="tenant-runtime",
            workspace_id="workspace-runtime", connector_type="runtime:costar",
            display_name="CoStar", credentials_encrypted=encrypted,
            dek_wrapped=wrapped, key_version=version,
            created_by="user-runtime", is_active=True,
        ),
    ])
    await db_session.commit()

    credentials = await load_credentials_for_tenant(
        tenant_id="tenant-runtime",
        connector_id="costar",
        workspace_id="workspace-runtime",
        db=db_session,
    )
    assert credentials == {"api_key": "costar-key"}
    assert await load_credentials_for_tenant(
        tenant_id="tenant-runtime",
        connector_id="costar",
        workspace_id="workspace-other",
        db=db_session,
    ) is None


@pytest.mark.asyncio
async def test_google_drive_browse_returns_real_folders_and_files(monkeypatch) -> None:
    client = _Client([_Response({
        "nextPageToken": "next-page",
        "files": [
            {
                "id": "folder-1",
                "name": "Seller Data Room",
                "mimeType": "application/vnd.google-apps.folder",
                "parents": ["root"],
            },
            {
                "id": "file-1",
                "name": "Atlantic Quarter Rent Roll.xlsx",
                "mimeType": (
                    "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet"
                ),
                "size": "2048",
                "modifiedTime": "2026-08-09T09:00:00Z",
                "parents": ["root"],
            },
        ],
    })])
    monkeypatch.setattr(
        "cyrenza.connectors.selection.get_decrypted_credentials",
        AsyncMock(return_value={"access_token": "token"}),
    )
    monkeypatch.setattr(
        "cyrenza.connectors.selection.httpx.AsyncClient",
        lambda **_kwargs: client,
    )

    page = await browse_connected_source("google_drive", _ctx(), limit=25)

    assert [item.item_type for item in page.items] == ["folder", "file"]
    assert page.items[1].size_bytes == 2048
    assert page.next_cursor == "next-page"
    assert "'root' in parents" in client.requests[0][1]["params"]["q"]


@pytest.mark.asyncio
async def test_gmail_browse_returns_threads_not_unstructured_mail(monkeypatch) -> None:
    client = _Client([
        _Response({"threads": [{"id": "thread-1"}]}),
        _Response({
            "snippet": "Please find the updated rent roll",
            "messages": [{
                "payload": {"headers": [
                    {"name": "Subject", "value": "Atlantic Quarter diligence"},
                    {"name": "From", "value": "broker@example.com"},
                    {"name": "Date", "value": "9 Aug 2026"},
                ]},
            }],
        }),
    ])
    monkeypatch.setattr(
        "cyrenza.connectors.selection.get_decrypted_credentials",
        AsyncMock(return_value={"access_token": "token"}),
    )
    monkeypatch.setattr(
        "cyrenza.connectors.selection.httpx.AsyncClient",
        lambda **_kwargs: client,
    )

    page = await browse_connected_source("gmail", _ctx(), query="Atlantic Quarter")

    assert len(page.items) == 1
    assert page.items[0].resource_id == "thread:thread-1"
    assert page.items[0].item_type == "thread"
    assert page.items[0].name == "Atlantic Quarter diligence"
    assert client.requests[0][1]["params"]["q"] == "Atlantic Quarter"


@pytest.mark.asyncio
async def test_unsupported_connector_cannot_enter_deal_picker(monkeypatch) -> None:
    monkeypatch.setattr(
        "cyrenza.connectors.selection.get_decrypted_credentials",
        AsyncMock(return_value={"access_token": "token"}),
    )
    with pytest.raises(ConnectorError, match="does not support Deal selection"):
        await browse_connected_source("costar", _ctx())
