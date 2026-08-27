"""OCR quality is a production admission boundary, not parser telemetry."""
from __future__ import annotations

import io
import os
import shutil
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def test_ocr_quality_penalizes_garbage_and_unreadable_spans() -> None:
    from cyrenza.vault.ocr_quality import text_quality_score

    clean = (
        "ATLANTIC QUARTER RENT ROLL\n"
        "Tenant | Suite | Monthly Base Rent | Lease Expiry\n"
        "North Quay Market | G01 | R125,000 | 30 June 2031"
    )
    garbage = "|||| Ã¢Â� 111 lll /// ??? \ufffd \ufffd"
    illegible = clean.replace("North Quay Market", "[ILLEGIBLE] [ILLEGIBLE] [ILLEGIBLE]")

    assert text_quality_score(clean) >= 0.85
    assert text_quality_score(clean) > text_quality_score(illegible)
    assert text_quality_score(garbage) < 0.55


def test_currency_grouping_normalization_preserves_digits() -> None:
    from cyrenza.vault.reader import _normalize_financial_grouping

    assert _normalize_financial_grouping(
        "NOI R11,545 000 and rent R125000",
    ) == "NOI R11,545,000 and rent R125,000"
    assert _normalize_financial_grouping(
        "REVISED EXPIRY: 30 SEPTEMBER 2032",
    ) == "REVISED EXPIRY: 30 SEPTEMBER 2032"


def test_ocr_ensemble_exposes_numeric_disagreement_and_prefers_consensus() -> None:
    from cyrenza.vault.reader import _select_ocr_ensemble_candidate

    candidates = [
        (0.94, "OPTION NOTICE: 480 DAYS", [], 0.0),
        (0.93, "OPTION NOTICE: 180 DAYS", [], -3.0),
        (0.92, "OPTION NOTICE: 180 DAYS", [], -5.0),
    ]

    selected, disagreements = _select_ocr_ensemble_candidate(candidates)

    assert selected[1] == "OPTION NOTICE: 180 DAYS"
    assert disagreements == {
        ("OPTION NOTICE DAYS", 0): (("180",), ("480",)),
    }

    resolved, disagreements = _select_ocr_ensemble_candidate([
        (0.94, "MONTHLY RENT R130,000", [], 0.0),
        (0.93, "MONTHLY RENT R130,000", [], -3.0),
        (0.92, "MONTHLY RENT R130,000", [], 3.0),
        (0.91, "MONTHLY RENT R180,000", [], 5.0),
    ])
    assert resolved[1] == "MONTHLY RENT R130,000"
    assert disagreements == {}

    _selected, disagreements = _select_ocr_ensemble_candidate([
        (0.94, "SUITE 211\nSUITE 212", [], 0.0),
        (0.93, "SUITE 210\nSUITE 211", [], -3.0),
        (0.92, "SUITE 211\nSUITE 212", [], 3.0),
    ])
    assert disagreements == {}

    formatted, _disagreements = _select_ocr_ensemble_candidate([
        (0.94, "NET OPERATING INCOME R11,545000", [], 0.0),
        (0.93, "NET OPERATING INCOME R11,545,000", [], -3.0),
    ])
    assert formatted[1].endswith("R11,545,000")

    _selected, disagreements = _select_ocr_ensemble_candidate([
        (0.94, "North Quay G01 1,200 R125,000", [], 0.0),
        (0.93, "North Quay G01 1,200 R125, 000", [], -3.0),
        (0.92, "North Quay G01 1,200 R125,000", [], 3.0),
    ])
    assert disagreements == {}


def test_rotated_ocr_boxes_are_mapped_back_to_source_coordinates() -> None:
    from cyrenza.vault.reader import _inverse_rotated_bbox

    recovered = _inverse_rotated_bbox(
        30, 80, 40, 90,
        rotation=90,
        original_width=100,
        original_height=200,
        rotated_width=200,
        rotated_height=100,
    )

    assert recovered == pytest.approx((10, 30, 20, 40))


def test_document_quality_is_controlled_by_its_weakest_page() -> None:
    from cyrenza.vault.ocr_quality import document_quality

    quality = document_quality([
        {"state": "native_text", "confidence": 0.97},
        {"state": "ocr_low_confidence", "confidence": 0.74},
        {"state": "ocr_complete", "confidence": 0.91},
    ])

    assert quality["minimum_page_confidence"] == 0.74
    assert quality["low_confidence_page_count"] == 1
    assert quality["authoritative_page_count"] == 2
    assert quality["complete"] is False


