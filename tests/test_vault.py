"""
Vault tests — upload, search, fetch.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.models import VaultFileRow


class TestVaultStorage:
    @pytest.mark.asyncio
    async def test_store_file_local(self, db_session, seed_storage_identity):
        """Test storing a file to local filesystem."""
        from cyrenza.vault.storage import store_file
        await seed_storage_identity(db_session, tenant_id="test-tenant", user_id="test-user", workspace_id="test-ws")

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("cyrenza.vault.storage.get_settings") as mock_settings:
                mock_settings.return_value.storage_backend = "local"
                mock_settings.return_value.local_storage_path = tmpdir
                mock_settings.return_value.max_file_size_mb = 50

                # Create a mock upload file. Phase 7 H5 validates magic
                # bytes against the claimed extension — use a real PDF
                # prefix so the upload survives content validation.
                pdf_content = b"%PDF-1.4\n%test content here"
                mock_file = AsyncMock()
                mock_file.filename = "test_report.pdf"
                mock_file.read = AsyncMock(return_value=pdf_content)

                # Tranche 4: store_file takes folder_id (UUID) — None
                # means workspace root. Folders are first-class rows
                # now and validated for existence; pass None here.
                result = await store_file(
                    file=mock_file,
                    tenant_id="test-tenant",
                    workspace_id="test-ws",
                    user_id="test-user",
                    folder_id=None,
                    db=db_session,
                )

                assert result.filename == "test_report.pdf"
                assert result.document_type == "pdf"
                assert result.size_bytes == len(pdf_content)
                assert result.folder_id is None
                assert result.file_id  # UUID generated

                # Verify file was written
                stored_path = Path(tmpdir) / result.storage_path
                assert stored_path.exists()
                assert stored_path.read_bytes() == pdf_content

    @pytest.mark.asyncio
    async def test_store_artifact(self, db_session):
        """Test storing an artifact."""
        from cyrenza.vault.storage import store_artifact

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("cyrenza.vault.storage.get_settings") as mock_settings:
                mock_settings.return_value.storage_backend = "local"
                mock_settings.return_value.local_storage_path = tmpdir

                storage_path, download_url = await store_artifact(
                    artifact_id="artifact-123",
                    filename="analysis_report.docx",
                    content=b"DOCX bytes here",
                    tenant_id="test-tenant",
                )

                assert "artifact-123" in storage_path
                assert download_url.startswith("/v1/artifacts/")

    @pytest.mark.asyncio
    async def test_detect_file_types(self):
        """Test file type detection from extensions."""
        from cyrenza.vault.storage import EXTENSION_TO_TYPE

        assert EXTENSION_TO_TYPE[".pdf"] == "pdf"
        assert EXTENSION_TO_TYPE[".xlsx"] == "xlsx"
        assert EXTENSION_TO_TYPE[".docx"] == "docx"
        assert EXTENSION_TO_TYPE[".csv"] == "csv"
        assert EXTENSION_TO_TYPE[".md"] == "markdown"
        assert EXTENSION_TO_TYPE[".json"] == "json"
        assert EXTENSION_TO_TYPE[".png"] == "image"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("backend", ["gcs", "s3"])
    async def test_cloud_artifact_keeps_authenticated_download_boundary(self, backend):
        from cyrenza.vault.storage import store_artifact

        with patch("cyrenza.vault.storage.get_settings") as settings, \
             patch(f"cyrenza.vault.storage._store_{backend}", new_callable=AsyncMock) as write:
            settings.return_value.storage_backend = backend
            path, url = await store_artifact("saved-document", "comparison.docx", b"controlled", "tenant")
        write.assert_awaited_once_with(path, b"controlled", settings.return_value)
        assert path == "artifacts/tenant/saved-document/comparison.docx"
        assert url == "/v1/artifacts/saved-document/download"


class TestVaultReader:
    @pytest.mark.asyncio
    async def test_read_text_file(self):
        """Test reading a plain text file."""
        from cyrenza.vault.reader import read_file_content

        content = b"This is a test document.\n\nIt has multiple paragraphs."

        from cyrenza.vault.parser_boundary import IsolatedTextResult
        with patch(
            "cyrenza.vault.parser_boundary.extract_text_isolated",
            new=AsyncMock(return_value=IsolatedTextResult(
                text=content.decode(), extraction_method="digital",
                ocr_used=False, pages=(),
            )),
        ):

            text = await read_file_content("vault/test/doc.txt", "txt")
            assert "test document" in text
            assert "multiple paragraphs" in text

    @pytest.mark.asyncio
    async def test_read_csv_file(self):
        """Test reading a CSV file."""
        from cyrenza.vault.reader import read_file_content

        csv_content = b"Name,Revenue,EBITDA\nCompA,100M,12M\nCompB,85M,10M"

        from cyrenza.vault.parser_boundary import IsolatedTextResult
        with patch(
            "cyrenza.vault.parser_boundary.extract_text_isolated",
            new=AsyncMock(return_value=IsolatedTextResult(
                text=csv_content.decode(), extraction_method="digital",
                ocr_used=False, pages=(),
            )),
        ):

            text = await read_file_content("vault/test/data.csv", "csv")
            assert "CompA" in text
            assert "Revenue" in text

    @pytest.mark.asyncio
    async def test_extract_tables_from_csv(self):
        """Test table extraction from CSV."""
        from cyrenza.vault.reader import extract_tables_from_file

        with patch(
            "cyrenza.vault.parser_boundary.extract_quality_isolated",
            new=AsyncMock(return_value={
                "tables": [{
                    "headers": ["Metric", "FY23", "FY24"],
                    "rows": [["Revenue", "85M", "92M"], ["EBITDA", "12M", "14M"]],
                }],
            }),
        ):

            tables = await extract_tables_from_file("vault/test/data.csv", "csv")
            assert len(tables) == 1
            assert tables[0]["headers"] == ["Metric", "FY23", "FY24"]
            assert len(tables[0]["rows"]) == 2


class TestVaultIntegration:
    @pytest.mark.asyncio
    async def test_upload_search_fetch_flow(self, db_session, mock_redis):
        """End-to-end: upload a file, search for it, fetch its content."""
        # 1. Insert a folder + file record (simulating upload).
        # Tranche 4: files reference folders via folder_id FK.
        from cyrenza.models import VaultFolderRow
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.vault_search import VaultSearchTool
        folder_row = VaultFolderRow(
            id="folder-reports-123",
            tenant_id="test-tenant", workspace_id="test-ws",
            parent_id=None, name="reports", path="reports",
            owner_id="test-user",
        )
        db_session.add(folder_row)
        file_row = VaultFileRow(
            id="file-abc-123",
            tenant_id="test-tenant",
            workspace_id="test-ws",
            filename="Q3_Credit_Report.pdf",
            document_type="pdf",
            size_bytes=45000,
            storage_path="vault/test-tenant/test-ws/file-abc-123/Q3_Credit_Report.pdf",
            owner_id="test-user",
            folder_id=folder_row.id,
        )
        db_session.add(file_row)
        await db_session.commit()

        # 2. Search for it
        ctx = ToolContext(
            tenant_id="test-tenant",
            user_id="test-user",
            workspace_id="test-ws",
            db=db_session,
            redis=mock_redis,
        )

        search_tool = VaultSearchTool()
        result = await search_tool.execute({"query": "Credit"}, ctx)

        assert not result.is_error
        assert result.data["total_found"] >= 1
        found_ids = [r["file_id"] for r in result.data["results"]]
        assert "file-abc-123" in found_ids
