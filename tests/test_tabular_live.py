"""An open table receives committed-change signals, never a second narrator."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cyrenza.cre.tabular_live import CHANNEL, TabularNotifications, table_change_frames, table_topic


class Connection:
    def __init__(self):
        self.closed = False
        self.listener = None
        self.terminated = None

    async def fetchval(self, query):
        return 8

    async def add_listener(self, channel, callback):
        assert channel == CHANNEL
        self.listener = callback

    def add_termination_listener(self, callback):
        self.terminated = callback

    def is_closed(self):
        return self.closed

    async def close(self):
        self.closed = True
        if self.terminated:
            self.terminated(self)

    def notify(self, tenant="tenant", table="table"):
        self.listener(self, 1, CHANNEL, table_topic(tenant, table))


@pytest.fixture
def listener(monkeypatch):
    connection = Connection()
    connect = AsyncMock(return_value=connection)
    monkeypatch.setattr("cyrenza.cre.tabular_live.asyncpg.connect", connect)
    return TabularNotifications("postgresql://localhost/controlled"), connection, connect


@pytest.mark.asyncio
async def test_live_table_starts_with_resync_and_coalesces_changes_without_polling(listener):
    hub, connection, connect = listener
    frames = table_change_frames(hub, tenant_id="tenant", tabular_id="table", heartbeat_seconds=0.01)
    first = await anext(frames)
    assert b'event: tabular_changed' in first and b'"tabular_id": "table"' in first
    for _ in range(10000):
        connection.notify()
    assert len(hub._subscribers[table_topic("tenant", "table")]) == 1
    assert b'event: tabular_changed' in await anext(frames)
    connection.notify(tenant="different-firm")
    assert await anext(frames) == b"event: ping\ndata: {}\n\n"
    connect.assert_awaited_once()
    await frames.aclose()
    assert connection.closed and not hub._subscribers


@pytest.mark.asyncio
async def test_views_share_one_listener_and_last_disconnect_releases_it(listener):
    hub, connection, connect = listener
    a = table_change_frames(hub, tenant_id="tenant", tabular_id="table")
    b = table_change_frames(hub, tenant_id="tenant", tabular_id="table")
    await anext(a)
    await anext(b)
    connect.assert_awaited_once()
    await a.aclose()
    assert not connection.closed
    connection.notify()
    assert b'tabular_changed' in await anext(b)
    await b.aclose()
    assert connection.closed


@pytest.mark.asyncio
async def test_listener_loss_is_explicit_and_next_connection_resyncs(listener, monkeypatch):
    hub, connection, _ = listener
    frames = table_change_frames(hub, tenant_id="tenant", tabular_id="table")
    await anext(frames)
    await connection.close()
    error = await anext(frames)
    assert b'TABULAR_UPDATES_UNAVAILABLE' in error and b'"recoverable": true' in error
    with pytest.raises(StopAsyncIteration):
        await anext(frames)
    replacement = Connection()
    monkeypatch.setattr("cyrenza.cre.tabular_live.asyncpg.connect", AsyncMock(return_value=replacement))
    frames = table_change_frames(hub, tenant_id="tenant", tabular_id="table")
    assert b'tabular_changed' in await anext(frames)
    await frames.aclose()


@pytest.mark.asyncio
async def test_missing_commit_triggers_cannot_masquerade_as_live(listener):
    hub, connection, _ = listener
    connection.fetchval = AsyncMock(return_value=0)
    frames = table_change_frames(hub, tenant_id="tenant", tabular_id="table")
    assert b'TABULAR_UPDATES_UNAVAILABLE' in await anext(frames)
    await frames.aclose()
    assert connection.closed


@pytest.mark.asyncio
async def test_listener_error_survives_public_authorization_guard(test_client, listener):
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.routers.cre_tabular import live_tabular_updates
    from tests.test_api_cre_tabular import _assistant_table

    table = await _assistant_table(test_client, deal_id=None, title="Comparison", row_subject_type="loan_proposal")
    app = test_client._transport.app
    app.state.tabular_notifications, connection, _ = listener
    connection.fetchval = AsyncMock(return_value=0)
    async with app.state.session_factory_test() as db:
        response = await live_tabular_updates(table, SimpleNamespace(app=app),
            AuthContext(tenant_id="test-tenant-456", user_id="test-user-123", role="user"), db)
    output = b"".join([frame async for frame in response.generator])
    assert b"TABULAR_UPDATES_UNAVAILABLE" in output
    assert b"tabular_changed" not in output and b"message_stop" not in output


@pytest.mark.asyncio
async def test_table_subscription_rechecks_revocation_and_cleans_up(test_client, listener):
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.models import UserRow
    from cyrenza.routers.cre_tabular import live_tabular_updates
    from tests.test_api_cre_tabular import _assistant_table

    table = await _assistant_table(test_client, deal_id=None, title="Live comparison", row_subject_type="loan_proposal")
    app = test_client._transport.app
    app.state.tabular_notifications, connection, _ = listener
    factory = app.state.session_factory_test
    async with factory() as db:
        response = await live_tabular_updates(table, SimpleNamespace(app=app),
            AuthContext(tenant_id="test-tenant-456", user_id="test-user-123", role="user"), db)
    frames = response.generator
    assert b'tabular_changed' in await anext(frames)
    async with factory() as db:
        user = await db.get(UserRow, "test-user-123")
        user.status = "suspended"
        await db.commit()
    connection.notify("test-tenant-456", table)
    assert b'ACCESS_REVOKED' in await anext(frames)
    with pytest.raises(StopAsyncIteration):
        await anext(frames)
    assert connection.closed


@pytest.mark.asyncio
async def test_slow_cell_does_not_hold_completed_cell_and_early_stop_cancels_calls():
    from cyrenza.cre.tabular import _cell_results_as_completed

    cancelled = asyncio.Event()

    async def slow():
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    async def fast():
        return "completed-cell", {"value": 135000}

    async with _cell_results_as_completed([slow(), fast()]) as results:
        assert await asyncio.wait_for(anext(results), 1) == ("completed-cell", {"value": 135000})
    assert cancelled.is_set()
