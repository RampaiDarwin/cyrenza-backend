"""Unknown or partial vector deletion is never reported as successful cleanup."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from cyrenza.rag.vector_store import VectorStore, VectorStoreUnavailable


@pytest.mark.asyncio
async def test_disconnected_vector_deletion_raises():
    store = VectorStore()
    with pytest.raises(VectorStoreUnavailable):
        await store.delete_by_source("source", "firm")


@pytest.mark.asyncio
@pytest.mark.parametrize("failed,remaining", [(1,0),(0,1)])
async def test_partial_vector_deletion_does_not_claim_completion(monkeypatch, failed, remaining):
    store = VectorStore()
    store._client = MagicMock()
    collection = MagicMock()
    collection.data.delete_many.return_value = SimpleNamespace(successful=2,failed=failed)
    collection.aggregate.over_all.return_value = SimpleNamespace(total_count=remaining)
    monkeypatch.setattr(store,"_tenant_collection",lambda *args,**kwargs:collection)
    with pytest.raises(VectorStoreUnavailable):
        await store.delete_by_source("source","firm")


@pytest.mark.asyncio
async def test_confirmed_empty_delete_is_idempotent(monkeypatch):
    store = VectorStore()
    store._client = MagicMock()
    collection = MagicMock()
    collection.data.delete_many.return_value = SimpleNamespace(successful=0,failed=0)
    collection.aggregate.over_all.return_value = SimpleNamespace(total_count=0)
    monkeypatch.setattr(store,"_tenant_collection",lambda *args,**kwargs:collection)
    assert await store.delete_by_source("source","firm") == 0


@pytest.mark.asyncio
async def test_memory_delete_is_scoped_to_the_named_firm_and_user(monkeypatch):
    store = VectorStore()
    store._client = MagicMock()
    collection = MagicMock()
    collection.data.delete_many.return_value = SimpleNamespace(successful=2,failed=0)
    collection.aggregate.over_all.return_value = SimpleNamespace(total_count=0)
    tenant_collection = MagicMock(return_value=collection)
    monkeypatch.setattr(store,"_tenant_collection",tenant_collection)
    assert await store.delete_user_memories("firm","user") == 2
    assert tenant_collection.call_args.args == ("CyrenzaMemoriesV2", "firm")
    criteria = collection.data.delete_many.call_args.kwargs["where"]
    assert {(item.target, item.value) for item in criteria.filters} == {("tenant_id","firm"),("user_id","user")}


@pytest.mark.asyncio
async def test_one_expired_memory_never_deletes_a_users_other_corrections(monkeypatch):
    from unittest.mock import AsyncMock

    store = VectorStore()
    deletion = AsyncMock(return_value=1)
    monkeypatch.setattr(store,"_delete_matching_vectors",deletion)
    assert await store.delete_memory("firm","user","expired-memory") == 1
    criteria = deletion.await_args.args[2]
    def terms(node):
        if hasattr(node,"filters"):
            return set().union(*(terms(child) for child in node.filters))
        return {(node.target,node.value)}
    assert terms(criteria) == {
        ("tenant_id","firm"),("user_id","user"),("memory_id","expired-memory"),
    }
    with pytest.raises(ValueError):
        await store.delete_memory("firm","user","")
