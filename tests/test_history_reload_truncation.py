"""History-reload tool_result truncation + partial-persist guard.

The deep audit pinned the "streaming fails on the next prompt" demo-breaker
to turn-2 history reload re-injecting up to 256 KB of untruncated
tool_result per prior tool call — overflowing the provider request and
cascading to "all providers unavailable". This verifies the reload now
caps each replayed result to the in-loop per-result size, and that a
partial-persisted tool_call (one that lost its id) is skipped on BOTH the
tool_use and tool_result sides so the provider never sees an unmatched
pair.
"""
from __future__ import annotations

import uuid

import pytest

from cyrenza.models import ConversationRow, MessageRow
from cyrenza.pipeline.context import (
    _HISTORY_TOOL_RESULT_MAX_CHARS,
    load_conversation_history,
)

TENANT = "test-tenant-hist"


async def _seed_conversation(db, tool_calls):
    conv_id = str(uuid.uuid4())
    db.add(ConversationRow(
        id=conv_id, tenant_id=TENANT, workspace_id="ws-1", user_id="user-1",
    ))
    db.add(MessageRow(
        id=str(uuid.uuid4()), conversation_id=conv_id, tenant_id=TENANT,
        role="user", content="first question", sequence=1,
    ))
    db.add(MessageRow(
        id=str(uuid.uuid4()), conversation_id=conv_id, tenant_id=TENANT,
        role="assistant", content="using a tool", sequence=2,
        tool_calls=tool_calls,
    ))
    await db.commit()
    return conv_id


def _blocks(messages, block_type):
    out = []
    for m in messages:
        content = m.get("content")
        if isinstance(content, list):
            out.extend(b for b in content if b.get("type") == block_type)
    return out


@pytest.mark.asyncio
async def test_huge_tool_result_truncated_on_reload(db_session):
    huge = "X" * 50_000
    conv_id = await _seed_conversation(db_session, [{
        "id": "toolu_1", "name": "vault_search", "input": {},
        "result_content": huge, "result_is_error": False,
    }])
    _conv, messages, _inc = await load_conversation_history(
        conv_id, TENANT, db_session,
    )
    results = _blocks(messages, "tool_result")
    assert results, "expected a replayed tool_result block"
    content = results[0]["content"]
    assert len(content) <= _HISTORY_TOOL_RESULT_MAX_CHARS + 64, len(content)
    assert "truncated on history reload" in content
    # tool_use side intact and paired 1:1 with the tool_result side
    uses = _blocks(messages, "tool_use")
    assert [u["id"] for u in uses] == [r["tool_use_id"] for r in results]


@pytest.mark.asyncio
async def test_small_tool_result_passes_through(db_session):
    conv_id = await _seed_conversation(db_session, [{
        "id": "toolu_1", "name": "deal_analysis", "input": {},
        "result_content": "42", "result_is_error": False,
    }])
    _conv, messages, _inc = await load_conversation_history(
        conv_id, TENANT, db_session,
    )
    results = _blocks(messages, "tool_result")
    assert results[0]["content"] == "42"


@pytest.mark.asyncio
async def test_partial_persisted_toolcall_without_id_is_skipped(db_session):
    # A tool_call that lost its id (crash mid-execution) must be dropped on
    # BOTH sides — no unmatched tool_use, no orphan tool_result.
    conv_id = await _seed_conversation(db_session, [{
        "name": "vault_search", "input": {},  # NO id
        "result_content": "x", "result_is_error": False,
    }])
    _conv, messages, _inc = await load_conversation_history(
        conv_id, TENANT, db_session,
    )
    assert _blocks(messages, "tool_use") == []
    assert _blocks(messages, "tool_result") == []


@pytest.mark.asyncio
async def test_mixed_valid_and_idless_toolcalls_stay_balanced(db_session):
    conv_id = await _seed_conversation(db_session, [
        {"id": "toolu_ok", "name": "deal_analysis", "input": {}, "result_content": "1"},
        {"name": "broken", "input": {}, "result_content": "2"},  # no id
    ])
    _conv, messages, _inc = await load_conversation_history(
        conv_id, TENANT, db_session,
    )
    uses = _blocks(messages, "tool_use")
    results = _blocks(messages, "tool_result")
    assert [u["id"] for u in uses] == ["toolu_ok"]
    assert [r["tool_use_id"] for r in results] == ["toolu_ok"]
