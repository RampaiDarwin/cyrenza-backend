"""Connector dispatch must stop on uncertain or lost exclusive ownership."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from cyrenza.connectors import sync_engine


@pytest.mark.asyncio
async def test_lock_outage_never_falls_back_to_process_local_ownership(monkeypatch):
    cache = AsyncMock()
    cache.set.side_effect = ConnectionError("synthetic outage")
    monkeypatch.setattr("cyrenza.db.get_redis", lambda: cache)
    with pytest.raises(sync_engine.ConnectorLockUnavailableError):
        await sync_engine._acquire_sync_lock("connector")


@pytest.mark.asyncio
async def test_each_acquisition_has_a_unique_owner_and_release_compares_it(monkeypatch):
    cache = AsyncMock()
    cache.set.return_value = True
    cache.eval.return_value = 0
    monkeypatch.setattr("cyrenza.db.get_redis", lambda: cache)
    first = await sync_engine._acquire_sync_lock("connector")
    second = await sync_engine._acquire_sync_lock("connector")
    assert isinstance(first, str) and first != second
    await sync_engine._release_sync_lock("connector", first)
    assert cache.eval.call_args.args[-1] == first
    assert "get" in cache.eval.call_args.args[0] and "del" in cache.eval.call_args.args[0]
    cache.delete.assert_not_awaited()
    assert not await sync_engine._renew_sync_lock("connector", first)


@pytest.mark.asyncio
async def test_lease_loss_cancels_sync_and_releases_only_its_own_token(monkeypatch):
    stopped = asyncio.Event()
    async def waiting(*args, **kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()
    monkeypatch.setattr(sync_engine, "_run_connector_sync", waiting)
    monkeypatch.setattr(sync_engine, "_renew_sync_lock", AsyncMock(side_effect=[True, False]))
    release = AsyncMock()
    monkeypatch.setattr(sync_engine, "_release_sync_lock", release)
    with pytest.raises(sync_engine.ConnectorLockUnavailableError):
        await asyncio.wait_for(sync_engine._execute_connector_sync(
            "connector", sync_log_id="job", lock_token="owner-a", renew_interval=0.01), timeout=1)
    assert stopped.is_set()
    release.assert_awaited_once_with("connector", "owner-a")


@pytest.mark.asyncio
async def test_completed_sync_stops_heartbeat_and_releases_lock(monkeypatch):
    monkeypatch.setattr(sync_engine, "_run_connector_sync", AsyncMock())
    monkeypatch.setattr(sync_engine, "_renew_sync_lock", AsyncMock(return_value=True))
    release = AsyncMock()
    monkeypatch.setattr(sync_engine, "_release_sync_lock", release)
    await sync_engine._execute_connector_sync("connector", sync_log_id="job", lock_token="owner-a")
    release.assert_awaited_once_with("connector", "owner-a")


@pytest.mark.asyncio
async def test_expired_dispatch_cannot_start_writing(monkeypatch):
    run, release = AsyncMock(), AsyncMock()
    monkeypatch.setattr(sync_engine, "_run_connector_sync", run)
    monkeypatch.setattr(sync_engine, "_release_sync_lock", release)
    monkeypatch.setattr(sync_engine, "_renew_sync_lock", AsyncMock(return_value=False))
    with pytest.raises(sync_engine.ConnectorLockUnavailableError):
        await sync_engine._execute_connector_sync("connector", sync_log_id="job", lock_token="expired")
    run.assert_not_awaited()
    release.assert_awaited_once_with("connector", "expired")


@pytest.mark.asyncio
async def test_each_sync_check_recovers_unfinished_imports(test_client, monkeypatch):
    from cyrenza import db

    factory = test_client._transport.app.state.session_factory_test
    monkeypatch.setattr(db, "_worker_session_factory", factory)
    recovery = AsyncMock(return_value=0)
    monkeypatch.setattr(sync_engine, "recover_interrupted_connector_syncs", recovery)
    await sync_engine._check_and_sync()
    recovery.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_recovery_does_not_reset_live_receipts_or_starve_later_imports(test_client, monkeypatch):
    from datetime import UTC, datetime

    from sqlalchemy import select

    from cyrenza import db
    from cyrenza.models import ConnectorConfigRow, ConnectorSyncLogRow

    factory = test_client._transport.app.state.session_factory_test
    monkeypatch.setattr(db, "_worker_session_factory", factory)
    async with factory() as session:
        for identifier in ("live", "waiting"):
            session.add(ConnectorConfigRow(id=identifier, tenant_id="test-tenant-456",
                workspace_id="test-ws-001", created_by="test-user-123", connector_type=identifier))
        await session.flush()
        for index in range(102):
            session.add(ConnectorSyncLogRow(id=f"job-{index:03}", tenant_id="test-tenant-456",
                connector_id="live" if index < 101 else "waiting",
                started_at=datetime.now(UTC), status="processing" if index < 101 else "queued"))
        await session.commit()
    lock = AsyncMock(side_effect=lambda identifier: None if identifier == "live" else "token")
    monkeypatch.setattr(sync_engine, "_acquire_sync_lock", lock)
    dispatched = []
    def spawn(name, coroutine):
        dispatched.append(name)
        coroutine.close()
    monkeypatch.setattr("cyrenza.observability.task_manager.spawn", spawn)
    assert await sync_engine.recover_interrupted_connector_syncs() == 1
    assert dispatched == ["connector_sync_recovery:waiting"]
    async with factory() as session:
        statuses = (await session.scalars(select(ConnectorSyncLogRow.status).order_by(ConnectorSyncLogRow.id))).all()
        assert statuses == ["processing"] * 101 + ["queued"]


@pytest.mark.real_redis
@pytest.mark.asyncio
async def test_real_redis_expired_owner_cannot_release_or_renew_successor(monkeypatch):
    import os
    import uuid

    from redis.asyncio import Redis

    url = os.environ.get("CYRENZA_TEST_REDIS_URL")
    if not url:
        pytest.skip("Explicit disposable Redis URL required")
    cache = Redis.from_url(url, decode_responses=True)
    monkeypatch.setattr("cyrenza.db.get_redis", lambda: cache)
    identifier = "isolated-lock-test-" + uuid.uuid4().hex
    key = f"connector:lock:{identifier}"
    try:
        first = await sync_engine._acquire_sync_lock(identifier)
        assert first is not None
        assert await sync_engine._acquire_sync_lock(identifier) is None
        await cache.delete(key)  # Only the unique lock created by this test.
        second = await sync_engine._acquire_sync_lock(identifier)
        assert second is not None and second != first
        await sync_engine._release_sync_lock(identifier, first)
        assert await cache.get(key) == second
        assert not await sync_engine._renew_sync_lock(identifier, first)
        assert await sync_engine._renew_sync_lock(identifier, second, ttl=120)
        assert await cache.ttl(key) > 100
        await sync_engine._release_sync_lock(identifier, second)
        assert await cache.get(key) is None
    finally:
        await cache.delete(key)
        await cache.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["success", "partial", "selected", "scope_changed", "disconnected"])
async def test_sync_watermark_never_skips_partial_selected_or_inflight_changes(test_client, monkeypatch, outcome):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from cyrenza import db
    from cyrenza.connectors.base import SyncResult
    from cyrenza.models import ConnectorConfigRow, ConnectorSyncLogRow

    factory = test_client._transport.app.state.session_factory_test
    monkeypatch.setattr(db, "_worker_session_factory", factory)
    monkeypatch.setattr(db, "get_worker_session_factory", lambda: factory)
    previous = datetime(2026, 1, 1, tzinfo=UTC)
    async with factory() as session:
        session.add(ConnectorConfigRow(id="watermark-source", tenant_id="test-tenant-456",
            workspace_id="test-ws-001", created_by="test-user-123", connector_type="google_drive",
            last_sync_at=previous, config={}))
        await session.flush()
        session.add(ConnectorSyncLogRow(id="watermark-job", connector_id="watermark-source",
            tenant_id="test-tenant-456", status="queued", started_at=previous,
            metadata_={"resource_ids": ["selected-file"] if outcome == "selected" else []}))
        await session.commit()
    observed = []
    async def sync(ctx, options):
        observed.append(options)
        if outcome in {"scope_changed", "disconnected"}:
            async with factory() as writer:
                row = await writer.get(ConnectorConfigRow, "watermark-source")
                if outcome == "scope_changed":
                    row.config = {"resource_ids": ["new-scope"]}
                else:
                    row.is_active = False
                await writer.commit()
        return SyncResult(files_synced=1, files_failed=1 if outcome == "partial" else 0)
    fake = SimpleNamespace(sync=AsyncMock(side_effect=sync))
    monkeypatch.setattr("cyrenza.connectors.registry.get_connector_registry",
        lambda: SimpleNamespace(instantiate=lambda _: fake))
    await sync_engine._run_connector_sync("watermark-source", sync_log_id="watermark-job")
    async with factory() as session:
        config = await session.get(ConnectorConfigRow, "watermark-source")
        log = await session.get(ConnectorSyncLogRow, "watermark-job")
        expected = log.started_at if outcome == "success" else previous
        assert config.last_sync_at.replace(tzinfo=UTC) == expected.replace(tzinfo=UTC)
        assert log.completed_at >= log.started_at
        assert log.status == ("partial" if outcome == "partial" else "cancelled" if outcome == "disconnected" else "success")
        if outcome == "selected":
            assert observed[0].since is None  # Explicitly requested older files must not be filtered out.
        else:
            assert observed[0].since.replace(tzinfo=UTC) == previous
    # A queued callback delivered twice does not repeat terminal imports.
    await sync_engine._run_connector_sync("watermark-source", sync_log_id="watermark-job")
    assert fake.sync.await_count == 1
