"""
Read file content — extract text from various document types.

Supports digital PDFs, scanned PDFs (OCR via Tesseract), images (OCR),
DOCX, XLSX, CSV, and plain text formats. Layout-aware PDF extraction
uses PyMuPDF's block-based reading order.

OCR fallback chain: digital text → Tesseract OCR → vision LLM (if configured).
"""

from __future__ import annotations

import asyncio
import base64
import csv
import io
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

# Module-level extraction tracking for quality metadata
_last_extraction_method: str = "raw_decode"
_last_ocr_used: bool = False
_last_ocr_page_regions: dict[int, list[dict[str, Any]]] = {}
_last_page_text_lengths: dict[int, int] = {}

# Minimum average chars per page to consider a PDF "digital" (not scanned)
_SPARSE_TEXT_THRESHOLD = 50
# Max pages to OCR (prevents runaway on huge scanned docs)
_MAX_OCR_PAGES = 30


def _require_parser_process() -> None:
    """Fail closed before loading native document libraries in the API process."""
    if os.environ.get("CYRENZA_PARSER_MODE") not in {"text", "quality"}:
        raise VaultReadError(
            "native document extraction must run through parser_boundary"
        )


def _ocr_truncation_banner(processed: int, total: int, reason: str) -> str:
    """A LOUD in-text marker when OCR could not cover the whole document.

    2026-07-02 (capability-diagnosis fix): both OCR paths silently dropped
    pages past their caps — a 50-page scanned rent roll ingested as 30 pages
    and every downstream total looked complete. The banner travels with the
    extracted text into chunks, so agents and reviewers SEE the gap.
    """
    missing = max(0, total - processed)
    return (
        f"\n[EXTRACTION TRUNCATED — {reason}: processed the first {processed} "
        f"of {total} pages; {missing} page(s) are MISSING from this text. "
        f"Totals, rent rolls, and roll-ups from this document are INCOMPLETE.]"
    )


class VaultReadError(Exception):
    """Raised when file content cannot be extracted.

    The ingestion task catches this explicitly and marks the file's
    indexing_status='failed' with the exception message surfaced via
    `indexing_error`. Other callers (document_extract, vault_fetch) surface
    this as a tool error rather than indexing nonsense like
    "[Error reading file]" as legitimate content.
    """


# Tier F2 — supported reader strategies.
#
# * ``None`` (default) — existing behaviour: Tesseract at DPI=300,
#   vision-LLM fallback gated on ``settings.ocr_vision_llm_fallback``.
# * ``"hi_fi"`` — higher-fidelity OCR for low-confidence retries.
#   Bumps Tesseract DPI to 600 and **locally** forces vision-LLM
#   fallback ON regardless of the tenant default. Called by the
#   batch extractor's low-confidence retry path (Tier D1) so rows
#   that got unclean text the first pass get a cleaner second pass.
_SUPPORTED_STRATEGIES = frozenset({"hi_fi"})


async def read_file_content(
    storage_path: str,
    document_type: str,
    pages: str | None = None,
    strategy: str | None = None,
    storage_backend: str | None = None,
) -> str:
    """Read and extract text content from a stored file.

    ``strategy`` (Tier F2) — ``None`` (default, current behaviour) or
    ``"hi_fi"`` for a higher-fidelity OCR pass. See
    ``_SUPPORTED_STRATEGIES`` for the list of accepted values.
    Unknown strategies raise :class:`VaultReadError`.
    """
    global _last_extraction_method, _last_ocr_used
    _last_extraction_method = "raw_decode"
    _last_ocr_used = False

    if strategy is not None and strategy not in _SUPPORTED_STRATEGIES:
        raise VaultReadError(
            f"unknown_strategy: {strategy!r} "
            f"(supported: {sorted(_SUPPORTED_STRATEGIES)} or None)",
        )

    from cyrenza.vault.parser_boundary import (
        ParserBoundaryError,
        extract_text_isolated,
    )

    try:
        result = await extract_text_isolated(
            storage_path,
            document_type,
            backend=storage_backend,
            pages=pages,
            strategy=strategy,
        )
        _last_extraction_method = result.extraction_method
        _last_ocr_used = result.ocr_used
        return result.text
    except FileNotFoundError as exc:
        raise VaultReadError(f"file_not_found: {storage_path}") from exc
    except ParserBoundaryError as exc:
        raise VaultReadError(f"parse_failed: {exc}") from exc
    # rationale: storage providers expose unrelated SDK exception families;
    # this public reader normalizes all of them into the VaultReadError contract
    except Exception as exc:
        raise VaultReadError(
            f"storage_read_failed: {type(exc).__name__}: {exc}"
        ) from exc


