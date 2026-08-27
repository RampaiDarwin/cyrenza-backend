from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from cyrenza.rag.vector_store import (
    COLLECTION_NAME,
    TenantIsolationError,
    VectorStore,
    VectorStoreConfigurationError,
)


def _store_with_collection(collection: MagicMock) -> VectorStore:
    store = VectorStore()
    client = MagicMock()
    client.collections.get.return_value = collection
    store._client = client
    return store


def test_native_tenant_view_is_required_for_reads() -> None:
    collection = MagicMock()
    tenant_view = MagicMock()
    collection.tenants.exists.return_value = True
    collection.with_tenant.return_value = tenant_view
    store = _store_with_collection(collection)

    result = store._tenant_collection(COLLECTION_NAME, "firm-1", create=False)

    assert result is tenant_view
    collection.with_tenant.assert_called_once_with("firm-1")
    collection.tenants.create.assert_not_called()


def test_missing_tenant_is_not_created_by_read() -> None:
    collection = MagicMock()
    collection.tenants.exists.return_value = False
    store = _store_with_collection(collection)

    assert store._tenant_collection(
        COLLECTION_NAME,
        "firm-1",
        create=False,
    ) is None
    collection.tenants.create.assert_not_called()
    collection.with_tenant.assert_not_called()


def test_first_write_creates_native_tenant() -> None:
    collection = MagicMock()
    tenant_view = MagicMock()
    collection.tenants.exists.return_value = False
    collection.with_tenant.return_value = tenant_view
    store = _store_with_collection(collection)

    result = store._tenant_collection(COLLECTION_NAME, "firm-1", create=True)

    assert result is tenant_view
    collection.tenants.create.assert_called_once_with("firm-1")
    collection.with_tenant.assert_called_once_with("firm-1")


def test_native_tenant_view_rejects_empty_tenant() -> None:
    store = _store_with_collection(MagicMock())

    with pytest.raises(TenantIsolationError):
        store._tenant_collection(COLLECTION_NAME, "", create=False)


def test_existing_shared_collection_is_rejected() -> None:
    collection = MagicMock()
    collection.config.get.return_value = SimpleNamespace(
        multi_tenancy_config=SimpleNamespace(enabled=False),
        properties=[],
    )
    store = _store_with_collection(collection)

    with pytest.raises(VectorStoreConfigurationError):
        store._migrate_collection(
            COLLECTION_NAME,
            [],
            {},
            MagicMock(),
        )


def test_collection_creation_enables_native_multi_tenancy() -> None:
    pytest.importorskip("weaviate.classes.config")
    store = VectorStore()
    client = MagicMock()
    client.collections.exists.return_value = False
    store._client = client

    store._ensure_collections()

    assert client.collections.create.call_count == 2
    for call in client.collections.create.call_args_list:
        config = call.kwargs["multi_tenancy_config"]
        assert config.enabled is True
        assert config.autoTenantCreation is False
        assert config.autoTenantActivation is False


@pytest.mark.asyncio
async def test_process_vector_store_is_closed_and_released(monkeypatch) -> None:
    import cyrenza.rag.vector_store as vector_store_module

    store = MagicMock()
    store.close = AsyncMock()
    monkeypatch.setattr(vector_store_module, "_store", store)

    await vector_store_module.close_vector_store()

    store.close.assert_awaited_once()
    assert vector_store_module._store is None


@pytest.mark.asyncio
async def test_search_uses_tenant_view_and_server_side_visibility() -> None:
    pytest.importorskip("weaviate.classes.query")
    root = MagicMock()
    tenant_view = MagicMock()
    root.tenants.exists.return_value = True
    root.with_tenant.return_value = tenant_view
    tenant_view.query.hybrid.return_value = SimpleNamespace(objects=[])
    store = _store_with_collection(root)

    result = await store.search(
        query_vector=[0.1, 0.2],
        tenant_id="firm-1",
        query_text="approved acquisition assumptions",
        source_types=["firm_generated"],
        firm_classes=["firm_generated", "firm_authored_legacy"],
        firm_visibility_user_id="user-1",
        firm_visibility_workspace_id="workspace-1",
    )

    assert result == []
    root.with_tenant.assert_called_once_with("firm-1")
    kwargs = tenant_view.query.hybrid.call_args.kwargs
    assert kwargs["filters"] is not None
