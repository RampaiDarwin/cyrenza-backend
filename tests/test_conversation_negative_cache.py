"""Conversation-scoped negative caching for repeated Vault evidence searches."""

from __future__ import annotations

import pytest

from cyrenza.tools._conversation_negative_cache import is_cached_empty, mark_empty


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, bytes] = {}

    async def get(self, key: str):
        return self.store.get(key)

    async def setex(self, key: str, ttl: int, value):
        del ttl
        self.store[key] = value.encode() if isinstance(value, str) else value


@pytest.mark.asyncio
async def test_miss_then_mark_then_hit():
    redis = _FakeRedis()
    args = {"action": "search", "query": "anchor termination right"}
    common = {
        "redis": redis, "tenant_id": "t1", "conversation_id": "c1",
        "tool_name": "vault_evidence", "args": args,
    }
    assert not await is_cached_empty(**common)
    await mark_empty(**common)
    assert await is_cached_empty(**common)


@pytest.mark.asyncio
async def test_cache_is_tenant_and_conversation_scoped():
    redis = _FakeRedis()
    args = {"action": "search", "query": "environmental report"}
    await mark_empty(
        redis=redis, tenant_id="tenant-a", conversation_id="conv-a",
        tool_name="vault_evidence", args=args,
    )
    assert await is_cached_empty(
        redis=redis, tenant_id="tenant-a", conversation_id="conv-a",
        tool_name="vault_evidence", args=args,
    )
    assert not await is_cached_empty(
        redis=redis, tenant_id="tenant-b", conversation_id="conv-a",
        tool_name="vault_evidence", args=args,
    )
    assert not await is_cached_empty(
        redis=redis, tenant_id="tenant-a", conversation_id="conv-b",
        tool_name="vault_evidence", args=args,
    )


@pytest.mark.asyncio
async def test_cache_is_action_and_query_specific():
    redis = _FakeRedis()
    await mark_empty(
        redis=redis, tenant_id="t1", conversation_id="c1",
        tool_name="vault_evidence",
        args={"action": "search", "query": "covenant headroom"},
    )
    assert not await is_cached_empty(
        redis=redis, tenant_id="t1", conversation_id="c1",
        tool_name="vault_evidence",
        args={"action": "search", "query": "covenant restructuring"},
    )
    assert not await is_cached_empty(
        redis=redis, tenant_id="t1", conversation_id="c1",
        tool_name="firm_intelligence",
        args={"action": "search", "query": "covenant headroom"},
    )


@pytest.mark.asyncio
async def test_cache_fails_open_without_redis_or_conversation():
    args = {"action": "search", "query": "title report"}
    assert not await is_cached_empty(
        redis=None, tenant_id="t1", conversation_id="c1",
        tool_name="vault_evidence", args=args,
    )
    redis = _FakeRedis()
    await mark_empty(
        redis=redis, tenant_id="t1", conversation_id=None,
        tool_name="vault_evidence", args=args,
    )
    assert not await is_cached_empty(
        redis=redis, tenant_id="t1", conversation_id=None,
        tool_name="vault_evidence", args=args,
    )
