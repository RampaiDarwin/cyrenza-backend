"""
Phase D3 — Weaviate tenant-isolation hard assertion.

Every public entry point on :class:`VectorStore` must reject a missing,
empty, or non-string ``tenant_id`` BEFORE any Weaviate filter is built.
A cross-tenant data leak is a product-ending failure class, so this is
enforced at runtime with :class:`TenantIsolationError` rather than left
to convention.
"""

from __future__ import annotations

import inspect

import pytest

from cyrenza.rag.vector_store import (
    TenantIsolationError,
    VectorStore,
    _require_tenant_id,
)


class TestRequireTenantId:
    """The helper is the single source of truth — unit-test it tightly."""

    def test_valid_tenant_id_passes(self):
        _require_tenant_id("tenant-abc", "some_method")

    def test_none_raises(self):
        with pytest.raises(TenantIsolationError, match="tenant_id"):
            _require_tenant_id(None, "some_method")

    def test_empty_string_raises(self):
        with pytest.raises(TenantIsolationError):
            _require_tenant_id("", "some_method")

    def test_whitespace_only_raises(self):
        with pytest.raises(TenantIsolationError):
            _require_tenant_id("   \t\n  ", "some_method")

    def test_non_string_int_raises(self):
        with pytest.raises(TenantIsolationError):
            _require_tenant_id(42, "some_method")

    def test_non_string_zero_raises(self):
        with pytest.raises(TenantIsolationError):
            _require_tenant_id(0, "some_method")

    def test_method_name_appears_in_message(self):
        with pytest.raises(TenantIsolationError, match="search_memories"):
            _require_tenant_id(None, "search_memories")


@pytest.fixture
def store() -> VectorStore:
    s = VectorStore()
    s._client = None
    return s


class TestVectorStoreAssertions:

    @pytest.mark.parametrize("bad_tid", [None, "", "   ", 0, False, 42])
    def test_tenant_collection_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            store._tenant_collection(
                "CyrenzaDocumentsV2",
                bad_tid,
                create=False,
            )

    @pytest.mark.parametrize("bad_tid", [None, "", "   ", 0, False, 42])
    @pytest.mark.asyncio
    async def test_search_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store.search(query_vector=[0.1] * 384, tenant_id=bad_tid, query_text="x")

    @pytest.mark.parametrize("bad_tid", [None, "", "   ", 0])
    @pytest.mark.asyncio
    async def test_search_with_parent_expansion_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store.search_with_parent_expansion(query_vector=[0.1] * 384, tenant_id=bad_tid)

    @pytest.mark.parametrize("bad_tid", [None, "", "   "])
    @pytest.mark.asyncio
    async def test_get_chunks_by_ids_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store.get_chunks_by_ids(chunk_ids=["a"], tenant_id=bad_tid)

    @pytest.mark.parametrize("bad_tid", [None, "", "   "])
    @pytest.mark.asyncio
    async def test_fetch_by_chunk_ids_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store._fetch_by_chunk_ids(chunk_ids=["a"], tenant_id=bad_tid)

    @pytest.mark.parametrize("bad_tid", [None, "", "   "])
    @pytest.mark.asyncio
    async def test_delete_by_source_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store.delete_by_source(source_id="f1", tenant_id=bad_tid)

    @pytest.mark.parametrize("bad_tid", [None, "", "   ", 0, False])
    @pytest.mark.asyncio
    async def test_delete_user_memories_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store.delete_user_memories(tenant_id=bad_tid, user_id="u1")

    @pytest.mark.parametrize("bad_tid", [None, "", "   ", 0, False])
    @pytest.mark.asyncio
    async def test_delete_memory_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store.delete_memory(tenant_id=bad_tid, user_id="u1", memory_id="m1")

    @pytest.mark.parametrize("bad_tid", [None, "", "   ", 0, False])
    @pytest.mark.asyncio
    async def test_delete_matching_vectors_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store._delete_matching_vectors("CyrenzaDocumentsV2", bad_tid, None)

    @pytest.mark.parametrize("bad_tid", [None, "", "   "])
    @pytest.mark.asyncio
    async def test_list_source_ids_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store.list_source_ids(tenant_id=bad_tid)

    @pytest.mark.parametrize("bad_tid", [None, "", "   "])
    @pytest.mark.asyncio
    async def test_store_memory_vector_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store.store_memory_vector(
                memory_id="m1", content="x", tenant_id=bad_tid,
                user_id="u1", memory_type="fact", vector=[0.1] * 384,
            )

    @pytest.mark.parametrize("bad_tid", [None, "", "   "])
    @pytest.mark.asyncio
    async def test_search_memories_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store.search_memories(query_vector=[0.1] * 384, tenant_id=bad_tid, user_id="u1")

    @pytest.mark.parametrize("bad_tid", [None, "", "   "])
    @pytest.mark.asyncio
    async def test_store_rejects(self, store, bad_tid):
        with pytest.raises(TenantIsolationError):
            await store.store(
                chunks=[{"content": "x", "source_id": "s", "chunk_index": 0}],
                vectors=[[0.1] * 384], tenant_id=bad_tid,
            )



_EXEMPT_METHODS = {"__init__", "connect", "close", "_ensure_collections", "_migrate_collection"}


def test_every_tenant_scoped_method_is_covered():
    """Tripwire: any new tenant_id-taking method must have a _rejects test."""
    tested = {
        name.removeprefix("test_").removesuffix("_rejects")
        for name, _ in inspect.getmembers(TestVectorStoreAssertions, predicate=inspect.isfunction)
        if name.startswith("test_") and name.endswith("_rejects")
    }
    tested.discard("")

    tenant_scoped = set()
    for name, member in inspect.getmembers(VectorStore, predicate=inspect.isfunction):
        if name in _EXEMPT_METHODS:
            continue
        try:
            sig = inspect.signature(member)
        except (TypeError, ValueError):
            continue
        if "tenant_id" in sig.parameters:
            tenant_scoped.add(name)

    norm_scoped = {m.lstrip("_") if m.startswith("_") else m for m in tenant_scoped}
    norm_tested = {m.lstrip("_") if m.startswith("_") else m for m in tested}
    missing = norm_scoped - norm_tested
    assert not missing, f"VectorStore methods missing _rejects tests: {sorted(missing)}"
