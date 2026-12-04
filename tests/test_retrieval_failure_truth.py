"""Retrieval outage and a successful empty search are different outcomes."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from cyrenza.rag.vector_store import VectorStore, VectorStoreUnavailable


@pytest.mark.asyncio
async def test_unavailable_store_is_not_empty_evidence(monkeypatch):
    store=VectorStore()
    monkeypatch.setattr(store,"connect",AsyncMock())
    with pytest.raises(VectorStoreUnavailable):
        await store.search(query_vector=[0.1],tenant_id="firm")
    with pytest.raises(VectorStoreUnavailable):
        await store.list_source_ids("firm")
    with pytest.raises(VectorStoreUnavailable):
        await store._fetch_by_chunk_ids(["chunk"],"firm")


@pytest.mark.asyncio
async def test_search_provider_fault_is_not_no_results(monkeypatch):
    store=VectorStore()
    store._client=MagicMock()
    collection=MagicMock()
    collection.query.hybrid.side_effect=RuntimeError("controlled hybrid outage")
    collection.query.near_vector.side_effect=RuntimeError("controlled vector outage")
    monkeypatch.setattr(store,"_tenant_collection",lambda *args,**kwargs:collection)
    with pytest.raises(VectorStoreUnavailable):
        await store.search(query_vector=[0.1],tenant_id="firm",query_text="terms")
    collection.query.near_vector.side_effect=None
    collection.query.near_vector.return_value=SimpleNamespace(objects=[])
    assert await store.search(query_vector=[0.1],tenant_id="firm",query_text="terms")==[]


def test_incomplete_empty_search_is_not_presented_as_no_evidence():
    from cyrenza.tools.vault_evidence import _vault_search_presentation
    presentation=_vault_search_presentation({"results":[],"retrieval_state":"degraded"},title="Terms")
    assert "filename matches only" in presentation["title"]
    assert "could not be checked" in presentation["empty_message"]
    assert "No Vault evidence matched" not in presentation["empty_message"]