async def _extract_content_from_bytes(
    raw_bytes: bytes,
    document_type: str,
    pages: str | None = None,
    *,
    strategy: str | None = None,
) -> str:
    """Extract text content from raw file bytes. Core dispatch logic."""
    global _last_extraction_method, _last_ocr_page_regions
    global _last_ocr_used, _last_page_text_lengths
    _last_ocr_page_regions = {}
    _last_page_text_lengths = {}
    try:
        if document_type == "pdf":
            return await _extract_pdf(raw_bytes, pages, strategy=strategy)
        elif document_type == "docx":
            _last_extraction_method = "digital"
            return _extract_docx(raw_bytes)
        elif document_type == "xlsx":
            _last_extraction_method = "digital"
            return _extract_xlsx(raw_bytes)
        elif document_type == "csv":
            _last_extraction_method = "digital"
            return raw_bytes.decode("utf-8", errors="replace")
        elif document_type in ("txt", "markdown", "html"):
            _last_extraction_method = "digital"
            return raw_bytes.decode("utf-8", errors="replace")
        elif document_type == "json":
            _last_extraction_method = "digital"
            try:
                data = json.loads(raw_bytes)
                return json.dumps(data, indent=2, ensure_ascii=False)
            except json.JSONDecodeError:
                return raw_bytes.decode("utf-8", errors="replace")
        elif document_type == "image":
            return await _extract_image_text(raw_bytes)
        else:
            return raw_bytes.decode("utf-8", errors="replace")
    # rationale: document parser fallback; partial content beats no content
    except Exception as e:
        # Phase 4: raise instead of returning a placeholder. See VaultReadError.
        logger.error("content_extraction_failed",
                     doc_type=document_type, error=str(e))
        raise VaultReadError(
            f"extract_failed_{document_type}: {type(e).__name__}: {e}"
        ) from e


def _extract_tables_from_bytes(
    raw_bytes: bytes,
    document_type: str,
) -> list[dict[str, Any]]:
    """Extract tables from raw file bytes. Core dispatch logic."""
    if document_type == "csv":
        return _tables_from_csv(raw_bytes)
    elif document_type == "xlsx":
        return _tables_from_xlsx(raw_bytes)
    elif document_type == "pdf":
        return _tables_from_pdf(raw_bytes)
    elif document_type == "docx":
        return _tables_from_docx(raw_bytes)
    else:
        return []


async def read_file_with_quality(
    storage_path: str,
    document_type: str,
    pages: str | None = None,
    storage_backend: str | None = None,
) -> dict[str, Any]:
    """Read content + tables + quality metadata. Used by document_extract tool."""
    global _last_extraction_method, _last_ocr_used
    _last_extraction_method = "raw_decode"
    _last_ocr_used = False

    try:
        from cyrenza.vault.parser_boundary import extract_quality_isolated

        result = await extract_quality_isolated(
            storage_path,
            document_type,
            backend=storage_backend,
            pages=pages,
        )
        _last_extraction_method = str(
            (result.get("quality") or {}).get("method") or "unknown"
        )
        _last_ocr_used = bool(
            (result.get("quality") or {}).get("ocr_used")
        )
        return result
    # rationale: quality reads return explicit failure metadata to tool callers
    except Exception as e:
        logger.error("isolated_file_read_failed", path=storage_path, error=str(e))
        err = f"[Error reading file: {type(e).__name__}]"
        return {
            "text": err, "tables": [],
            "quality": {"method": "raw_decode", "confidence": 0.50,
                        "ocr_used": False, "page_count": None,
                        "char_count": len(err), "has_tables": False},
        }



async def extract_tables_from_file(
    storage_path: str,
    document_type: str,
) -> list[dict[str, Any]]:
    """Extract tables from a document. Returns list of {headers, rows} dicts."""
    try:
        from cyrenza.vault.parser_boundary import extract_quality_isolated

        result = await extract_quality_isolated(storage_path, document_type)
        return list(result.get("tables") or ())
    # rationale: document parser fallback; partial content beats no content
    except Exception as e:
        logger.error("table_read_failed", path=storage_path, error=str(e))
        return []


