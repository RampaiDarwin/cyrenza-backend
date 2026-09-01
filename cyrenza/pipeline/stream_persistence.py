"""Incremental persistence for in-flight assistant turns.

Each long-running streaming turn writes checkpoint state to
``streaming_message_snapshots`` so the FE can recover the partial
output across tab close + reload + Redis-TTL-expiry. The hot path
calls :func:`update_snapshot` on a throttle (every ~5 seconds OR
~500 new chars) so DB load stays bounded; PostgreSQL checkpoints use
an independently committed worker transaction so a long-running chat
request cannot hide its own recovery state. Turn finalisation calls
:func:`finalize_snapshot` to flip the row to ``completed``;
mid-turn cancellation calls :func:`mark_snapshot_interrupted` for
audit + observability. A durable recovery sweep converts abandoned
``streaming`` rows to ``interrupted`` after a process exit.

All writes are best-effort. A snapshot-write failure must NEVER break
the streaming response or the canonical end-of-turn ``MessageRow``
persistence — those are the source of truth. The snapshot is a
secondary checkpoint; degraded persistence here is acceptable.

Implementation notes
--------------------
* The initial row and terminal completion remain cohesive with the
  canonical turn transaction. Incremental PostgreSQL checkpoints and
  interruption markers use the worker session factory and commit
  independently. SQLite tests retain the caller session because the
  in-memory database is connection-local.
* Throttle state is per-stream — a small dict keyed by ``stream_id``
  holds last-flushed state. Cleared at finalize / interrupt.
* Postgres UPSERT used on the start path so that re-entering the
  pipeline on retry re-uses the existing snapshot row instead of
  failing on PK conflict. SQLite (test fixture) uses INSERT OR REPLACE.
"""
from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import func, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.db_typing import affected_rows
from cyrenza.models import StreamingMessageSnapshotRow

logger = structlog.get_logger(__name__)


def _encode_json(val: Any) -> str | None:
    """Serialize list/dict to JSON text for raw-SQL parameter binding.

    asyncpg + sqlite3 don't auto-serialize Python lists/dicts when bound
    via ``text()`` parameters; ORM-based queries do. We use raw SQL here
    for the upsert + throttled-update hot path, so handle JSON encoding
    explicitly.
    """
    if val is None:
        return None
    if isinstance(val, str):
        return val
    return json.dumps(val)


# Per-stream throttle state — keyed by ``stream_id``. Holds:
#   last_flush_ts: monotonic seconds of last DB write
#   last_flush_chars: len(content) at last write
# Lives in-process; cleared at finalize / interrupt. A handful of
# keys at any time (one per active stream); no leak risk for normal
# traffic.
_throttle_state: dict[str, dict[str, Any]] = {}

# Tunables — could move to settings, but the values are uncontroversial.
_FLUSH_INTERVAL_SECONDS = 5.0
_FLUSH_CHAR_DELTA = 500
STREAM_SNAPSHOT_STALE_AFTER_SECONDS = 300


@asynccontextmanager
async def _checkpoint_session(
    request_session: AsyncSession,
) -> AsyncIterator[tuple[AsyncSession, bool]]:
    """Yield the session used for a recoverable checkpoint.

    PostgreSQL receives a short worker transaction which commits before the
    method returns. This is the essential recovery property: another request
    can observe the checkpoint even while the model turn's main transaction
    remains open. In-memory SQLite tests must use the caller's connection.
    """

    if request_session.get_bind().dialect.name != "postgresql":
        yield request_session, False
        return

    try:
        from cyrenza.db import get_worker_session_factory

        factory = get_worker_session_factory()
    except (AssertionError, RuntimeError):
        # Import-time/unit contexts may not have initialized the application
        # factories. Falling back preserves best-effort semantics.
        yield request_session, False
        return

    async with factory() as writer:
        try:
            yield writer, True
            await writer.commit()
        except BaseException:
            await writer.rollback()
            raise