def test_ocr_table_recovery_preserves_exact_cell_sources() -> None:
    from cyrenza.vault.ocr_tables import tables_from_ocr_pages

    def line(y: float, values: tuple[str, ...]) -> dict:
        starts = (40.0, 230.0, 390.0, 520.0)
        tokens = [
            {
                "text": value,
                "confidence": 0.96,
                "bbox": [
                    starts[index], y,
                    starts[index] + max(25.0, len(value) * 8.0), y + 14.0,
                ],
            }
            for index, value in enumerate(values)
        ]
        return {
            "kind": "ocr_line",
            "text": " ".join(values),
            "confidence": 0.96,
            "bbox": [40.0, y, 590.0, y + 14.0],
            "tokens": tokens,
        }

    tables = tables_from_ocr_pages([{
        "page_number": 4,
        "state": "ocr_complete",
        "confidence": 0.94,
        "width": 612.0,
        "layout_regions": [
            line(100.0, ("Tenant", "Suite", "Area", "Rent")),
            line(125.0, ("Quay", "G01", "1200", "125000")),
            line(150.0, ("Harbour", "G02", "950", "98000")),
        ],
    }])

    assert len(tables) == 1
    assert tables[0]["page"] == 4
    assert tables[0]["headers"] == ["Tenant", "Suite", "Area", "Rent"]
    assert tables[0]["rows"][1] == ["Harbour", "G02", "950", "98000"]
    assert tables[0]["source_resolution"] == "cell"
    assert tables[0]["cell_boxes"][0][3] == [520.0, 125.0, 568.0, 139.0]


@pytest.mark.asyncio
async def test_mixed_pdf_recovers_only_the_unsafe_page() -> None:
    import cyrenza.vault.reader as reader

    native = (
        "EXECUTED LEASE AGREEMENT with complete parties, premises, term, rent, "
        "options, notice provisions, signatures and governing conditions."
    )
    recovered = (
        "LEASE SCHEDULE\nTenant: North Quay Market\n"
        "Monthly Base Rent: R125,000\nLease Expiry: 30 June 2031"
    )
    fake_fitz = MagicMock()
    document = MagicMock()
    document.__len__ = MagicMock(return_value=2)
    fake_fitz.open.return_value = document

    async def recover(_document, page_numbers, *, strategy=None):
        assert page_numbers == [1]
        reader._last_page_results[2] = {
            "state": "ocr_complete",
            "method": "ocr_tesseract_rotation",
            "confidence": 0.91,
            "text": recovered,
            "rotation_applied": 90,
            "warnings": [],
        }
        return [recovered]

    reader._last_page_results = {}
    with (
        patch.dict(os.environ, {"CYRENZA_PARSER_MODE": "text"}),
        patch.dict(sys.modules, {"pymupdf": fake_fitz}),
        patch(
            "cyrenza.vault.reader._extract_pdf_page_text",
            side_effect=[native, ""],
        ),
        patch(
            "cyrenza.vault.reader._ocr_pdf_pages",
            new_callable=AsyncMock,
            side_effect=recover,
        ),
    ):
        text = await reader._extract_pdf(b"mixed-pdf")

    assert native in text
    assert recovered in text
    assert reader._last_page_results[1]["method"] == "digital"
    assert reader._last_page_results[2]["rotation_applied"] == 90
    assert reader._last_extraction_method == "mixed_page_recovery"


@pytest.mark.asyncio
async def test_uncalibrated_ocr_cannot_become_authoritative() -> None:
    from cyrenza.vault.ocr_quality import SAFE_OCR_CONFIDENCE
    from cyrenza.vault.reader import _local_ocr_page

    page = MagicMock()
    page.get_textpage_ocr.return_value = MagicMock()
    page.get_text.side_effect = [
        "Executed lease agreement with complete rent term expiry and parties. " * 4,
        [(10, 10, 90, 30, "Executed", 0, 0, 0)],
    ]
    with patch(
        "cyrenza.vault.reader._ocr_page_at_best_rotation",
        new_callable=AsyncMock,
        return_value=None,
    ):
        _text, _regions, confidence, method, _rotation = await _local_ocr_page(
            page, dpi=300, strategy=None,
        )

    assert method == "ocr_tesseract_uncalibrated"
    assert confidence < SAFE_OCR_CONFIDENCE


