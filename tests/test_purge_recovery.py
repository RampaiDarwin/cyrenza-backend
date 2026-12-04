"""Deletion recovery must retain ownership and never commit a cancelled purge."""
import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import update

from cyrenza.models import ArtifactRow, GdprPurgeLockRow, MemoryRow, UserRow, VaultFileRow
from cyrenza.security import data_purge, purge_lock
from tests.test_account_purge_retention import seed


@pytest.mark.asyncio
async def test_expired_purge_owner_cannot_release_or_renew_successor(db_session):
    first = await purge_lock.acquire_purge_lock(db_session, "user", tenant_id="firm")
    assert isinstance(first, str)
    await db_session.execute(update(GdprPurgeLockRow).where(GdprPurgeLockRow.user_id == "user").values(
        lease_expires_at=datetime.now(UTC)-timedelta(seconds=1)))
    await db_session.commit()
    second = await purge_lock.acquire_purge_lock(db_session, "user", tenant_id="firm")
    assert second and first != second
    assert not await purge_lock.renew_purge_lock(db_session, "user", tenant_id="firm", owner_token=first)
    assert not await purge_lock.release_purge_lock(db_session, "user", tenant_id="firm", owner_token=first)
    await db_session.commit()
    assert await purge_lock.is_purge_in_progress(db_session, "user", tenant_id="firm")
    assert await purge_lock.renew_purge_lock(db_session, "user", tenant_id="firm", owner_token=second)
    await db_session.commit()


@pytest.mark.asyncio
async def test_unknown_purge_state_is_not_permission_to_upload():
    db = AsyncMock()
    db.execute.side_effect = ConnectionError("synthetic outage")
    with pytest.raises(purge_lock.PurgeCoordinationError):
        await purge_lock.is_purge_in_progress(db, "user", tenant_id="firm")


@pytest.mark.asyncio
async def test_provider_failure_retains_rows_for_retry_and_blocks_late_cancellation(test_client, monkeypatch):
    factory = test_client._transport.app.state.session_factory_test
    await seed(factory)
    blobs = AsyncMock(return_value=True)
    vectors = AsyncMock(side_effect=RuntimeError("synthetic vector outage"))
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", blobs)
    monkeypatch.setattr("cyrenza.rag.vector_store.get_vector_store",
                        AsyncMock(return_value=SimpleNamespace(delete_by_source=vectors)))
    async with factory() as db:
        with pytest.raises(RuntimeError, match="vector"):
            await data_purge.execute_data_purge("departing", "purge-firm", db)
    async with factory() as db:
        assert await db.get(ArtifactRow, "preserve-output") is not None
        assert await db.get(VaultFileRow, "preserve-file") is not None
        assert await db.get(UserRow, "departing") is not None
        assert await purge_lock.is_purge_in_progress(db, "departing", tenant_id="purge-firm")
        with pytest.raises(data_purge.PurgeDeferredError, match="started"):
            await data_purge.cancel_data_purge("departing", "purge-firm", db)
    vectors.side_effect = None
    vectors.return_value = 0
    async with factory() as db:
        assert (await data_purge.execute_data_purge("departing", "purge-firm", db))["user"] == 1
    async with factory() as db:
        assert await db.get(UserRow, "departing") is None
        assert await db.get(VaultFileRow, "preserve-file") is None


@pytest.mark.asyncio
async def test_cancellation_rolls_back_before_releasing_lease(test_client, monkeypatch):
    factory = test_client._transport.app.state.session_factory_test
    await seed(factory)
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", AsyncMock(return_value=True))
    monkeypatch.setattr("cyrenza.rag.vector_store.get_vector_store",
        AsyncMock(return_value=SimpleNamespace(delete_by_source=AsyncMock(side_effect=asyncio.CancelledError()))))
    async with factory() as db:
        with pytest.raises(asyncio.CancelledError):
            await data_purge.execute_data_purge("departing", "purge-firm", db)
    async with factory() as db:
        assert await db.get(ArtifactRow, "preserve-output") is not None
        assert await db.get(VaultFileRow, "preserve-file") is not None
        assert await db.get(UserRow, "departing") is not None


@pytest.mark.asyncio
async def test_early_cancellation_and_waiting_period_remain_real(test_client):
    factory = test_client._transport.app.state.session_factory_test
    await seed(factory, with_file=False)
    async with factory() as db:
        await data_purge.cancel_data_purge("departing", "purge-firm", db)
        await db.commit()
        assert (await db.get(UserRow, "departing")).status == "active"
        with pytest.raises(data_purge.PurgeDeferredError):
            await data_purge.execute_data_purge("departing", "purge-firm", db)


@pytest.mark.asyncio
async def test_profile_edits_cannot_remove_started_cleanup_or_reactivate_account(test_client):
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    await seed(factory, with_file=False)
    async with factory() as db:
        user = await db.get(UserRow, "departing")
        user.deletion_started_at = datetime.now(UTC)
        await db.commit()
    headers = auth_headers(user_id="departing", tenant_id="purge-firm")
    edited = await test_client.put("/v1/users/me", headers=headers,
        json={"profile": {"_account_cleanup_started_at": None, "deletion_started_at": None}})
    assert edited.status_code == 403, edited.text
    cancelled = await test_client.post("/v1/users/me/cancel-deletion", headers=headers)
    assert cancelled.status_code == 409
    async with factory() as db:
        user = await db.get(UserRow, "departing")
        assert user.deletion_started_at is not None and user.status == "deletion_pending"


@pytest.mark.asyncio
async def test_account_memory_deletion_waits_for_searchable_copy_removal(test_client, monkeypatch):
    factory = test_client._transport.app.state.session_factory_test
    await seed(factory, with_file=False)
    async with factory() as db:
        db.add(MemoryRow(id="personal-memory", tenant_id="purge-firm", workspace_id="purge-space",
                         user_id="departing", content="Controlled private correction"))
        await db.commit()
    delete_memories = AsyncMock(side_effect=RuntimeError("memory index unavailable"))
    monkeypatch.setattr("cyrenza.rag.vector_store.get_vector_store", AsyncMock(
        return_value=SimpleNamespace(delete_user_memories=delete_memories)))
    async with factory() as db:
        with pytest.raises(RuntimeError, match="memory index"):
            await data_purge.execute_data_purge("departing", "purge-firm", db)
    async with factory() as db:
        assert await db.get(MemoryRow, "personal-memory") is not None
        assert await db.get(UserRow, "departing") is not None
    delete_memories.side_effect = None
    delete_memories.return_value = 1
    async with factory() as db:
        assert (await data_purge.execute_data_purge("departing", "purge-firm", db))["user"] == 1
    delete_memories.assert_awaited_with("purge-firm", "departing")
