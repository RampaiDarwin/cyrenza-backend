"""Tests for the typed upload contract (Tranche 4).

Pre-Tranche-4 the upload endpoint accepted any form-field name and
silently dropped unknown ones (the bug that motivated this work).
Now ``folder_id`` is the canonical field; unknown UUIDs return 404;
omitting it lands the file at workspace root explicitly.

The legacy alias-tolerance shim (``folder``, ``folderId``, ``parent``)
is still wired during the transition window — when invoked it logs
``vault_legacy_folder_alias_used`` and resolves to the folder if
possible. The shim is scheduled for removal in the next release.
"""

from __future__ import annotations

import io

import pytest

from tests.conftest import auth_headers
from tests.vault_security_helpers import mark_vault_file_clean


def _pdf(tag: str = "x") -> bytes:
    return f"%PDF-1.4\n{tag}".encode()


async def _create_folder(test_client, name: str):
    resp = await test_client.post(
        "/v1/vault/folders?workspace_id=test-ws-001",
        headers=auth_headers(),
        json={"workspace_id": "test-ws-001", "name": name},
    )
    assert resp.status_code == 201
    return resp.json()["id"]


class TestUploadFolderIdResolution:

    @pytest.mark.asyncio
    async def test_canonical_folder_id_form_field(self, test_client):
        fid = await _create_folder(test_client, "Inbox")
        resp = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("a.pdf", io.BytesIO(_pdf("a")), "application/pdf")},
            data={"folder_id": fid},
        )
        assert resp.status_code == 200
        assert resp.json()["folder_id"] == fid
        assert resp.json()["folder"] == "Inbox"

    @pytest.mark.asyncio
    async def test_canonical_folder_id_query_param(self, test_client):
        fid = await _create_folder(test_client, "QueryFolder")
        resp = await test_client.post(
            f"/v1/vault/upload?workspace_id=test-ws-001&folder_id={fid}",
            headers=auth_headers(),
            files={"file": ("b.pdf", io.BytesIO(_pdf("b")), "application/pdf")},
        )
        assert resp.status_code == 200
        assert resp.json()["folder_id"] == fid

    @pytest.mark.asyncio
    async def test_unknown_folder_id_404(self, test_client):
        bogus = "deadbeef-dead-beef-dead-beefdeadbeef"
        resp = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("c.pdf", io.BytesIO(_pdf("c")), "application/pdf")},
            data={"folder_id": bogus},
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_no_folder_lands_at_root(self, test_client):
        resp = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("d.pdf", io.BytesIO(_pdf("d")), "application/pdf")},
        )
        assert resp.status_code == 200
        assert resp.json()["folder_id"] is None

    @pytest.mark.asyncio
    async def test_folderid_camelcase_form_alias_works(self, test_client):
        """Until the shim is ripped out, camelCase ``folderId`` still routes."""
        fid = await _create_folder(test_client, "CamelCase")
        resp = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("e.pdf", io.BytesIO(_pdf("e")), "application/pdf")},
            data={"folderId": fid},
        )
        assert resp.status_code == 200
        assert resp.json()["folder_id"] == fid


class TestListWithFolderIdScope:

    @pytest.mark.asyncio
    async def test_list_inside_folder_returns_only_those_files(self, test_client):
        fid = await _create_folder(test_client, "Bucket")
        resp_in = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("inside.pdf", io.BytesIO(_pdf("in")), "application/pdf")},
            data={"folder_id": fid},
        )
        await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("outside.pdf", io.BytesIO(_pdf("out")), "application/pdf")},
        )
        await mark_vault_file_clean(test_client, resp_in.json()["file_id"])

        listing = await test_client.get(
            f"/v1/vault/files?workspace_id=test-ws-001&folder_id={fid}",
            headers=auth_headers(),
        )
        assert listing.status_code == 200
        names = [f["filename"] for f in listing.json()["files"]]
        assert "inside.pdf" in names
        assert "outside.pdf" not in names

    @pytest.mark.asyncio
    async def test_list_root_excludes_folder_files(self, test_client):
        fid = await _create_folder(test_client, "Sealed")
        inside = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("inside.pdf", io.BytesIO(_pdf()), "application/pdf")},
            data={"folder_id": fid},
        )
        root = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("rootlevel.pdf", io.BytesIO(_pdf()), "application/pdf")},
        )
        await mark_vault_file_clean(test_client, inside.json()["file_id"])
        await mark_vault_file_clean(test_client, root.json()["file_id"])

        # No folder_id => root only.
        listing = await test_client.get(
            "/v1/vault/files?workspace_id=test-ws-001",
            headers=auth_headers(),
        )
        names = [f["filename"] for f in listing.json()["files"]]
        assert "rootlevel.pdf" in names
        assert "inside.pdf" not in names

    @pytest.mark.asyncio
    async def test_list_unknown_folder_id_404(self, test_client):
        listing = await test_client.get(
            "/v1/vault/files?workspace_id=test-ws-001&folder_id=nonexistent",
            headers=auth_headers(),
        )
        assert listing.status_code == 404


class TestPatchFileMove:

    @pytest.mark.asyncio
    async def test_move_via_folder_id_canonical(self, test_client):
        fid = await _create_folder(test_client, "Target")
        upload = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("orphan.pdf", io.BytesIO(_pdf()), "application/pdf")},
        )
        file_id = upload.json()["file_id"]
        resp = await test_client.patch(
            f"/v1/vault/files/{file_id}",
            headers=auth_headers(),
            json={"folder_id": fid},
        )
        assert resp.status_code == 200
        assert resp.json()["folder_id"] == fid
        assert resp.json()["folder"] == "Target"

    @pytest.mark.asyncio
    async def test_move_to_root_with_null(self, test_client):
        fid = await _create_folder(test_client, "From")
        upload = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("x.pdf", io.BytesIO(_pdf()), "application/pdf")},
            data={"folder_id": fid},
        )
        file_id = upload.json()["file_id"]
        resp = await test_client.patch(
            f"/v1/vault/files/{file_id}",
            headers=auth_headers(),
            json={"folder_id": None},
        )
        assert resp.status_code == 200
        assert resp.json()["folder_id"] is None

    @pytest.mark.asyncio
    async def test_unknown_folder_id_404(self, test_client):
        upload = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("y.pdf", io.BytesIO(_pdf()), "application/pdf")},
        )
        resp = await test_client.patch(
            f"/v1/vault/files/{upload.json()['file_id']}",
            headers=auth_headers(),
            json={"folder_id": "nonexistent-uuid"},
        )
        assert resp.status_code == 404
