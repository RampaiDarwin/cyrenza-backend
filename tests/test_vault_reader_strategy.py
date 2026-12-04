"""Tier F2 — reader ``strategy`` kwarg tests.

Covers:

* ``read_file_content(strategy="hi_fi")`` passes DPI=600 to Tesseract.
* ``strategy="hi_fi"`` forces vision_llm_fallback True even when the
  tenant default keeps it off.
* ``strategy=None`` preserves existing 300 DPI + setting-driven fallback.
* Unknown strategy values raise :class:`VaultReadError`.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.vault.ingestion_task import (
    _merge_page_recoveries,
    _needs_high_fidelity_retry,
    _unsafe_page_spec,
)
from cyrenza.vault.reader import (
    VaultReadError,
    _extract_pdf,
    _ocr_pdf_pages,
    _parse_page_range,
    _recover_capped_pdf_pages,
    _vision_ocr_pdf_pages,
    read_file_content,
)


@pytest.mark.asyncio
async def test_capped_pdf_pages_are_drained_in_independent_batches():
    primary = {
        "text": "page one",
        "tables": [],
        "quality": {"method": "ocr_tesseract", "complete": False},
        "pages": [
            {
                "page_number": 1, "state": "ocr_complete",
                "method": "ocr_tesseract_rotation", "confidence": 0.94,
                "text": "page one", "truncated": False,
            },
            {
                "page_number": 2, "state": "ocr_required",
                "method": "ocr_page_cap", "confidence": 0.0,
                "text": "", "truncated": True,
            },
            {
                "page_number": 3, "state": "ocr_required",
                "method": "ocr_page_cap", "confidence": 0.0,
                "text": "", "truncated": True,
            },
        ],
    }
    isolated = AsyncMock(return_value={
        "pages": [
            {
                "page_number": 2, "state": "ocr_complete",
                "method": "ocr_tesseract_rotation", "confidence": 0.93,
                "text": "page two", "truncated": False,
            },
            {
                "page_number": 3, "state": "ocr_complete",
                "method": "ocr_tesseract_rotation", "confidence": 0.92,
                "text": "page three", "truncated": False,
            },
        ],
    })

    recovered = await _recover_capped_pdf_pages(
        primary,
        storage_path="vault/source.pdf",
        storage_backend="local",
        strategy=None,
        isolated_reader=isolated,
    )

    assert recovered["text"] == "page one\n\npage two\n\npage three"
    assert recovered["quality"]["complete"] is True
    assert recovered["quality"]["chunk_recovery_recovered_count"] == 2
    isolated.assert_awaited_once()


def test_page_selection_supports_non_contiguous_retry_pages():
    assert _parse_page_range("2,4-5,9", 10) == [1, 3, 4, 8]
    assert _parse_page_range("invalid", 3) == [0, 1, 2]


def test_ingestion_retries_only_unreadable_pdf_pages():
    assert _needs_high_fidelity_retry(
        "pdf", ({"state": "native_text"}, {"state": "ocr_required"}),
    )
    assert not _needs_high_fidelity_retry(
        "pdf", ({"state": "native_text"}, {"state": "ocr_complete"}),
    )
    assert not _needs_high_fidelity_retry(
        "docx", ({"state": "ocr_required"},),
    )
    assert _needs_high_fidelity_retry(
        "pdf", ({"state": "ocr_low_confidence", "confidence": 0.73},),
    )
    assert _needs_high_fidelity_retry(
        "image", ({"state": "ocr_required"},),
    )
    assert _needs_high_fidelity_retry(
        "pdf", ({"state": "ocr_complete", "truncated": True},),
    )
    assert _unsafe_page_spec((
        {"page_number": 1, "state": "native_text"},
        {"page_number": 2, "state": "ocr_required"},
        {"page_number": 4, "state": "ocr_complete", "truncated": True},
    )) == "2,4"


def test_high_fidelity_retry_merges_pages_without_degrading_native_text():
    from cyrenza.vault.parser_boundary import IsolatedTextResult

    primary = IsolatedTextResult(
        text="exact native page\n\nweak page",
        extraction_method="mixed_page_recovery",
        ocr_used=True,
        pages=(
            {
                "page_number": 1, "state": "native_text", "confidence": 0.98,
                "text": "exact native page", "method": "digital",
            },
            {
                "page_number": 2, "state": "ocr_low_confidence",
                "confidence": 0.71, "text": "weak page", "method": "ocr_vision",
            },
        ),
    )
    retry = IsolatedTextResult(
        text="inferior OCR page\n\nrecovered schedule",
        extraction_method="ocr_tesseract_ensemble_hi_fi",
        ocr_used=True,
        pages=(
            {
                "page_number": 1, "state": "ocr_complete", "confidence": 0.93,
                "text": "inferior OCR page", "method": "ocr_tesseract_rotation",
            },
            {
                "page_number": 2, "state": "ocr_complete", "confidence": 0.95,
                "text": "recovered schedule", "method": "ocr_tesseract_rotation",
            },
        ),
    )

    merged = _merge_page_recoveries(primary, retry)

    assert merged.extraction_method == "pagewise_high_fidelity_merge"
    assert merged.text == "exact native page\n\nrecovered schedule"
    assert merged.pages[0]["method"] == "digital"
    assert merged.pages[1]["text"] == "recovered schedule"

# =============================================================================
# Unknown strategy rejection
# =============================================================================

class TestStrategyValidation:

    @pytest.mark.asyncio
    async def test_unknown_strategy_raises(self):
        with pytest.raises(VaultReadError) as exc:
            await read_file_content(
                storage_path="/anywhere",
                document_type="pdf",
                strategy="bogus",
            )
        assert "unknown_strategy" in str(exc.value)

    @pytest.mark.asyncio
    async def test_none_strategy_passes_validation(self):
        """Default strategy=None must not raise; the actual read
        may fail on missing file but that's the read-path error, not
        a strategy validation error."""
        with pytest.raises(VaultReadError) as exc:
            await read_file_content(
                storage_path="/nonexistent",
                document_type="pdf",
            )
        # Not a strategy error.
        assert "unknown_strategy" not in str(exc.value)


# =============================================================================
# _ocr_pdf_pages DPI gate
# =============================================================================

class TestOcrPdfPagesDpi:

    @pytest.mark.asyncio
    async def test_hi_fi_passes_dpi_600_to_textpage_ocr(self):
        """strategy='hi_fi' must flip DPI from 300 to 600."""
        captured_kwargs: list[dict] = []

        def _fake_textpage_ocr(**kwargs):
            captured_kwargs.append(kwargs)
            return MagicMock()

        expected = "high resolution lease extraction with complete material terms " * 2

        def _fake_get_text(*args, **_kwargs):
            if args and args[0] == "words":
                return [(10, 10, 100, 30, "lease", 0, 0, 0)]
            return expected

        page = MagicMock()
        page.get_textpage_ocr = _fake_textpage_ocr
        page.get_text = _fake_get_text

        doc = MagicMock()
        doc.__getitem__ = MagicMock(return_value=page)

        with patch(
            "cyrenza.vault.reader._ocr_available", return_value=True,
        ):
            result = await _ocr_pdf_pages(
                doc, range(1), strategy="hi_fi",
            )

        assert result == [expected]
        assert captured_kwargs[0]["dpi"] == 600

    @pytest.mark.asyncio
    async def test_default_strategy_uses_dpi_300(self):
        captured_kwargs: list[dict] = []

        def _fake_textpage_ocr(**kwargs):
            captured_kwargs.append(kwargs)
            return MagicMock()

        page = MagicMock()
        page.get_textpage_ocr = _fake_textpage_ocr
        page.get_text = MagicMock(return_value="text")
        doc = MagicMock()
        doc.__getitem__ = MagicMock(return_value=page)

        with patch(
            "cyrenza.vault.reader._ocr_available", return_value=True,
        ):
            await _ocr_pdf_pages(doc, range(1))

        assert captured_kwargs[0]["dpi"] == 300


# =============================================================================
# Vision-LLM fallback: hi_fi forces it on
# =============================================================================

class TestVisionOcrFallbackGate:

    @pytest.mark.asyncio
    async def test_hi_fi_forces_vision_fallback_even_when_disabled(self):
        """settings.ocr_vision_llm_fallback=False must NOT block
        hi_fi retries — they've already opted into the cost."""
        from cyrenza.config import get_settings

        settings_obj = get_settings()
        original = settings_obj.ocr_vision_llm_fallback

        try:
            settings_obj.ocr_vision_llm_fallback = False

            pix = MagicMock()
            pix.tobytes = MagicMock(return_value=b"fake-png-bytes")
            page = MagicMock()
            page.get_pixmap = MagicMock(return_value=pix)
            doc = MagicMock()
            doc.__getitem__ = MagicMock(return_value=page)

            with patch(
                "cyrenza.vault.reader._vision_llm_extract",
                new_callable=AsyncMock, return_value="extracted",
            ):
                result = await _vision_ocr_pdf_pages(
                    doc, range(1), strategy="hi_fi",
                )
            # Non-None — hi_fi bypassed the gate.
            assert result == ["extracted"]
        finally:
            settings_obj.ocr_vision_llm_fallback = original

    @pytest.mark.asyncio
    async def test_default_strategy_respects_vision_fallback_setting(self):
        """Without hi_fi, the setting remains authoritative."""
        from cyrenza.config import get_settings

        settings_obj = get_settings()
        original = settings_obj.ocr_vision_llm_fallback

        try:
            settings_obj.ocr_vision_llm_fallback = False

            doc = MagicMock()
            result = await _vision_ocr_pdf_pages(doc, range(1))
            # Gate blocked — returns None.
            assert result is None
        finally:
            settings_obj.ocr_vision_llm_fallback = original


