"""
Artifact tests — generate documents, verify output.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.base import ToolContext


def _make_ctx(db, redis):
    return ToolContext(
        tenant_id="test-tenant",
        user_id="test-user",
        workspace_id="test-ws",
        db=db,
        redis=redis,
        conversation_id="test-conv-001",
    )


class TestDocxGeneration:
    @pytest.mark.asyncio
    async def test_create_docx_with_sections(self, db_session, mock_redis):
        from cyrenza.tools.create_artifact import _create_docx

        content = _create_docx(
            title="Credit Analysis Report",
            content="",
            sections=[
                {"title": "Executive Summary", "content": "Strong credit quality."},
                {"title": "Financial Analysis", "content": "Revenue grew 8% YoY."},
            ],
        )

        assert isinstance(content, bytes)
        assert len(content) > 0
        # DOCX files start with PK (zip format)
        assert content[:2] == b"PK"

    @pytest.mark.asyncio
    async def test_create_docx_with_markdown(self, db_session, mock_redis):
        from cyrenza.tools.create_artifact import _create_docx

        markdown = (
            "# Credit Analysis\n\n"
            "## Summary\n\n"
            "The borrower shows strong fundamentals.\n\n"
            "- Revenue: $85M\n"
            "- EBITDA: $12M\n"
            "- Debt/EBITDA: 2.9x\n"
        )

        content = _create_docx(title="Report", content=markdown, sections=[])
        assert isinstance(content, bytes)
        assert len(content) > 0


class TestXlsxGeneration:
    @pytest.mark.asyncio
    async def test_create_xlsx_with_table_data(self):
        from cyrenza.tools.create_artifact import _create_xlsx

        content = _create_xlsx(
            title="Financial Model",
            table_data={
                "headers": ["Metric", "FY23", "FY24", "FY25"],
                "rows": [
                    ["Revenue", 85, 92, 100],
                    ["EBITDA", 12, 14, 16],
                    ["Net Income", 5, 7, 9],
                ],
                "sheet_name": "Financials",
            },
            content="",
        )

        assert isinstance(content, bytes)
        assert len(content) > 0
        assert content[:2] == b"PK"  # XLSX is ZIP

    @pytest.mark.asyncio
    async def test_create_xlsx_reads_back(self):
        """Verify XLSX can be read back and data is correct."""
        import io

        import openpyxl

        from cyrenza.tools.create_artifact import _create_xlsx

        content = _create_xlsx(
            title="Test Data",
            table_data={
                "headers": ["Name", "Value"],
                "rows": [["Revenue", 100], ["Costs", 60]],
            },
            content="",
        )

        wb = openpyxl.load_workbook(io.BytesIO(content))
        ws = wb.active
        assert ws.cell(1, 1).value == "Name"
        assert ws.cell(1, 2).value == "Value"
        assert ws.cell(2, 1).value == "Revenue"
        assert ws.cell(2, 2).value == 100


class TestCsvGeneration:
    def test_create_csv_from_table_data(self):
        from cyrenza.tools.create_artifact import _create_csv

        content = _create_csv(
            table_data={
                "headers": ["Metric", "Value"],
                "rows": [["Revenue", "85M"], ["EBITDA", "12M"]],
            },
            content="",
        )

        text = content.decode("utf-8")
        lines = text.strip().split("\n")
        assert len(lines) == 3  # header + 2 rows
        assert "Revenue" in lines[1]
        assert "EBITDA" in lines[2]


class TestJsonGeneration:
    def test_create_json_from_dict(self):
        from cyrenza.tools.create_artifact import _create_json

        content = _create_json(
            content='{"revenue": 85000000, "ebitda": 12000000}',
            table_data=None,
        )

        data = json.loads(content)
        assert data["revenue"] == 85000000

    def test_create_json_from_table_data(self):
        from cyrenza.tools.create_artifact import _create_json

        content = _create_json(
            content="",
            table_data={"headers": ["A", "B"], "rows": [[1, 2]]},
        )

        data = json.loads(content)
        assert data["headers"] == ["A", "B"]


class TestArtifactEndToEnd:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("fmt", ["docx", "pdf"])
    async def test_storage_failure_is_not_a_format_failure(self, db_session, mock_redis, fmt):
        from sqlalchemy import select

        from cyrenza.exceptions import StorageError
        from cyrenza.models import ArtifactRow
        from cyrenza.tools.create_artifact import CreateArtifactTool

        with patch("cyrenza.vault.storage.store_artifact", new_callable=AsyncMock) as store:
            store.side_effect = StorageError("private bucket path and provider diagnostic")
            result = await CreateArtifactTool().execute({
                "title": "Lender comparison",
                "format": fmt,
                "content": "The comparison is available. The recommendation remains for professional review.",
            }, _make_ctx(db_session, mock_redis))

        store.assert_awaited_once()
        assert result.is_error
        assert result.error_code == "document_storage_unavailable"
        assert "could not be confirmed" in result.error_message
        assert "not a document-format" in result.error_message
        assert "Do not retry" in result.error_message
        assert "private bucket" not in result.to_content_string()
        assert "artifact_id" not in result.data
        assert not (await db_session.execute(select(ArtifactRow))).scalars().all()

    @pytest.mark.asyncio
    async def test_full_artifact_creation(self, db_session, mock_redis):
        """Create an artifact through the tool and verify it's stored."""
        from cyrenza.tools.create_artifact import CreateArtifactTool

        tool = CreateArtifactTool()
        ctx = _make_ctx(db_session, mock_redis)

        with patch("cyrenza.vault.storage.store_artifact", new_callable=AsyncMock) as mock_store:
            mock_store.return_value = ("artifacts/test/report.csv", "/v1/artifacts/test-123/download")

            result = await tool.execute(
                {
                    "title": "Portfolio Analysis",
                    "format": "csv",
                    "table_data": {
                        "headers": ["Asset", "Weight", "Return"],
                        "rows": [
                            ["Equities", "60%", "12%"],
                            ["Bonds", "30%", "5%"],
                            ["Cash", "10%", "2%"],
                        ],
                    },
                },
                ctx,
            )

        assert not result.is_error
        assert result.data["title"] == "Portfolio Analysis"
        assert result.data["format"] == "csv"
        assert result.data["size_bytes"] > 0
        assert "download_url" in result.data

    @pytest.mark.asyncio
    async def test_create_docx_via_tool(self, db_session, mock_redis):
        """E2E: CreateArtifactTool produces a DOCX through the full execute() path."""
        from cyrenza.tools.create_artifact import CreateArtifactTool

        tool = CreateArtifactTool()
        ctx = _make_ctx(db_session, mock_redis)

        with patch("cyrenza.vault.storage.store_artifact", new_callable=AsyncMock) as mock_store:
            mock_store.return_value = (
                "artifacts/test/report.docx",
                "/v1/artifacts/test-456/download",
            )

            result = await tool.execute(
                {
                    "title": "Credit Analysis Report",
                    "format": "docx",
                    "content": (
                        "# Executive Summary\n\n"
                        "Strong credit quality with BBB+ rating.\n\n"
                        "## Key Metrics\n\n"
                        "- Revenue: $85M\n"
                        "- Debt/EBITDA: 2.9x\n"
                    ),
                },
                ctx,
            )

        assert not result.is_error
        assert result.data["format"] == "docx"
        assert result.data["size_bytes"] > 0

        # Verify store_artifact was called with actual DOCX bytes
        store_call_args = mock_store.call_args
        artifact_bytes = store_call_args[1].get("content") or store_call_args[0][0]
        if isinstance(artifact_bytes, bytes):
            assert artifact_bytes[:2] == b"PK"  # DOCX is ZIP

    @pytest.mark.asyncio
    async def test_create_xlsx_via_tool(self, db_session, mock_redis):
        """E2E: CreateArtifactTool produces an XLSX through the full execute() path."""
        from cyrenza.tools.create_artifact import CreateArtifactTool

        tool = CreateArtifactTool()
        ctx = _make_ctx(db_session, mock_redis)

        with patch("cyrenza.vault.storage.store_artifact", new_callable=AsyncMock) as mock_store:
            mock_store.return_value = (
                "artifacts/test/model.xlsx",
                "/v1/artifacts/test-789/download",
            )

            result = await tool.execute(
                {
                    "title": "Financial Model",
                    "format": "xlsx",
                    "table_data": {
                        "headers": ["Metric", "FY24", "FY25"],
                        "rows": [
                            ["Revenue", 92, 100],
                            ["EBITDA", 14, 16],
                        ],
                    },
                },
                ctx,
            )

        assert not result.is_error
        assert result.data["format"] == "xlsx"
        assert result.data["size_bytes"] > 0

    @pytest.mark.asyncio
    async def test_create_html_via_tool(self, db_session, mock_redis):
        """E2E: CreateArtifactTool produces HTML."""
        from cyrenza.tools.create_artifact import CreateArtifactTool

        tool = CreateArtifactTool()
        ctx = _make_ctx(db_session, mock_redis)

        with patch("cyrenza.vault.storage.store_artifact", new_callable=AsyncMock) as mock_store:
            mock_store.return_value = (
                "artifacts/test/report.html",
                "/v1/artifacts/test-html/download",
            )

            result = await tool.execute(
                {
                    "title": "Dashboard",
                    "format": "html",
                    "content": "<h1>Market Report</h1><p>Analysis content.</p>",
                },
                ctx,
            )

        assert not result.is_error
        assert result.data["format"] == "html"


