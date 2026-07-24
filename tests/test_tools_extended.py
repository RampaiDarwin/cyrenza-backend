"""
Extended tool execution tests — vault_fetch_file,
document_extract, delegate_agent, batch_process. Tests actual
execute() logic, not just parameter schemas.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.tools.base import ToolContext


def _mock_db():
    db = MagicMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    result.scalars.return_value.all.return_value = []
    db.execute = AsyncMock(return_value=result)
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    db.refresh = AsyncMock()
    db.get = AsyncMock(return_value=None)
    return db


def _make_ctx(**overrides) -> ToolContext:
    defaults = {
        "tenant_id": "t-1",
        "workspace_id": "ws-1",
        "user_id": "u-1",
        "conversation_id": "conv-1",
        "db": _mock_db(),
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
    # is_row_user_visible() inspects both values. Without concrete defaults,
    # MagicMock truthiness makes every mocked file appear pending.
    mock.status = overrides.get("status", "ready")
    mock.deleted_at = overrides.get("deleted_at", None)
    return mock


# ---------------------------------------------------------------------------
# VaultFetchFileTool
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
        # 2026-05-19 — content is prefixed with a [SRC:file:file:0]
        # citation seed + a filename header, then the raw body.
        body = "Report content here with detailed analysis."
        assert result.data["content"] == (
            f"[SRC:f1:f1:0]\nfilename: report.pdf\n\n{body}"
        )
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
        # Pagination math runs on the raw body (offset=100 → 400 chars,
        # then truncated to max_chars=50). The [SRC:...] + filename seed
        # is prepended ahead of that 50-char body slice.
        src_seed = "[SRC:f1:f1:0]\nfilename: report.pdf\n\n"
        assert result.data["content"] == src_seed + ("A" * 50)
        assert result.data["content"].startswith(src_seed)
        assert len(result.data["content"]) == len(src_seed) + 50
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
        # `task` was renamed to the structured `sub_question` param.
        assert "sub_question" in required

    async def test_delegate_agent_not_found(self):
        from cyrenza.tools.delegate_agent import DelegateAgentTool
        tool = DelegateAgentTool()

        mock_registry = MagicMock()
        mock_registry.get.return_value = None
        mock_registry.list_all.return_value = []
        ctx = _make_ctx(agent_registry=mock_registry)

        result = await tool.execute(
            {"agent_id": "nonexistent-agent", "sub_question": "Review this"}, ctx
        )
        assert result.is_error
        assert "not found" in result.error_message.lower()

    async def test_delegate_depth_limit(self):
        from cyrenza.tools.delegate_agent import DelegateAgentTool
        tool = DelegateAgentTool()

        ctx = _make_ctx(delegation_depth=2)

        result = await tool.execute(
            {"agent_id": "some-agent", "sub_question": "Analyze this"}, ctx
        )
        assert result.is_error
        assert "depth limit" in result.error_message.lower()

    async def test_delegate_happy_path(self, agent_registry):
        # The delegate_to_agent execute() path now (a) requires the
        # structured `sub_question` param, (b) drives the receiver's
        # mini-loop through `cyrenza.llm.providers.stream_with_fallback`
        # (async, returns a (event_iterator, active_model,
        # active_provider) 3-tuple — NOT the old get_provider/
        # resolve_model seam), and (c) returns the receiver's answer on
        # data["answer"] (not data["response"]). The receiver streams
        # plain prose with no trailing JSON envelope, so
        # _parse_structured_return falls back to answer=full_text — that
        # full text is what must surface on data["answer"].
        from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
        from cyrenza.tools.delegate_agent import DelegateAgentTool

        tool = DelegateAgentTool()
        # The session double supports best-effort consultation persistence
        # and cold-start consultation recall without a real PostgreSQL server.
        ctx = _make_ctx(agent_registry=agent_registry, delegation_depth=0)

        # The receiver's streamed text — a text block, two text deltas,
        # block stop, then the message-end token tally. Mirrors the event
        # shape _run_delegated_loop consumes in test_followup_items.py.
        receiver_events = [
            BlockStart(block_type="text", block_id="b0"),
            BlockDelta("text_delta", text="The credit risk assessment shows "),
            BlockDelta("text_delta", text="moderate exposure with a BBB rating."),
            BlockStop(),
            MessageEnd(stop_reason="end_turn", input_tokens=50, output_tokens=20),
        ]

        async def _fake_stream():
            for ev in receiver_events:
                yield ev

        class _FakeModel:
            provider = "anthropic"
            model_id = "claude-haiku-4-5"

        # stream_with_fallback is async and returns the 3-tuple.
        async def _fake_stream_with_fallback(**kwargs):
            return _fake_stream(), _FakeModel(), "anthropic"

        with (
            patch(
                "cyrenza.llm.providers.stream_with_fallback",
                new=_fake_stream_with_fallback,
            ),
            patch(
                "cyrenza.llm.registry.resolve_model",
                return_value=_FakeModel(),
            ),
        ):
            result = await tool.execute(
                {
                    "agent_id": "test-analyst",
                    "sub_question": "Assess credit risk for Acme Corp",
                },
                ctx,
            )

        assert not result.is_error, result.error_message
        # The delegated answer must surface verbatim on data["answer"].
        answer = result.data["answer"]
        assert "credit risk assessment" in answer.lower()
        assert "bbb rating" in answer.lower()
        assert result.data["agent_id"] == "test-analyst"
        # A completed consultation carries its CONSULT marker + status.
        assert result.data["status"] == "completed"
        assert result.data["marker"].startswith("[CONSULT:")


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

        # `instruction` is a required param read before the file_ids
        # validation; supply it so the empty-file_ids guard fires.
        result = await tool.execute(
            {"file_ids": [], "instruction": "extract key terms"}, ctx
        )
        assert result.is_error
        assert "no file" in result.error_message.lower()

    async def test_batch_too_many_files(self):
        from cyrenza.tools.batch.batch_process import BatchProcessTool
        tool = BatchProcessTool()
        ctx = _make_ctx()

        result = await tool.execute(
            {
                "file_ids": [f"f{i}" for i in range(101)],
                "instruction": "extract key terms",
            },
            ctx,
        )
        assert result.is_error
        assert "100" in result.error_message