@pytest.mark.asyncio
async def test_one_ocr_page_failure_does_not_discard_successful_siblings() -> None:
    import cyrenza.vault.reader as reader

    pages = [MagicMock(), MagicMock()]
    for page in pages:
        page.rect.width = 612
        page.rect.height = 792
        page.get_pixmap.return_value.tobytes.return_value = b"page-image"
    safe_text = (
        "RENT ROLL Tenant Suite Area Monthly Rent North Quay G01 1200 125000 "
        "Lease Expiry 30 June 2031"
    )
    safe_regions = [{
        "bbox": [10, 10, 500, 30],
        "text": safe_text,
        "confidence": 0.96,
        "kind": "ocr_line",
        "source_resolution": "line",
        "rotation_applied": 0,
        "tokens": [],
    }]
    document = MagicMock()
    document.__getitem__.side_effect = pages
    with (
        patch("cyrenza.vault.reader._ocr_available", return_value=True),
        patch(
            "cyrenza.vault.reader._local_ocr_page",
            new_callable=AsyncMock,
            side_effect=[
                RuntimeError("damaged page"),
                (safe_text, safe_regions, 0.94, "ocr_tesseract_rotation", 0),
            ],
        ),
        patch(
            "cyrenza.vault.reader._vision_llm_extract",
            new_callable=AsyncMock,
            return_value="[ILLEGIBLE]",
        ),
    ):
        result = await reader._ocr_pdf_pages(document, [0, 1])

    assert result is not None
    assert result[1] == safe_text
    assert reader._last_page_results[1]["state"] != "ocr_complete"
    assert reader._last_page_results[2]["state"] == "ocr_complete"
    assert reader._last_page_results[2]["text"] == safe_text


@pytest.mark.asyncio
@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract unavailable")
async def test_real_rotated_image_recovers_lines_and_page_quality() -> None:
    from PIL import Image, ImageDraw

    from cyrenza.vault.parser_boundary import extract_quality_bytes_isolated

    font = _test_font(32)
    image = Image.new("RGB", (1100, 500), "white")
    draw = ImageDraw.Draw(image)
    lines = (
        "ATLANTIC QUARTER RENT ROLL",
        "Tenant North Quay Market Suite G01",
        "Monthly Base Rent R125000",
        "Lease Expiry 30 June 2031",
    )
    for index, line in enumerate(lines):
        draw.text((45, 45 + index * 90), line, fill="black", font=font)
    rotated = image.rotate(90, expand=True, fillcolor="white")
    buffer = io.BytesIO()
    rotated.save(buffer, format="PNG")

    payload = await extract_quality_bytes_isolated(
        buffer.getvalue(), "image", strategy="hi_fi",
    )

    assert "ATLANTIC" in payload["text"].upper()
    assert "125000" in payload["text"].replace(",", "")
    assert payload["pages"][0]["state"] == "ocr_complete"
    applied_rotation = float(payload["pages"][0]["rotation_applied"])
    assert min(
        abs(applied_rotation - expected) for expected in (90, 180, 270)
    ) <= 5
    assert payload["quality"]["complete"] is True
    assert payload["quality"]["minimum_page_confidence"] >= 0.82
    assert all(
        region["kind"] == "ocr_line"
        and region["source_resolution"] == "line"
        for region in payload["pages"][0]["layout_regions"]
    )


@pytest.mark.asyncio
@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract unavailable")
async def test_real_scanned_table_recovers_cells_without_flattening() -> None:
    from PIL import Image, ImageDraw

    from cyrenza.vault.parser_boundary import extract_quality_bytes_isolated

    font = _test_font(28)
    image = Image.new("RGB", (1600, 650), "white")
    draw = ImageDraw.Draw(image)
    starts = (60, 550, 850, 1120)
    rows = (
        ("Tenant", "Suite", "Area", "Monthly Rent"),
        ("North Quay", "G01", "1,200", "R125,000"),
        ("Harbour Foods", "G02", "950", "R98,000"),
        ("Coastal Bank", "101", "2,400", "R220,000"),
    )
    for row_index, row in enumerate(rows):
        y = 80 + row_index * 105
        for x, value in zip(starts, row, strict=True):
            draw.text((x, y), value, fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")

    payload = await extract_quality_bytes_isolated(
        buffer.getvalue(), "image", strategy="hi_fi",
    )

    assert payload["quality"]["complete"] is True
    assert payload["quality"]["has_tables"] is True
    assert len(payload["tables"]) == 1
    table = payload["tables"][0]
    assert table["headers"] == ["Tenant", "Suite", "Area", "Monthly Rent"]
    assert table["rows"][0][2:] == ["1,200", "R125,000"]
    assert len(table["cell_boxes"][0][3]) == 4
    assert table["source_resolution"] == "cell"


def _test_font(size: int):
    from PIL import ImageFont

    candidates = (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()
