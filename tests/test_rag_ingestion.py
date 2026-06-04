"""Tests for cyrenza.rag.ingestion — chunking, hierarchical strategy, structure preservation."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from cyrenza.rag.ingestion import (
    APPROX_CHARS_PER_TOKEN,
    CHUNK_SIZE_TOKENS,
    _build_context_header,
    _extract_document_context,
    _get_section_path,
    _split_into_blocks,
    chunk_hierarchical,
    chunk_text,
    ingest_document,
)

# =============================================================================
# Flat chunking
# =============================================================================

class TestChunkText:

    def test_basic_short_text(self):
        """Short text → one chunk with correct fields."""
        chunks = chunk_text("Hello world", "src-1", "test.txt", domain="legal")
        assert len(chunks) == 1
        assert chunks[0]["content"] == "Hello world"
        assert chunks[0]["source_id"] == "src-1"
        assert chunks[0]["source_name"] == "test.txt"
        assert chunks[0]["domain"] == "legal"
        assert chunks[0]["chunk_type"] == "standard"
        assert chunks[0]["chunk_index"] == 0
        assert chunks[0]["chunk_id"]  # Non-empty hash

    def test_empty_input(self):
        assert chunk_text("", "src-1", "test.txt") == []
        assert chunk_text("   \n  ", "src-1", "test.txt") == []

    def test_overlap_region(self):
        """Chunks that exceed char limit produce overlapping content."""
        # Create text exceeding one chunk (512 tokens * 4 chars = 2048 chars)
        para_a = "Alpha sentence. " * 80  # ~1280 chars
        para_b = "Beta sentence. " * 80   # ~1280 chars
        text = para_a.strip() + "\n\n" + para_b.strip()

        chunks = chunk_text(text, "src-1", "test.txt")
        assert len(chunks) >= 2

        # Verify overlap: end of chunk 0 appears at start of chunk 1
        overlap_chars = 50 * APPROX_CHARS_PER_TOKEN  # 200 chars
        tail_of_first = chunks[0]["content"][-overlap_chars:]
        assert tail_of_first in chunks[1]["content"]

    def test_preserves_code_fences(self):
        """Code blocks stay in a single chunk."""
        code_block = "```python\ndef hello():\n    print('world')\n```"
        text = f"Some intro text.\n\n{code_block}\n\nSome outro text."

        blocks = _split_into_blocks(text)
        # The code block should be one of the blocks
        assert any("```python" in b and "print('world')" in b for b in blocks)

    def test_preserves_markdown_tables(self):
        """Markdown tables stay in a single chunk."""
        table = "| Name | Value |\n| --- | --- |\n| A | 100 |\n| B | 200 |"
        text = f"Intro paragraph.\n\n{table}\n\nConclusion paragraph."

        blocks = _split_into_blocks(text)
        # The table should be one block
        table_blocks = [b for b in blocks if "| Name | Value |" in b]
        assert len(table_blocks) == 1
        assert "| A | 100 |" in table_blocks[0]
        assert "| B | 200 |" in table_blocks[0]

    def test_oversized_single_block(self):
        """A single block larger than char_limit gets its own chunk intact."""
        huge_block = "x" * (CHUNK_SIZE_TOKENS * APPROX_CHARS_PER_TOKEN + 500)
        chunks = chunk_text(huge_block, "src-1", "test.txt")
        assert len(chunks) == 1
        assert len(chunks[0]["content"]) > CHUNK_SIZE_TOKENS * APPROX_CHARS_PER_TOKEN

    def test_chunk_ids_are_deterministic(self):
        """Same input → same chunk IDs."""
        c1 = chunk_text("Consistent content here.", "src-1", "test.txt")
        c2 = chunk_text("Consistent content here.", "src-1", "test.txt")
        assert c1[0]["chunk_id"] == c2[0]["chunk_id"]

    def test_chunk_ids_differ_for_different_sources(self):
        c1 = chunk_text("Same content", "src-1", "test.txt")
        c2 = chunk_text("Same content", "src-2", "test.txt")
        assert c1[0]["chunk_id"] != c2[0]["chunk_id"]


# =============================================================================
# Hierarchical chunking
# =============================================================================

class TestChunkHierarchical:

    def test_empty_input(self):
        assert chunk_hierarchical("", "src-1", "test.txt") == []
        assert chunk_hierarchical("   ", "src-1", "test.txt") == []

    def test_creates_parent_and_children(self):
        """Hierarchical chunking produces both parent and child chunks."""
        # Build text large enough for at least 1 parent and multiple children
        text = "\n\n".join(f"Paragraph {i}. " * 30 for i in range(10))
        chunks = chunk_hierarchical(text, "src-1", "test.txt", domain="finance")

        parents = [c for c in chunks if c["chunk_type"] == "parent"]
        children = [c for c in chunks if c["chunk_type"] == "child"]
        assert len(parents) >= 1
        assert len(children) >= 1

        # Every child links to a parent
        parent_ids = {p["chunk_id"] for p in parents}
        for child in children:
            assert child["parent_chunk_id"] in parent_ids

    def test_contextual_headers(self):
        """Children have context_header with document title and section path."""
        text = "# Financial Report\n\n## Revenue\n\nRevenue was $100M.\n\n" * 50
        chunks = chunk_hierarchical(
            text, "src-1", "report.pdf", use_contextual_headers=True,
        )

        children = [c for c in chunks if c["chunk_type"] == "child"]
        assert len(children) > 0

        # At least some children have context headers
        headers = [c["context_header"] for c in children if c["context_header"]]
        assert len(headers) > 0
        assert any("Document: Financial Report" in h for h in headers)

    def test_section_path_computed(self):
        text = "# Title\n\n## Chapter 1\n\n### Section A\n\nContent A.\n\n" * 40
        chunks = chunk_hierarchical(text, "src-1", "doc.md")

        paths = [c["section_path"] for c in chunks if c["section_path"]]
        assert len(paths) > 0

    def test_small_text_single_parent(self):
        """Text smaller than parent_size produces exactly 1 parent."""
        text = "Short document content."
        chunks = chunk_hierarchical(text, "src-1", "small.txt")
        parents = [c for c in chunks if c["chunk_type"] == "parent"]
        assert len(parents) == 1
        assert parents[0]["content"] == "Short document content."


# =============================================================================
# Document context extraction
# =============================================================================

class TestDocumentContext:

    def test_extract_title_from_heading(self):
        ctx = _extract_document_context("# My Document\n\nContent here.", "file.md")
        assert ctx["title"] == "My Document"

    def test_extract_title_from_first_line(self):
        ctx = _extract_document_context("Some Title Line\n\nContent.", "file.txt")
        assert ctx["title"] == "Some Title Line"

    def test_extract_title_falls_back_to_first_line(self):
        ctx = _extract_document_context("\n\n\nContent.", "report.pdf")
        # First non-empty line is "Content.", used as title
        assert ctx["title"] == "Content."

    def test_extract_title_uses_source_name_when_all_empty(self):
        ctx = _extract_document_context("", "report.pdf")
        assert ctx["title"] == "report.pdf"

    def test_heading_index(self):
        text = "# H1\n\nParagraph\n\n## H2\n\nMore text\n\n### H3\n\nDeep"
        ctx = _extract_document_context(text, "doc.md")
        assert len(ctx["headings"]) == 3
        assert ctx["headings"][0][1] == "H1"
        assert ctx["headings"][0][2] == 1
        assert ctx["headings"][1][1] == "H2"
        assert ctx["headings"][1][2] == 2
        assert ctx["headings"][2][1] == "H3"
        assert ctx["headings"][2][2] == 3

    def test_get_section_path_empty(self):
        assert _get_section_path([], 0) == ""

    def test_get_section_path_hierarchy(self):
        headings = [(0, "Title", 1), (50, "Chapter 1", 2), (150, "Section A", 3)]
        path = _get_section_path(headings, 200)
        assert path == "Title > Chapter 1 > Section A"

    def test_get_section_path_clears_deeper(self):
        headings = [
            (0, "Title", 1),
            (50, "Chapter 1", 2),
            (100, "Section A", 3),
            (150, "Chapter 2", 2),  # This should clear Section A
        ]
        path = _get_section_path(headings, 200)
        assert path == "Title > Chapter 2"
        assert "Section A" not in path

    def test_build_context_header_with_section(self):
        h = _build_context_header("Report", "Revenue > Q4")
        assert h == "Document: Report | Section: Revenue > Q4"

    def test_build_context_header_no_section(self):
        h = _build_context_header("Report", "")
        assert h == "Document: Report"


# =============================================================================
# Block splitting
# =============================================================================

class TestSplitIntoBlocks:

    def test_paragraphs_split_on_double_newline(self):
        text = "Para one.\n\nPara two.\n\nPara three."
        blocks = _split_into_blocks(text)
        assert len(blocks) == 3

    def test_code_fence_stays_together(self):
        text = "Before.\n\n```\ncode line 1\ncode line 2\n```\n\nAfter."
        blocks = _split_into_blocks(text)
        code_blocks = [b for b in blocks if "```" in b]
        assert len(code_blocks) == 1
        assert "code line 1" in code_blocks[0]
        assert "code line 2" in code_blocks[0]

    def test_table_stays_together(self):
        text = "Intro.\n\n| A | B |\n| 1 | 2 |\n| 3 | 4 |\n\nOutro."
        blocks = _split_into_blocks(text)
        table_blocks = [b for b in blocks if "|" in b]
        assert len(table_blocks) == 1


# =============================================================================
# End-to-end ingestion
# =============================================================================

class TestIngestDocument:

    @pytest.mark.asyncio
    async def test_ingest_flat(self, mock_embeddings, mock_vector_store):
        """Full ingestion flow with flat chunking."""
        with patch("cyrenza.rag.ingestion.get_vector_store", return_value=mock_vector_store):
            with patch("cyrenza.rag.ingestion.async_embed_batch",
                       side_effect=mock_embeddings[1].side_effect):
                stored = await ingest_document(
                    content="Test document content for ingestion.",
                    source_id="src-1",
                    source_name="test.txt",
                    tenant_id="tenant-1",
                    domain="legal",
                    use_hierarchical=False,
                )
                assert stored >= 1
                assert len(mock_vector_store._documents) >= 1
                assert mock_vector_store._documents[0]["_tenant_id"] == "tenant-1"

    @pytest.mark.asyncio
    async def test_ingest_hierarchical(self, mock_embeddings, mock_vector_store):
        """Hierarchical ingestion creates both parents and children."""
        text = "\n\n".join(f"Paragraph {i}. " * 30 for i in range(10))

        with patch("cyrenza.rag.ingestion.get_vector_store", return_value=mock_vector_store):
            with patch("cyrenza.rag.ingestion.async_embed_batch",
                       side_effect=mock_embeddings[1].side_effect):
                stored = await ingest_document(
                    content=text,
                    source_id="src-2",
                    source_name="big.md",
                    tenant_id="tenant-1",
                    use_hierarchical=True,
                )
                assert stored > 1

                types = {d.get("chunk_type") for d in mock_vector_store._documents}
                assert "parent" in types
                assert "child" in types

    @pytest.mark.asyncio
    async def test_ingest_empty_returns_zero(self, mock_embeddings, mock_vector_store):
        with patch("cyrenza.rag.ingestion.get_vector_store", return_value=mock_vector_store):
            with patch("cyrenza.rag.ingestion.async_embed_batch",
                       side_effect=mock_embeddings[1].side_effect):
                stored = await ingest_document("", "src-3", "empty.txt", "tenant-1")
                assert stored == 0

    @pytest.mark.asyncio
    async def test_reingestion_deletes_old_chunks(self, mock_embeddings, mock_vector_store):
        """Re-ingesting the same source_id deletes old chunks first."""
        with patch("cyrenza.rag.ingestion.get_vector_store", return_value=mock_vector_store):
            with patch("cyrenza.rag.ingestion.async_embed_batch",
                       side_effect=mock_embeddings[1].side_effect):
                await ingest_document("First version.", "src-4", "doc.txt", "t1",
                                      use_hierarchical=False)
                first_count = len(mock_vector_store._documents)

                await ingest_document("Second version.", "src-4", "doc.txt", "t1",
                                      use_hierarchical=False)
                # Old chunks removed, new ones added — count should be same
                assert len(mock_vector_store._documents) == first_count