# ---------------------------------------------------------------------------
# PDF extraction — layout-aware with OCR fallback
# ---------------------------------------------------------------------------

async def _extract_pdf(
    data: bytes, pages: str | None = None,
    *, strategy: str | None = None,
) -> str:
    """Extract text from PDF. Digital text first, OCR fallback for scanned pages.

    ``strategy="hi_fi"`` (Tier F2) bumps Tesseract DPI 300→600 and
    forces vision-LLM fallback on regardless of tenant default —
    used by the batch extractor's low-confidence retry path to
    attack the underlying OCR quality, not just escalate the LLM.
    """
    global _last_extraction_method, _last_ocr_used

    _require_parser_process()

    try:
        import pymupdf as fitz
    except ImportError:
        return _extract_pdf_pdfplumber_fallback(data, pages)

    doc = fitz.open(stream=data, filetype="pdf")
    page_range = _parse_page_range(pages, len(doc))

    # Pass 1: layout-aware digital text extraction.
    # Tier F2 — hi_fi skips the digital pass entirely: the caller has
    # already decided OCR is the bottleneck (low-confidence on the
    # first read), so re-running the same digital extraction would
    # return the same thin text.
    if strategy == "hi_fi":
        combined = ""
        avg_chars = 0.0
    else:
        text_parts = []
        for page_num in page_range:
            page_text = _extract_pdf_page_text(doc[page_num])
            text_parts.append(page_text)
            _last_page_text_lengths[page_num + 1] = len(page_text.strip())
        combined = "\n\n".join(text_parts)
        _last_extraction_method = "digital"
        avg_chars = len(combined.strip()) / max(len(page_range), 1)

    # OCR path fires on sparse-text PDFs OR under hi_fi strategy.
    if strategy == "hi_fi" or avg_chars < _SPARSE_TEXT_THRESHOLD:
        ocr_result = await _ocr_pdf_pages(doc, page_range, strategy=strategy)
        if ocr_result:
            combined = "\n\n".join(ocr_result)

    return combined


def _extract_pdf_page_text(page: Any) -> str:
    """Extract text from a single PDF page with layout awareness.

    Uses PyMuPDF's dict output which provides text blocks with bounding boxes
    in reading order — handles multi-column layouts better than bare get_text().
    """
    try:
        blocks = page.get_text("dict")["blocks"]
    # rationale: document parser fallback; partial content beats no content
    except Exception:
        return page.get_text()

    parts = []
    for block in blocks:
        if block.get("type") != 0:  # 0 = text block
            continue
        block_lines = []
        for line in block.get("lines", []):
            line_text = " ".join(
                span["text"] for span in line.get("spans", []) if span.get("text")
            )
            if line_text.strip():
                block_lines.append(line_text)
        if block_lines:
            parts.append("\n".join(block_lines))

    return "\n\n".join(parts)


def _extract_pdf_pdfplumber_fallback(data: bytes, pages: str | None = None) -> str:
    """Fallback PDF extraction using pdfplumber when PyMuPDF unavailable."""
    global _last_extraction_method
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            page_range = _parse_page_range(pages, len(pdf.pages))
            texts = [pdf.pages[i].extract_text() or "" for i in page_range]
            _last_extraction_method = "digital"
            return "\n\n".join(texts)
    except ImportError:
        logger.warning("no_pdf_library")
        return "[PDF content — install PyMuPDF or pdfplumber to extract]"


# ---------------------------------------------------------------------------
# OCR — Tesseract via PyMuPDF, with vision LLM fallback
# ---------------------------------------------------------------------------

def _ocr_available() -> bool:
    """Check OCR prerequisites without importing a native PDF library.

    PyMuPDF is loaded only inside the isolated parser path. Importing it merely
    to answer an availability question can load MuPDF into the API process and
    has caused native-library collisions during test collection.
    """
    import importlib.util
    import shutil

    from cyrenza.config import get_settings
    if not get_settings().ocr_enabled:
        return False
    return (
        importlib.util.find_spec("pymupdf") is not None
        and shutil.which("tesseract") is not None
    )


