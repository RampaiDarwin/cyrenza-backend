"""Scanned rent-roll extraction bellwether — pixels in, exact tie-out out.

The wedge input arrives as scans. This gate proves, hermetically, that the
REAL extraction path (sparse-text detection -> Tesseract OCR at 300 DPI)
recovers a rent roll from a pure-image PDF well enough that the roll ties out
EXACTLY: every unit id recognized, every rent parseable, the reconstructed
total equal to the known ground truth to the dollar.

Provenance: 2026-07-03 — the same procedure against the real Lund Pointe OM
(rasterized at 150 DPI / JPEG-75, a realistic office scan) recovered 25/25
units and reconstructed the $22,280 monthly total exactly. This test rebuilds
that experiment synthetically (reportlab renders the roll -> PyMuPDF rasterizes
to image-only JPEG pages -> the production reader extracts) so the capability
can never silently regress. No binary fixtures, no network, no LLM — the
vision fallback is a separate path; this locks the Tesseract spine.
"""

from __future__ import annotations

import asyncio
import io
import re

import pytest

from cyrenza.vault.reader import _ocr_available

# The synthetic roll — 12 units, deliberately scan-hostile values (commas,
# repeated digits, similar unit ids). Ground truth total: $11,940/mo.
UNITS = [
    ("A-101", "3/2", "1,080", 1_215),
    ("A-102", "2/1", "840", 770),
    ("A-103", "2/1", "840", 895),
    ("B-101", "3/2", "1,050", 995),
    ("B-102", "2/1", "840", 795),
    ("B-103", "2/1", "840", 850),
    ("B-104", "3/1", "1,050", 875),
    ("C-101", "3/2", "1,050", 995),
    ("C-102", "2/1", "840", 1_090),
    ("C-103", "2/1", "840", 1_180),
    ("C-104", "3/2", "1,050", 1_285),
    ("D-101", "3/2", "1,050", 995),
]
TRUTH_TOTAL = sum(r for *_, r in UNITS)


def _build_digital_roll_pdf() -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.units import inch
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=LETTER)
    rows = [["Unit", "Type", "SF", "Monthly Rent"]]
    rows += [[u, t, sf, f"${r:,}"] for u, t, sf, r in UNITS]
    rows.append([f"{len(UNITS)} Units", "", "", f"${TRUTH_TOTAL:,}"])
    table = Table(rows, colWidths=[1.2 * inch] * 4)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 11),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
        ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
    ]))
    doc.build([table])
    return buf.getvalue()


def _rasterize_to_scan(pdf_bytes: bytes, dpi: int = 150, quality: int = 75) -> bytes:
    """Digital PDF -> image-only PDF (a true scan: zero text layer)."""
    from PIL import Image

    from cyrenza.tools.artifact_preview import _rasterize_pdf_page

    rendered = _rasterize_pdf_page(pdf_bytes, dpi=dpi)
    assert rendered is not None
    image = Image.open(io.BytesIO(rendered)).convert("RGB")
    jpeg = io.BytesIO()
    image.save(jpeg, format="JPEG", quality=quality)
    image = Image.open(io.BytesIO(jpeg.getvalue())).convert("RGB")
    scanned = io.BytesIO()
    image.save(scanned, format="PDF", resolution=dpi)
    return scanned.getvalue()


def _extract_scan(payload: bytes) -> str:
    from cyrenza.vault.parser_boundary import extract_bytes_isolated

    return asyncio.run(extract_bytes_isolated(payload, "pdf")).text


def _reconstruct_roll(text: str) -> tuple[set[str], int]:
    """Parse unit ids + first dollar amount after each from OCR text."""
    ids: set[str] = set()
    total = 0
    tokens = re.split(r"\s+", text)
    for i, tok in enumerate(tokens):
        if re.fullmatch(r"[ABCD]-\d{3}", tok) and tok not in ids:
            for nxt in tokens[i + 1:i + 8]:
                m = re.fullmatch(r"\$([\d,]+)", nxt)
                if m:
                    ids.add(tok)
                    total += int(m.group(1).replace(",", ""))
                    break
    return ids, total


@pytest.mark.skipif(not _ocr_available(), reason="tesseract not installed on this runner")
def test_scanned_rent_roll_ties_out_exactly():
    digital = _build_digital_roll_pdf()
    scanned = _rasterize_to_scan(digital)

    text = _extract_scan(scanned)
    assert len(text.strip()) >= 100, "Tesseract returned insufficient rent-roll text"

    ids, total = _reconstruct_roll(text)
    missing = {u for u, *_ in UNITS} - ids
    assert not missing, f"OCR lost unit ids: {sorted(missing)}"
    assert total == TRUTH_TOTAL, (
        f"scanned roll does NOT tie out: reconstructed ${total:,} vs "
        f"truth ${TRUTH_TOTAL:,} — the wedge input regressed"
    )
    # the printed grand-total row must also survive OCR
    assert f"{TRUTH_TOTAL:,}" in text


@pytest.mark.skipif(not _ocr_available(), reason="tesseract not installed on this runner")
def test_degraded_scan_still_ties_out_at_120dpi():
    """A rougher scan (120 DPI, heavier JPEG) — the floor we currently hold."""
    digital = _build_digital_roll_pdf()
    scanned = _rasterize_to_scan(digital, dpi=120, quality=60)

    text = _extract_scan(scanned)
    assert len(text.strip()) >= 100, "Tesseract returned insufficient degraded text"

    ids, total = _reconstruct_roll(text)
    assert len(ids) == len(UNITS), f"lost units at 120dpi: {len(ids)}/{len(UNITS)}"
    assert total == TRUTH_TOTAL, (
        f"120dpi scan off by ${total - TRUTH_TOTAL:,} — degraded-scan floor broken"
    )
