"""Firm Intelligence source classification tests.

Pre-Phase-H every chunk carried a single ``source_type`` field that
was either ``"firm_generated"`` or ``""``. H.1 adds two orthogonal
columns:

  * ``provenance_source`` — HOW the chunk reached the corpus
    (cyrenza_artifact, user_upload, connector_sync).
  * ``firm_knowledge_class`` — WHAT KIND of content it is for
    citation + denial-check semantics (firm_generated,
    firm_authored_legacy, firm_received, external_reference,
    unclassified).

This module locks in:

  1. Constants exposed by ``cyrenza.knowledge.policies``.
  2. ``ingest_document`` defaults + chunk stamping.
  3. ``store_and_ingest`` stashes the classification on
     ``VaultFileRow.metadata_`` so the background ingestion task can
     re-thread it into ``ingest_document``.
  4. ``firm_knowledge_search`` mode parameter (``all_firm`` vs
     ``generated_only``) + per-class boost weights.
  5. Back-compat: pre-Phase-H chunks tagged with the legacy
     ``source_type='firm_generated'`` still register as firm work
     even when ``firm_knowledge_class`` is empty.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from cyrenza.knowledge.policies import (
    FIRM_GENERATED_SOURCE_TYPE,
    FIRM_KNOWLEDGE_BOOST_BY_CLASS,
    FIRM_KNOWLEDGE_CLASSES,
    FIRM_WORK_CLASSES,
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


def test_firm_work_classes_covers_generated_and_legacy_only():
    """FIRM_RECEIVED and EXTERNAL_REFERENCE are NOT firm work product
    for the Verification-Before-Denial guardrail — they're material the
    firm received from third parties, not material the firm authored."""
    assert FIRM_WORK_CLASSES == frozenset({
        FirmKnowledgeClass.FIRM_GENERATED.value,
        FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value,
    })


def test_firm_knowledge_boost_weights_match_plan_values():
    """The plan calls for FIRM_GENERATED 1.25× and FIRM_AUTHORED_LEGACY
    1.10× to preserve the "Cyrenza work is the strongest signal"
    ordering while still surfacing legacy matter docs."""
    assert FIRM_KNOWLEDGE_BOOST_BY_CLASS[FirmKnowledgeClass.FIRM_GENERATED.value] == 1.25
    assert FIRM_KNOWLEDGE_BOOST_BY_CLASS[FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value] == 1.10
    # Non-firm classes should not get an artificial boost.
    assert FIRM_KNOWLEDGE_BOOST_BY_CLASS[FirmKnowledgeClass.FIRM_RECEIVED.value] == 1.00
    assert FIRM_KNOWLEDGE_BOOST_BY_CLASS[FirmKnowledgeClass.EXTERNAL_REFERENCE.value] == 1.00
    assert FIRM_KNOWLEDGE_BOOST_BY_CLASS[FirmKnowledgeClass.UNCLASSIFIED.value] == 1.00


# ---------------------------------------------------------------------------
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
# firm_knowledge_search — mode + back-compat semantics.
# ---------------------------------------------------------------------------


def _build_hit(
    *,
    score: float = 0.8,
    source_type: str = "",
    firm_knowledge_class: str = "",
    chunk_id: str = "c",
) -> dict:
    return {
        "content": "hit",
        "score": score,
        "source_id": "src",
        "source_name": "x",
        "chunk_id": chunk_id,
        "chunk_index": 0,
        "domain": "",
        "source_type": source_type,
        "firm_knowledge_class": firm_knowledge_class,
        "firm_knowledge_quality": "",
        "firm_knowledge_artifact_id": "",
        "firm_knowledge_agent_id": "",
        "firm_knowledge_audience": "",
        "firm_knowledge_format": "",
        "firm_knowledge_discoverable_by": "tenant_wide",
        "firm_knowledge_creator_id": "",
        "firm_knowledge_workspace_id": "",
        "provenance_source": "",
    }


@pytest.mark.asyncio
async def test_firm_knowledge_search_all_firm_mode_accepts_legacy_and_generated():
    """Default mode='all_firm' boosts both firm_generated AND
    firm_authored_legacy chunks. Pre-H chunks with the legacy
    source_type='firm_generated' (but empty firm_knowledge_class)
    keep working — back-compat is preserved."""
    from cyrenza.knowledge import retrieval as r

    hits = [
        # New-style firm_generated chunk
        _build_hit(score=0.50, firm_knowledge_class="firm_generated",
                   chunk_id="new_gen"),
        # New-style firm_authored_legacy chunk
        _build_hit(score=0.50, firm_knowledge_class="firm_authored_legacy",
                   chunk_id="new_legacy"),
        # Legacy chunk pre-H — only source_type was set
        _build_hit(score=0.50, source_type=FIRM_GENERATED_SOURCE_TYPE,
                   chunk_id="legacy"),
        # External reference (not firm work) — should NOT boost
        _build_hit(score=0.50, firm_knowledge_class="external_reference",
                   chunk_id="external"),
    ]

    class _FakeStore:
        async def search(self, *args, **kwargs):
            return hits

    async def _fake_get_store():
        return _FakeStore()

    # Mock the tenant-settings fetch to enabled.
    class _Settings:
        enabled = True
        discoverable_by = "tenant_wide"
        discoverability_default = "tenant_wide"

    async def _fake_settings(*args, **kwargs):
        return _Settings()

    with patch("cyrenza.rag.vector_store.get_vector_store", _fake_get_store), \
         patch("cyrenza.vault.acl.authorized_vault_source_ids", return_value=[]), \
         patch.object(r, "get_tenant_settings", _fake_settings):
        results = await r.firm_knowledge_search(
            query_vector=[0.0] * 8, query_text="q",
            tenant_id="t", user_id="u", workspace_id="w",
            top_k=10, db=None, mode="all_firm",
        )

    by_id = {r_["chunk_id"]: r_ for r_ in results}
    # Only firm-work hits survive the firm-only vector query. Ordinary Vault
    # chunks must enter through the separately permission-filtered source query.
    assert set(by_id) == {"new_gen", "new_legacy", "legacy"}
    assert by_id["new_gen"]["boost_applied"] is True
    assert by_id["new_legacy"]["boost_applied"] is True
    assert by_id["legacy"]["boost_applied"] is True
    # Per-class boost weights surface on the hit.
    assert by_id["new_gen"]["firm_knowledge_boost"] == 1.25
    assert by_id["new_legacy"]["firm_knowledge_boost"] == 1.10


@pytest.mark.asyncio
async def test_firm_knowledge_search_generated_only_mode_excludes_legacy_class():
    """mode='generated_only' restricts to firm_generated. Legacy
    matter docs (firm_authored_legacy) get the discoverability bypass
    but DON'T receive the firm-work boost — they're material that
    might be referenced but isn't the strict 'Cyrenza produced this'
    citation source."""
    from cyrenza.knowledge import retrieval as r

    hits = [
        _build_hit(score=0.50, firm_knowledge_class="firm_generated",
                   chunk_id="gen"),
        _build_hit(score=0.50, firm_knowledge_class="firm_authored_legacy",
                   chunk_id="legacy"),
    ]

    class _FakeStore:
        async def search(self, *args, **kwargs):
            return hits

    async def _fake_get_store():
        return _FakeStore()

    class _Settings:
        enabled = True
        discoverable_by = "tenant_wide"
        discoverability_default = "tenant_wide"

    async def _fake_settings(*args, **kwargs):
        return _Settings()

    with patch("cyrenza.rag.vector_store.get_vector_store", _fake_get_store), \
         patch("cyrenza.vault.acl.authorized_vault_source_ids", return_value=[]), \
         patch.object(r, "get_tenant_settings", _fake_settings):
        results = await r.firm_knowledge_search(
            query_vector=[0.0] * 8, query_text="q",
            tenant_id="t", user_id="u", workspace_id="w",
            top_k=10, db=None, mode="generated_only",
        )

    by_id = {r_["chunk_id"]: r_ for r_ in results}
    # Strict mode excludes authored-legacy content at the query boundary.
    assert by_id["gen"]["boost_applied"] is True
    assert "legacy" not in by_id


@pytest.mark.asyncio
async def test_firm_knowledge_search_firm_only_filters_out_external():
    """firm_only=True drops any hit that isn't firm work product."""
    from cyrenza.knowledge import retrieval as r

    hits = [
        _build_hit(score=0.50, firm_knowledge_class="firm_generated",
                   chunk_id="gen"),
        _build_hit(score=0.50, firm_knowledge_class="external_reference",
                   chunk_id="external"),
        _build_hit(score=0.50, firm_knowledge_class="firm_received",
                   chunk_id="received"),
    ]

    captured_search_kwargs = {}

    class _FakeStore:
        async def search(self, *args, **kwargs):
            captured_search_kwargs.update(kwargs)
            return hits

    async def _fake_get_store():
        return _FakeStore()

    class _Settings:
        enabled = True
        discoverability_default = "tenant_wide"

    async def _fake_settings(*args, **kwargs):
        return _Settings()

    with patch("cyrenza.rag.vector_store.get_vector_store", _fake_get_store), \
         patch.object(r, "get_tenant_settings", _fake_settings):
        results = await r.firm_knowledge_search(
            query_vector=[0.0] * 8, query_text="q",
            tenant_id="t", user_id="u", workspace_id="w",
            top_k=10, db=None, firm_only=True,
        )

    chunk_ids = {r_["chunk_id"] for r_ in results}
    assert chunk_ids == {"gen"}, (
        f"firm_only should drop external + received; got {chunk_ids}"
    )
    assert captured_search_kwargs["source_types"] == [
        FIRM_GENERATED_SOURCE_TYPE
    ]
    assert captured_search_kwargs["firm_classes"] == sorted(FIRM_WORK_CLASSES)
    assert captured_search_kwargs["firm_visibility_user_id"] == "u"
    assert captured_search_kwargs["firm_visibility_workspace_id"] == "w"
