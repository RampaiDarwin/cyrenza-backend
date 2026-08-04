"""Live OCR corpus for difficult CRE source documents."""

from __future__ import annotations

import asyncio
import io
import random
from pathlib import Path
from unittest.mock import patch

import pytest

from cyrenza.vault.reader import _ocr_available

pytestmark = pytest.mark.skipif(
    not _ocr_available(), reason="tesseract not installed on this runner",
)

_SANS_FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"
_HAND_FONT = "/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf"


def _font(path: str, size: int):
    from PIL import ImageFont

    selected = path if Path(path).is_file() else _SANS_FONT
    return ImageFont.truetype(selected, size=size)


def _to_image_pdf(image) -> bytes:
    import fitz

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    document = fitz.open()
    page = document.new_page(width=image.width, height=image.height)
    page.insert_image(page.rect, stream=buffer.getvalue())
    payload = document.tobytes()
    check = fitz.open(stream=payload, filetype="pdf")
    assert not check[0].get_text().strip()
    return payload


def _to_multi_page_image_pdf(images) -> bytes:
    import fitz

    document = fitz.open()
    for image in images:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        page = document.new_page(width=image.width, height=image.height)
        page.insert_image(page.rect, stream=buffer.getvalue())
    payload = document.tobytes()
    check = fitz.open(stream=payload, filetype="pdf")
    assert all(not page.get_text().strip() for page in check)
    return payload


def _ocr_result(payload: bytes):
    from cyrenza.vault.parser_boundary import extract_text_isolated

    async def chunks(*args, **kwargs):
        yield payload

    with patch("cyrenza.vault.storage.file_chunk_iterator", chunks):
        result = asyncio.run(extract_text_isolated(
            "trusted/live-ocr-case.pdf", "pdf", backend="local",
        ))
    return result


def _ocr(payload: bytes) -> str:
    return _ocr_result(payload).text


def test_rotated_lease_schedule_recovers_material_terms():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1600, 900), "white")
    draw = ImageDraw.Draw(image)
    font = _font(_SANS_FONT, 52)
    lines = [
        "MERIDIAN LOGISTICS - SUITE 410",
        "MONTHLY RENT R485,000",
        "LEASE EXPIRY 31 MARCH 2031",
    ]
    for index, line in enumerate(lines):
        draw.text((90, 110 + index * 150), line, fill="black", font=font)
    rotated = image.rotate(90, expand=True, fillcolor="white")

    result = _ocr_result(_to_image_pdf(rotated))
    text = result.text.upper().replace(" ", "")
    assert "MERIDIANLOGISTICS" in text
    assert "485,000" in text
    assert "31MARCH2031" in text
    assert result.pages[0]["extraction_version"] == "reader-v2"
    regions = result.pages[0]["layout_regions"]
    assert any(region["text"].upper().startswith("MERIDIAN") for region in regions)
    assert all(len(region["bbox"]) == 4 for region in regions)
    assert all(region["kind"] == "ocr_word" for region in regions)


def test_direct_image_rent_roll_preserves_word_level_evidence():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1600, 900), "white")
    draw = ImageDraw.Draw(image)
    font = _font(_SANS_FONT, 52)
    lines = [
        "HARBOUR POINT RENT ROLL",
        "TENANT NORTH QUAY MARKET",
        "MONTHLY RENT R275,000",
        "LEASE EXPIRY 30 JUNE 2032",
    ]
    for index, line in enumerate(lines):
        draw.text((90, 100 + index * 150), line, fill="black", font=font)
    payload = io.BytesIO()
    image.save(payload, format="PNG")

    from cyrenza.vault.parser_boundary import extract_text_isolated

    async def chunks(*args, **kwargs):
        yield payload.getvalue()

    with patch("cyrenza.vault.storage.file_chunk_iterator", chunks):
        result = asyncio.run(extract_text_isolated(
            "trusted/direct-rent-roll.png", "image", backend="local",
        ))

    normalized = result.text.upper().replace(" ", "")
    assert "HARBOURPOINTRENTROLL" in normalized
    assert "275,000" in normalized
    assert len(result.pages) == 1
    page = result.pages[0]
    assert page["state"] == "ocr_complete"
    assert page["width"] > 0
    assert page["height"] > 0
    assert page["text_length"] > 50
    assert page["layout_regions"]
    assert any(
        region["text"].upper().startswith("HARBOUR")
        for region in page["layout_regions"]
    )
    assert all(
        len(region["bbox"]) == 4
        and region["kind"] == "ocr_word"
        for region in page["layout_regions"]
    )


def test_low_contrast_damaged_t12_recovers_noi():
    from PIL import Image, ImageDraw, ImageFilter

    random.seed(7)
    image = Image.new("L", (1700, 1000), 238)
    draw = ImageDraw.Draw(image)
    font = _font(_SANS_FONT, 48)
    lines = [
        "TRAILING TWELVE MONTH OPERATING STATEMENT",
        "RENTAL INCOME R18,420,000",
        "OPERATING EXPENSES R6,875,000",
        "NET OPERATING INCOME R11,545,000",
    ]
    for index, line in enumerate(lines):
        draw.text((80, 100 + index * 155), line, fill=75, font=font)
    pixels = image.load()
    for _ in range(24_000):
        x = random.randrange(image.width)
        y = random.randrange(image.height)
        pixels[x, y] = random.choice((185, 205, 250))
    image = image.filter(ImageFilter.GaussianBlur(radius=0.7)).convert("RGB")

    text = _ocr(_to_image_pdf(image)).upper().replace(" ", "")
    assert "RENTALINCOME" in text
    assert "6,875,000" in text
    assert "11,545,000" in text


