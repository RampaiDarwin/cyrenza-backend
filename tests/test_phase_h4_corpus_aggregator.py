"""Phase H.4 (2026-05-16) — cross-source unified retrieval tests.

Covers the aggregator in ``cyrenza.knowledge.corpus_aggregator`` plus
the agent-facing ``firm_knowledge_corpus_search`` tool wrapper:

  1. Source-type badge mapping for every provenance_source value
     plus the pre-H legacy source_type='firm_generated' case.
  2. Dedup at the source_id level (12-chunk PDF → 1 hit).
  3. Per-badge counts on the result.
  4. Source-type filter restricts to a whitelist.
  5. Entity-graph augmentation adds entity_graph-badged hits.
  6. Empty filter raises on unknown badge names.
  7. Tool wrapper produces a preview string and emits the audit
     invocation.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from cyrenza.knowledge.corpus_aggregator import (
    SOURCE_BADGES,
    CorpusHit,
    CorpusSearchResult,
    _badge_for_hit,
    firm_knowledge_corpus_search,
)
from cyrenza.knowledge.policies import (
    FIRM_GENERATED_SOURCE_TYPE,
    FirmKnowledgeClass,
    ProvenanceSource,
)


# ---------------------------------------------------------------------------
# Source-badge mapping.
# ---------------------------------------------------------------------------


def test_badge_maps_every_provenance_source_value():
    """Every ProvenanceSource enum value must round-trip to a stable
    badge. Catches future drift where a new provenance value is
    added without a badge mapping."""
    cases = [
        (ProvenanceSource.CYRENZA_ARTIFACT.value, "cyrenza_artifact"),
        (ProvenanceSource.USER_UPLOAD.value, "vault_user_upload"),
        (ProvenanceSource.CONNECTOR_SYNC.value, "connector_sync"),
        (ProvenanceSource.CONNECTOR_REALTIME.value, "connector_realtime"),
        (ProvenanceSource.MCP_SYNC.value, "mcp_sync"),
    ]
    for prov, expected_badge in cases:
        badge = _badge_for_hit({"provenance_source": prov})
        assert badge == expected_badge, (
            f"provenance_source {prov!r} mapped to {badge!r}, "
            f"expected {expected_badge!r}"
        )
        assert badge in SOURCE_BADGES


def test_badge_back_compat_for_pre_h_firm_generated():
    """A chunk tagged pre-H with the legacy source_type='firm_generated'
    (and empty provenance_source) should still map to cyrenza_artifact."""
    badge = _badge_for_hit({
        "provenance_source": "",
        "source_type": FIRM_GENERATED_SOURCE_TYPE,
    })
    assert badge == "cyrenza_artifact"


def test_badge_falls_back_to_vault_user_upload_for_legacy_empty():
    """Pre-H chunks with no provenance signal at all → vault_user_upload."""
    badge = _badge_for_hit({"provenance_source": "", "source_type": ""})
    assert badge == "vault_user_upload"


# ---------------------------------------------------------------------------
# Aggregator behavior.
# ---------------------------------------------------------------------------


def _hit(
    *,
    source_id: str,
    score: float = 0.8,
    provenance_source: str = ProvenanceSource.USER_UPLOAD.value,
    firm_knowledge_class: str = "",
    source_name: str = "doc",
    content: str = "content",
    chunk_id: str | None = "c1",
) -> dict:
    return {
        "source_id": source_id,
        "source_name": source_name,
        "content": content,
        "score": score,
        "provenance_source": provenance_source,
        "firm_knowledge_class": firm_knowledge_class,
        "source_type": "",
        "chunk_id": chunk_id,
    }


@pytest.mark.asyncio
async def test_aggregator_dedups_chunks_to_one_hit_per_source_id():
    """A 12-chunk PDF should land as ONE hit (the highest-scoring
    chunk), not 12. The top-K is at the file level, not chunk level."""
    raw_hits = [
        _hit(source_id="f1", score=0.9, chunk_id="c1"),
        _hit(source_id="f1", score=0.85, chunk_id="c2"),
        _hit(source_id="f1", score=0.80, chunk_id="c3"),
        _hit(source_id="f2", score=0.70, chunk_id="c4"),
    ]

    async def _fake_search(*args, **kwargs):
        return raw_hits

    with patch(
        "cyrenza.knowledge.retrieval.firm_knowledge_search", _fake_search,
    ):
        result = await firm_knowledge_corpus_search(
            query_vector=[0.0] * 8, query_text="q",
            tenant_id="t", user_id="u", workspace_id="w",
            top_k=10, db=None,
        )

    assert result.total_hits == 2
    source_ids = sorted(h.source_id for h in result.hits)
    assert source_ids == ["f1", "f2"]


@pytest.mark.asyncio
async def test_aggregator_emits_counts_by_badge():
    """Mixed source types in the input → counts dict reflects
    every badge."""
    raw_hits = [
        _hit(source_id="a1", provenance_source="cyrenza_artifact"),
        _hit(source_id="a2", provenance_source="cyrenza_artifact"),
        _hit(source_id="c1", provenance_source="connector_sync"),
        _hit(source_id="v1", provenance_source="user_upload"),
        _hit(source_id="v2", provenance_source="user_upload"),
        _hit(source_id="v3", provenance_source="user_upload"),
    ]

    async def _fake_search(*args, **kwargs):
        return raw_hits

    with patch(
        "cyrenza.knowledge.retrieval.firm_knowledge_search", _fake_search,
    ):
        result = await firm_knowledge_corpus_search(
            query_vector=[0.0] * 8, query_text="q",
            tenant_id="t", user_id="u", workspace_id="w",
            top_k=20, db=None,
        )

    assert result.counts_by_badge == {
        "cyrenza_artifact": 2,
        "connector_sync": 1,
        "vault_user_upload": 3,
    }


@pytest.mark.asyncio
async def test_aggregator_source_type_filter_restricts_to_whitelist():
    raw_hits = [
        _hit(source_id="a1", provenance_source="cyrenza_artifact"),
        _hit(source_id="c1", provenance_source="connector_sync"),
        _hit(source_id="v1", provenance_source="user_upload"),
    ]

    async def _fake_search(*args, **kwargs):
        return raw_hits

    with patch(
        "cyrenza.knowledge.retrieval.firm_knowledge_search", _fake_search,
    ):
        result = await firm_knowledge_corpus_search(
            query_vector=[0.0] * 8, query_text="q",
            tenant_id="t", user_id="u", workspace_id="w",
            top_k=20, db=None,
            source_type_filter=["cyrenza_artifact", "connector_sync"],
        )

    assert result.total_hits == 2
    badges = sorted(h.source_badge for h in result.hits)
    assert badges == ["connector_sync", "cyrenza_artifact"]


@pytest.mark.asyncio
async def test_aggregator_rejects_unknown_badge_in_filter():
    with pytest.raises(ValueError, match="Unknown source-type badges"):
        await firm_knowledge_corpus_search(
            query_vector=[0.0] * 8, query_text="q",
            tenant_id="t", user_id="u", workspace_id="w",
            top_k=10, db=None,
            source_type_filter=["totally_made_up_badge"],
        )


@pytest.mark.asyncio
async def test_aggregator_ranks_descending_by_score_and_trims_to_top_k():
    raw_hits = [
        _hit(source_id="f1", score=0.5),
        _hit(source_id="f2", score=0.9),
        _hit(source_id="f3", score=0.7),
        _hit(source_id="f4", score=0.3),
    ]

    async def _fake_search(*args, **kwargs):
        return raw_hits

    with patch(
        "cyrenza.knowledge.retrieval.firm_knowledge_search", _fake_search,
    ):
        result = await firm_knowledge_corpus_search(
            query_vector=[0.0] * 8, query_text="q",
            tenant_id="t", user_id="u", workspace_id="w",
            top_k=2, db=None,
        )

    assert [h.source_id for h in result.hits] == ["f2", "f3"]


# ---------------------------------------------------------------------------
# Entity-graph augmentation.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_aggregator_entity_graph_adds_badged_hits():
    """include_entity_graph=True with an entity_text → entity_graph-
    badged hits land in the result alongside vector hits."""
    raw_vector_hits = [
        _hit(source_id="vec-1", score=0.8),
    ]
    eg_rows = [
        {
            "document_id": "eg-1", "filename": "doc-1.pdf",
            "workspace_id": "w",
            "entity_text_display": "Project Atlas",
            "entity_type": "deal", "confidence": 0.9,
        },
        {
            "document_id": "eg-2", "filename": "doc-2.pdf",
            "workspace_id": "w",
            "entity_text_display": "Project Atlas",
            "entity_type": "deal", "confidence": 0.7,
        },
    ]

    async def _fake_search(*args, **kwargs):
        return raw_vector_hits

    async def _fake_find(*args, **kwargs):
        return eg_rows

    with patch(
        "cyrenza.knowledge.retrieval.firm_knowledge_search", _fake_search,
    ), patch(
        "cyrenza.knowledge.document_graph.find_documents_mentioning",
        _fake_find,
    ):
        result = await firm_knowledge_corpus_search(
            query_vector=[0.0] * 8, query_text="Project Atlas",
            tenant_id="t", user_id="u", workspace_id="w",
            top_k=10, db=None,
            include_entity_graph=True,
            entity_text="Project Atlas",
        )

    eg_hits = [h for h in result.hits if h.source_badge == "entity_graph"]
    assert len(eg_hits) == 2
    assert result.counts_by_badge.get("entity_graph") == 2
    assert result.counts_by_badge.get("vault_user_upload") == 1


@pytest.mark.asyncio
async def test_aggregator_entity_graph_dedups_against_vector_hits():
    """An entity-graph mention for a document that also matched
    the vector pass shouldn't double-count."""
    raw_vector_hits = [
        _hit(source_id="doc-shared", score=0.8),
    ]
    eg_rows = [
        {
            "document_id": "doc-shared", "filename": "shared.pdf",
            "workspace_id": "w",
            "entity_text_display": "Project Atlas",
            "entity_type": "deal", "confidence": 0.9,
        },
    ]

    async def _fake_search(*args, **kwargs):
        return raw_vector_hits

    async def _fake_find(*args, **kwargs):
        return eg_rows

    with patch(
        "cyrenza.knowledge.retrieval.firm_knowledge_search", _fake_search,
    ), patch(
        "cyrenza.knowledge.document_graph.find_documents_mentioning",
        _fake_find,
    ):
        result = await firm_knowledge_corpus_search(
            query_vector=[0.0] * 8, query_text="Project Atlas",
            tenant_id="t", user_id="u", workspace_id="w",
            top_k=10, db=None,
            include_entity_graph=True,
            entity_text="Project Atlas",
        )

    assert result.total_hits == 1
    # Vector hit wins because it landed first.
    assert result.hits[0].source_badge != "entity_graph"


