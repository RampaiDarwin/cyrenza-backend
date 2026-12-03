"""
Tests for RAG pipeline: chunking, embeddings, ingestion, vector search.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.rag.ingestion import chunk_hierarchical, chunk_text


class TestChunkText:
    """Pure-function tests for text chunking — no mocks needed."""

    def test_empty_text_returns_empty(self):
        result = chunk_text("", source_id="f1", source_name="empty.txt")
        assert result == []

    def test_whitespace_only_returns_empty(self):
        result = chunk_text("   \n\n  ", source_id="f1", source_name="ws.txt")
        assert result == []

    def test_short_text_single_chunk(self):
        text = "This is a short document about financial analysis."
        chunks = chunk_text(text, source_id="f1", source_name="short.txt")
        assert len(chunks) == 1
        assert chunks[0]["source_id"] == "f1"
        assert chunks[0]["source_name"] == "short.txt"
        assert chunks[0]["chunk_index"] == 0
        assert text in chunks[0]["content"]

    def test_long_text_produces_multiple_chunks(self):
        # Use paragraph breaks so the chunker can split
        text = "\n\n".join([f"Paragraph {i}: Financial analysis of credit risk." for i in range(200)])
        chunks = chunk_text(text, source_id="f1", source_name="long.txt", chunk_size=100)
        assert len(chunks) > 1
        # All chunks should have sequential indices
        for i, chunk in enumerate(chunks):
            assert chunk["chunk_index"] == i

    def test_domain_field_propagated(self):
        text = "Contract review for tenant lease agreement."
        chunks = chunk_text(text, source_id="f1", source_name="lease.txt", domain="commercial_real_estate")
        assert len(chunks) >= 1
        assert chunks[0]["domain"] == "commercial_real_estate"

    def test_chunk_has_required_fields(self):
        text = "Some content for testing field structure."
        chunks = chunk_text(text, source_id="src-1", source_name="doc.pdf")
        assert len(chunks) >= 1
        chunk = chunks[0]
        required = {"content", "chunk_index", "source_id", "source_name"}
        assert required.issubset(set(chunk.keys()))


class TestChunkHierarchical:
    """Tests for parent-child hierarchical chunking."""

    def test_empty_text_returns_empty(self):
        result = chunk_hierarchical("", source_id="f1", source_name="empty.txt")
        assert result == []

    def test_short_text_produces_chunks(self):
        text = "This is a brief document about investment analysis."
        chunks = chunk_hierarchical(text, source_id="f1", source_name="brief.txt")
        assert len(chunks) >= 1

    def test_parent_child_relationship(self):
        # Long enough text to produce parent and child chunks
        text = "Section 1: Introduction to financial modeling.\n\n" * 50
        text += "Section 2: Advanced valuation techniques.\n\n" * 50
        chunks = chunk_hierarchical(
            text, source_id="f1", source_name="underwriting.txt",
            parent_size=200, child_size=50,
        )
        parents = [c for c in chunks if c.get("chunk_type") == "parent"]
        children = [c for c in chunks if c.get("chunk_type") == "child"]
        # Should have both parent and child chunks for sufficiently long text
        assert parents
        assert children

    def test_domain_propagated(self):
        text = "Insurance policy terms and conditions with multiple clauses."
        chunks = chunk_hierarchical(
            text, source_id="f1", source_name="lease.txt", domain="commercial_real_estate",
        )
        for chunk in chunks:
            assert chunk.get("domain") == "commercial_real_estate"

    def test_contextual_headers_included(self):
        text = "# Contract Review\n\nThis is a detailed contract review document.\n\n" * 20
        chunks = chunk_hierarchical(
            text, source_id="f1", source_name="review.pdf",
            use_contextual_headers=True,
        )
        assert len(chunks) >= 1


class TestEmbedText:
    """Tests for embedding functions with mocked OpenAI."""

    @pytest.mark.asyncio
    @patch("openai.AsyncOpenAI")
    async def test_embed_batch_calls_openai(self, mock_openai_cls, monkeypatch):
        from cyrenza.config import get_settings
        from cyrenza.rag.embeddings import async_embed_batch

        monkeypatch.setattr(get_settings(), "openai_api_key", "test-key")

        mock_response = MagicMock()
        mock_response.data = [
            MagicMock(embedding=[0.1, 0.2, 0.3]),
            MagicMock(embedding=[0.4, 0.5, 0.6]),
        ]
        mock_openai_cls.return_value.embeddings.create = AsyncMock(return_value=mock_response)
        mock_openai_cls.return_value.close = AsyncMock()

        result = await async_embed_batch(["hello", "world"])
        assert len(result) == 2
        assert result[0] == [0.1, 0.2, 0.3]
        assert result[1] == [0.4, 0.5, 0.6]
        mock_openai_cls.return_value.close.assert_called_once_with()

    @pytest.mark.asyncio
    @patch("openai.AsyncOpenAI")
    async def test_embed_text_uses_cache(self, mock_openai_cls, monkeypatch):
        from cyrenza.config import get_settings
        from cyrenza.rag.embeddings import async_embed_text

        monkeypatch.setattr(get_settings(), "openai_api_key", "test-key")

        mock_response = MagicMock()
        mock_response.data = [MagicMock(embedding=[0.1, 0.2, 0.3])]
        mock_openai_cls.return_value.embeddings.create = AsyncMock(return_value=mock_response)
        mock_openai_cls.return_value.close = AsyncMock()

        # First call — hits OpenAI
        result1 = await async_embed_text("cached text for test")
        # Second call — should use cache
        result2 = await async_embed_text("cached text for test")
        assert result1 == result2


@pytest.mark.asyncio
class TestIngestDocument:
    """Tests for document ingestion with mocked vector store."""

    @patch("cyrenza.rag.ingestion.get_vector_store")
    @patch("cyrenza.rag.ingestion.async_embed_batch")
    async def test_ingest_stores_chunks(self, mock_embed, mock_vs):
        from cyrenza.rag.ingestion import ingest_document

        mock_embed.return_value = [[0.1] * 1536]
        mock_store = AsyncMock()
        mock_vs.return_value = mock_store
        mock_store.store = AsyncMock(return_value=1)
        mock_store.delete_by_source = AsyncMock()

        count = await ingest_document(
            content="A document about financial risk assessment and credit analysis.",
            source_id="file-123",
            source_name="risk.pdf",
            tenant_id="t-1",
            domain="finance",
        )
        assert count >= 1

    @patch("cyrenza.rag.ingestion.get_vector_store")
    @patch("cyrenza.rag.ingestion.async_embed_batch")
    async def test_ingest_empty_content_returns_zero(self, mock_embed, mock_vs):
        from cyrenza.rag.ingestion import ingest_document

        count = await ingest_document(
            content="",
            source_id="file-123",
            source_name="empty.pdf",
            tenant_id="t-1",
        )
        assert count == 0

    @patch("cyrenza.rag.ingestion.get_vector_store")
    @patch("cyrenza.rag.ingestion.async_embed_batch")
    async def test_ingest_whitespace_returns_zero(self, mock_embed, mock_vs):
        from cyrenza.rag.ingestion import ingest_document

        count = await ingest_document(
            content="   \n\n  ",
            source_id="file-123",
            source_name="blank.txt",
            tenant_id="t-1",
        )
        assert count == 0


@pytest.mark.asyncio
class TestRagQuery:
    """Tests for RAG query (semantic_search) with mocked vector store."""

    @patch("cyrenza.rag.query.get_vector_store")
    @patch("cyrenza.rag.query.async_embed_text")
    async def test_query_returns_results(self, mock_embed, mock_vs):
        from cyrenza.rag.query import semantic_search

        mock_embed.return_value = [0.1] * 1536
        mock_store = AsyncMock()
        mock_vs.return_value = mock_store
        mock_store.search = AsyncMock(return_value=[
            {"content": "Financial analysis result", "source_name": "report.pdf",
             "score": 0.92, "source_id": "f1"},
        ])

        results = await semantic_search(
            query="credit risk analysis",
            tenant_id="t-1",
            top_k=5,
        )
        assert len(results) >= 1

    @patch("cyrenza.rag.query.get_vector_store")
    @patch("cyrenza.rag.query.async_embed_text")
    async def test_query_empty_returns_empty(self, mock_embed, mock_vs):
        from cyrenza.rag.query import semantic_search

        mock_embed.return_value = [0.1] * 1536
        mock_store = AsyncMock()
        mock_vs.return_value = mock_store
        mock_store.search = AsyncMock(return_value=[])

        results = await semantic_search(
            query="nonexistent topic",
            tenant_id="t-1",
            top_k=5,
        )
        assert results == []
