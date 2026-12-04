"""Phase 4 — POST /v1/vault/files/{id}/reindex endpoint tests."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_owner_can_inspect_rejected_upload_but_not_download_it(test_client):
    from cyrenza.models import VaultFileRow
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        for suffix, owner in (("own", "test-user-123"), ("other", "someone-else")):
            session.add(VaultFileRow(
                id=f"rejected-{suffix}", tenant_id="test-tenant-456", workspace_id="test-ws-001",
                owner_id=owner, filename="document.pdf", document_type="pdf", size_bytes=100,
                storage_path=f"quarantine/{suffix}.pdf", status="rejected", security_status="rejected",
                indexing_status="failed", security_scan_error="PDF active content is not accepted: /embeddedfile",
            ))
        await session.commit()
    listed = await test_client.get("/v1/vault/files", params={"workspace_id": "test-ws-001"}, headers=auth_headers())
    assert listed.status_code == 200, listed.text
    assert [file["file_id"] for file in listed.json()["files"]] == ["rejected-own"]
    assert listed.json()["files"][0]["processing_issue"]["code"] == "embedded_content"
    detail = await test_client.get("/v1/vault/files/rejected-own", headers=auth_headers())
    assert detail.status_code == 200, detail.text
    assert detail.json()["processing_issue"]["recovery"] == "replace"
    assert (await test_client.get("/v1/vault/files/rejected-other", headers=auth_headers())).status_code == 404
    for endpoint in ("download", "signed-url"):
        denied = await test_client.get(f"/v1/vault/files/rejected-own/{endpoint}", headers=auth_headers())
        assert denied.status_code in {403, 404, 409}, denied.text


@pytest.mark.asyncio
async def test_exact_source_metadata_can_open_retained_older_version(test_client):
    from cyrenza.models import VaultFileRow
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(VaultFileRow(id="retained-source-v1", tenant_id="test-tenant-456", workspace_id="test-ws-001",
            owner_id="test-user-123", filename="Proposal.pdf", document_type="pdf", size_bytes=100,
            storage_path="original.pdf", status="ready", security_status="clean", version=1, is_latest=False))
        await session.commit()
    response = await test_client.get("/v1/vault/files/retained-source-v1", headers=auth_headers())
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 1 and not response.json()["is_latest"]


class TestReindexEndpointAuth:
    def test_endpoint_is_defined(self):
        """Source-level check — regression insurance if someone removes it."""
        from pathlib import Path

        src = Path("cyrenza/routers/vault.py").read_text()
        assert "@router.post(\"/vault/files/{file_id}/reindex\")" in src
        assert "Only tenant admins or the owner can reindex vault files" in src

    def test_admin_check_rejects_member_role(self):
        """Confirm the role gate logic covers the common role names."""
        from pathlib import Path

        src = Path("cyrenza/routers/vault.py").read_text()
        # The check should use the same pattern the other privileged writes use.
        # Loose match — admin + owner must both appear in the auth check.
        start = src.index("reindex_vault_file")
        body = src[start : start + 2000]
        assert '"admin"' in body and '"owner"' in body


class TestReindexEndpointBehavior:
    """Exercise the endpoint handler logic directly, bypassing HTTP."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("rejected", [False, True])
    async def test_reindex_resets_status_and_schedules(self, db_session, seed_storage_identity, rejected):
        from cyrenza.app_deps import AuthContext
        from cyrenza.models import PendingIngestionRow, VaultFileRow
        from cyrenza.routers.vault import reindex_vault_file

        # The reindex handler now enforces workspace membership
        # (require_workspace_member, min_role=editor). The caller below is a
        # tenant admin — which bypasses the member check — but the workspace
        # must still EXIST and belong to the tenant, else the gate 404s
        # ("Workspace not found") before the bypass applies. Seed it.
        await seed_storage_identity(db_session,tenant_id="t1",user_id="u1",workspace_id="w1")

        # Seed a failed file.
        file_id = str(uuid.uuid4())
        file_row = VaultFileRow(
            id=file_id,
            tenant_id="t1",
            workspace_id="w1",
            filename="broken.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path="vault/t1/w1/x/broken.pdf",
            owner_id="u1",
            is_indexed=False,
            indexing_status="failed",
            indexing_error="prior failure",
            status="rejected" if rejected else "ready",
            security_status="rejected" if rejected else "clean",
            security_scan_error="PDF active content is not accepted: /openaction" if rejected else None,
        )
        db_session.add(file_row)
        await db_session.commit()

        auth = AuthContext(
            user_id="u1",
            tenant_id="t1",
            role="admin",
        )

        # Patch the background ingestion task so we can observe the schedule
        # without actually running it.
        #
        # The reindex handler schedules ingestion via
        #   from cyrenza.vault.ingestion_task import ingest_vault_file
        #   _spawn_task("vault_ingest_file", ingest_vault_file(pending_id=...))
        # (local import at call time). The old patch target
        # ``cyrenza.app._ingest_vault_file`` no longer exists — the function
        # was renamed ``_ingest_vault_file`` -> ``ingest_vault_file`` and
        # lives in ``cyrenza.vault.ingestion_task``. Patch it there so the
        # call-time ``from ... import`` resolves to the fake.
        scheduled: list[str] = []

        async def _fake_ingest(pending_id: str):
            scheduled.append(pending_id)

        with patch("cyrenza.vault.ingestion_task.ingest_vault_file", new=_fake_ingest), \
             patch("cyrenza.rag.vector_store.get_vector_store",
                   new=AsyncMock(return_value=MagicMock(
                       delete_by_source=AsyncMock(return_value=0),
                   ))):
            result = await reindex_vault_file(
                file_id=file_id, auth=auth, session=db_session,
            )
            repeated = await reindex_vault_file(
                file_id=file_id, auth=auth, session=db_session,
            )

        assert result.indexing_status == "pending"
        assert result.file_id == file_id
        assert result.pending_id
        assert repeated.pending_id == result.pending_id

        # File status flipped.
        await db_session.refresh(file_row)
        assert file_row.indexing_status == "pending"
        assert file_row.is_indexed is False
        assert file_row.indexing_error is None
        assert file_row.status == ("quarantined" if rejected else "ready")
        assert file_row.security_status == ("pending" if rejected else "clean")
        assert file_row.security_scan_error is None

        # PendingIngestionRow created.
        from sqlalchemy import select
        stmt = select(PendingIngestionRow).where(
            PendingIngestionRow.file_id == file_id
        )
        pendings = (await db_session.execute(stmt)).scalars().all()
        assert len(pendings) == 1

    @pytest.mark.asyncio
    async def test_reindex_404_for_other_tenant(self, db_session):
        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.models import VaultFileRow
        from cyrenza.routers.vault import reindex_vault_file

        file_id = str(uuid.uuid4())
        file_row = VaultFileRow(
            id=file_id,
            tenant_id="tenant-A",
            workspace_id="w1",
            filename="x.pdf",
            document_type="pdf",
            size_bytes=10,
            storage_path="vault/tenant-A/w1/x/x.pdf",
            owner_id="u1",
        )
        db_session.add(file_row)
        await db_session.commit()

        auth = AuthContext(
            user_id="u1",
            tenant_id="tenant-B",  # Different tenant!
            role="admin",
        )

        with pytest.raises(HTTPException) as exc:
            await reindex_vault_file(
                file_id=file_id, auth=auth, session=db_session,
            )
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_reindex_forbidden_for_member_role(self, db_session):
        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.models import VaultFileRow
        from cyrenza.routers.vault import reindex_vault_file

        file_id = str(uuid.uuid4())
        file_row = VaultFileRow(
            id=file_id,
            tenant_id="t1",
            workspace_id="w1",
            filename="x.pdf",
            document_type="pdf",
            size_bytes=10,
            storage_path="vault/t1/w1/x/x.pdf",
            owner_id="u1",
        )
        db_session.add(file_row)
        await db_session.commit()

        auth = AuthContext(
            user_id="u1",
            tenant_id="t1",
            role="member",  # not admin/owner
        )

        with pytest.raises(HTTPException) as exc:
            await reindex_vault_file(
                file_id=file_id, auth=auth, session=db_session,
            )
        assert exc.value.status_code == 403
