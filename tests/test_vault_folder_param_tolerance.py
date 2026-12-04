"""Regression tests for the "files disappear on refresh" Vault bug.

Scenario: a frontend creates a folder via ``POST /v1/vault/folders``
then uploads files using one of several common spellings for the
folder identifier (``folder``, ``folder_id``, ``folderId``, ``parent``).
Pre-fix, anything other than ``folder`` was silently dropped and the
files landed at the workspace root, making them invisible from the
in-folder list view. The fix accepts any of the alias spellings and
adds a ``PATCH /v1/vault/files/{id}`` recovery endpoint so misplaced
files can be relocated without re-uploading.

These tests pin both the new behaviour (alias-tolerant upload + PATCH
move) and the original ``folder=`` field so we don't regress the
canonical contract.
"""

from __future__ import annotations

import io

import pytest

from tests.conftest import auth_headers
from tests.vault_security_helpers import mark_vault_file_clean


def _pdf_bytes(tag: str = "test") -> bytes:
    """Minimal byte stream that passes the magic-byte PDF validator."""
    return f"%PDF-1.4\n{tag}".encode()


async def _create_folder(test_client, name: str) -> str:
    """Helper: create a folder and return its id."""
    resp = await test_client.post(
        "/v1/vault/folders?workspace_id=test-ws-001",
        headers=auth_headers(),
        json={"name": name, "workspace_id": "test-ws-001"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _upload(
    test_client, *, folder_field: str | None, folder_value: str | None,
    filename: str, query_folder: str | None = None,
):
    """Upload a file with an optional folder field/value and optional
    ``?folder=`` query param. Returns the parsed JSON body."""
    url = "/v1/vault/upload?workspace_id=test-ws-001"
    if query_folder is not None:
        url += f"&folder={query_folder}"
    files = {"file": (filename, io.BytesIO(_pdf_bytes(filename)), "application/pdf")}
    data = {}
    if folder_field is not None and folder_value is not None:
        data[folder_field] = folder_value
    resp = await test_client.post(
        url, headers=auth_headers(), files=files, data=data,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


class TestUploadFolderParamAliases:
    """The bug: anything other than ``folder`` was silently dropped."""

    @pytest.mark.asyncio
    async def test_canonical_folder_field_still_works(self, test_client):
        folder_id = await _create_folder(test_client, "Reports")
        body = await _upload(
            test_client, folder_field="folder", folder_value=folder_id,
            filename="report.pdf",
        )
        assert body["folder"] == "Reports"

    @pytest.mark.asyncio
    async def test_folder_id_snake_case_lands_in_folder(self, test_client):
        folder_id = await _create_folder(test_client, "Drafts")
        body = await _upload(
            test_client, folder_field="folder_id", folder_value=folder_id,
            filename="draft.pdf",
        )
        assert body["folder"] == "Drafts"

    @pytest.mark.asyncio
    async def test_folder_id_camel_case_lands_in_folder(self, test_client):
        folder_id = await _create_folder(test_client, "Inbox")
        body = await _upload(
            test_client, folder_field="folderId", folder_value=folder_id,
            filename="inbox.pdf",
        )
        assert body["folder"] == "Inbox"

    @pytest.mark.asyncio
    async def test_parent_alias_lands_in_folder(self, test_client):
        folder_id = await _create_folder(test_client, "Archive")
        body = await _upload(
            test_client, folder_field="parent", folder_value=folder_id,
            filename="archived.pdf",
        )
        assert body["folder"] == "Archive"

    @pytest.mark.asyncio
    async def test_canonical_form_field_wins_over_legacy_query(self, test_client):
        """Tranche 4: canonical ``folder_id`` form field wins over the
        legacy ``?folder=`` query alias. (Pre-Tranche-4 the precedence
        was query > form; the new contract is canonical > legacy.)"""
        primary = await _create_folder(test_client, "Primary")
        secondary = await _create_folder(test_client, "Secondary")
        body = await _upload(
            test_client,
            folder_field="folder_id", folder_value=secondary,
            filename="picky.pdf",
            query_folder=primary,
        )
        assert body["folder"] == "Secondary"

    @pytest.mark.asyncio
    async def test_no_folder_param_lands_at_root(self, test_client):
        body = await _upload(
            test_client, folder_field=None, folder_value=None,
            filename="root.pdf",
        )
        assert body["folder"] is None


class TestFolderListAfterUpload:
    """End-to-end: upload via alias → list inside folder → file is there.

    This is the exact regression: pre-fix, the list query returned an
    empty array because the file silently landed at root.
    """

    @pytest.mark.asyncio
    async def test_files_visible_in_folder_after_alias_upload(self, test_client):
        # Tranche 4: list endpoint requires the canonical ``folder_id``
        # query param; the ``folder=`` alias was removed when the
        # underlying text column went away.
        folder_id = await _create_folder(test_client, "Pipeline")
        body = await _upload(
            test_client, folder_field="folder_id", folder_value=folder_id,
            filename="deal.pdf",
        )
        await mark_vault_file_clean(test_client, body["file_id"])
        resp = await test_client.get(
            f"/v1/vault/files?workspace_id=test-ws-001&folder_id={folder_id}",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        names = [f["filename"] for f in resp.json()["files"]]
        assert "deal.pdf" in names


class TestPatchFileMove:
    """The recovery endpoint for misplaced files."""

    @pytest.mark.asyncio
    async def test_move_file_into_folder_by_id(self, test_client):
        folder_id = await _create_folder(test_client, "Bucket")
        body = await _upload(
            test_client, folder_field=None, folder_value=None,
            filename="orphan.pdf",
        )
        file_id = body["file_id"]
        assert body["folder"] is None
        await mark_vault_file_clean(test_client, file_id)

        resp = await test_client.patch(
            f"/v1/vault/files/{file_id}",
            headers=auth_headers(),
            json={"folder": folder_id},  # legacy alias still honoured
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["folder"] == "Bucket"

        # And it's now visible inside the folder (canonical query param).
        listing = await test_client.get(
            f"/v1/vault/files?workspace_id=test-ws-001&folder_id={folder_id}",
            headers=auth_headers(),
        )
        assert "orphan.pdf" in [f["filename"] for f in listing.json()["files"]]

    @pytest.mark.asyncio
    async def test_move_file_back_to_root_with_null(self, test_client):
        folder_id = await _create_folder(test_client, "Temp")
        body = await _upload(
            test_client, folder_field="folder", folder_value=folder_id,
            filename="moveme.pdf",
        )
        file_id = body["file_id"]
        assert body["folder"] == "Temp"

        resp = await test_client.patch(
            f"/v1/vault/files/{file_id}",
            headers=auth_headers(),
            json={"folder": None},
        )
        assert resp.status_code == 200
        assert resp.json()["folder"] is None

    @pytest.mark.asyncio
    async def test_patch_unknown_folder_id_returns_404(self, test_client):
        body = await _upload(
            test_client, folder_field=None, folder_value=None,
            filename="noplace.pdf",
        )
        # 36-char hex string that doesn't resolve to any folder.
        bogus = "deadbeef-dead-beef-dead-beefdeadbeef"
        resp = await test_client.patch(
            f"/v1/vault/files/{body['file_id']}",
            headers=auth_headers(),
            json={"folder": bogus},
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_patch_unknown_file_returns_404(self, test_client):
        resp = await test_client.patch(
            "/v1/vault/files/does-not-exist",
            headers=auth_headers(),
            json={"folder": None},
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_patch_rejects_non_string_folder(self, test_client):
        body = await _upload(
            test_client, folder_field=None, folder_value=None,
            filename="badtype.pdf",
        )
        resp = await test_client.patch(
            f"/v1/vault/files/{body['file_id']}",
            headers=auth_headers(),
            json={"folder": 12345},
        )
        assert resp.status_code == 400


class TestExtractFolderParamUnit:
    """Direct unit tests for the helper, for fast feedback when
    extending the alias list."""

    def test_query_param_takes_precedence(self):
        from cyrenza.app_utils import extract_folder_param

        class DummyForm(dict):
            def get(self, key, default=None):
                return super().get(key, default)

        form = DummyForm({"folder": "form-value"})
        assert extract_folder_param("query-value", form) == "query-value"

    def test_falls_back_through_alias_list(self):
        from cyrenza.app_utils import extract_folder_param

        class DummyForm(dict):
            def get(self, key, default=None):
                return super().get(key, default)

        # Each spelling in turn.
        for key in ("folder", "folder_id", "folderId", "parent_folder", "parent"):
            assert extract_folder_param(None, DummyForm({key: f"v-{key}"})) == f"v-{key}"

    def test_returns_none_when_nothing_present(self):
        from cyrenza.app_utils import extract_folder_param

        class DummyForm(dict):
            def get(self, key, default=None):
                return super().get(key, default)

        assert extract_folder_param(None, DummyForm()) is None
        assert extract_folder_param("", DummyForm()) is None
        assert extract_folder_param(None, DummyForm({"folder": "   "})) is None

    def test_strips_whitespace(self):
        from cyrenza.app_utils import extract_folder_param

        class DummyForm(dict):
            def get(self, key, default=None):
                return super().get(key, default)

        assert extract_folder_param("  abc  ", DummyForm()) == "abc"
        assert extract_folder_param(None, DummyForm({"folder_id": "  xyz  "})) == "xyz"
