"""Tests for vault endpoints — folders, files, listing."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from tests.conftest import auth_headers


class TestCreateFolder:

    @pytest.mark.asyncio
    async def test_requires_auth(self, test_client):
        resp = await test_client.post("/v1/vault/folders", json={"name": "test"})
        assert resp.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_create_folder(self, test_client):
        resp = await test_client.post(
            "/v1/vault/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
            json={"name": "contracts", "workspace_id": "test-ws-001"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == "contracts"
        assert "id" in data

    @pytest.mark.asyncio
    async def test_create_folder_missing_name(self, test_client):
        resp = await test_client.post(
            "/v1/vault/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
            json={"workspace_id": "test-ws-001"},
        )
        assert resp.status_code == 400


class TestListFolders:

    @pytest.mark.asyncio
    async def test_list_folders(self, test_client):
        resp = await test_client.get(
            "/v1/vault/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)

    @pytest.mark.asyncio
    async def test_list_folders_requires_workspace(self, test_client):
        resp = await test_client.get(
            "/v1/vault/folders",
            headers=auth_headers(),
        )
        assert resp.status_code == 422


class TestListFiles:

    @pytest.mark.asyncio
    async def test_list_files_requires_auth(self, test_client):
        """Unauthenticated request is rejected."""
        resp = await test_client.get("/v1/vault/files?workspace_id=ws1")
        assert resp.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_list_files_requires_workspace(self, test_client):
        resp = await test_client.get("/v1/vault/files", headers=auth_headers())
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_restricted_rows_cannot_hide_later_visible_pages(self, test_client):
        """Pagination is calculated after the restricted-file ACL check."""
        from cyrenza.models import UserRow, VaultFileRow

        factory = test_client._transport.app.state.session_factory_test
        now = datetime.now(UTC)
        async with factory() as session:
            session.add(UserRow(
                id="vault-other-owner",
                tenant_id="test-tenant-456",
                email="vault-owner@example.com",
                username="vault-other-owner",
                password_hash="not-used-in-this-test",
                role="user",
                status="active",
                email_verified=True,
            ))
            inaccessible = [
                VaultFileRow(
                    id=f"restricted-hidden-{index}",
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    filename=f"Restricted {index}.pdf",
                    document_type="pdf",
                    size_bytes=100,
                    storage_path=f"test/restricted-{index}.pdf",
                    status="ready",
                    owner_id="vault-other-owner",
                    access_level="restricted",
                    allowed_users=[],
                    created_at=now - timedelta(seconds=index),
                )
                for index in range(55)
            ]
            visible = [
                VaultFileRow(
                    id=f"visible-evidence-{index}",
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    filename=f"Visible Evidence {index}.pdf",
                    document_type="pdf",
                    size_bytes=100,
                    storage_path=f"test/visible-{index}.pdf",
                    status="ready",
                    owner_id="test-user-123",
                    access_level="workspace",
                    created_at=now - timedelta(seconds=100 + index),
                )
                for index in range(3)
            ]
            session.add_all([*inaccessible, *visible])
            await session.commit()

        first = await test_client.get(
            "/v1/vault/files?workspace_id=test-ws-001&limit=2",
            headers=auth_headers(role="user"),
        )
        assert first.status_code == 200, first.text
        assert [row["file_id"] for row in first.json()["files"]] == [
            "visible-evidence-0",
            "visible-evidence-1",
        ]
        assert first.json()["has_more"] is True

        second = await test_client.get(
            "/v1/vault/files",
            params={
                "workspace_id": "test-ws-001",
                "limit": 2,
                "cursor": first.json()["next_cursor"],
            },
            headers=auth_headers(role="user"),
        )
        assert second.status_code == 200, second.text
        assert [row["file_id"] for row in second.json()["files"]] == [
            "visible-evidence-2",
        ]
        assert second.json()["has_more"] is False

    @pytest.mark.asyncio
    async def test_invalid_cursor_is_rejected(self, test_client):
        response = await test_client.get(
            "/v1/vault/files",
            params={"workspace_id": "test-ws-001", "cursor": "not-base64"},
            headers=auth_headers(),
        )
        assert response.status_code == 422