async def _ocr_pdf_pages(
    doc: Any, page_range: range,
    *, strategy: str | None = None,
) -> list[str] | None:
    """OCR scanned PDF pages via Tesseract. Returns None if unavailable.

    ``strategy="hi_fi"`` bumps DPI 300→600 (~4x pixel density) — slower
    but catches text missed at lower resolution (small print, faded
    scans, old faxes). The caller pays the extra CPU time because they
    already know the first pass was bad.
    """
    global _last_extraction_method, _last_ocr_page_regions
    global _last_ocr_used, _last_page_text_lengths

    if not _ocr_available():
        # Try vision LLM fallback
        return await _vision_ocr_pdf_pages(doc, page_range, strategy=strategy)

    capped = page_range if len(page_range) <= _MAX_OCR_PAGES else range(
        page_range.start, page_range.start + _MAX_OCR_PAGES)

    dpi = 600 if strategy == "hi_fi" else 300

    try:
        parts = []
        for page_num in capped:
            page = doc[page_num]
            tp = page.get_textpage_ocr(language="eng", dpi=dpi, full=True)
            text = page.get_text(textpage=tp)
            regions = [
                {
                    "bbox": [round(float(value), 2) for value in word[:4]],
                    "text": str(word[4]).strip()[:1000],
                    "confidence": None,
                    "kind": "ocr_word",
                }
                for word in page.get_text("words", textpage=tp)
                if str(word[4]).strip()
            ]
            if not _ocr_text_is_plausible(text):
                rotated = await _ocr_page_at_best_rotation(page, dpi=dpi)
                if rotated is not None:
                    text, regions = rotated
            _last_ocr_page_regions[page_num + 1] = regions
            _last_page_text_lengths[page_num + 1] = len(text.strip())
            parts.append(text)

        if any(p.strip() for p in parts):
            _last_extraction_method = (
                "ocr_tesseract_hi_fi" if strategy == "hi_fi"
                else "ocr_tesseract"
            )
            _last_ocr_used = True
            logger.info(
                "ocr_tesseract_success",
                pages=len(parts), dpi=dpi, strategy=strategy,
            )
            if len(page_range) > _MAX_OCR_PAGES:
                logger.warning(
                    "ocr_page_cap_truncation",
                    processed=len(capped), total=len(page_range),
                )
                parts.append(_ocr_truncation_banner(
                    len(capped), len(page_range), "OCR page cap"))
            return parts
        return None
    # rationale: document parser fallback; partial content beats no content
    except Exception as e:
        logger.warning("ocr_tesseract_failed", error=str(e))
        return await _vision_ocr_pdf_pages(
            doc, page_range, strategy=strategy,
        )


def _ocr_text_is_plausible(text: str) -> bool:
    compact = "".join(text.split())
    # PyMuPDF's OCR can return a few high-confidence fragments from a ruled
    # table while losing every data row. Treat low-information output as a
    # failed first pass so the page-segmentation fallback gets a chance.
    if len(compact) < 80:
        return False
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9$%,.\-/]{2,}", text)
    covered = sum(len(word) for word in words)
    return len(words) >= 8 and covered / len(compact) >= 0.45