async def start_snapshot(
    *,
    session: AsyncSession,
    stream_id: str,
    tenant_id: str,
    conversation_id: str,
    message_id: str,
    user_id: str,
    agent_id: str | None,
    model: str | None,
) -> None:
    """Insert the snapshot row at the moment first content is emitted.

    Idempotent on retry: an existing row for this ``stream_id`` is
    re-used (the pipeline retried mid-turn and is starting again from
    where it left off). Best-effort — failure logs and proceeds.
    """
    bind = await session.connection()
    is_postgres = bind.dialect.name == "postgresql"

    try:
        if is_postgres:
            await session.execute(
                text(
                    "INSERT INTO streaming_message_snapshots "
                    "(stream_id, tenant_id, conversation_id, message_id, "
                    " user_id, agent_id, model, content, status, "
                    " started_at, updated_at) "
                    "VALUES (:sid, :tid, :cid, :mid, :uid, :aid, :model, "
                    "        '', 'streaming', NOW(), NOW()) "
                    "ON CONFLICT (stream_id) DO UPDATE SET "
                    "  status = 'streaming', updated_at = NOW()"
                ),
                {
                    "sid": stream_id, "tid": tenant_id,
                    "cid": conversation_id, "mid": message_id,
                    "uid": user_id, "aid": agent_id, "model": model,
                },
            )
        else:
            # SQLite test fixture path. ON CONFLICT works in modern
            # SQLite too, but keep the simple form.
            await session.execute(
                text(
                    "INSERT OR REPLACE INTO streaming_message_snapshots "
                    "(stream_id, tenant_id, conversation_id, message_id, "
                    " user_id, agent_id, model, content, status, "
                    " started_at, updated_at) "
                    "VALUES (:sid, :tid, :cid, :mid, :uid, :aid, :model, "
                    "        '', 'streaming', CURRENT_TIMESTAMP, "
                    "        CURRENT_TIMESTAMP)"
                ),
                {
                    "sid": stream_id, "tid": tenant_id,
                    "cid": conversation_id, "mid": message_id,
                    "uid": user_id, "aid": agent_id, "model": model,
                },
            )
        # Reset throttle state.
        _throttle_state[stream_id] = {
            "last_flush_ts": time.monotonic(),
            "last_flush_chars": 0,
            "tenant_id": tenant_id,
            "user_id": user_id,
        }
    # rationale: snapshot persistence is best-effort; never break the stream
    except Exception as e:
        logger.warning(
            "stream_snapshot_start_failed",
            stream_id=stream_id, error=str(e)[:300],
        )


async def update_snapshot(
    *,
    session: AsyncSession,
    stream_id: str,
    content: str,
    tool_calls: list[dict] | None = None,
    thinking_content: str | None = None,
    force: bool = False,
) -> bool:
    """Throttled UPDATE of the snapshot's accumulated content.

    Returns ``True`` if the write fired, ``False`` if it was throttled
    (caller can ignore — not an error). Called per text-delta in the
    streaming loop; the throttle keeps the DB write rate bounded.

    Set ``force=True`` to bypass the throttle (useful at terminal
    events where the caller wants the latest state durably committed
    before finalize).
    """
    state = _throttle_state.get(stream_id)
    now_mono = time.monotonic()
    if state is not None and not force:
        elapsed = now_mono - state["last_flush_ts"]
        chars_since = len(content) - int(state["last_flush_chars"])
        if elapsed < _FLUSH_INTERVAL_SECONDS and chars_since < _FLUSH_CHAR_DELTA:
            return False  # throttled

    try:
        tenant_id = str((state or {}).get("tenant_id") or "")
        user_id = str((state or {}).get("user_id") or "")
        async with _checkpoint_session(session) as (writer, _independent):
            predicates = [
                StreamingMessageSnapshotRow.stream_id == stream_id,
                StreamingMessageSnapshotRow.status == "streaming",
            ]
            if tenant_id:
                predicates.append(
                    StreamingMessageSnapshotRow.tenant_id == tenant_id,
                )
            if user_id:
                predicates.append(
                    StreamingMessageSnapshotRow.user_id == user_id,
                )
            result = await writer.execute(
                update(StreamingMessageSnapshotRow)
                .where(*predicates)
                .values(
                    content=content,
                    tool_calls=tool_calls,
                    thinking_content=thinking_content,
                    updated_at=func.now(),
                ),
            )
            if affected_rows(result) == 0:
                return False
        if state is not None:
            state["last_flush_ts"] = now_mono
            state["last_flush_chars"] = len(content)
        return True
    # rationale: snapshot persistence is best-effort; never break the stream
    except Exception as e:
        logger.warning(
            "stream_snapshot_update_failed",
            stream_id=stream_id, error=str(e)[:300],
        )
        return False


async def finalize_snapshot(
    *,
    session: AsyncSession,
    stream_id: str,
    final_content: str,
    final_tool_calls: list[dict] | None = None,
    final_thinking: str | None = None,
) -> None:
    """Flip the snapshot to ``completed`` at end of turn.

    Called from the turn-finalisation path after the canonical
    ``MessageRow`` is inserted. The snapshot's ``content`` is updated
    to the final form; the FE's ``/state`` endpoint can serve from
    either the snapshot or the canonical row from this point on.
    """
    try:
        await session.execute(
            text(
                "UPDATE streaming_message_snapshots SET "
                "  content = :content, tool_calls = :tc, "
                "  thinking_content = :think, "
                "  status = 'completed', "
                "  final_committed_at = CURRENT_TIMESTAMP, "
                "  updated_at = CURRENT_TIMESTAMP "
                "WHERE stream_id = :sid"
            ),
            {
                "content": final_content,
                "tc": _encode_json(final_tool_calls),
                "think": final_thinking,
                "sid": stream_id,
            },
        )
    # rationale: snapshot persistence is best-effort; never break finalisation
    except Exception as e:
        logger.warning(
            "stream_snapshot_finalize_failed",
            stream_id=stream_id, error=str(e)[:300],
        )
    finally:
        _throttle_state.pop(stream_id, None)


