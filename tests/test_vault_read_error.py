"""Phase 4 — vault/reader raises VaultReadError instead of returning
placeholder strings.

Before Phase 4 the reader returned strings like ``"[Error reading file]"``
on failure. The ingestion task then dutifully indexed those placeholders
as legitimate content. Now each failure mode raises so the ingestion task
can route the file to ``indexing_status='failed'``.
"""

from __future__ import annotations

from pathlib import Path

import pytest


class TestVaultReadErrorType:
    def test_is_an_exception_subclass(self):
        from cyrenza.vault.reader import VaultReadError

        assert issubclass(VaultReadError, Exception)

    def test_carries_message(self):
        from cyrenza.vault.reader import VaultReadError

        e = VaultReadError("storage_read_failed: IOError: oops")
        assert "storage_read_failed" in str(e)


class TestReaderRaises:
    @pytest.mark.asyncio
    async def test_file_not_found_raises(self):
        """Line-48 placeholder replacement: FileNotFoundError → VaultReadError."""
        from unittest.mock import AsyncMock, patch

        from cyrenza.vault.reader import VaultReadError, read_file_content

        with patch(
            "cyrenza.vault.parser_boundary.extract_text_isolated",
            new=AsyncMock(side_effect=FileNotFoundError("gone")),
        ):
            with pytest.raises(VaultReadError) as exc:
                await read_file_content("vault/missing.pdf", "pdf")
            assert "file_not_found" in str(exc.value)

    @pytest.mark.asyncio
    async def test_storage_io_error_raises(self):
        """Line-51 placeholder replacement: general storage failure."""
        from unittest.mock import AsyncMock, patch

        from cyrenza.vault.reader import VaultReadError, read_file_content

        with patch(
            "cyrenza.vault.parser_boundary.extract_text_isolated",
            new=AsyncMock(side_effect=RuntimeError("S3 hiccup")),
        ):
            with pytest.raises(VaultReadError) as exc:
                await read_file_content("vault/x.pdf", "pdf")
            assert "storage_read_failed" in str(exc.value)
            assert "RuntimeError" in str(exc.value)

    @pytest.mark.asyncio
    async def test_corrupt_bytes_raise(self):
        """Line-92 placeholder replacement: parse failure → VaultReadError."""
        from cyrenza.vault.reader import VaultReadError, _extract_content_from_bytes

        # Random non-PDF bytes with `pdf` doc type — PyMuPDF will throw.
        bad = b"not a real PDF at all, just random bytes"
        with pytest.raises(VaultReadError) as exc:
            await _extract_content_from_bytes(bad, "pdf")
        assert "extract_failed_pdf" in str(exc.value)

    def test_read_file_content_path_raises_not_returns(self):
        """Safety net: `read_file_content` (the ingestion path) no longer
        returns placeholder strings on error. The quality-tracking path
        (`read_file_with_quality`, used by document_extract) still returns
        structured error dicts — those are acceptable because the caller
        surfaces them as tool errors, not as indexed content.
        """
        src = Path("cyrenza/vault/reader.py").read_text()

        # Locate `read_file_content` and confirm its body uses raises.
        start = src.index("async def read_file_content(")
        end = src.index("async def ", start + 1)
        read_body = src[start:end]
        assert 'return "[File not found in storage]"' not in read_body
        assert 'return f"[Error reading file:' not in read_body
        assert "raise VaultReadError" in read_body

        # And `_extract_content_from_bytes` must also raise.
        start2 = src.index("async def _extract_content_from_bytes(")
        end2 = src.index("\ndef ", start2 + 1)
        extract_body = src[start2:end2]
        assert "raise VaultReadError" in extract_body
        assert 'return f"[Corrupt or unreadable' not in extract_body
