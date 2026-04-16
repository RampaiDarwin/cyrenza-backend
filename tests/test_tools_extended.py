"""
Extended tool execution tests — vault_fetch_file, rag_query,
document_extract, delegate_agent, batch_process. Tests actual
execute() logic, not just parameter schemas.
"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from cyrenza.tools.base import ToolContext, ToolResult, ErrorCode


def _make_ctx(**overrides) -> ToolContext:
    defaults = {
        "tenant_id": "t-1",
        "workspace_id": "ws-1",
        "user_id": "u-1",
        "conversation_id": "conv-1",
        "db": AsyncMock(),
        "redis": AsyncMock(),
    }
    defaults.update(overrides)
    return ToolContext(**defaults)


def _mock_vault_file(**overrides):
    """Create a mock VaultFileRow with sensible defaults."""
    mock = MagicMock()
    mock.id = overrides.get("id", "f1")
    mock.filename = overrides.get("filename", "report.pdf")
    mock.tenant_id = overrides.get("tenant_id", "t-1")
    mock.workspace_id = overrides.get("workspace_id", "ws-1")
    mock.storage_path = overrides.get("storage_path", "/storage/report.pdf")
    mock.document_type = overrides.get("document_type", "pdf")
    mock.is_indexed = overrides.get("is_indexed", False)
    mock.size_bytes = overrides.get("size_bytes", 5000)
    mock.page_count = overrides.get("page_count", 10)
    # Phase 7 vault remediation (B2) fields — is_row_user_visible() inspects
    # both. Without real values a MagicMock is truthy and not in READY_STATUSES,
    # which would make every mocked file look like it's stuck in pending.
    mock.status = overrides.get("status", "ready")
    mock.deleted_at = overrides.get("deleted_at", None)
    return mock


# ---------------------------------------------------------------------------
# VaultFetchFileTool (Tranche 7 split — single-file read)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestVaultFetchFileTool:
    """Tests for vault_fetch_file tool execution logic."""

    async def test_vault_fetch_by_id(self):
        from cyrenza.tools.vault_fetch_file import VaultFetchFileTool
        tool = VaultFetchFileTool()
        assert tool.name == "vault_fetch_file"

        mock_file = _mock_vault_file()
        mock_db = AsyncMock()
        mock_db.get = AsyncMock(return_value=mock_file)
        ctx = _make_ctx(db=mock_db)

        with (
            patch("cyrenza.vault.reader.read_file_content", new_callable=AsyncMock) as mock_read,
            patch("cyrenza.vault.storage.get_download_url", new_callable=AsyncMock) as mock_url,
        ):
            mock_read.return_value = "Report content here with detailed analysis."
            mock_url.return_value = "https://storage.example.com/report.pdf"
            result = await tool.execute({"file_id": "f1"}, ctx)

        assert not result.is_error
        assert result.data["filename"] == "report.pdf"
        assert result.data["content"] == "Report content here with detailed analysis."
        assert result.data["download_url"] == "https://storage.example.com/report.pdf"
        assert result.data["truncated"] is False

    async def test_vault_fetch_pagination(self):
        from cyrenza.tools.vault_fetch_file import VaultFetchFileTool
        tool = VaultFetchFileTool()

        mock_file = _mock_vault_file()
        mock_db = AsyncMock()
        mock_db.get = AsyncMock(return_value=mock_file)
        ctx = _make_ctx(db=mock_db)

        long_content = "A" * 500  # 500 chars
        with (
            patch("cyrenza.vault.reader.read_file_content", new_callable=AsyncMock) as mock_read,
            patch("cyrenza.vault.storage.get_download_url", new_callable=AsyncMock) as mock_url,
        ):
            mock_read.return_value = long_content
            mock_url.return_value = "https://storage.example.com/report.pdf"
            result = await tool.execute(
                {"file_id": "f1", "offset": 100, "max_chars": 50}, ctx
            )

        assert not result.is_error
        assert result.data["truncated"] is True
        assert result.data["has_more"] is True
        assert len(result.data["content"]) == 50
        assert result.data["total_chars"] == 500

    async def test_vault_fetch_file_not_found(self):
        from cyrenza.tools.vault_fetch_file import VaultFetchFileTool
        tool = VaultFetchFileTool()

        mock_db = AsyncMock()
        mock_db.get = AsyncMock(return_value=None)
        ctx = _make_ctx(db=mock_db)

        result = await tool.execute({"file_id": "nonexistent"}, ctx)
        assert result.is_error
        assert "not found" in result.error_message.lower()

    async def test_vault_fetch_tenant_isolation(self):
        from cyrenza.tools.vault_fetch_file import VaultFetchFileTool
        tool = VaultFetchFileTool()

        mock_file = _mock_vault_file(tenant_id="tenant-b")
        mock_db = AsyncMock()
        mock_db.get = AsyncMock(return_value=mock_file)
        ctx = _make_ctx(tenant_id="tenant-a", db=mock_db)

        result = await tool.execute({"file_id": "f1"}, ctx)
        assert result.is_error
        assert "denied" in result.error_message.lower()

    async def test_vault_fetch_workspace_isolation(self):
        from cyrenza.tools.vault_fetch_file import VaultFetchFileTool
        tool = VaultFetchFileTool()

        mock_file = _mock_vault_file(workspace_id="other-ws")
        mock_db = AsyncMock()
        mock_db.get = AsyncMock(return_value=mock_file)
        ctx = _make_ctx(workspace_id="ws-1", db=mock_db)

        result = await tool.execute({"file_id": "f1"}, ctx)
        assert result.is_error
        assert "denied" in result.error_message.lower()


# ---------------------------------------------------------------------------
# RAGQueryTool
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestRagQueryTool:
    """Tests for rag_query tool execution logic."""

    async def test_rag_query_tool_schema(self):
        from cyrenza.tools.rag_query import RAGQueryTool
        tool = RAGQueryTool()
        assert tool.name == "rag_query"
        assert "query" in tool.parameters.get("required", [])

    async def test_rag_query_returns_results(self):
        from cyrenza.tools.rag_query import RAGQueryTool
        tool = RAGQueryTool()
        ctx = _make_ctx()

        mock_results = [
            {
                "content": "The federal funds rate was increased to 5.25%.",
                "score": 0.92,
                "source_id": "file-abc",
                "source_name": "fed_minutes.pdf",
                "chunk_id": "chunk-001",
                "chunk_type": "standard",
            },
            {
                "content": "Inflation remains above the 2% target.",
                "score": 0.85,
                "source_id": "file-def",
                "source_name": "economic_report.pdf",
                "chunk_id": "chunk-002",
            },
        ]

        with patch("cyrenza.rag.query.semantic_search", new_callable=AsyncMock) as mock_search:
            mock_search.return_value = mock_results
            result = await tool.execute(
                {"query": "federal funds rate", "top_k": 5}, ctx
            )

        assert not result.is_error
        assert result.data["total_found"] == 2
        assert result.data["results"][0]["score"] == 0.92
        assert "federal funds rate" in result.data["results"][0]["content"]
        mock_search.assert_called_once()

    async def test_rag_query_handles_error(self):
        from cyrenza.tools.rag_query import RAGQueryTool
        tool = RAGQueryTool()
        ctx = _make_ctx()

        with patch("cyrenza.rag.query.semantic_search", new_callable=AsyncMock) as mock_search:
            mock_search.side_effect = Exception("vector store unavailable")
            result = await tool.execute({"query": "test"}, ctx)

        assert result.is_error
        assert "RAG search failed" in result.error_message

    async def test_rag_query_clamps_top_k(self):
        from cyrenza.tools.rag_query import RAGQueryTool
        tool = RAGQueryTool()
        ctx = _make_ctx()

        with patch("cyrenza.rag.query.semantic_search", new_callable=AsyncMock) as mock_search:
            mock_search.return_value = []
            await tool.execute({"query": "test", "top_k": 999}, ctx)

        # top_k should be clamped to 30
        call_kwargs = mock_search.call_args[1]
        assert call_kwargs["top_k"] == 30


# ---------------------------------------------------------------------------
# DocumentExtractTool
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestDocumentExtractTool:
    """Tests for document_extract tool execution logic."""

    async def test_extract_tool_schema(self):
        from cyrenza.tools.document_extract import DocumentExtractTool
        tool = DocumentExtractTool()
        assert tool.name == "document_extract"
        assert "file_id" in tool.parameters.get("required", [])

    async def test_extract_basic_text(self):
        from cyrenza.tools.document_extract import DocumentExtractTool
        tool = DocumentExtractTool()

        mock_file = _mock_vault_file(document_type="pdf")
        mock_db = AsyncMock()
        mock_db.get = AsyncMock(return_value=mock_file)
        ctx = _make_ctx(db=mock_db)

        extraction = {
            "text": "This is a lease agreement between Acme Corp and Tenant LLC.",
            "tables": [],
            "quality": {
                "page_count": 3,
                "method": "pdfminer",
                "ocr_confidence": None,
                "text_confidence": 0.95,
            },
        }

        with patch(
            "cyrenza.vault.reader.read_file_with_quality",
            new_callable=AsyncMock,
            return_value=extraction,
        ):
            result = await tool.execute({"file_id": "f1"}, ctx)

        assert not result.is_error
        assert "lease agreement" in result.data["text"]
        assert result.data["page_count"] == 3

    async def test_extract_with_tables(self):
        from cyrenza.tools.document_extract import DocumentExtractTool
        tool = DocumentExtractTool()

        mock_file = _mock_vault_file(document_type="xlsx")
        mock_db = AsyncMock()
        mock_db.get = AsyncMock(return_value=mock_file)
        ctx = _make_ctx(db=mock_db)

        extraction = {
            "text": "Financial summary Q4 2025",
            "tables": [
                {
                    "headers": ["Metric", "Value"],
                    "rows": [["Revenue", "85M"], ["EBITDA", "12M"]],
                },
            ],
            "quality": {"page_count": 1, "method": "openpyxl"},
        }

        with patch(
            "cyrenza.vault.reader.read_file_with_quality",
            new_callable=AsyncMock,
            return_value=extraction,
        ):
            result = await tool.execute(
                {"file_id": "f1", "extract_tables": True}, ctx
            )

        assert not result.is_error
        assert result.data["table_count"] >= 1

    async def test_extract_file_not_found(self):
        from cyrenza.tools.document_extract import DocumentExtractTool
        tool = DocumentExtractTool()

        mock_db = AsyncMock()
        mock_db.get = AsyncMock(return_value=None)
        ctx = _make_ctx(db=mock_db)

        result = await tool.execute({"file_id": "nonexistent"}, ctx)
        assert result.is_error
        assert "not found" in result.error_message.lower()


# ---------------------------------------------------------------------------
# DelegateAgentTool
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestDelegateAgentTool:
    """Tests for delegate_to_agent tool execution logic."""

    async def test_delegate_tool_schema(self):
        from cyrenza.tools.delegate_agent import DelegateAgentTool
        tool = DelegateAgentTool()
        assert tool.name == "delegate_to_agent"
        required = tool.parameters.get("required", [])
        assert "agent_id" in required
        assert "task" in required

    async def test_delegate_agent_not_found(self):
        from cyrenza.tools.delegate_agent import DelegateAgentTool
        tool = DelegateAgentTool()

        mock_registry = MagicMock()
        mock_registry.get.return_value = None
        mock_registry.list_all.return_value = []
        ctx = _make_ctx(agent_registry=mock_registry)

        result = await tool.execute(
            {"agent_id": "nonexistent-agent", "task": "Review this"}, ctx
        )
        assert result.is_error
        assert "not found" in result.error_message.lower()

    async def test_delegate_depth_limit(self):
        from cyrenza.tools.delegate_agent import DelegateAgentTool
        tool = DelegateAgentTool()

        ctx = _make_ctx(delegation_depth=2)

        result = await tool.execute(
            {"agent_id": "some-agent", "task": "Analyze this"}, ctx
        )
        assert result.is_error
        assert "depth limit" in result.error_message.lower()

    async def test_delegate_happy_path(self, agent_registry):
        from cyrenza.tools.delegate_agent import DelegateAgentTool
        from cyrenza.llm.providers import BlockStart, BlockDelta, BlockStop, MessageEnd

        tool = DelegateAgentTool()
        ctx = _make_ctx(agent_registry=agent_registry, delegation_depth=0)

        # Mock the LLM provider to return a simple text response
        async def mock_provider_stream(**kwargs):
            yield BlockStart(block_type="text", block_id="b0")
            yield BlockDelta(delta_type="text_delta", text="The credit risk assessment shows ")
            yield BlockDelta(delta_type="text_delta", text="moderate exposure with BBB rating.")
            yield BlockStop()
            yield MessageEnd(stop_reason="end_turn", input_tokens=50, output_tokens=20)

        mock_provider = MagicMock()
        mock_provider.stream = MagicMock(return_value=mock_provider_stream())

        with (
            patch("cyrenza.llm.registry.resolve_model") as mock_resolve,
            patch("cyrenza.llm.providers.get_provider", return_value=mock_provider),
            patch("cyrenza.pipeline.prompt.build_system_prompt", return_value="You are an analyst."),
        ):
            mock_resolve.return_value = MagicMock(
                model_id="claude-haiku-4.5",
                provider="anthropic",
                temperature=0.2,
                max_tokens=4096,
            )
            result = await tool.execute(
                {"agent_id": "test-analyst", "task": "Assess credit risk for Acme Corp"},
                ctx,
            )

        assert not result.is_error
        assert "credit risk" in result.data["response"].lower()
        assert result.data["agent_id"] == "test-analyst"


# ---------------------------------------------------------------------------
# BatchProcessTool
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestBatchProcessTool:
    """Tests for batch_process tool input validation."""

    async def test_batch_tool_schema(self):
        from cyrenza.tools.batch.batch_process import BatchProcessTool
        tool = BatchProcessTool()
        assert tool.name == "batch_process"
        props = tool.parameters.get("properties", {})
        assert "file_ids" in props

    async def test_batch_empty_file_ids(self):
        from cyrenza.tools.batch.batch_process import BatchProcessTool
        tool = BatchProcessTool()
        ctx = _make_ctx()

        result = await tool.execute({"file_ids": []}, ctx)
        assert result.is_error
        assert "no file" in result.error_message.lower()

    async def test_batch_too_many_files(self):
        from cyrenza.tools.batch.batch_process import BatchProcessTool
        tool = BatchProcessTool()
        ctx = _make_ctx()

        result = await tool.execute(
            {"file_ids": [f"f{i}" for i in range(101)]}, ctx
        )
        assert result.is_error
        assert "100" in result.error_message
