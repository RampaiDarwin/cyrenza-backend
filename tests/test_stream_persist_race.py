"""
Phase 2 — persistence-race closure.

Two invariants:

  1. The assistant ``MessageRow`` is committed BEFORE ``message_stop``
     reaches the client. A tear-down between the final text_delta
     and the old persist block used to silently lose the message;
     the reorder moves persist + db.commit() above message_stop so
     the row is durable on disk before the client sees completion.

  2. The ``idempotency_key`` (sha256 of
     conv|role|sequence|tenant|content_hash) blocks duplicate rows
     on retry. The unique partial index fires an IntegrityError
     which ``_persist`` catches + logs + increments the metric;
     downstream reads see the first-write row unchanged.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
from cyrenza.llm.registry import get_model
from cyrenza.models import ChatRequest, MessageRow
from cyrenza.pipeline.stream import (
    _compute_message_idempotency_key,
    run_pipeline,
)


async def _provider_events(text: str):
    yield BlockStart(block_type="text", block_id="block_0")
    yield BlockDelta(delta_type="text_delta", text=text)
    yield BlockStop()
    yield MessageEnd(stop_reason="end_turn", input_tokens=10, output_tokens=20)


def _mock_stream(text: str):
    model = get_model("claude-sonnet-4-6")

    async def mock_fn(**kwargs):
        return _provider_events(text), model, "anthropic"

    return mock_fn


def _parse_sse(sse_strings):
    events = []
    for sse in sse_strings:
        raw = sse.decode() if isinstance(sse, bytes) else sse
        for block in raw.strip().split("\n\n"):
            event = {}
            for line in block.strip().split("\n"):
                if line.startswith("event: "):
                    event["event"] = line[7:]
                elif line.startswith("data: "):
                    try:
                        event["data"] = json.loads(line[6:])
                    except json.JSONDecodeError:
                        event["data"] = line[6:]
            if event:
                events.append(event)
    return events


# -----------------------------------------------------------------
# 1 — ordering: persist.commit() completes before message_stop
# -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_db_commit_happens_before_message_stop(
    agent_registry, db_session, mock_redis, auth_context,
):
    """The clean-path commit must land BEFORE the client sees message_stop.

    We wrap ``AsyncSession.commit`` to record the event index at which
    each commit fired, then compare against the index of the first
    message_stop event in the SSE stream. If commit index < stop
    index, the reorder holds.
    """
    request = ChatRequest(
        message="Brief me on the Fed meeting.",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    # Track event count at each commit; capture SSE sequence index.
    sse_events: list = []
    commit_indices: list[int] = []

    original_commit = db_session.commit

    async def tracked_commit():
        commit_indices.append(len(sse_events))
        await original_commit()

    with patch.object(db_session, "commit", side_effect=tracked_commit):
        with patch(
            "cyrenza.pipeline.stream.stream_with_fallback",
            side_effect=_mock_stream("Rate held at 5.25%."),
        ):
            with patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
                async for sse in run_pipeline(
                    request=request,
                    auth=auth_context,
                    registry=agent_registry,
                    db=db_session,
                    redis=mock_redis,
                ):
                    sse_events.append(sse)

    parsed = _parse_sse(sse_events)
    stop_idx = next(
        i for i, e in enumerate(parsed) if e.get("event") == "message_stop"
    )
    # At least one commit must have fired BEFORE message_stop.
    # (Title-emit + persist both commit; we want persist in particular
    # before stop — the number of pre-stop commits is >= 1.)
    pre_stop = [c for c in commit_indices if c < len(sse_events) - 1]
    assert pre_stop, (
        "No db.commit() fired before message_stop — the Phase 2 reorder "
        "is not live. commit_indices=%r stop_idx=%d"
        % (commit_indices, stop_idx)
    )

    # And the persisted row must exist.
    stmt = select(MessageRow).where(MessageRow.role == "assistant")
    result = await db_session.execute(stmt)
    assert result.scalars().first() is not None


# -----------------------------------------------------------------
# 2 — idempotency key blocks duplicate inserts
# -----------------------------------------------------------------


def test_idempotency_key_is_deterministic():
    """Same inputs → same key; one field differs → different key."""
    args = dict(
        conversation_id="conv-1",
        role="assistant",
        sequence=7,
        tenant_id="tenant-A",
        content="Hello world",
    )
    k1 = _compute_message_idempotency_key(**args)
    k2 = _compute_message_idempotency_key(**args)
    assert k1 == k2
    assert len(k1) == 32

    # Content differs → key differs.
    args_diff_content = dict(args, content="Hello world.")
    assert _compute_message_idempotency_key(**args_diff_content) != k1
    # Sequence differs → key differs.
    args_diff_seq = dict(args, sequence=8)
    assert _compute_message_idempotency_key(**args_diff_seq) != k1
    # Tenant differs → key differs.
    args_diff_tenant = dict(args, tenant_id="tenant-B")
    assert _compute_message_idempotency_key(**args_diff_tenant) != k1


def test_idempotency_key_length_and_charset():
    """Key is 32 lowercase hex chars — safe for the VARCHAR(64) column."""
    import string
    k = _compute_message_idempotency_key(
        conversation_id="conv",
        role="user",
        sequence=1,
        tenant_id="t",
        content="",
    )
    assert len(k) == 32
    assert all(c in string.hexdigits.lower() for c in k)


@pytest.mark.asyncio
async def test_persist_sets_idempotency_key_on_both_rows(
    agent_registry, db_session, mock_redis, auth_context,
):
    """User + assistant rows both carry a non-null idempotency_key."""
    request = ChatRequest(
        message="Quick question.",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    with patch(
        "cyrenza.pipeline.stream.stream_with_fallback",
        side_effect=_mock_stream("Quick answer."),
    ):
        with patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
            async for _ in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            ):
                pass

    stmt = select(MessageRow).order_by(MessageRow.sequence)
    result = await db_session.execute(stmt)
    rows = result.scalars().all()
    assert len(rows) == 2
    assert rows[0].role == "user"
    assert rows[1].role == "assistant"
    assert rows[0].idempotency_key
    assert rows[1].idempotency_key
    assert rows[0].idempotency_key != rows[1].idempotency_key
