"""Tests for the conversation-scoped negative cache used by
firm_knowledge_check (and other read-only retrieval tools).

The Aurora MSA conversation made the same firm_knowledge_check call
on multiple turns, each returning zero hits — wasting embedding +
DB spend. The negative cache short-circuits those subsequent calls.
"""
from __future__ import annotations

import pytest

from cyrenza.tools._conversation_negative_cache import (
    is_cached_empty,
    mark_empty,
)


class _FakeRedis:
    """Minimal async Redis stand-in for tests. Honours setex TTL via
    a simple dict; we don't need expiry semantics for unit tests.
    """

    def __init__(self) -> None:
        self.store: dict[str, bytes] = {}

    async def get(self, key: str):
        return self.store.get(key)

    async def setex(self, key: str, ttl: int, value):
        # store the value; ttl is ignored in the fake
        if isinstance(value, str):
            value = value.encode()
        self.store[key] = value


@pytest.mark.asyncio
async def test_miss_then_mark_then_hit():
    r = _FakeRedis()
    args = {"topic": "covenant headroom", "matter_id": None}

    # Initial check — should miss
    assert not await is_cached_empty(
        redis=r, tenant_id="t1", conversation_id="c1",
        tool_name="firm_knowledge_check", args=args,
    )

    # Mark as empty
    await mark_empty(
        redis=r, tenant_id="t1", conversation_id="c1",
        tool_name="firm_knowledge_check", args=args,
    )

    # Subsequent check — should hit
    assert await is_cached_empty(
        redis=r, tenant_id="t1", conversation_id="c1",
        tool_name="firm_knowledge_check", args=args,
    )


@pytest.mark.asyncio
async def test_isolated_by_tenant():
    """A cached empty for tenant A must not leak to tenant B."""
    r = _FakeRedis()
    args = {"topic": "credit", "matter_id": None}

    await mark_empty(
        redis=r, tenant_id="tenant-a", conversation_id="c1",
        tool_name="firm_knowledge_check", args=args,
    )

    assert await is_cached_empty(
        redis=r, tenant_id="tenant-a", conversation_id="c1",
        tool_name="firm_knowledge_check", args=args,
    )
    assert not await is_cached_empty(
        redis=r, tenant_id="tenant-b", conversation_id="c1",
        tool_name="firm_knowledge_check", args=args,
    )


@pytest.mark.asyncio
async def test_isolated_by_conversation():
    """Conversation A's negative verdict must not affect conversation B
    in the same tenant — each chat is its own scope.
    """
    r = _FakeRedis()
    args = {"topic": "indemnity", "matter_id": None}

    await mark_empty(
        redis=r, tenant_id="t1", conversation_id="conv-a",
        tool_name="firm_knowledge_check", args=args,
    )
    assert await is_cached_empty(
        redis=r, tenant_id="t1", conversation_id="conv-a",
        tool_name="firm_knowledge_check", args=args,
    )
    assert not await is_cached_empty(
        redis=r, tenant_id="t1", conversation_id="conv-b",
        tool_name="firm_knowledge_check", args=args,
    )


@pytest.mark.asyncio
async def test_isolated_by_tool_name():
    """firm_knowledge_check empty must not short-circuit vault_search."""
    r = _FakeRedis()
    args = {"query": "msa template", "top_k": 10}

    await mark_empty(
        redis=r, tenant_id="t1", conversation_id="c1",
        tool_name="firm_knowledge_check", args=args,
    )
    assert await is_cached_empty(
        redis=r, tenant_id="t1", conversation_id="c1",
        tool_name="firm_knowledge_check", args=args,
    )
    assert not await is_cached_empty(
        redis=r, tenant_id="t1", conversation_id="c1",
        tool_name="vault_search", args=args,
    )


@pytest.mark.asyncio
async def test_arg_normalization_distinguishes_different_topics():
    """Different topic strings produce different cache keys; one
    "no hits" verdict for topic A does NOT silence topic B.
    """
    r = _FakeRedis()
    await mark_empty(
        redis=r, tenant_id="t1", conversation_id="c1",
        tool_name="firm_knowledge_check",
        args={"topic": "covenant headroom", "matter_id": None},
    )
    # Same prefix, different topic — must miss
    assert not await is_cached_empty(
        redis=r, tenant_id="t1", conversation_id="c1",
        tool_name="firm_knowledge_check",
        args={"topic": "covenant restructuring", "matter_id": None},
    )


@pytest.mark.asyncio
async def test_failopen_when_redis_unavailable():
    """If Redis client is None / errors, is_cached_empty returns False
    and mark_empty silently skips. The tool always falls back to fresh
    execution.
    """
    assert not await is_cached_empty(
        redis=None, tenant_id="t1", conversation_id="c1",
        tool_name="firm_knowledge_check",
        args={"topic": "x"},
    )
    # mark_empty must not raise even with no client
    await mark_empty(
        redis=None, tenant_id="t1", conversation_id="c1",
        tool_name="firm_knowledge_check",
        args={"topic": "x"},
    )


@pytest.mark.asyncio
async def test_failopen_when_no_conversation_id():
    """No conversation_id — no caching. A request that hasn't been
    bound to a conversation yet must always execute fresh.
    """
    r = _FakeRedis()
    await mark_empty(
        redis=r, tenant_id="t1", conversation_id=None,
        tool_name="firm_knowledge_check",
        args={"topic": "x"},
    )
    # Nothing should have been written
    assert not await is_cached_empty(
        redis=r, tenant_id="t1", conversation_id=None,
        tool_name="firm_knowledge_check",
        args={"topic": "x"},
    )