# =============================================================================
# _extract_pdf hi_fi path skips digital extraction
# =============================================================================

class TestExtractPdfHiFi:

    @pytest.mark.asyncio
    async def test_hi_fi_skips_digital_and_fires_ocr(self):
        """hi_fi means 'the digital pass was already bad on the
        first read' — don't re-run the same digital extraction. Go
        straight to OCR."""
        import os
        import sys

        fake_fitz = MagicMock()
        doc = MagicMock()
        doc.__len__ = MagicMock(return_value=3)
        fake_fitz.open = MagicMock(return_value=doc)

        with (
            patch.dict(os.environ, {"CYRENZA_PARSER_MODE": "text"}),
            patch.dict(sys.modules, {"pymupdf": fake_fitz}),
            patch(
                "cyrenza.vault.reader._ocr_pdf_pages",
                new_callable=AsyncMock,
                return_value=["hi-fi page 1", "hi-fi page 2", "hi-fi page 3"],
            ) as ocr_mock,
            patch(
                "cyrenza.vault.reader._extract_pdf_page_text",
                return_value="SHOULD NOT BE CALLED",
            ) as digital_mock,
        ):
            out = await _extract_pdf(b"fake-pdf", strategy="hi_fi")

        assert "hi-fi page 1" in out
        ocr_mock.assert_awaited_once()
        # Digital extraction was NOT called in hi_fi mode.
        digital_mock.assert_not_called()