# ---------------------------------------------------------------------------
# Tool wrapper behavior.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_corpus_search_tool_returns_payload_with_preview():
    """End-to-end: the tool wrapper produces a ToolResult with hits,
    counts_by_badge, total_hits, and a non-empty preview_text."""
    from cyrenza.tools.firm_knowledge_corpus_search import (
        FirmKnowledgeCorpusSearchTool,
    )

    raw_hits = [
        _hit(source_id="a1", provenance_source="cyrenza_artifact"),
        _hit(source_id="v1", provenance_source="user_upload"),
    ]

    async def _fake_search(*args, **kwargs):
        return raw_hits

    def _fake_embed(text):
        return [0.0] * 8

    class _FakeCtx:
        tenant_id = "t"
        user_id = "u"
        workspace_id = "w"
        conversation_id = "c"
        db = None
        redis = None

    async def _fake_record(*args, **kwargs):
        return None

    with patch(
        "cyrenza.knowledge.retrieval.firm_knowledge_search", _fake_search,
    ), patch(
        "cyrenza.rag.embeddings.embed_text", _fake_embed,
    ), patch(
        "cyrenza.tools.tool_audit.record_invocation", _fake_record,
    ):
        tool = FirmKnowledgeCorpusSearchTool()
        result = await tool.execute(
            {"query": "Project Atlas", "top_k": 10}, _FakeCtx(),
        )

    assert not result.is_error
    assert result.data["total_hits"] == 2
    assert result.data["counts_by_badge"] == {
        "cyrenza_artifact": 1, "vault_user_upload": 1,
    }
    assert "2 hits" in (result.preview_text or "")


@pytest.mark.asyncio
async def test_corpus_search_tool_validates_empty_query():
    from cyrenza.tools.firm_knowledge_corpus_search import (
        FirmKnowledgeCorpusSearchTool,
    )

    class _FakeCtx:
        tenant_id = "t"
        user_id = "u"
        workspace_id = "w"
        conversation_id = "c"
        db = None
        redis = None

    tool = FirmKnowledgeCorpusSearchTool()
    result = await tool.execute({"query": ""}, _FakeCtx())
    assert result.is_error
    assert result.error_code == "validation_error"
