"""Produced-document retention is enforced before any external erasure."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from cyrenza.models import ArtifactRow, ProfessionalWorkOutputRow, ProfessionalWorkRow
from cyrenza.security.artifact_retention import purge_expired_artifacts, require_artifact_retention_release
from cyrenza.vault.storage import artifact_storage_receipt
from cyrenza.vault.trash import EvidenceRetentionError


async def seed_document(factory, *, retained=False, receipt=True):
    async with factory() as db:
        db.add(ArtifactRow(
            id="retention-document", tenant_id="test-tenant-456", workspace_id="test-ws-001",
            title="Controlled document", format="txt", storage_path="artifacts/test-tenant-456/retention-document/result.txt",
            deleted_at=datetime.now(UTC)-timedelta(days=35),
            metadata_={"storage_receipt": artifact_storage_receipt()} if receipt else {},
        ))
        if retained:
            db.add(ProfessionalWorkRow(
                id="held-work", tenant_id="test-tenant-456", workspace_id="test-ws-001",
                created_by_user_id="test-user-123", assignment_type="lender_comparison",
                title="Held comparison", purpose="Controlled fixture", legal_hold=True,
            ))
            await db.flush()
            db.add(ProfessionalWorkOutputRow(
                id="held-output", tenant_id="test-tenant-456", workspace_id="test-ws-001",
                professional_work_id="held-work", artifact_id="retention-document", artifact_version=1,
                title="Accepted comparison", format="txt", status="accepted", produced_by="assistant",
                created_by_user_id="test-user-123",
            ))
        await db.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("retained,receipt", [(True, True), (False, False)])
async def test_retained_or_unlocated_document_defers_before_blob_deletion(test_client, monkeypatch, retained, receipt):
    factory = test_client._transport.app.state.session_factory_test
    await seed_document(factory, retained=retained, receipt=receipt)
    deletion = AsyncMock(return_value=True)
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", deletion)
    async with factory() as db:
        result = await purge_expired_artifacts(db, cutoff=datetime.now(UTC)-timedelta(days=30))
        assert result == {"purged": 0, "deferred": 1}
        assert await db.get(ArtifactRow, "retention-document") is not None
    deletion.assert_not_awaited()


@pytest.mark.asyncio
async def test_partial_document_erasure_retries_main_and_previews(test_client, monkeypatch):
    factory = test_client._transport.app.state.session_factory_test
    await seed_document(factory)
    deletion = AsyncMock(side_effect=[True, RuntimeError("controlled preview outage")])
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", deletion)
    cutoff = datetime.now(UTC)-timedelta(days=30)
    async with factory() as db:
        assert await purge_expired_artifacts(db, cutoff=cutoff) == {"purged": 0, "deferred": 1}
        assert await db.get(ArtifactRow, "retention-document") is not None
    deletion.side_effect = None
    deletion.return_value = True
    async with factory() as db:
        assert await purge_expired_artifacts(db, cutoff=cutoff) == {"purged": 1, "deferred": 0}
        assert await db.get(ArtifactRow, "retention-document") is None
    assert [call.args[0] for call in deletion.await_args_list][-3:] == [
        "artifacts/test-tenant-456/retention-document/result.txt",
        "artifacts/test-tenant-456/retention-document/preview.png",
        "artifacts/test-tenant-456/retention-document/preview.txt",
    ]
    assert all(call.kwargs["backend"] == "local" for call in deletion.await_args_list)


@pytest.mark.asyncio
async def test_artifact_lineage_prevents_erasure(test_client):
    factory = test_client._transport.app.state.session_factory_test
    await seed_document(factory)
    async with factory() as db:
        db.add(ArtifactRow(id="dependent-version", tenant_id="test-tenant-456", workspace_id="test-ws-001",
            title="Revision", format="txt", storage_path="controlled/revision.txt", parent_artifact_id="retention-document"))
        await db.commit()
        artifact = await db.get(ArtifactRow, "retention-document")
        with pytest.raises(EvidenceRetentionError, match="retained output"):
            await require_artifact_retention_release(db, artifact)


@pytest.mark.asyncio
async def test_held_artifact_cannot_be_hidden_through_delete_endpoint(test_client):
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    await seed_document(factory, retained=True)
    async with factory() as db:
        artifact = await db.get(ArtifactRow, "retention-document")
        artifact.deleted_at = None
        await db.commit()
    result = await test_client.delete("/v1/artifacts/retention-document", headers=auth_headers())
    assert result.status_code == 409
    async with factory() as db:
        assert (await db.get(ArtifactRow, "retention-document")).deleted_at is None


@pytest.mark.asyncio
async def test_unknown_account_document_location_defers_before_irreversible_start(test_client, monkeypatch):
    from cyrenza.models import UserRow
    from cyrenza.security.data_purge import PurgeDeferredError, execute_data_purge
    from tests.test_account_purge_retention import seed

    factory = test_client._transport.app.state.session_factory_test
    await seed(factory)
    async with factory() as db:
        (await db.get(ArtifactRow, "preserve-output")).metadata_ = {}
        await db.commit()
    deletion = AsyncMock()
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", deletion)
    async with factory() as db:
        with pytest.raises(PurgeDeferredError, match="storage provenance"):
            await execute_data_purge("departing", "purge-firm", db)
        assert (await db.get(UserRow, "departing")).deletion_started_at is None
    deletion.assert_not_awaited()
