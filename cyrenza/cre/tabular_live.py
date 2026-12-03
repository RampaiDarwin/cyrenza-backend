"""Commit-driven invalidation of open Tabular results, not another result store.

PostgreSQL commits are authoritative. NOTIFY contains only a routing digest;
one connection fans it out to bounded, coalescing subscriber events. Every
subscription starts with a resync so reconnect never depends on replaying
lost notifications. The existing grid supplies authorized values and sources.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager

import asyncpg  # type: ignore[import-untyped]
from sqlalchemy.engine import make_url

CHANNEL = "cyrenza_tabular_changed"


def table_topic(tenant_id: str, tabular_id: str) -> str:
    # Correlation only, not an authorization token or a security digest.
    return hashlib.md5(f"{tenant_id}:{tabular_id}".encode(), usedforsecurity=False).hexdigest()


class TabularNotifications:
    """One database listener for the service's currently open table views."""

    def __init__(self, database_url: str):
        self._url = make_url(database_url)
        self._connection = None
        self._lock = asyncio.Lock()
        self._subscribers: dict[str, set[asyncio.Event]] = defaultdict(set)

    def _notified(self, connection, _pid, _channel, payload):
        if connection is self._connection:
            for subscriber in self._subscribers.get(payload, ()):
                subscriber.set()

    def _terminated(self, connection):
        if connection is self._connection:
            for subscribers in self._subscribers.values():
                for subscriber in subscribers:
                    subscriber.set()

    @asynccontextmanager
    async def subscribe(self, tenant_id: str, tabular_id: str):
        topic = table_topic(tenant_id, tabular_id)
        changed = asyncio.Event()
        async with self._lock:
            if self._connection is None or self._connection.is_closed():
                if not self._url.drivername.startswith("postgresql"):
                    raise RuntimeError("Live Tabular requires PostgreSQL")
                connection = await asyncpg.connect(
                    self._url.set(drivername="postgresql").render_as_string(hide_password=False),
                    timeout=10,
                )
                try:
                    installed = await connection.fetchval("""
                        SELECT count(*) FROM pg_trigger
                        WHERE tgfoid = to_regproc('notify_tabular_change')
                          AND NOT tgisinternal AND tgenabled <> 'D'
                    """)
                    if installed != 8:
                        raise RuntimeError("Tabular commit notifications are not installed")
                    await connection.add_listener(CHANNEL, self._notified)
                    connection.add_termination_listener(self._terminated)
                except BaseException:
                    await connection.close()
                    raise
                self._connection = connection
            connection = self._connection
            self._subscribers[topic].add(changed)
        try:
            yield connection, changed
        finally:
            async with self._lock:
                self._subscribers[topic].discard(changed)
                if not self._subscribers[topic]:
                    del self._subscribers[topic]
                if not self._subscribers and self._connection is not None:
                    connection, self._connection = self._connection, None
                    await connection.close()

    async def close(self):
        async with self._lock:
            if self._connection is not None:
                connection = self._connection
                await connection.close()
                self._connection = None


async def table_change_frames(notifications, *, tenant_id, tabular_id, heartbeat_seconds=5):
    """No model calls, percentages, run IDs or prose are emitted here."""
    from cyrenza.pipeline.sse_accumulator import sse_frame

    sequence = 0
    connection_id = uuid.uuid4().hex
    try:
        async with notifications.subscribe(tenant_id, tabular_id) as (connection, changed):
            # Subscribe BEFORE the initial refresh: no snapshot/listen gap.
            while True:
                if connection.is_closed():
                    raise ConnectionError("Tabular notification connection closed")
                sequence += 1
                yield sse_frame("tabular_changed", f"{connection_id}:{sequence}", json.dumps({"tabular_id": tabular_id}))
                while not changed.is_set():
                    try:
                        await asyncio.wait_for(changed.wait(), timeout=heartbeat_seconds)
                    except TimeoutError:
                        # A keepalive also rechecks authorization in the outer
                        # guard. It is NOT a timed query/refresh of table data.
                        yield b"event: ping\ndata: {}\n\n"
                changed.clear()
    except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError, RuntimeError):
        yield sse_frame("stream_error", f"{connection_id}:error", json.dumps({
            "error_code": "TABULAR_UPDATES_UNAVAILABLE",
            "error_message": "Live table updates were interrupted. Reconnect to retrieve the current table.",
            "recoverable": True,
        }))
