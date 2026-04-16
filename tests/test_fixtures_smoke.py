"""Smoke test — verifies all conftest fixtures are importable and non-None."""

from __future__ import annotations

import pytest


def test_mock_vector_store_exists(mock_vector_store):
    assert mock_vector_store is not None
    assert hasattr(mock_vector_store, "store")
    assert hasattr(mock_vector_store, "search")
    assert hasattr(mock_vector_store, "search_with_parent_expansion")
    assert hasattr(mock_vector_store, "delete_by_source")
    assert hasattr(mock_vector_store, "store_memory_vector")
    assert hasattr(mock_vector_store, "search_memories")


def test_mock_embeddings_exists(mock_embeddings):
    assert mock_embeddings is not None
    assert len(mock_embeddings) == 4  # async_embed_text, async_embed_batch, sync variants


def test_mock_cohere_rerank_exists(mock_cohere_rerank):
    assert mock_cohere_rerank is not None


def test_mock_file_storage_exists(mock_file_storage):
    assert mock_file_storage is not None
    assert "read" in mock_file_storage
    assert "store_artifact" in mock_file_storage
    assert "contents" in mock_file_storage
    assert "tmp_path" in mock_file_storage


@pytest.mark.asyncio
async def test_populated_memories_exist(populated_memories):
    assert len(populated_memories) == 10
    types = {m.memory_type for m in populated_memories}
    assert "entity" in types
    assert "preference" in types
    assert "decision" in types
    assert "numeric_fact" in types
    assert "task_status" in types


def test_make_mock_provider_events():
    from tests.conftest import make_mock_provider_events
    events = make_mock_provider_events("Hello world")
    assert len(events) >= 3  # BlockStart, BlockDelta(s), BlockStop, MessageEnd


def test_make_mock_llm_json_response():
    from tests.conftest import make_mock_llm_json_response
    events = make_mock_llm_json_response({"key": "value"})
    assert len(events) >= 3


def test_deterministic_vectors():
    from tests.conftest import _deterministic_vector
    v1 = _deterministic_vector("hello")
    v2 = _deterministic_vector("hello")
    v3 = _deterministic_vector("world")
    assert v1 == v2  # Same text → same vector
    assert v1 != v3  # Different text → different vector
    assert len(v1) == 1536
