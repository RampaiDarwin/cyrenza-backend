"""Tests for cyrenza.rag.query, rerank, and hyde — search, reranking, HyDE."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import MockVectorStore, _deterministic_vector

# =============================================================================
# Helpers
# =============================================================================

def _seed_store(store: MockVectorStore, tenant: str = "t1", n: int = 5):
    """Seed the mock vector store with n documents."""
    for i in range(n):
        content = f"Document {i} about {'finance' if i % 2 == 0 else 'legal'} topics."
        store._documents.append({
            "content": content,
            "source_id": f"src-{i}",
            "source_name": f"doc_{i}.txt",
            "chunk_id": f"chunk-{i}",
            "chunk_index": 0,
            "domain": "finance" if i % 2 == 0 else "legal",
            "chunk_type": "standard",
            "parent_chunk_id": "",
            "context_header": "",
            "section_path": "",
            "_vector": _deterministic_vector(content),
            "_tenant_id": tenant,
        })


def _seed_hierarchical(store: MockVectorStore, tenant: str = "t1"):
    """Seed with parent-child chunks."""
    parent_id = "parent-001"
    store._documents.append({
        "content": "Full parent content about contract review methodology.",
        "source_id": "src-h",
        "source_name": "contract.pdf",
        "chunk_id": parent_id,
        "chunk_index": 0,
        "domain": "legal",
        "chunk_type": "parent",
        "parent_chunk_id": "",
        "context_header": "Document: Contract | Section: Methodology",
        "section_path": "Methodology",
        "_vector": _deterministic_vector("Full parent content about contract review methodology."),
        "_tenant_id": tenant,
    })

    for i in range(3):
        child_content = f"Child chunk {i} discussing specific contract clause analysis."
        store._documents.append({
            "content": child_content,
            "source_id": "src-h",
            "source_name": "contract.pdf",
            "chunk_id": f"child-{i}",
            "chunk_index": i,
            "domain": "legal",
            "chunk_type": "child",
            "parent_chunk_id": parent_id,
            "context_header": "Document: Contract | Section: Clauses",
            "section_path": "Clauses",
            "_vector": _deterministic_vector(child_content),
            "_tenant_id": tenant,
        })


# =============================================================================
# Semantic search
# =============================================================================

class TestSemanticSearch:

    @pytest.mark.asyncio
    async def test_basic_retrieval(self, mock_embeddings, mock_vector_store):
        _seed_store(mock_vector_store)

        with patch("cyrenza.rag.query.get_vector_store", return_value=mock_vector_store), \
             patch("cyrenza.rag.query.async_embed_text",
                   side_effect=mock_embeddings[0].side_effect):
            from cyrenza.rag.query import semantic_search
            results = await semantic_search("finance topics", "t1", top_k=3)

            assert len(results) <= 3
            assert all(r["score"] > 0 for r in results)
            # Results are sorted by score descending
            scores = [r["score"] for r in results]
            assert scores == sorted(scores, reverse=True)

    @pytest.mark.asyncio
    async def test_tenant_isolation(self, mock_embeddings, mock_vector_store):
        _seed_store(mock_vector_store, tenant="t1")

        with patch("cyrenza.rag.query.get_vector_store", return_value=mock_vector_store), \
             patch("cyrenza.rag.query.async_embed_text",
                   side_effect=mock_embeddings[0].side_effect):
            from cyrenza.rag.query import semantic_search
            results = await semantic_search("finance", "wrong-tenant", top_k=5)
            assert len(results) == 0

    @pytest.mark.asyncio
    async def test_domain_filter(self, mock_embeddings, mock_vector_store):
        _seed_store(mock_vector_store)

        with patch("cyrenza.rag.query.get_vector_store", return_value=mock_vector_store), \
             patch("cyrenza.rag.query.async_embed_text",
                   side_effect=mock_embeddings[0].side_effect):
            from cyrenza.rag.query import semantic_search
            results = await semantic_search(
                "document topics", "t1", domain="finance", top_k=10,
            )
            assert all(r["domain"] == "finance" for r in results)

    @pytest.mark.asyncio
    async def test_source_ids_filter(self, mock_embeddings, mock_vector_store):
        _seed_store(mock_vector_store)

        with patch("cyrenza.rag.query.get_vector_store", return_value=mock_vector_store), \
             patch("cyrenza.rag.query.async_embed_text",
                   side_effect=mock_embeddings[0].side_effect):
            from cyrenza.rag.query import semantic_search
            results = await semantic_search(
                "topics", "t1", source_ids=["src-0", "src-1"], top_k=10,
            )
            assert all(r["source_id"] in ("src-0", "src-1") for r in results)

    @pytest.mark.asyncio
    async def test_min_score_filtering(self, mock_embeddings, mock_vector_store):
        _seed_store(mock_vector_store)

        with patch("cyrenza.rag.query.get_vector_store", return_value=mock_vector_store), \
             patch("cyrenza.rag.query.async_embed_text",
                   side_effect=mock_embeddings[0].side_effect):
            from cyrenza.rag.query import semantic_search
            # Very high min_score should filter most results
            results = await semantic_search("test", "t1", min_score=0.99)
            # May return 0 or very few results
            assert all(r["score"] >= 0.99 for r in results)

    @pytest.mark.asyncio
    async def test_parent_expansion(self, mock_embeddings, mock_vector_store):
        _seed_hierarchical(mock_vector_store)

        with patch("cyrenza.rag.query.get_vector_store", return_value=mock_vector_store), \
             patch("cyrenza.rag.query.async_embed_text",
                   side_effect=mock_embeddings[0].side_effect), \
             patch("cyrenza.config.get_settings") as mock_settings:
            settings = mock_settings.return_value
            settings.rag_use_hyde = False
            settings.rerank_enabled = False
            settings.rag_over_fetch_multiplier = 2
            settings.rag_hierarchical_chunking = True

            from cyrenza.rag.query import semantic_search
            results = await semantic_search(
                "contract clause", "t1", use_parent_expansion=True, top_k=5,
            )
            # Should return parent chunks (expanded from child matches)
            parent_results = [r for r in results if r.get("chunk_type") == "parent"]
            assert len(parent_results) >= 1


# =============================================================================
# Reranking
# =============================================================================

class TestRerank:

    @pytest.mark.asyncio
    async def test_rerank_reorders_results(self):
        from cyrenza.rag.rerank import rerank

        docs = [
            {"content": "Short", "score": 0.5, "source_id": "a"},
            {"content": "Medium length content", "score": 0.6, "source_id": "b"},
            {"content": "Very long and detailed content about finance", "score": 0.7, "source_id": "c"},
        ]

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "results": [
                {"index": 2, "relevance_score": 0.95},
                {"index": 0, "relevance_score": 0.8},
                {"index": 1, "relevance_score": 0.6},
            ]
        }

        mock_client_instance = AsyncMock()
        mock_client_instance.post = AsyncMock(return_value=mock_response)
        mock_client_instance.__aenter__ = AsyncMock(return_value=mock_client_instance)
        mock_client_instance.__aexit__ = AsyncMock()

        with patch("cyrenza.rag.rerank.get_settings") as mock_s:
            mock_s.return_value.cohere_api_key = "test-key"
            mock_s.return_value.rerank_model = "rerank-v3.5"

            with patch("httpx.AsyncClient", return_value=mock_client_instance):
                result = await rerank("finance query", docs, top_k=3)
                assert len(result) == 3
                assert result[0]["source_id"] == "c"
                assert result[0]["score"] == 0.95

    @pytest.mark.asyncio
    async def test_rerank_no_api_key_returns_original(self):
        from cyrenza.rag.rerank import rerank

        docs = [{"content": "A", "score": 0.5}, {"content": "B", "score": 0.6}]

        with patch("cyrenza.config.get_settings") as mock_s:
            mock_s.return_value.cohere_api_key = ""  # No key
            result = await rerank("test", docs, top_k=2)
            assert len(result) == 2
            assert result[0]["content"] == "A"  # Original order preserved

    @pytest.mark.asyncio
    async def test_rerank_api_failure_returns_original(self):
        from cyrenza.rag.rerank import rerank

        docs = [{"content": "X", "score": 0.5}, {"content": "Y", "score": 0.6}]

        with patch("cyrenza.config.get_settings") as mock_s:
            mock_s.return_value.cohere_api_key = "test-key"
            mock_s.return_value.rerank_model = "rerank-v3.5"

            with patch("httpx.AsyncClient") as mock_client:
                mock_client.return_value.__aenter__ = AsyncMock(
                    return_value=MagicMock(post=AsyncMock(side_effect=Exception("API down"))),
                )
                mock_client.return_value.__aexit__ = AsyncMock()

                result = await rerank("test", docs, top_k=2)
                assert len(result) == 2  # Fallback to original


# =============================================================================
# HyDE
# =============================================================================

class TestHyDE:

    def test_should_use_hyde_long_query(self):
        from cyrenza.rag.hyde import _should_use_hyde
        assert _should_use_hyde("What is the financial impact of climate change on insurance?")

    def test_should_use_hyde_question_mark(self):
        from cyrenza.rag.hyde import _should_use_hyde
        assert _should_use_hyde("price?")

    def test_should_not_use_hyde_short_query(self):
        from cyrenza.rag.hyde import _should_use_hyde
        assert not _should_use_hyde("hello")
        assert not _should_use_hyde("revenue")

    @pytest.mark.asyncio
    async def test_generate_hypothetical_answer(self):
        # 2026-07-02: HyDE routes through the shared provider layer (R5), so mock
        # stream_with_fallback rather than the old direct anthropic client.
        from cyrenza.llm.providers import BlockDelta, MessageEnd
        from cyrenza.rag.hyde import generate_hypothetical_answer

        async def _fake_events():
            yield BlockDelta(
                block_index=0, delta_type="text_delta",
                text="Insurance premiums increase due to climate risk.",
            )
            yield MessageEnd(stop_reason="end_turn", input_tokens=50, output_tokens=12)

        fake_model = MagicMock()
        fake_model.model_id = "gpt-5.4-mini"
        fake_model.provider = "openai"

        with patch("cyrenza.rag.hyde.get_settings") as mock_s:
            mock_s.return_value.rag_use_hyde = True

            with patch(
                "cyrenza.llm.providers.stream_with_fallback",
                new=AsyncMock(return_value=(_fake_events(), fake_model, "openai")),
            ):
                result = await generate_hypothetical_answer(
                    "What is the impact of climate change on insurance premiums?",
                    domain="insurance",
                )
                assert result is not None
                assert "insurance" in result.lower()

    @pytest.mark.asyncio
    async def test_hyde_returns_none_for_short_query(self):
        from cyrenza.rag.hyde import generate_hypothetical_answer
        result = await generate_hypothetical_answer("hello")
        assert result is None

    @pytest.mark.asyncio
    async def test_hyde_returns_none_when_disabled(self):
        from cyrenza.rag.hyde import generate_hypothetical_answer

        with patch("cyrenza.config.get_settings") as mock_s:
            mock_s.return_value.rag_use_hyde = False
            result = await generate_hypothetical_answer(
                "What is the financial impact of climate change?",
            )
            assert result is None
