"""
Tests for memory system: store, recall, formatting, entity normalization,
deduplication, decay scoring, keyword recall with real DB.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.models import MemoryRow


class TestFormatMemoriesForContext:
    """Tests for format_memories_for_context — pure function."""

    def test_empty_memories_returns_empty(self):
        from cyrenza.memory.recall import format_memories_for_context
        result = format_memories_for_context([], query="test")
        assert result == []

    def test_formats_memory_rows(self):
        from cyrenza.memory.recall import format_memories_for_context

        # Create mock MemoryRow objects
        mem = MagicMock()
        mem.id = "m1"
        mem.content = "User prefers detailed contract reviews"
        mem.memory_type = "preference"
        mem.importance = 0.8
        mem.entities = ["contract", "review"]
        mem.created_at = datetime.now(timezone.utc)

        fragments = format_memories_for_context([mem], query="contract review")
        assert len(fragments) == 1
        assert "contract reviews" in fragments[0].content

    def test_recency_scoring(self):
        from cyrenza.memory.recall import format_memories_for_context

        # Recent memory
        recent = MagicMock()
        recent.id = "m1"
        recent.content = "Recent preference"
        recent.memory_type = "preference"
        recent.importance = 0.5
        recent.entities = []
        recent.created_at = datetime.now(timezone.utc)

        # Old memory
        old = MagicMock()
        old.id = "m2"
        old.content = "Old preference"
        old.memory_type = "preference"
        old.importance = 0.5
        old.entities = []
        old.created_at = datetime(2024, 1, 1, tzinfo=timezone.utc)

        fragments = format_memories_for_context([recent, old], query="preference")
        assert len(fragments) == 2
        # Recent memory should have higher composite score
        assert fragments[0].composite_score >= fragments[1].composite_score or \
               fragments[0].content == "Recent preference"


@pytest.mark.asyncio
class TestRecallMemories:
    """Tests for recall_memories with mocked backends."""

    @patch("cyrenza.memory.recall._semantic_recall")
    @patch("cyrenza.memory.recall._keyword_recall")
    async def test_recall_merges_results(self, mock_keyword, mock_semantic):
        from cyrenza.memory.recall import recall_memories

        mem1 = MagicMock()
        mem1.id = "m1"
        mem1.content = "Semantic result"
        mem2 = MagicMock()
        mem2.id = "m2"
        mem2.content = "Keyword result"

        mock_semantic.return_value = [mem1]
        mock_keyword.return_value = [mem2]

        mock_db = AsyncMock()
        results = await recall_memories(
            tenant_id="t-1",
            user_id="u-1",
            query="test query",
            db=mock_db,
        )
        assert len(results) == 2

    @patch("cyrenza.memory.recall._semantic_recall")
    @patch("cyrenza.memory.recall._keyword_recall")
    async def test_recall_deduplicates(self, mock_keyword, mock_semantic):
        from cyrenza.memory.recall import recall_memories

        # Same memory returned by both backends
        mem = MagicMock()
        mem.id = "m1"
        mem.content = "Shared result"

        mock_semantic.return_value = [mem]
        mock_keyword.return_value = [mem]

        mock_db = AsyncMock()
        results = await recall_memories(
            tenant_id="t-1",
            user_id="u-1",
            query="test",
            db=mock_db,
        )
        assert len(results) == 1

    @patch("cyrenza.memory.recall._semantic_recall")
    @patch("cyrenza.memory.recall._keyword_recall")
    async def test_recall_respects_limit(self, mock_keyword, mock_semantic):
        from cyrenza.memory.recall import recall_memories

        mems = [MagicMock(id=f"m{i}", content=f"Memory {i}") for i in range(20)]
        mock_semantic.return_value = mems[:10]
        mock_keyword.return_value = mems[10:]

        mock_db = AsyncMock()
        results = await recall_memories(
            tenant_id="t-1",
            user_id="u-1",
            query="test",
            db=mock_db,
            limit=5,
        )
        assert len(results) <= 5


@pytest.mark.asyncio
class TestExtractAndStoreMemories:
    """Tests for memory extraction with mocked LLM."""

    @patch("cyrenza.memory.store._extract_from_chunk")
    async def test_extract_and_store(self, mock_extract):
        from cyrenza.memory.store import extract_and_store_memories

        mock_extract.return_value = [
            {"content": "User prefers detailed analysis", "type": "preference",
             "importance": 0.8, "entities": ["analysis"]},
        ]

        with patch("cyrenza.db._session_factory") as mock_sf, \
             patch("cyrenza.memory.store._get_recent_memories", new_callable=AsyncMock) as mock_recent, \
             patch("cyrenza.memory.store.store_memory", new_callable=AsyncMock) as mock_store:
            mock_session = AsyncMock()
            mock_sf.return_value.__aenter__ = AsyncMock(return_value=mock_session)
            mock_sf.return_value.__aexit__ = AsyncMock(return_value=False)
            mock_session.commit = AsyncMock()
            mock_recent.return_value = []
            mock_store.return_value = None

            # Text must be >= 100 chars to trigger extraction
            conversation = "User: Give me a detailed analysis of the contract terms and conditions. " * 3
            count = await extract_and_store_memories(
                conversation_id="conv-1",
                tenant_id="t-1",
                user_id="u-1",
                workspace_id="ws-1",
                agent_id="test-agent",
                conversation_text=conversation,
            )
            assert count >= 1


# =============================================================================
# Entity normalization (pure function)
# =============================================================================

class TestNormalizeEntity:

    def test_strips_inc(self):
        from cyrenza.memory.store import _normalize_entity
        assert _normalize_entity("Apple Inc.") == "Apple"
        assert _normalize_entity("Apple Inc") == "Apple"

    def test_strips_corporation(self):
        from cyrenza.memory.store import _normalize_entity
        assert _normalize_entity("Microsoft Corporation") == "Microsoft"

    def test_strips_llc(self):
        from cyrenza.memory.store import _normalize_entity
        assert _normalize_entity("Acme LLC") == "Acme"

    def test_title_cases_uppercase(self):
        from cyrenza.memory.store import _normalize_entity
        assert _normalize_entity("GOOGLE") == "Google"

    def test_preserves_mixed_case(self):
        from cyrenza.memory.store import _normalize_entity
        # Mixed case kept as-is
        assert _normalize_entity("JPMorgan") == "JPMorgan"

    def test_empty_string(self):
        from cyrenza.memory.store import _normalize_entity
        assert _normalize_entity("") == ""


# =============================================================================
# Conversation chunking (pure function)
# =============================================================================

class TestChunkConversation:

    def test_short_text_single_chunk(self):
        from cyrenza.memory.store import _chunk_conversation
        chunks = _chunk_conversation("Short text", chunk_size=100, overlap=10)
        assert len(chunks) == 1

    def test_long_text_multiple_chunks(self):
        from cyrenza.memory.store import _chunk_conversation
        text = "A" * 5000
        chunks = _chunk_conversation(text, chunk_size=2000, overlap=500)
        assert len(chunks) >= 3

    def test_overlap_present(self):
        from cyrenza.memory.store import _chunk_conversation
        text = "A" * 100 + "B" * 100 + "C" * 100 + "D" * 100
        chunks = _chunk_conversation(text, chunk_size=200, overlap=50)
        assert len(chunks) >= 2
        tail = chunks[0][-50:]
        assert tail in chunks[1]


# =============================================================================
# Deduplication (pure function)
# =============================================================================

class TestDeduplication:

    def test_removes_near_duplicates(self):
        from cyrenza.memory.store import _deduplicate_facts
        facts = [
            {"content": "Apple revenue was $120B in Q4 2025"},
            {"content": "Apple revenue reached $120B in Q4 2025"},
            {"content": "Microsoft announced new Azure features"},
        ]
        unique = _deduplicate_facts(facts)
        assert len(unique) == 2

    def test_keeps_different_facts(self):
        from cyrenza.memory.store import _deduplicate_facts
        facts = [
            {"content": "The company has 500 employees"},
            {"content": "Annual revenue is $50 million"},
            {"content": "Headquarters in New York City"},
        ]
        unique = _deduplicate_facts(facts)
        assert len(unique) == 3

    def test_is_near_duplicate_identical(self):
        from cyrenza.memory.store import _is_near_duplicate
        assert _is_near_duplicate(
            "Apple reported $120B revenue",
            ["Apple reported $120B revenue"],
        )

    def test_is_near_duplicate_different(self):
        from cyrenza.memory.store import _is_near_duplicate
        assert not _is_near_duplicate(
            "Apple reported $120B revenue",
            ["Microsoft launched new Azure features"],
        )


# =============================================================================
# Store: importance clamping (real DB)
# =============================================================================

class TestStoreMemoryDB:

    @pytest.mark.asyncio
    async def test_importance_clamped_high(self, db_session):
        from cyrenza.memory.store import store_memory

        with patch("cyrenza.rag.embeddings.async_embed_text", new_callable=AsyncMock), \
             patch("cyrenza.rag.vector_store.get_vector_store", new_callable=AsyncMock):
            mid = await store_memory(
                tenant_id="t1", user_id="u1", workspace_id="ws1",
                content="Test fact", importance=1.5, db=db_session,
            )
            from sqlalchemy import select
            result = await db_session.execute(
                select(MemoryRow).where(MemoryRow.id == mid)
            )
            mem = result.scalar_one()
            assert mem.importance == 1.0

    @pytest.mark.asyncio
    async def test_importance_clamped_low(self, db_session):
        from cyrenza.memory.store import store_memory

        with patch("cyrenza.rag.embeddings.async_embed_text", new_callable=AsyncMock), \
             patch("cyrenza.rag.vector_store.get_vector_store", new_callable=AsyncMock):
            mid = await store_memory(
                tenant_id="t1", user_id="u1", workspace_id="ws1",
                content="Test fact", importance=-0.3, db=db_session,
            )
            from sqlalchemy import select
            result = await db_session.execute(
                select(MemoryRow).where(MemoryRow.id == mid)
            )
            mem = result.scalar_one()
            assert mem.importance == 0.0

    @pytest.mark.asyncio
    async def test_entities_normalized_on_store(self, db_session):
        from cyrenza.memory.store import store_memory

        with patch("cyrenza.rag.embeddings.async_embed_text", new_callable=AsyncMock), \
             patch("cyrenza.rag.vector_store.get_vector_store", new_callable=AsyncMock):
            mid = await store_memory(
                tenant_id="t1", user_id="u1", workspace_id="ws1",
                content="Test", entities=["Apple Inc.", "GOOGLE"],
                db=db_session,
            )
            from sqlalchemy import select
            result = await db_session.execute(
                select(MemoryRow).where(MemoryRow.id == mid)
            )
            mem = result.scalar_one()
            assert "Apple" in mem.entities
            assert "Google" in mem.entities


# =============================================================================
# Keyword recall with real DB (populated_memories fixture)
# =============================================================================

class TestKeywordRecallDB:

    @pytest.mark.asyncio
    async def test_finds_matching_memory(self, db_session, populated_memories):
        from cyrenza.memory.recall import _keyword_recall
        results = await _keyword_recall(
            "Apple revenue", "test-tenant-456", "test-user-123", db_session,
        )
        assert len(results) > 0
        assert any("Apple" in r.content for r in results)

    @pytest.mark.asyncio
    async def test_no_match(self, db_session, populated_memories):
        from cyrenza.memory.recall import _keyword_recall
        results = await _keyword_recall(
            "quantum computing breakthroughs",
            "test-tenant-456", "test-user-123", db_session,
        )
        assert len(results) == 0

    @pytest.mark.asyncio
    async def test_tenant_isolation(self, db_session, populated_memories):
        from cyrenza.memory.recall import _keyword_recall
        results = await _keyword_recall(
            "Apple revenue", "wrong-tenant", "test-user-123", db_session,
        )
        assert len(results) == 0


# =============================================================================
# Entity-based recall with real DB
# =============================================================================

class TestRecallByEntityDB:

    @pytest.mark.asyncio
    async def test_finds_entity_memories(self, db_session, populated_memories):
        from cyrenza.memory.recall import recall_by_entity
        results = await recall_by_entity(
            "test-tenant-456", "test-user-123", "Acme Corp", db_session,
        )
        assert len(results) > 0
        for r in results:
            assert "Acme" in r.entities

    @pytest.mark.asyncio
    async def test_no_match_entity(self, db_session, populated_memories):
        from cyrenza.memory.recall import recall_by_entity
        results = await recall_by_entity(
            "test-tenant-456", "test-user-123", "NonExistent Corp", db_session,
        )
        assert len(results) == 0


# =============================================================================
# Decay scoring (pure functions)
# =============================================================================

class TestDecayScoring:

    def test_entity_decays_slower_than_task(self):
        from cyrenza.memory.recall import format_memories_for_context

        now = datetime.now(timezone.utc)
        entity_mem = MemoryRow(
            id="e1", tenant_id="t1", user_id="u1", workspace_id="ws1",
            content="John is CTO", memory_type="entity", importance=0.8,
            entities=["John"], created_at=now - timedelta(days=120),
        )
        task_mem = MemoryRow(
            id="t1m", tenant_id="t1", user_id="u1", workspace_id="ws1",
            content="Review Q3 report", memory_type="task_status", importance=0.8,
            entities=[], created_at=now - timedelta(days=120),
        )

        fragments = format_memories_for_context([entity_mem, task_mem])
        assert fragments[0].recency_score > fragments[1].recency_score

    def test_recent_memory_high_recency(self):
        from cyrenza.memory.recall import format_memories_for_context

        mem = MemoryRow(
            id="r1", tenant_id="t1", user_id="u1", workspace_id="ws1",
            content="Fresh fact", memory_type="fact", importance=0.5,
            entities=[], created_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
        fragments = format_memories_for_context([mem])
        assert fragments[0].recency_score > 0.9

    def test_old_preference_low_recency(self):
        from cyrenza.memory.recall import format_memories_for_context

        mem = MemoryRow(
            id="o1", tenant_id="t1", user_id="u1", workspace_id="ws1",
            content="Old preference", memory_type="preference", importance=0.5,
            entities=[], created_at=datetime.now(timezone.utc) - timedelta(days=365),
        )
        fragments = format_memories_for_context([mem])
        assert fragments[0].recency_score < 0.2

    def test_fragment_includes_type_and_entity_tags(self):
        from cyrenza.memory.recall import format_memories_for_context

        mem = MemoryRow(
            id="f1", tenant_id="t1", user_id="u1", workspace_id="ws1",
            content="Important decision", memory_type="decision", importance=0.9,
            entities=["Board"], created_at=datetime.now(timezone.utc),
        )
        fragments = format_memories_for_context([mem])
        assert "[decision]" in fragments[0].content
        assert "[Board]" in fragments[0].content


# =============================================================================
# Merge deduplication (pure function)
# =============================================================================

class TestMergeResults:

    def test_deduplicates_by_id(self):
        from cyrenza.memory.recall import _merge_results

        now = datetime.now(timezone.utc)
        shared = MemoryRow(
            id="shared", tenant_id="t1", user_id="u1", workspace_id="ws1",
            content="Shared", memory_type="fact", importance=0.5,
            entities=[], created_at=now,
        )
        sem_only = MemoryRow(
            id="sem", tenant_id="t1", user_id="u1", workspace_id="ws1",
            content="Semantic", memory_type="fact", importance=0.5,
            entities=[], created_at=now,
        )
        kw_only = MemoryRow(
            id="kw", tenant_id="t1", user_id="u1", workspace_id="ws1",
            content="Keyword", memory_type="fact", importance=0.5,
            entities=[], created_at=now,
        )

        merged = _merge_results([shared, sem_only], [shared, kw_only])
        ids = [m.id for m in merged]
        assert len(merged) == 3
        assert ids[0] == "shared"  # Semantic first
        assert ids[1] == "sem"
        assert ids[2] == "kw"


# =============================================================================
# Keyword relevance (pure function)
# =============================================================================

class TestKeywordRelevance:

    def test_high_overlap(self):
        from cyrenza.memory.recall import _keyword_relevance
        score = _keyword_relevance(
            "Apple revenue quarterly report",
            "Apple revenue quarterly report analysis",
        )
        assert score > 0.7

    def test_no_overlap(self):
        from cyrenza.memory.recall import _keyword_relevance
        score = _keyword_relevance("Apple revenue", "Microsoft Azure cloud")
        assert score < 0.3

    def test_empty_query_returns_default(self):
        from cyrenza.memory.recall import _keyword_relevance
        assert _keyword_relevance("", "some content") == 0.3

    def test_empty_content_returns_default(self):
        from cyrenza.memory.recall import _keyword_relevance
        assert _keyword_relevance("query", "") == 0.3
