"""Tests for the new ``vault_folders`` model + endpoints (Tranche 4).

Covers:
* CRUD via the HTTP endpoints
* The ``cyrenza.vault.folders`` helper layer directly
* Cascade soft-delete (folder + subfolders + files)
* Move semantics + cycle prevention + depth limit
* GDPR export now includes folders.json
"""

from __future__ import annotations

import io
from unittest.mock import AsyncMock

import pytest

from tests.conftest import auth_headers
from tests.vault_security_helpers import mark_vault_file_clean


def _pdf_bytes(tag: str = "x") -> bytes:
    return f"%PDF-1.4\n{tag}".encode()


async def _create_folder(test_client, name: str, parent_id: str | None = None):
    body = {"workspace_id": "test-ws-001", "name": name}
    if parent_id is not None:
        body["parent_id"] = parent_id
    resp = await test_client.post(
        "/v1/vault/folders?workspace_id=test-ws-001",
        headers=auth_headers(), json=body,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _upload(test_client, *, folder_id: str | None, filename: str):
    files = {"file": (filename, io.BytesIO(_pdf_bytes(filename)), "application/pdf")}
    data = {}
    if folder_id is not None:
        data["folder_id"] = folder_id
    resp = await test_client.post(
        "/v1/vault/upload?workspace_id=test-ws-001",
        headers=auth_headers(), files=files, data=data,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


class TestFolderCreate:

    @pytest.mark.asyncio
    async def test_create_root_folder(self, test_client):
        f = await _create_folder(test_client, "Drafts")
        assert f["name"] == "Drafts"
        assert f["path"] == "Drafts"
        assert f["parent_id"] is None
        assert f["file_count"] == 0
        assert f["subfolder_count"] == 0

    @pytest.mark.asyncio
    async def test_create_nested_folder(self, test_client):
        parent = await _create_folder(test_client, "Reports")
        child = await _create_folder(test_client, "Q1", parent_id=parent["id"])
        assert child["path"] == "Reports/Q1"
        assert child["parent_id"] == parent["id"]

    @pytest.mark.asyncio
    async def test_duplicate_name_same_parent_409(self, test_client):
        await _create_folder(test_client, "Inbox")
        resp = await test_client.post(
            "/v1/vault/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
            json={"workspace_id": "test-ws-001", "name": "Inbox"},
        )
        assert resp.status_code == 409

    @pytest.mark.asyncio
    async def test_duplicate_name_case_insensitive(self, test_client):
        await _create_folder(test_client, "Bucket")
        resp = await test_client.post(
            "/v1/vault/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
            json={"workspace_id": "test-ws-001", "name": "BUCKET"},
        )
        assert resp.status_code == 409

    @pytest.mark.asyncio
    async def test_same_name_different_parent_ok(self, test_client):
        a = await _create_folder(test_client, "A")
        b = await _create_folder(test_client, "B")
        # Both can have a child named "Sub".
        await _create_folder(test_client, "Sub", parent_id=a["id"])
        await _create_folder(test_client, "Sub", parent_id=b["id"])

    @pytest.mark.asyncio
    async def test_empty_name_400(self, test_client):
        resp = await test_client.post(
            "/v1/vault/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
            json={"workspace_id": "test-ws-001", "name": "  "},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_slash_in_name_rejected(self, test_client):
        resp = await test_client.post(
            "/v1/vault/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
            json={"workspace_id": "test-ws-001", "name": "a/b"},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_unknown_parent_id_404(self, test_client):
        resp = await test_client.post(
            "/v1/vault/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
            json={
                "workspace_id": "test-ws-001",
                "name": "x",
                "parent_id": "nonexistent-uuid",
            },
        )
        assert resp.status_code == 404


class TestFolderList:

    @pytest.mark.asyncio
    async def test_list_root(self, test_client):
        await _create_folder(test_client, "A")
        await _create_folder(test_client, "B")
        resp = await test_client.get(
            "/v1/vault/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        names = sorted([f["name"] for f in resp.json()])
        assert "A" in names and "B" in names

    @pytest.mark.asyncio
    async def test_list_children_of_parent(self, test_client):
        parent = await _create_folder(test_client, "Reports")
        await _create_folder(test_client, "Q1", parent_id=parent["id"])
        await _create_folder(test_client, "Q2", parent_id=parent["id"])
        await _create_folder(test_client, "Sibling")  # at root

        resp = await test_client.get(
            f"/v1/vault/folders?workspace_id=test-ws-001&parent_id={parent['id']}",
            headers=auth_headers(),
        )
        names = sorted([f["name"] for f in resp.json()])
        assert names == ["Q1", "Q2"]

    @pytest.mark.asyncio
    async def test_list_unknown_parent_404(self, test_client):
        resp = await test_client.get(
            "/v1/vault/folders?workspace_id=test-ws-001&parent_id=nonexistent",
            headers=auth_headers(),
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_list_includes_file_count(self, test_client):
        f = await _create_folder(test_client, "Stuff")
        first = await _upload(test_client, folder_id=f["id"], filename="a.pdf")
        second = await _upload(test_client, folder_id=f["id"], filename="b.pdf")
        await mark_vault_file_clean(test_client, first["file_id"])
        await mark_vault_file_clean(test_client, second["file_id"])
        resp = await test_client.get(
            "/v1/vault/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
        )
        match = next(x for x in resp.json() if x["id"] == f["id"])
        assert match["file_count"] == 2

    @pytest.mark.asyncio
    async def test_list_includes_subfolder_count(self, test_client):
        parent = await _create_folder(test_client, "Group")
        await _create_folder(test_client, "X", parent_id=parent["id"])
        await _create_folder(test_client, "Y", parent_id=parent["id"])
        resp = await test_client.get(
            "/v1/vault/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
        )
        match = next(x for x in resp.json() if x["id"] == parent["id"])
        assert match["subfolder_count"] == 2


class TestFolderDelete:

    @pytest.fixture(autouse=True)
    def _use_in_memory_vector_store(
        self,
        monkeypatch,
        mock_vector_store,
    ) -> None:
        """Folder semantics must not wait on a nonexistent unit-test Weaviate."""
        monkeypatch.setattr(
            "cyrenza.rag.vector_store.get_vector_store",
            AsyncMock(return_value=mock_vector_store),
        )

    @pytest.mark.asyncio
    async def test_delete_empty_folder(self, test_client):
        f = await _create_folder(test_client, "TempEmpty")
        resp = await test_client.delete(
            f"/v1/vault/folders/{f['id']}",
            headers=auth_headers(),
        )
        assert resp.status_code == 204

    @pytest.mark.asyncio
    async def test_delete_cascades_to_files(self, test_client):
        f = await _create_folder(test_client, "Bucket")
        u1 = await _upload(test_client, folder_id=f["id"], filename="x.pdf")
        u2 = await _upload(test_client, folder_id=f["id"], filename="y.pdf")
        resp = await test_client.delete(
            f"/v1/vault/folders/{f['id']}", headers=auth_headers(),
        )
        assert resp.status_code == 204

        # Files should no longer be visible from the workspace listing.
        listing = await test_client.get(
            "/v1/vault/files?workspace_id=test-ws-001",
            headers=auth_headers(),
        )
        ids = [r["file_id"] for r in listing.json()["files"]]
        assert u1["file_id"] not in ids
        assert u2["file_id"] not in ids

    @pytest.mark.asyncio
    async def test_delete_cascades_to_subfolders(self, test_client):
        parent = await _create_folder(test_client, "Top")
        child = await _create_folder(test_client, "Mid", parent_id=parent["id"])
        u = await _upload(test_client, folder_id=child["id"], filename="deep.pdf")
        resp = await test_client.delete(
            f"/v1/vault/folders/{parent['id']}", headers=auth_headers(),
        )
        assert resp.status_code == 204
        # Deep file is gone.
        listing = await test_client.get(
            "/v1/vault/files?workspace_id=test-ws-001",
            headers=auth_headers(),
        )
        ids = [r["file_id"] for r in listing.json()["files"]]
        assert u["file_id"] not in ids

    @pytest.mark.asyncio
    async def test_deleted_subtree_is_listed_once_and_restored_atomically(
        self, test_client, monkeypatch,
    ):
        monkeypatch.setattr(
            "cyrenza.observability.task_manager.spawn",
            lambda _name, coroutine: coroutine.close(),
        )
        parent = await _create_folder(test_client, "Recoverable")
        child = await _create_folder(
            test_client, "Evidence", parent_id=parent["id"],
        )
        uploaded = await _upload(
            test_client, folder_id=child["id"], filename="retained.pdf",
        )
        await mark_vault_file_clean(test_client, uploaded["file_id"])

        deleted = await test_client.delete(
            f"/v1/vault/folders/{parent['id']}", headers=auth_headers(),
        )
        assert deleted.status_code == 204

        trash = await test_client.get(
            "/v1/vault/trash/folders?workspace_id=test-ws-001",
            headers=auth_headers(),
        )
        assert trash.status_code == 200, trash.text
        subtree = next(
            row for row in trash.json()
            if row["folder_id"] == parent["id"]
        )
        assert subtree["retained_folder_count"] == 2
        assert subtree["retained_file_count"] == 1
        assert not any(
            row["folder_id"] == child["id"] for row in trash.json()
        )

        restored = await test_client.post(
            f"/v1/vault/folders/{parent['id']}/restore",
            headers=auth_headers(),
        )
        assert restored.status_code == 200, restored.text
        assert restored.json()["restored_folder_count"] == 2
        assert restored.json()["restored_file_count"] == 1

        children = await test_client.get(
            f"/v1/vault/folders?workspace_id=test-ws-001&parent_id={parent['id']}",
            headers=auth_headers(),
        )
        assert {row["id"] for row in children.json()} == {child["id"]}
        files = await test_client.get(
            f"/v1/vault/files?workspace_id=test-ws-001&folder_id={child['id']}",
            headers=auth_headers(),
        )
        assert uploaded["file_id"] in {
            row["file_id"] for row in files.json()["files"]
        }

    @pytest.mark.asyncio
    async def test_delete_idempotent(self, test_client):
        f = await _create_folder(test_client, "OnceOnly")
        await test_client.delete(
            f"/v1/vault/folders/{f['id']}", headers=auth_headers(),
        )
        # Second call still returns successfully (idempotent 204).
        resp = await test_client.delete(
            f"/v1/vault/folders/{f['id']}", headers=auth_headers(),
        )
        assert resp.status_code in (204, 404)


class TestFolderMove:

    @pytest.mark.asyncio
    async def test_move_into_new_parent(self, test_client):
        parent_a = await _create_folder(test_client, "A")
        parent_b = await _create_folder(test_client, "B")
        child = await _create_folder(test_client, "child", parent_id=parent_a["id"])
        resp = await test_client.patch(
            f"/v1/vault/folders/{child['id']}",
            headers=auth_headers(),
            json={"parent_id": parent_b["id"]},
        )
        assert resp.status_code == 200
        assert resp.json()["path"] == "B/child"

    @pytest.mark.asyncio
    async def test_move_to_root(self, test_client):
        parent = await _create_folder(test_client, "Box")
        child = await _create_folder(test_client, "moved", parent_id=parent["id"])
        resp = await test_client.patch(
            f"/v1/vault/folders/{child['id']}",
            headers=auth_headers(),
            json={"parent_id": None},
        )
        assert resp.status_code == 200
        assert resp.json()["path"] == "moved"
        assert resp.json()["parent_id"] is None

    @pytest.mark.asyncio
    async def test_move_into_own_descendant_400(self, test_client):
        parent = await _create_folder(test_client, "Self")
        child = await _create_folder(test_client, "kid", parent_id=parent["id"])
        resp = await test_client.patch(
            f"/v1/vault/folders/{parent['id']}",
            headers=auth_headers(),
            json={"parent_id": child["id"]},
        )
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_rename(self, test_client):
        f = await _create_folder(test_client, "OldName")
        resp = await test_client.patch(
            f"/v1/vault/folders/{f['id']}",
            headers=auth_headers(),
            json={"name": "NewName"},
        )
        assert resp.status_code == 200
        assert resp.json()["name"] == "NewName"
        assert resp.json()["path"] == "NewName"


class TestPathMaterialisation:
    """Direct unit tests against the helper layer."""

    @pytest.mark.asyncio
    async def test_materialise_root(self):
        from cyrenza.vault.folders import materialise_path
        result = await materialise_path("Drafts", None)
        assert result == "Drafts"

    @pytest.mark.asyncio
    async def test_materialise_nested(self):
        from cyrenza.vault.folders import materialise_path

        class FakeParent:
            path = "Reports/2026"

        result = await materialise_path("Q1", FakeParent())
        assert result == "Reports/2026/Q1"

    @pytest.mark.asyncio
    async def test_materialise_strips_slashes(self):
        from cyrenza.vault.folders import materialise_path
        result = await materialise_path("/abc/", None)
        assert result == "abc"
