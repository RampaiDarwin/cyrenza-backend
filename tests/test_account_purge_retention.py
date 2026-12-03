"""Account deletion must stop before irreversible work when records are retained."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cyrenza.models import (
    ArtifactRow,
    CollectionRow,
    ConversationRow,
    ProfessionalWorkRow,
    TenantRow,
    UserRow,
    VaultFileRow,
    WorkspaceRow,
)
from cyrenza.security import data_purge


@pytest.fixture(autouse=True)
def no_external_cleanup(monkeypatch):
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", AsyncMock(return_value=True))
    monkeypatch.setattr("cyrenza.rag.vector_store.get_vector_store",
                        AsyncMock(return_value=SimpleNamespace(delete_by_source=AsyncMock(return_value=0))))


async def seed(factory, *, shared=False, retained=False, with_file=True):
    from cyrenza.vault.storage import artifact_storage_receipt
    async with factory() as db:
        db.add(TenantRow(id="purge-firm", name="Purge fixture", slug="purge-firm"))
        await db.flush()
        db.add(UserRow(id="departing", tenant_id="purge-firm", email="departing@example.test",
                      role="user", status="deletion_pending",
                      deletion_requested_at=datetime.now(UTC)-timedelta(days=31)))
        await db.flush()
        db.add(WorkspaceRow(id="purge-space", tenant_id="purge-firm", owner_id="departing",
                            name="Controlled", slug="controlled", is_personal=not shared))
        await db.flush()
        if with_file:
            db.add(VaultFileRow(id="preserve-file", tenant_id="purge-firm", workspace_id="purge-space",
                               owner_id="departing", filename="retained.txt", storage_path="controlled",
                               document_type="txt", size_bytes=20, status="ready", security_status="clean"))
            db.add(ConversationRow(id="purge-conversation", tenant_id="purge-firm", workspace_id="purge-space",
                                   user_id="departing", title="Controlled conversation"))
            await db.flush()
            db.add(ArtifactRow(id="preserve-output", tenant_id="purge-firm", workspace_id="purge-space",
                               conversation_id="purge-conversation", title="Retained output", format="docx",
                               storage_path="controlled.docx", metadata_={"storage_receipt": artifact_storage_receipt()}))
        if retained:
            db.add(ProfessionalWorkRow(id="retained-work", tenant_id="purge-firm", workspace_id="purge-space",
                created_by_user_id="departing", assignment_type="lender_comparison", title="Retained comparison",
                purpose="Controlled fixture", legal_hold=True))
        await db.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("shared,retained", [(True,False),(False,True)])
async def test_account_purge_defers_before_any_external_deletion(test_client, monkeypatch, shared, retained):
    factory = test_client._transport.app.state.session_factory_test
    await seed(factory, shared=shared, retained=retained)
    blob = AsyncMock()
    vectors = AsyncMock(return_value=SimpleNamespace(delete_by_source=AsyncMock()))
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", blob)
    monkeypatch.setattr("cyrenza.rag.vector_store.get_vector_store", vectors)
    async with factory() as db:
        with pytest.raises(data_purge.PurgeDeferredError):
            await data_purge.execute_data_purge("departing", "purge-firm", db)
    blob.assert_not_awaited()
    vectors.assert_not_awaited()
    async with factory() as db:
        assert await db.get(VaultFileRow,"preserve-file") is not None
        assert await db.get(ArtifactRow,"preserve-output") is not None
        assert (await db.get(UserRow,"departing")).status == "deletion_pending"


@pytest.mark.asyncio
async def test_empty_personal_account_can_be_removed_without_touching_other_people(test_client):
    factory = test_client._transport.app.state.session_factory_test
    await seed(factory, with_file=False)
    async with factory() as db:
        db.add(CollectionRow(id="private-continuity", tenant_id="purge-firm",
            workspace_id="purge-space", owner_id="departing", name="General CRE work"))
        await db.commit()
    async with factory() as db:
        result = await data_purge.execute_data_purge("departing", "purge-firm", db)
        assert result["user"] == 1
        assert result["collections"] == 1
    async with factory() as db:
        assert await db.get(UserRow,"departing") is None
        assert await db.get(WorkspaceRow,"purge-space") is None
        assert await db.get(CollectionRow,"private-continuity") is None
        assert await db.get(UserRow,"test-user-123") is not None


@pytest.mark.asyncio
async def test_pending_metering_survives_account_cleanup_until_disposition(test_client,monkeypatch):
    from cyrenza.models import UsageEventRow

    factory = test_client._transport.app.state.session_factory_test
    await seed(factory,with_file=False)
    async with factory() as db:
        db.add(UsageEventRow(tenant_id="purge-firm",user_id="departing",event_type="agent_run",
            metadata_={"stripe_metering":{"state":"pending"}}))
        await db.commit()
        with pytest.raises(data_purge.PurgeDeferredError,match="billing"):
            await data_purge.execute_data_purge("departing","purge-firm",db)
        assert (await db.get(UserRow,"departing")).deletion_started_at is None


@pytest.mark.asyncio
async def test_retention_deferral_does_not_prevent_other_due_accounts(test_client, monkeypatch):
    factory = test_client._transport.app.state.session_factory_test
    await seed(factory, retained=True)
    async with factory() as db:
        db.add(UserRow(id="empty-departing", tenant_id="purge-firm", email="empty@example.test",
                      role="user", status="deletion_pending",
                      deletion_requested_at=datetime.now(UTC)-timedelta(days=31)))
        await db.commit()
        assert await data_purge.check_and_run_pending_purges(db) == 1
    async with factory() as db:
        assert await db.get(UserRow,"departing") is not None
        assert await db.get(UserRow,"empty-departing") is None


@pytest.mark.asyncio
async def test_personal_output_used_by_another_workspace_is_retained(test_client, monkeypatch):
    from cyrenza.models import ProfessionalWorkOutputRow

    factory = test_client._transport.app.state.session_factory_test
    await seed(factory)
    async with factory() as db:
        db.add(UserRow(id="remaining-colleague", tenant_id="purge-firm", email="remaining@example.test",
                       role="user", status="active"))
        await db.flush()
        db.add(WorkspaceRow(id="retaining-space", tenant_id="purge-firm", owner_id="remaining-colleague",
                            name="Retaining", slug="retaining", is_personal=False))
        await db.flush()
        db.add(ProfessionalWorkRow(id="retaining-work", tenant_id="purge-firm", workspace_id="retaining-space",
                                  title="Retained output", purpose="Controlled fixture", assignment_type="lender_comparison",
                                  created_by_user_id="remaining-colleague"))
        await db.flush()
        db.add(ProfessionalWorkOutputRow(id="retaining-link", tenant_id="purge-firm", workspace_id="retaining-space",
            professional_work_id="retaining-work", artifact_id="preserve-output", artifact_version=1,
            format="docx", produced_by="assistant", title="Retained output", created_by_user_id="remaining-colleague"))
        await db.commit()
    blob = AsyncMock()
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob",blob)
    async with factory() as db:
        with pytest.raises(data_purge.PurgeDeferredError):
            await data_purge.execute_data_purge("departing","purge-firm",db)
    blob.assert_not_awaited()
