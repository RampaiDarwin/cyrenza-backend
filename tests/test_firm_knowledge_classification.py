"""Source-origin labels persist through ingestion without granting firm authority."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from cyrenza.knowledge.policies import (
    FIRM_KNOWLEDGE_CLASSES,
    PROVENANCE_SOURCES,
    FirmKnowledgeClass,
    ProvenanceSource,
)

# ---------------------------------------------------------------------------
# Constants.
# ---------------------------------------------------------------------------


def test_provenance_source_enum_has_cre_members():
    assert {s.value for s in ProvenanceSource} == {
        "cyrenza_artifact",
        "user_upload",
        "connector_sync",
    }
    assert set(PROVENANCE_SOURCES) == {s.value for s in ProvenanceSource}


def test_firm_knowledge_class_enum_has_five_members():
    assert {c.value for c in FirmKnowledgeClass} == {
        "firm_generated",
        "firm_authored_legacy",
        "firm_received",
        "external_reference",
        "unclassified",
    }
    assert set(FIRM_KNOWLEDGE_CLASSES) == {c.value for c in FirmKnowledgeClass}


# ingest_document — chunk stamping defaults.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_document_stamps_default_classifications_on_every_chunk():
    """Caller that didn't thread the new kwargs gets safe defaults:
    user_upload + unclassified. The auto-classifier picks up
    unclassified on a later pass."""
    from cyrenza.rag import ingestion as ingestion_module

    captured_chunks: list[list[dict]] = []

    async def _fake_embed(texts):
        return [[0.0] * 8 for _ in texts]

    class _FakeStore:
        async def delete_by_source(self, *args, **kwargs):
            return None

        async def store(self, chunks, vectors, tenant_id):
            captured_chunks.append(chunks)
            return len(chunks)

    async def _fake_get_store():
        return _FakeStore()

    with patch.object(ingestion_module, "async_embed_batch", _fake_embed), \
         patch.object(ingestion_module, "get_vector_store", _fake_get_store):
        n = await ingestion_module.ingest_document(
            content="A short body for testing.",
            source_id="src-1",
            source_name="test.txt",
            tenant_id="t-1",
            use_hierarchical=False,
        )

    assert n >= 1
    assert captured_chunks, "Store was never called"
    for chunk in captured_chunks[0]:
        assert chunk["provenance_source"] == "user_upload"
        assert chunk["firm_knowledge_class"] == "unclassified"


@pytest.mark.asyncio
async def test_ingest_document_honours_caller_supplied_classifications():
    """When the caller threads connector_sync + firm_generated, every
    chunk lands with those exact tags."""
    from cyrenza.rag import ingestion as ingestion_module

    captured_chunks: list[list[dict]] = []

    async def _fake_embed(texts):
        return [[0.0] * 8 for _ in texts]

    class _FakeStore:
        async def delete_by_source(self, *args, **kwargs):
            return None

        async def store(self, chunks, vectors, tenant_id):
            captured_chunks.append(chunks)
            return len(chunks)

    async def _fake_get_store():
        return _FakeStore()

    with patch.object(ingestion_module, "async_embed_batch", _fake_embed), \
         patch.object(ingestion_module, "get_vector_store", _fake_get_store):
        await ingestion_module.ingest_document(
            content="A Clio matter doc synced via connector.",
            source_id="src-2",
            source_name="matter-memo.docx",
            tenant_id="t-1",
            use_hierarchical=False,
            provenance_source="connector_sync",
            firm_knowledge_class="firm_generated",
        )

    for chunk in captured_chunks[0]:
        assert chunk["provenance_source"] == "connector_sync"
        assert chunk["firm_knowledge_class"] == "firm_generated"


@pytest.mark.asyncio
async def test_ingest_document_rejects_invalid_class_falls_back_to_unclassified():
    """A caller that passes a garbage value gets the safe default —
    the safety property holds even when a connector ships a bug."""
    from cyrenza.rag import ingestion as ingestion_module

    captured_chunks: list[list[dict]] = []

    async def _fake_embed(texts):
        return [[0.0] * 8 for _ in texts]

    class _FakeStore:
        async def delete_by_source(self, *args, **kwargs):
            return None

        async def store(self, chunks, vectors, tenant_id):
            captured_chunks.append(chunks)
            return len(chunks)

    async def _fake_get_store():
        return _FakeStore()

    with patch.object(ingestion_module, "async_embed_batch", _fake_embed), \
         patch.object(ingestion_module, "get_vector_store", _fake_get_store):
        await ingestion_module.ingest_document(
            content="Body.",
            source_id="src-3",
            source_name="x.txt",
            tenant_id="t-1",
            use_hierarchical=False,
            provenance_source="not_a_real_source",
            firm_knowledge_class="not_a_real_class",
        )

    for chunk in captured_chunks[0]:
        # Garbage → safest defaults.
        assert chunk["provenance_source"] == "user_upload"
        assert chunk["firm_knowledge_class"] == "unclassified"


# ---------------------------------------------------------------------------