async def _ocr_page_at_best_rotation(
    page: Any, *, dpi: int,
) -> tuple[str, list[dict[str, Any]]] | None:
    """Recover pixel-rotated pages by selecting the highest-confidence OCR."""
    from PIL import Image

    pixmap = page.get_pixmap(dpi=dpi, alpha=False)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    best_score = -1.0
    best_words: list[str] = []
    best_regions: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="cyrenza-ocr-rotation-") as raw_dir:
        root = Path(raw_dir)
        for rotation in (0, 90, 180, 270):
            candidate = image if rotation == 0 else image.rotate(
                rotation, expand=True, fillcolor="white",
            )
            image_path = root / f"page-{rotation}.png"
            await asyncio.to_thread(candidate.save, image_path, format="PNG")
            process = await asyncio.create_subprocess_exec(
                "tesseract",
                str(image_path),
                "stdout",
                "--dpi",
                str(dpi),
                "--psm",
                "3",
                "-l",
                "eng",
                "tsv",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await process.communicate()
            if process.returncode != 0:
                continue
            score = 0.0
            words: list[str] = []
            regions: list[dict[str, Any]] = []
            for line in stdout.decode("utf-8", errors="replace").splitlines()[1:]:
                columns = line.split("\t", 11)
                if len(columns) != 12:
                    continue
                word = columns[11].strip()
                try:
                    confidence = float(columns[10])
                except ValueError:
                    continue
                if word and confidence >= 0:
                    words.append(word)
                    score += confidence * max(1, len(word))
                    left = float(columns[6])
                    top = float(columns[7])
                    width = float(columns[8])
                    height = float(columns[9])
                    bbox = _inverse_rotated_bbox(
                        left,
                        top,
                        left + width,
                        top + height,
                        rotation=rotation,
                        original_width=image.width,
                        original_height=image.height,
                    )
                    scale_x = float(page.rect.width) / image.width
                    scale_y = float(page.rect.height) / image.height
                    regions.append({
                        "bbox": [
                            round(bbox[0] * scale_x, 2),
                            round(bbox[1] * scale_y, 2),
                            round(bbox[2] * scale_x, 2),
                            round(bbox[3] * scale_y, 2),
                        ],
                        "text": word[:1000],
                        "confidence": round(confidence / 100.0, 4),
                        "kind": "ocr_word",
                    })
            if score > best_score:
                best_score = score
                best_words = words
                best_regions = regions
    if not best_words:
        return None
    return " ".join(best_words), best_regions


def _inverse_rotated_bbox(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    *,
    rotation: int,
    original_width: int,
    original_height: int,
) -> tuple[float, float, float, float]:
    def inverse(x: float, y: float) -> tuple[float, float]:
        if rotation == 90:
            return original_width - y, x
        if rotation == 180:
            return original_width - x, original_height - y
        if rotation == 270:
            return y, original_height - x
        return x, y

    points = (
        inverse(x0, y0),
        inverse(x1, y0),
        inverse(x0, y1),
        inverse(x1, y1),
    )
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return min(xs), min(ys), max(xs), max(ys)


async def _vision_ocr_pdf_pages(
    doc: Any, page_range: range,
    *, strategy: str | None = None,
) -> list[str] | None:
    """Fallback: render PDF pages to images and OCR via vision LLM.

    Phase 4: token-capped. We tally a rough token count (≈ len(text) // 4)
    as we go and stop processing remaining pages once `ocr_vision_max_tokens`
    is reached. Partial content is still returned and flagged via
    `_last_extraction_method = 'ocr_vision_partial'` so downstream code
    knows the read was capped.

    ``strategy="hi_fi"`` (Tier F2) forces this path on regardless of
    ``settings.ocr_vision_llm_fallback`` — the caller has decided the
    retry is worth the cost.
    """
    global _last_extraction_method, _last_ocr_used
    from cyrenza.config import get_settings

    settings = get_settings()
    # Tier F2 — hi_fi strategy forces vision fallback on even when the
    # tenant default keeps it off. Low-confidence retry has already
    # opted into the extra LLM spend.
    if strategy != "hi_fi" and not settings.ocr_vision_llm_fallback:
        return None

    capped = page_range if len(page_range) <= _MAX_OCR_PAGES else range(
        page_range.start, page_range.start + _MAX_OCR_PAGES)
    max_tokens = max(int(settings.ocr_vision_max_tokens or 0), 0)

    try:
        parts: list[str] = []
        total_tokens = 0
        pages_skipped = 0
        hit_cap = False
        for page_num in capped:
            if max_tokens and total_tokens >= max_tokens:
                # Budget blown — skip the remaining pages.
                hit_cap = True
                pages_skipped = len(list(capped)) - len(parts)
                break
            page = doc[page_num]
            pix = page.get_pixmap(dpi=200)
            image_bytes = pix.tobytes("png")
            text = await _vision_llm_extract(image_bytes)
            parts.append(text)
            total_tokens += len(text) // 4  # rough char→token proxy

        content_pages = len(parts)
        if any(p.strip() for p in parts):
            _last_extraction_method = (
                "ocr_vision_partial" if hit_cap else "ocr_vision"
            )
            _last_ocr_used = True
            if hit_cap:
                logger.warning(
                    "ocr_vision_capped",
                    pages_processed=content_pages,
                    pages_skipped=pages_skipped,
                    approx_tokens=total_tokens,
                    max_tokens=max_tokens,
                )
                parts.append(_ocr_truncation_banner(
                    content_pages, len(capped), "vision token budget"))
            else:
                logger.info("ocr_vision_success", pages=content_pages)
            if len(page_range) > _MAX_OCR_PAGES:
                logger.warning(
                    "ocr_page_cap_truncation",
                    processed=min(content_pages, _MAX_OCR_PAGES),
                    total=len(page_range),
                )
                parts.append(_ocr_truncation_banner(
                    min(content_pages, _MAX_OCR_PAGES), len(page_range),
                    "OCR page cap"))
            return parts
        return None
    # rationale: document parser fallback; partial content beats no content
    except Exception as e:
        logger.warning("ocr_vision_failed", error=str(e))
        return None


async def _extract_image_text(data: bytes) -> str:
    """Extract text from an image file via OCR."""
    global _last_extraction_method, _last_ocr_page_regions
    global _last_ocr_used, _last_page_text_lengths

    _require_parser_process()

    try:
        import pymupdf as fitz
        # PyMuPDF detects the encoded image type from the stream, so PNG,
        # JPEG, GIF and WebP uploads share the same evidence coordinate space.
        doc = fitz.open(stream=data)
        page = doc[0]

        if _ocr_available():
            try:
                tp = page.get_textpage_ocr(language="eng", dpi=300, full=True)
                text = page.get_text(textpage=tp)
                regions = [
                    {
                        "bbox": [round(float(value), 2) for value in word[:4]],
                        "text": str(word[4]).strip()[:1000],
                        "confidence": None,
                        "kind": "ocr_word",
                    }
                    for word in page.get_text("words", textpage=tp)
                    if str(word[4]).strip()
                ]
                if not _ocr_text_is_plausible(text):
                    rotated = await _ocr_page_at_best_rotation(page, dpi=300)
                    if rotated is not None:
                        text, regions = rotated
                if text.strip():
                    _last_extraction_method = "ocr_tesseract"
                    _last_ocr_used = True
                    _last_ocr_page_regions[1] = regions
                    _last_page_text_lengths[1] = len(text.strip())
                    return text
            # rationale: document parser fallback; partial content beats no content
            except Exception as e:
                logger.warning("image_ocr_tesseract_failed", error=str(e))

        # Vision LLM fallback for images
        from cyrenza.config import get_settings
        if get_settings().ocr_vision_llm_fallback:
            text = await _vision_llm_extract(data)
            if text.strip():
                _last_extraction_method = "ocr_vision"
                _last_ocr_used = True
                _last_ocr_page_regions[1] = [{
                    "bbox": [
                        0.0,
                        0.0,
                        round(float(page.rect.width), 2),
                        round(float(page.rect.height), 2),
                    ],
                    "text": text.strip()[:1000],
                    "confidence": None,
                    "kind": "ocr_page",
                }]
                _last_page_text_lengths[1] = len(text.strip())
                return text

        return "[Image file — OCR unavailable. Install Tesseract for text extraction.]"

    except ImportError:
        # No PyMuPDF — try vision LLM directly
        from cyrenza.config import get_settings
        if get_settings().ocr_vision_llm_fallback:
            text = await _vision_llm_extract(data)
            if text.strip():
                _last_extraction_method = "ocr_vision"
                _last_ocr_used = True
                return text
        return "[Image file — install PyMuPDF and Tesseract for OCR extraction.]"


async def _vision_llm_extract(image_bytes: bytes) -> str:
    """Extract text from an image using a vision LLM (Claude Haiku 4.5)."""
    try:
        from cyrenza.llm.providers import BlockDelta, get_provider
        from cyrenza.llm.registry import live_equivalent_model, resolve_model

        model = resolve_model("standard")  # Haiku 4.5 — cheap, vision-capable
        # Redirect the billing-dead model id to the live equivalent so the
        # direct provider.stream() call never hits a dead provider (the
        # all-Bedrock config maps the OpenAI standard-tier model to Claude on
        # Bedrock). stream_with_fallback does this for the main loop.
        model = live_equivalent_model(model)
        provider = get_provider(model.provider)

        b64 = base64.b64encode(image_bytes).decode()
        messages = [{
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/png", "data": b64},
                },
                {
                    "type": "text",
                    "text": (
                        "Extract ALL text from this image exactly as it appears. "
                        "Preserve layout, tables, columns, and structure. "
                        "Return only the extracted text, no commentary."
                    ),
                },
            ],
        }]

        text = ""
        async for event in provider.stream(
            model=model, system_prompt="You are a precise OCR system.",
            messages=messages, tools=None, temperature=0.0, max_tokens=4096,
        ):
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                text += event.text

        return text
    # rationale: document parser fallback; partial content beats no content
    except Exception as e:
        logger.warning("vision_llm_extract_failed", error=str(e))
        return ""


