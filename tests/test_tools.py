"""
Tool tests — each tool: happy path + error cases.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.tools.base import ToolContext


@pytest.fixture
def tool_ctx(db_session, mock_redis):
    """Tool execution context for tests."""
    # Since db_session and mock_redis are async fixtures, we handle this carefully
    return None  # Will be created in each test


def _make_ctx(db, redis):
    return ToolContext(
        tenant_id="test-tenant",
        user_id="test-user",
        workspace_id="test-ws",
        db=db,
        redis=redis,
        conversation_id="test-conv-001",
    )


# =============================================================================
# Vault Search
# =============================================================================

class TestVaultSearch:
    @pytest.mark.asyncio
    async def test_search_finds_files(self, db_session, mock_redis):
        from cyrenza.models import VaultFileRow
        from cyrenza.tools.vault_search import VaultSearchTool

        # Insert test files
        for i, name in enumerate(["Q3_Financial_Report.pdf", "Annual_Budget.xlsx", "Meeting_Notes.docx"]):
            db_session.add(VaultFileRow(
                tenant_id="test-tenant",
                workspace_id="test-ws",
                filename=name,
                document_type=name.split(".")[-1],
                size_bytes=1000 * (i + 1),
                storage_path=f"vault/test/{name}",
                owner_id="test-user",
            ))
        await db_session.commit()

        tool = VaultSearchTool()
        ctx = _make_ctx(db_session, mock_redis)

        result = await tool.execute({"query": "Financial"}, ctx)
        assert not result.is_error
        assert result.data["total_found"] >= 1
        filenames = [r["filename"] for r in result.data["results"]]
        assert any("Financial" in f for f in filenames)

    @pytest.mark.asyncio
    async def test_search_empty_results(self, db_session, mock_redis):
        from cyrenza.tools.vault_search import VaultSearchTool
        tool = VaultSearchTool()
        ctx = _make_ctx(db_session, mock_redis)

        result = await tool.execute({"query": "nonexistent_file_xyz"}, ctx)
        assert not result.is_error
        assert result.data["total_found"] == 0


# =============================================================================
# Web Search
# =============================================================================

class TestWebSearch:
    @pytest.mark.asyncio
    async def test_search_returns_results(self, db_session, mock_redis):
        from cyrenza.tools.web_search import WebSearchTool
        tool = WebSearchTool()
        ctx = _make_ctx(db_session, mock_redis)

        mock_response = MagicMock()
        mock_response.json.return_value = {
            "organic": [
                {"title": "Federal Reserve", "snippet": "The current rate is 5.5%", "link": "https://fed.gov"},
                {"title": "Reuters", "snippet": "Fed holds rates steady", "link": "https://reuters.com"},
            ],
        }
        mock_response.raise_for_status = MagicMock()

        with patch("cyrenza.tools.web_search.get_settings") as mock_settings:
            mock_settings.return_value.parallel_api_key = ""
            mock_settings.return_value.serper_api_key = "test-key"
            with patch("cyrenza.tools.web_search.httpx.AsyncClient") as mock_client_cls:
                mock_client = AsyncMock()
                mock_client.__aenter__ = AsyncMock(return_value=mock_client)
                mock_client.__aexit__ = AsyncMock(return_value=False)
                mock_client.post = AsyncMock(return_value=mock_response)
                mock_client_cls.return_value = mock_client

                result = await tool.execute({"query": "federal funds rate"}, ctx)

        assert not result.is_error
        assert result.data["total_results"] == 2

    @pytest.mark.asyncio
    async def test_search_no_api_key(self, db_session, mock_redis):
        from cyrenza.tools.web_search import WebSearchTool
        tool = WebSearchTool()
        ctx = _make_ctx(db_session, mock_redis)

        with patch("cyrenza.tools.web_search.get_settings") as mock_settings:
            mock_settings.return_value.parallel_api_key = ""
            mock_settings.return_value.serper_api_key = ""
            result = await tool.execute({"query": "test"}, ctx)

        assert result.is_error
        assert "not configured" in result.error_message


# =============================================================================
# Create Artifact
# =============================================================================

class TestCreateArtifact:
    @pytest.mark.asyncio
    async def test_create_markdown(self, db_session, mock_redis):
        from cyrenza.tools.create_artifact import CreateArtifactTool
        tool = CreateArtifactTool()
        ctx = _make_ctx(db_session, mock_redis)

        with patch("cyrenza.vault.storage.store_artifact", new_callable=AsyncMock) as mock_store:
            mock_store.return_value = ("artifacts/test/report.markdown", "/v1/artifacts/123/download")

            result = await tool.execute(
                {
                    "title": "Credit Analysis Report",
                    "format": "markdown",
                    "content": "# Credit Analysis\n\nThe borrower shows strong financials...",
                },
                ctx,
            )

        assert not result.is_error
        assert result.data["format"] == "markdown"
        assert result.data["size_bytes"] > 0
        assert "download_url" in result.data

    @pytest.mark.asyncio
    async def test_create_csv(self, db_session, mock_redis):
        from cyrenza.tools.create_artifact import CreateArtifactTool
        tool = CreateArtifactTool()
        ctx = _make_ctx(db_session, mock_redis)

        with patch("cyrenza.vault.storage.store_artifact", new_callable=AsyncMock) as mock_store:
            mock_store.return_value = ("artifacts/test/data.csv", "/v1/artifacts/456/download")

            result = await tool.execute(
                {
                    "title": "Financial Data",
                    "format": "csv",
                    "table_data": {
                        "headers": ["Metric", "FY23", "FY24"],
                        "rows": [
                            ["Revenue", "85M", "92M"],
                            ["EBITDA", "12M", "14M"],
                        ],
                    },
                },
                ctx,
            )

        assert not result.is_error
        assert result.data["format"] == "csv"
