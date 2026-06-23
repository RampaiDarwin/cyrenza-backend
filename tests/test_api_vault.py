"""Tests for vault endpoints — folders, files, listing."""

from __future__ import annotations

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
    async def test_list_files_requires_auth(self, test_client):
        resp = await test_client.get("/v1/vault/files?workspace_id=ws1")
        assert resp.status_code in (401, 403)