# ---------------------------------------------------------------------------
# Non-PDF extractors (unchanged logic)
# ---------------------------------------------------------------------------

def _extract_docx(data: bytes) -> str:
    """Extract text from DOCX, including table content."""
    try:
        from docx import Document

        doc = Document(io.BytesIO(data))
        parts = []
        for p in doc.paragraphs:
            if p.text.strip():
                parts.append(p.text)
        for table in doc.tables:
            table_rows = []
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                table_rows.append(" | ".join(cells))
            if table_rows:
                parts.append("\n".join(table_rows))
        return "\n\n".join(parts)
    except ImportError:
        return "[DOCX content — install python-docx to extract]"


def _extract_xlsx(data: bytes) -> str:
    """Extract text from XLSX, sheet by sheet."""
    try:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        parts = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            parts.append(f"=== Sheet: {sheet_name} ===")
            for row in ws.iter_rows(values_only=True):
                cells = [str(c) if c is not None else "" for c in row]
                if any(cells):
                    parts.append("\t".join(cells))
        return "\n".join(parts)
    except ImportError:
        return "[XLSX content — install openpyxl to extract]"


# ---------------------------------------------------------------------------
# Table extraction
# ---------------------------------------------------------------------------

def _tables_from_csv(data: bytes) -> list[dict[str, Any]]:
    """Parse CSV into table structure."""
    text = data.decode("utf-8", errors="replace")
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return []
    return [{"headers": rows[0], "rows": rows[1:], "row_count": len(rows) - 1}]