async def mark_snapshot_interrupted(
    *,
    session: AsyncSession,
    stream_id: str,
    final_content: str | None = None,
    reason: str | None = None,
) -> None:
    """Flip the snapshot to ``interrupted`` after a mid-turn failure.

    Best-effort — called from exception handlers in the streaming
    path. Persists whatever content was last seen so the FE can show
    "your previous turn was interrupted; here's what arrived" rather
    than losing the partial output.
    """
    try:
        state = _throttle_state.get(stream_id) or {}
        tenant_id = str(state.get("tenant_id") or "")
        user_id = str(state.get("user_id") or "")
        predicates = [
            StreamingMessageSnapshotRow.stream_id == stream_id,
            StreamingMessageSnapshotRow.status == "streaming",
        ]
        if tenant_id:
            predicates.append(
                StreamingMessageSnapshotRow.tenant_id == tenant_id,
            )
        if user_id:
            predicates.append(
                StreamingMessageSnapshotRow.user_id == user_id,
            )
        values: dict[str, object] = {
            "status": "interrupted",
            "updated_at": func.now(),
        }
        if final_content is not None:
            values["content"] = final_content
        async with _checkpoint_session(session) as (writer, _independent):
            await writer.execute(
                update(StreamingMessageSnapshotRow)
                .where(*predicates)
                .values(**values),
            )
    # rationale: best-effort; never re-raise from cancel handlers
    except Exception as e:
        logger.warning(
            "stream_snapshot_interrupt_failed",
            stream_id=stream_id, error=str(e)[:300], reason=reason,
        )
    finally:
        _throttle_state.pop(stream_id, None)


async def recover_stale_stream_snapshots(
    *,
    session: AsyncSession | None = None,
    stale_after_seconds: int = STREAM_SNAPSHOT_STALE_AFTER_SECONDS,
) -> int:
    """Mark snapshots abandoned by process death as interrupted.

    A live stream refreshes ``updated_at`` at least every five seconds while
    text or structured results arrive. Five minutes is deliberately generous
    enough to avoid reclaiming slow provider/tool intervals while ensuring a
    crashed process never leaves the product claiming work is still running.
    """

    owns_session = session is None
    if owns_session:
        from cyrenza.db import get_worker_session_factory

        session = get_worker_session_factory()()
    assert session is not None
    cutoff = datetime.now(UTC) - timedelta(seconds=max(30, stale_after_seconds))
    try:
        result = await session.execute(
            update(StreamingMessageSnapshotRow)
            .where(
                StreamingMessageSnapshotRow.status == "streaming",
                StreamingMessageSnapshotRow.updated_at < cutoff,
            )
            .values(status="interrupted", updated_at=func.now()),
        )
        recovered = affected_rows(result)
        if owns_session:
            await session.commit()
        if recovered:
            logger.warning("stale_stream_snapshots_recovered", count=recovered)
        return recovered
    except BaseException:
        if owns_session:
            await session.rollback()
        raise
    finally:
        if owns_session:
            await session.close()


async def fetch_snapshot(
    *,
    session: AsyncSession,
    stream_id: str,
    tenant_id: str,
    user_id: str,
) -> dict[str, Any] | None:
    """Read the snapshot for the named stream, scoped to user and tenant.

    Conversations are private to their author even when several colleagues
    share a workspace. Returns ``None`` if the row doesn't exist or belongs to
    another user or tenant; callers fold every case into a 404 so stream IDs
    cannot probe another principal's work.
    """
    result = await session.execute(
        text(
            "SELECT stream_id, tenant_id, conversation_id, message_id, "
            "       user_id, agent_id, model, content, tool_calls, "
            "       thinking_content, status, started_at, updated_at, "
            "       final_committed_at "
            "FROM streaming_message_snapshots "
            "WHERE stream_id = :sid AND tenant_id = :tid AND user_id = :uid"
        ),
        {"sid": stream_id, "tid": tenant_id, "uid": user_id},
    )
    row = result.first()
    if row is None:
        return None
    raw_tc = row[8]
    if isinstance(raw_tc, str):
        try:
            tool_calls = json.loads(raw_tc) if raw_tc else None
        except json.JSONDecodeError:
            tool_calls = None
    else:
        # asyncpg's JSONB binding returns parsed Python objects directly;
        # SQLite's TEXT-encoded JSON came in as str above.
        tool_calls = raw_tc
    return {
        "stream_id": row[0],
        "tenant_id": row[1],
        "conversation_id": row[2],
        "message_id": row[3],
        "user_id": row[4],
        "agent_id": row[5],
        "model": row[6],
        "content": row[7] or "",
        "tool_calls": tool_calls,
        "thinking_content": row[9],
        "status": row[10],
        "started_at": row[11],
        "updated_at": row[12],
        "final_committed_at": row[13],
    }