class TestPdfGeneration:
    def test_create_pdf_basic(self):
        """_create_pdf produces valid PDF bytes."""
        from cyrenza.tools.create_artifact import _create_pdf

        content = _create_pdf(
            title="Analysis Report",
            content="# Summary\nStrong fundamentals with stable cash flows.",
            sections=[],
            branding={},
        )

        assert isinstance(content, bytes)
        assert len(content) > 100
        assert content[:5] == b"%PDF-"

    def test_create_pdf_with_branding(self):
        """_create_pdf applies branding to the PDF."""
        from cyrenza.tools.create_artifact import _create_pdf

        content = _create_pdf(
            title="Branded Report",
            content="Analysis content for the branded report.",
            sections=[],
            branding={
                "company_name": "Acme Capital",
                "primary_color": "#ff0000",
            },
        )

        assert isinstance(content, bytes)
        assert content[:5] == b"%PDF-"


class TestArtifactValidation:
    @pytest.mark.asyncio
    async def test_empty_docx_is_rejected_as_not_a_work_product(self, db_session, mock_redis):
        from cyrenza.tools.create_artifact import CreateArtifactTool

        tool = CreateArtifactTool()
        ctx = _make_ctx(db_session, mock_redis)

        result = await tool.execute(
            {"title": "Empty", "format": "docx"},
            ctx,
        )
        assert result.is_error
        assert "content is required" in result.error_message
        assert not result.data.get("artifact_id")

    @pytest.mark.asyncio
    async def test_empty_xlsx_is_rejected_as_not_a_model(self, db_session, mock_redis):
        from cyrenza.tools.create_artifact import CreateArtifactTool

        tool = CreateArtifactTool()
        ctx = _make_ctx(db_session, mock_redis)

        result = await tool.execute(
            {"title": "Empty Spreadsheet", "format": "xlsx"},
            ctx,
        )
        assert result.is_error
        assert "Spreadsheet data is required" in result.error_message
        assert not result.data.get("artifact_id")

    @pytest.mark.asyncio
    async def test_reconstitutes_content_from_prior_assistant_turns(
        self, db_session, mock_redis,
    ):
        """The Aurora MSA bug repro. The model drafted substantive
        content across multiple turns (assistant_6 had the MSA,
        assistant_8 had the riders). When the user said "Generate
        the DOCX now" the model called create_artifact with no
        content because the drafting only lives in chat history.

        Pre-fix: ToolResult.error("Cannot create an empty document").
        Post-fix: server walks back through MessageRow.content for
        prior assistant turns of this conversation, stitches the
        substantive bodies, and renders a real DOCX.
        """
        import uuid

        from cyrenza.models import (
            ConversationRow,
            MessageRow,
            TenantRow,
            UserRow,
        )
        from cyrenza.tools.create_artifact import CreateArtifactTool

        # Seed a conversation with prior substantive assistant turns
        tenant_id = "test-tenant"
        user_id = "test-user"
        conv_id = "test-conv-recon-001"
        ws_id = "test-ws"

        # Minimal tenant + user for FK
        db_session.add(TenantRow(id=tenant_id, name="T", slug="t"))
        db_session.add(UserRow(
            id=user_id, tenant_id=tenant_id,
            email="t@t.com", password_hash="x", role="admin",
        ))
        db_session.add(ConversationRow(
            id=conv_id, tenant_id=tenant_id, user_id=user_id,
            workspace_id=ws_id, title="Aurora MSA",
        ))
        # Substantive assistant turn 1 — drafted MSA body
        msa_body = (
            "AURORA MASTER SERVICES AGREEMENT\n\n"
            "1. Framework; Statements of Work. " + "X " * 400 + "\n\n"
            "2. Services. " + "Y " * 400
        )
        db_session.add(MessageRow(
            id=str(uuid.uuid4()), conversation_id=conv_id,
            tenant_id=tenant_id, role="assistant",
            content=msa_body, sequence=1, agent_id="contract-review",
        ))
        # Substantive assistant turn 2 — drafted riders
        riders_body = (
            "COLD-CHAIN LOGISTICS RIDER\n\n"
            "1. Scope of Cold-Chain Services. " + "A " * 400 + "\n\n"
            "STANDARD DISTRIBUTION RIDER\n\n"
            "1. Scope of Distribution Services. " + "B " * 400
        )
        db_session.add(MessageRow(
            id=str(uuid.uuid4()), conversation_id=conv_id,
            tenant_id=tenant_id, role="assistant",
            content=riders_body, sequence=2, agent_id="contract-review",
        ))
        await db_session.commit()

        from cyrenza.tools.base import ToolContext
        ctx = ToolContext(
            tenant_id=tenant_id, user_id=user_id, workspace_id=ws_id,
            db=db_session, redis=mock_redis, conversation_id=conv_id,
        )

        tool = CreateArtifactTool()
        # Model calls create_artifact with NO content (the bug case)
        result = await tool.execute(
            {
                "title": "Aurora MSA Form Package",
                "format": "docx",
                "artifact_type": "draft_agreement",
            },
            ctx,
        )

        assert not result.is_error, (
            f"Reconstitution path must succeed. Got: {result.error_message}"
        )
        assert result.data.get("artifact_id")
        # The artifact must be substantial — not a 1-cell placeholder.
        # Reconstitution should have pulled in ~3K+ chars of body.
        assert (result.data.get("size_bytes") or 0) > 5000, (
            "Reconstituted DOCX too small; content waterfall didn't pull "
            "prior turns"
        )