def test_mixed_layout_appraisal_recovers_both_columns():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1800, 1100), "white")
    draw = ImageDraw.Draw(image)
    heading = _font(_SANS_FONT, 54)
    body = _font(_SANS_FONT, 42)
    draw.text((70, 55), "CAPE POINT CENTRE APPRAISAL", fill="black", font=heading)
    left = ["MARKET VALUE", "R245,000,000", "CAP RATE 8.25%"]
    right = ["COMPARABLE SALE", "HARBOUR EXCHANGE", "R17,100 PER SQM"]
    for index, line in enumerate(left):
        draw.text((90, 250 + index * 125), line, fill="black", font=body)
    for index, line in enumerate(right):
        draw.text((980, 250 + index * 125), line, fill="black", font=body)
    draw.line((900, 210, 900, 700), fill="black", width=3)

    text = _ocr(_to_image_pdf(image)).upper().replace(" ", "")
    assert "245,000,000" in text
    assert "8.25%" in text
    assert "HARBOUREXCHANGE" in text
    assert "17,100" in text


def test_handwritten_diligence_note_recovers_capex_and_action():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1800, 900), (252, 249, 237))
    draw = ImageDraw.Draw(image)
    font = _font(_HAND_FONT, 62)
    draw.text(
        (85, 150), "Roof replacement required before transfer", fill=(20, 35, 65), font=font,
    )
    draw.text(
        (85, 330), "CapEx budget R1,250,000", fill=(20, 35, 65), font=font,
    )

    text = _ocr(_to_image_pdf(image)).upper().replace(" ", "")
    assert "ROOF" in text
    assert "TRANSFER" in text
    assert "1,250,000" in text


def test_skewed_stamped_lease_amendment_recovers_changed_terms():
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1800, 1200), "white")
    draw = ImageDraw.Draw(image)
    heading = _font(_SANS_FONT, 54)
    body = _font(_SANS_FONT, 44)
    draw.text((110, 90), "SECOND LEASE AMENDMENT", fill="black", font=heading)
    lines = [
        "TENANT: NORTH QUAY PHARMACY",
        "REVISED EXPIRY: 30 SEPTEMBER 2032",
        "BASE RENT: R315,000 PER MONTH",
        "OPTION NOTICE: 180 DAYS",
    ]
    for index, line in enumerate(lines):
        draw.text((110, 250 + index * 135), line, fill="black", font=body)
    draw.rectangle((1080, 760, 1660, 1030), outline=(125, 125, 125), width=10)
    draw.text((1160, 825), "RECEIVED", fill=(115, 115, 115), font=heading)
    skewed = image.rotate(3.5, expand=True, fillcolor="white")

    text = _ocr(_to_image_pdf(skewed)).upper().replace(" ", "")
    assert "SECONDLEASEAMENDMENT" in text
    assert "NORTHQUAYPHARMACY" in text
    assert "30SEPTEMBER2032" in text
    assert "315,000" in text
    assert "180DAYS" in text


def test_faxed_bilingual_om_page_recovers_material_terms():
    from PIL import Image, ImageDraw, ImageFilter, ImageOps

    source = Image.new("L", (1728, 1100), 246)
    draw = ImageDraw.Draw(source)
    heading = _font(_SANS_FONT, 48)
    body = _font(_SANS_FONT, 38)
    draw.text((80, 65), "AANBODSMEMORANDUM / OFFERING MEMORANDUM", fill=25, font=heading)
    lines = [
        "EIENDOM / PROPERTY: SOUTH MARKET CENTRE",
        "KOOPPRYS / PURCHASE PRICE: R128,500,000",
        "NETTO BEDRYFSINKOMSTE / NET OPERATING INCOME: R10,420,000",
        "OKKUPASIE / OCCUPANCY: 93.5%",
    ]
    for index, line in enumerate(lines):
        draw.text((80, 230 + index * 130), line, fill=35, font=body)
    fax = source.resize((1050, 668)).filter(ImageFilter.GaussianBlur(0.45))
    fax = ImageOps.posterize(fax.convert("RGB"), 2).resize((1728, 1100))

    text = _ocr(_to_image_pdf(fax)).upper().replace(" ", "")
    assert "OFFERINGMEMORANDUM" in text
    assert "SOUTHMARKETCENTRE" in text
    assert "128,500,000" in text
    assert "10,420,000" in text
    assert "93.5%" in text


def test_large_multi_page_rent_schedule_persists_page_level_regions():
    from PIL import Image, ImageDraw

    images = []
    font = _font(_SANS_FONT, 46)
    for page_number in range(1, 4):
        image = Image.new("RGB", (2600, 1800), "white")
        draw = ImageDraw.Draw(image)
        draw.text(
            (90, 70),
            f"HARBOUR WORKS RENT SCHEDULE - PAGE {page_number} OF 3",
            fill="black",
            font=font,
        )
        for row in range(12):
            suite = f"{page_number}{row + 1:02d}"
            rent = 120_000 + page_number * 10_000 + row * 1_250
            draw.text(
                (100, 220 + row * 115),
                f"SUITE {suite}  TENANT HW-{suite}  MONTHLY RENT R{rent:,}",
                fill="black",
                font=font,
            )
        images.append(image)

    result = _ocr_result(_to_multi_page_image_pdf(images))
    normalized = result.text.upper().replace(" ", "")
    assert len(result.pages) == 3
    assert "PAGE1OF3" in normalized
    assert "PAGE3OF3" in normalized
    assert "SUITE301" in normalized
    assert all(page["state"] == "ocr_complete" for page in result.pages)
    assert all(page["text_length"] > 300 for page in result.pages)
    assert all(page["layout_regions"] for page in result.pages)