def _tables_from_xlsx(data: bytes) -> list[dict[str, Any]]:
    """Extract tables from XLSX."""
    try:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        tables = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = []
            headers = None
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                cells = [str(c) if c is not None else "" for c in row]
                if i == 0:
                    headers = cells
                else:
                    rows.append(cells)
            if headers and rows:
                tables.append({"sheet": sheet_name, "headers": headers,
                               "rows": rows[:500], "row_count": len(rows)})
        return tables
    except ImportError:
        return []


def _tables_from_pdf(data: bytes) -> list[dict[str, Any]]:
    """Extract tables from PDF using PyMuPDF find_tables (handles borderless)."""
    _require_parser_process()
    try:
        import pymupdf as fitz
        doc = fitz.open(stream=data, filetype="pdf")
        tables = []
        for i in range(min(len(doc), 20)):
            page = doc[i]
            try:
                tab_finder = page.find_tables()
                for tab in tab_finder.tables:
                    rows = tab.extract()
                    if rows and len(rows) > 1:
                        clean = [[cell or "" for cell in row] for row in rows]
                        tables.append({"page": i + 1, "headers": clean[0],
                                       "rows": clean[1:], "row_count": len(clean) - 1})
            # rationale: document parser fallback; partial content beats no content
            except Exception:
                pass  # Skip page on error, continue with others

        if tables:
            return tables
        # Fallback to pdfplumber if find_tables found nothing
        return _tables_from_pdf_pdfplumber(data)
    except ImportError:
        return _tables_from_pdf_pdfplumber(data)


def _tables_from_pdf_pdfplumber(data: bytes) -> list[dict[str, Any]]:
    """Fallback: extract tables from PDF using pdfplumber."""
    try:
        import pdfplumber
        tables = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for i, page in enumerate(pdf.pages[:20]):
                for table in (page.extract_tables() or []):
                    if table and len(table) > 1:
                        tables.append({"page": i + 1, "headers": table[0],
                                       "rows": table[1:], "row_count": len(table) - 1})
        return tables
    except ImportError:
        return []


def _tables_from_docx(data: bytes) -> list[dict[str, Any]]:
    """Extract tables from DOCX."""
    try:
        from docx import Document
        doc = Document(io.BytesIO(data))
        tables = []
        for table in doc.tables:
            rows = []
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                rows.append(cells)
            if rows:
                tables.append({"headers": rows[0] if rows else [],
                               "rows": rows[1:] if len(rows) > 1 else [],
                               "row_count": max(0, len(rows) - 1)})
        return tables
    except ImportError:
        return []


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def _parse_page_range(pages: str | None, total: int) -> range:
    """Parse a page range string like '1-5' into a range."""
    if not pages:
        return range(total)
    try:
        if "-" in pages:
            start, end = pages.split("-", 1)
            return range(max(0, int(start) - 1), min(total, int(end)))
        else:
            page_num = int(pages) - 1
            if 0 <= page_num < total:
                return range(page_num, page_num + 1)
    except ValueError:
        pass
    return range(total)
