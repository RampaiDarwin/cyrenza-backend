"""
Read file content — extract text from various document types.

Supports digital PDFs, scanned PDFs (OCR via Tesseract), images (OCR),
DOCX, PPTX, EML, XLSX, CSV, and plain text formats. Layout-aware PDF
extraction uses PyMuPDF's block-based reading order.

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
import shutil
import subprocess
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
_last_page_results: dict[int, dict[str, Any]] = {}
_last_table_coverage: dict[str, Any] = {}
_last_legacy_conversion: dict[str, Any] = {}

# Minimum average chars per page to consider a PDF "digital" (not scanned)
_SPARSE_TEXT_THRESHOLD = 50
# Max pages to OCR (prevents runaway on huge scanned docs)
_MAX_OCR_PAGES = 30


def _ocr_page_cap() -> int:
    from cyrenza.config import get_settings

    configured = getattr(
        get_settings(),
        "ocr_max_pages_per_document",
        _MAX_OCR_PAGES,
    )
    if not isinstance(configured, int) or isinstance(configured, bool):
        configured = _MAX_OCR_PAGES
    return max(1, configured)


def _require_parser_process() -> None:
    """Fail closed before loading native document libraries in the API process."""
    if os.environ.get("CYRENZA_PARSER_MODE") not in {"text", "quality"}:
        raise VaultReadError("native document extraction must run through parser_boundary")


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
    `indexing_error`. Other evidence readers surface
    this as a tool error rather than indexing nonsense like
    "[Error reading file]" as legitimate content.
    """


class VaultEvidenceQualityError(VaultReadError):
    """A direct read cannot promote unsafe page text to evidence."""

    def __init__(self, page_numbers: list[int]):
        self.page_numbers = page_numbers
        super().__init__("unreadable or low-confidence page(s): " + ", ".join(map(str, page_numbers)))


# Tier F2 — supported reader strategies.
#
# * ``None`` (default) — existing behaviour: Tesseract at DPI=300,
#   vision-LLM fallback gated on ``settings.ocr_vision_llm_fallback``.
# * ``"hi_fi"`` — higher-fidelity OCR for low-confidence retries.
#   Bumps Tesseract DPI to 600 and **locally** forces vision-LLM
#   fallback ON regardless of the tenant default. Called by the
#   Vault ingestion retry path when a first pass leaves OCR-required
#   pages, so incomplete evidence gets one bounded recovery attempt.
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
            f"unknown_strategy: {strategy!r} (supported: {sorted(_SUPPORTED_STRATEGIES)} or None)",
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
        from cyrenza.vault.ocr_quality import page_is_authoritative

        unsafe_pages = [int(page["page_number"]) for page in result.pages if not page_is_authoritative(page)]
        if unsafe_pages:
            raise VaultEvidenceQualityError(unsafe_pages)
        _last_extraction_method = result.extraction_method
        _last_ocr_used = result.ocr_used
        return result.text
    except VaultEvidenceQualityError:
        raise
    except FileNotFoundError as exc:
        raise VaultReadError(f"file_not_found: {storage_path}") from exc
    except ParserBoundaryError as exc:
        raise VaultReadError(f"parse_failed: {exc}") from exc
    # rationale: storage providers expose unrelated SDK exception families;
    # this public reader normalizes all of them into the VaultReadError contract
    except Exception as exc:
        raise VaultReadError(f"storage_read_failed: {type(exc).__name__}: {exc}") from exc


async def _extract_content_from_bytes(
    raw_bytes: bytes,
    document_type: str,
    pages: str | None = None,
    *,
    strategy: str | None = None,
) -> str:
    """Extract text content from raw file bytes. Core dispatch logic."""
    global _last_extraction_method, _last_ocr_page_regions
    global _last_ocr_used, _last_page_text_lengths, _last_page_results
    global _last_legacy_conversion
    _last_ocr_page_regions = {}
    _last_page_text_lengths = {}
    _last_page_results = {}
    _last_legacy_conversion = {}
    try:
        if document_type == "pdf":
            return await _extract_pdf(raw_bytes, pages, strategy=strategy)
        elif document_type == "docx":
            _last_extraction_method = "digital"
            return _extract_docx(raw_bytes)
        elif document_type == "doc":
            converted = _convert_legacy_office(raw_bytes, "doc", "docx")
            if converted is None:
                _last_extraction_method = "unsupported_legacy_binary"
                return (
                    "[Legacy DOC requires the isolated LibreOffice converter "
                    "before Cyrenza can admit its content as evidence.]"
                )
            _last_extraction_method = "legacy_doc_to_docx"
            return _extract_docx(converted)
        elif document_type == "pptx":
            _last_extraction_method = "digital"
            return _extract_pptx(raw_bytes)
        elif document_type == "eml":
            _last_extraction_method = "digital"
            return _extract_eml(raw_bytes)
        elif document_type == "xlsx":
            _last_extraction_method = "digital"
            return _extract_xlsx(raw_bytes)
        elif document_type == "xls":
            converted = _convert_legacy_office(raw_bytes, "xls", "xlsx")
            if converted is None:
                _last_extraction_method = "unsupported_legacy_binary"
                return (
                    "[Legacy XLS requires the isolated LibreOffice converter "
                    "before Cyrenza can admit its cells as evidence.]"
                )
            _last_extraction_method = "legacy_xls_to_xlsx"
            return _extract_xlsx(converted)
        elif document_type == "csv":
            _last_extraction_method = "digital"
            return raw_bytes.decode("utf-8", errors="replace")
        elif document_type in ("txt", "markdown"):
            _last_extraction_method = "digital"
            return raw_bytes.decode("utf-8", errors="replace")
        elif document_type == "html":
            from cyrenza.vault.native_structure import _html_visible_text

            _last_extraction_method = "digital"
            return _html_visible_text(raw_bytes.decode("utf-8", errors="replace"))
        elif document_type == "json":
            _last_extraction_method = "digital"
            try:
                data = json.loads(raw_bytes)
                return json.dumps(data, indent=2, ensure_ascii=False)
            except json.JSONDecodeError:
                return raw_bytes.decode("utf-8", errors="replace")
        elif document_type == "image":
            return await _extract_image_text(raw_bytes, strategy=strategy)
        else:
            return raw_bytes.decode("utf-8", errors="replace")
    # rationale: document parser fallback; partial content beats no content
    except Exception as e:
        # Phase 4: raise instead of returning a placeholder. See VaultReadError.
        logger.error("content_extraction_failed", doc_type=document_type, error=str(e))
        raise VaultReadError(f"extract_failed_{document_type}: {type(e).__name__}: {e}") from e


def _extract_tables_from_bytes(
    raw_bytes: bytes,
    document_type: str,
) -> list[dict[str, Any]]:
    """Extract tables from raw file bytes. Core dispatch logic."""
    global _last_table_coverage
    _last_table_coverage = {}
    if document_type == "csv":
        return _tables_from_csv(raw_bytes)
    elif document_type == "xlsx":
        return _tables_from_xlsx(raw_bytes)
    elif document_type == "xls":
        converted = _legacy_converted_bytes("xls", "xlsx") or _convert_legacy_office(raw_bytes, "xls", "xlsx")
        return _tables_from_xlsx(converted) if converted is not None else []
    elif document_type == "pdf":
        return _tables_from_pdf(raw_bytes)
    elif document_type == "docx":
        return _tables_from_docx(raw_bytes)
    elif document_type == "doc":
        converted = _legacy_converted_bytes("doc", "docx") or _convert_legacy_office(raw_bytes, "doc", "docx")
        return _tables_from_docx(converted) if converted is not None else []
    elif document_type == "pptx":
        return _tables_from_pptx(raw_bytes)
    else:
        return []


def _legacy_converted_bytes(source_type: str, target_type: str) -> bytes | None:
    if (
        _last_legacy_conversion.get("source_type") == source_type
        and _last_legacy_conversion.get("target_type") == target_type
    ):
        value = _last_legacy_conversion.get("bytes")
        return value if isinstance(value, bytes) else None
    return None


def _convert_legacy_office(
    raw_bytes: bytes,
    source_type: str,
    target_type: str,
) -> bytes | None:
    """Convert OLE Office content inside the isolated parser worker only."""
    global _last_legacy_conversion

    _require_parser_process()
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        _last_legacy_conversion = {
            "status": "unavailable",
            "source_type": source_type,
            "target_type": target_type,
            "error": "LibreOffice converter is unavailable",
        }
        return None
    with tempfile.TemporaryDirectory(prefix="cyrenza-legacy-office-") as raw_dir:
        work_dir = Path(raw_dir)
        source = work_dir / f"source.{source_type}"
        source.write_bytes(raw_bytes)
        profile = work_dir / "profile"
        command = [
            soffice,
            "--headless",
            "--nologo",
            "--nodefault",
            "--nolockcheck",
            "--nofirststartwizard",
            f"-env:UserInstallation=file://{profile}",
            "--convert-to",
            target_type,
            "--outdir",
            str(work_dir),
            str(source),
        ]
        try:
            completed = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=90,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            _last_legacy_conversion = {
                "status": "failed",
                "source_type": source_type,
                "target_type": target_type,
                "error": f"{type(exc).__name__}: {exc}"[:500],
            }
            return None
        converted = work_dir / f"source.{target_type}"
        if completed.returncode != 0 or not converted.is_file():
            detail = completed.stderr.decode("utf-8", errors="replace")[-500:]
            _last_legacy_conversion = {
                "status": "failed",
                "source_type": source_type,
                "target_type": target_type,
                "return_code": completed.returncode,
                "error": detail or "LibreOffice did not produce converted output",
            }
            return None
        payload = converted.read_bytes()
        _last_legacy_conversion = {
            "status": "converted",
            "source_type": source_type,
            "target_type": target_type,
            "size_bytes": len(payload),
            "bytes": payload,
        }
        return payload


async def read_file_with_quality(
    storage_path: str,
    document_type: str,
    pages: str | None = None,
    storage_backend: str | None = None,
    strategy: str | None = None,
) -> dict[str, Any]:
    """Read content, tables and extraction-quality metadata."""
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
            strategy=strategy,
        )
        _last_extraction_method = str((result.get("quality") or {}).get("method") or "unknown")
        _last_ocr_used = bool((result.get("quality") or {}).get("ocr_used"))
        if document_type == "pdf":
            result = await _recover_capped_pdf_pages(
                result,
                storage_path=storage_path,
                storage_backend=storage_backend,
                strategy=strategy,
                isolated_reader=extract_quality_isolated,
            )
        return result
    # rationale: quality reads return explicit failure metadata to tool callers
    except Exception as e:
        logger.error("isolated_file_read_failed", path=storage_path, error=str(e))
        err = f"[Error reading file: {type(e).__name__}]"
        return {
            "text": err,
            "tables": [],
            "quality": {
                "method": "raw_decode",
                "confidence": 0.50,
                "ocr_used": False,
                "page_count": None,
                "char_count": len(err),
                "has_tables": False,
            },
        }


async def _recover_capped_pdf_pages(
    extraction: dict[str, Any],
    *,
    storage_path: str,
    storage_backend: str | None,
    strategy: str | None,
    isolated_reader,
) -> dict[str, Any]:
    """Recover every page deferred by an individual OCR worker budget.

    Each child remains bounded, but the parent drains all deferred pages in
    independent batches. Failures remain explicit on the affected pages.
    """
    pages = [dict(page) for page in extraction.get("pages") or ()]
    deferred = [
        int(page.get("page_number") or 0)
        for page in pages
        if page.get("truncated")
        and str(page.get("method") or "")
        in {
            "ocr_page_cap",
            "ocr_vision_token_cap",
        }
        and int(page.get("page_number") or 0) > 0
    ]
    if not deferred:
        return extraction
    batch_size = _ocr_page_cap()
    recovered: dict[int, dict[str, Any]] = {}
    failures: list[dict[str, Any]] = []
    for offset in range(0, len(deferred), batch_size):
        batch = deferred[offset : offset + batch_size]
        page_spec = ",".join(str(page) for page in batch)
        try:
            payload = await isolated_reader(
                storage_path,
                "pdf",
                backend=storage_backend,
                pages=page_spec,
                strategy=strategy,
            )
            for page in payload.get("pages") or ():
                page_number = int(page.get("page_number") or 0)
                if page_number:
                    recovered[page_number] = dict(page)
        # rationale: isolated retries can fail through parser, storage, or process errors; preserve the affected pages as explicit failures
        except Exception as exc:
            failures.append(
                {
                    "pages": batch,
                    "error": f"{type(exc).__name__}: {exc}"[:500],
                }
            )
    merged_pages = []
    for page in pages:
        page_number = int(page.get("page_number") or 0)
        replacement = recovered.get(page_number)
        if replacement is not None and _page_payload_score(
            replacement,
        ) > _page_payload_score(page):
            merged_pages.append(replacement)
        else:
            merged_pages.append(page)
    merged = dict(extraction)
    merged["pages"] = merged_pages
    page_text = [str(page.get("text") or "") for page in merged_pages]
    if any(text.strip() for text in page_text):
        merged["text"] = "\n\n".join(page_text)
    from cyrenza.vault.ocr_quality import document_quality

    quality = dict(merged.get("quality") or {})
    quality.update(document_quality(merged_pages))
    quality.update(
        {
            "method": "chunked_page_recovery",
            "ocr_used": True,
            "page_count": len(merged_pages),
            "char_count": len(str(merged.get("text") or "")),
            "has_tables": bool(merged.get("tables")),
            "chunk_recovery_attempted": True,
            "chunk_recovery_page_count": len(deferred),
            "chunk_recovery_recovered_count": sum(
                not page.get("truncated") for page in merged_pages if int(page.get("page_number") or 0) in set(deferred)
            ),
            "chunk_recovery_failures": failures,
        }
    )
    merged["quality"] = quality
    return merged


def _page_payload_score(page: dict[str, Any]) -> tuple[int, float, int]:
    state_rank = {
        "native_text": 5,
        "ocr_complete": 4,
        "native_low_confidence": 3,
        "ocr_low_confidence": 2,
        "ocr_required": 1,
        "unreadable": 0,
    }
    return (
        state_rank.get(str(page.get("state") or ""), 0) - int(bool(page.get("truncated"))) * 5,
        float(page.get("confidence") or 0),
        len(str(page.get("text") or "").strip()),
    )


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
    data: bytes,
    pages: str | None = None,
    *,
    strategy: str | None = None,
) -> str:
    """Extract text from PDF. Digital text first, OCR fallback for scanned pages.

    ``strategy="hi_fi"`` (Tier F2) bumps Tesseract DPI 300→600 and
    forces vision-LLM fallback on regardless of tenant default —
    used by Vault ingestion when the first pass leaves OCR-required
    pages, attacking the underlying evidence quality directly.
    """
    global _last_extraction_method, _last_ocr_used, _last_page_results
    global _last_ocr_page_regions, _last_page_text_lengths

    from cyrenza.vault.ocr_quality import page_state, text_quality_score

    _last_page_results = {}
    _last_ocr_page_regions = {}
    _last_page_text_lengths = {}

    _require_parser_process()

    try:
        import pymupdf as fitz
    except ImportError:
        return _extract_pdf_pdfplumber_fallback(data, pages)

    doc = fitz.open(stream=data, filetype="pdf")
    page_range = _parse_page_range(pages, len(doc))

    # Evaluate each page independently. A document-level average used to let a
    # clean cover page conceal scanned or empty pages later in the file.
    native_by_page: dict[int, str] = {}
    ocr_page_numbers: list[int] = []
    if strategy == "hi_fi":
        # Preserve the established retry contract: hi-fi does not trust the
        # same native pass that already failed a page quality gate.
        ocr_page_numbers = list(page_range)
    else:
        for page_num in page_range:
            page_text = _extract_pdf_page_text(doc[page_num])
            native_by_page[page_num] = page_text
            _last_page_text_lengths[page_num + 1] = len(page_text.strip())
            quality = text_quality_score(page_text)
            confidence = round(0.84 + quality * 0.15, 4)
            state = page_state(
                method="digital",
                text=page_text,
                confidence=confidence,
            )
            if len(page_text.strip()) < _SPARSE_TEXT_THRESHOLD or state != "native_text":
                ocr_page_numbers.append(page_num)
            else:
                _last_page_results[page_num + 1] = {
                    "state": state,
                    "method": "digital",
                    "confidence": confidence,
                    "text": page_text,
                    "rotation_applied": 0,
                    "warnings": [],
                }

    ocr_parts: list[str] = []
    if ocr_page_numbers:
        ocr_parts = (
            await _ocr_pdf_pages(
                doc,
                ocr_page_numbers,
                strategy=strategy,
            )
            or []
        )
        # Tests and alternate OCR implementations may return text without
        # publishing page metadata. Convert that output into the same contract.
        for page_num, text in zip(ocr_page_numbers, ocr_parts, strict=False):
            if page_num + 1 in _last_page_results:
                continue
            quality = text_quality_score(text)
            confidence = round(0.52 + quality * 0.42, 4)
            _last_page_results[page_num + 1] = {
                "state": page_state(
                    method="ocr_tesseract",
                    text=text,
                    confidence=confidence,
                ),
                "method": "ocr_tesseract",
                "confidence": confidence,
                "text": text,
                "rotation_applied": 0,
                "warnings": [],
            }

    parts: list[str] = []
    methods: set[str] = set()
    for page_num in page_range:
        result = _last_page_results.get(page_num + 1)
        if result is None:
            native = native_by_page.get(page_num, "")
            result = {
                "state": "ocr_required",
                "method": "ocr_unresolved",
                "confidence": 0.0,
                "text": native,
                "rotation_applied": 0,
                "warnings": ["No OCR engine produced safe page text."],
            }
            _last_page_results[page_num + 1] = result
        parts.append(str(result.get("text") or ""))
        methods.add(str(result.get("method") or "unknown"))

    page_cap = _ocr_page_cap()
    if len(ocr_page_numbers) > page_cap:
        parts.append(
            _ocr_truncation_banner(
                min(len(ocr_page_numbers), page_cap),
                len(ocr_page_numbers),
                "OCR page cap",
            )
        )
    if methods == {"digital"}:
        _last_extraction_method = "digital"
    elif len(methods) == 1:
        _last_extraction_method = next(iter(methods))
    else:
        _last_extraction_method = "mixed_page_recovery"
    _last_ocr_used = any(method.startswith("ocr") for method in methods)
    return "\n\n".join(parts)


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
            line_text = " ".join(span["text"] for span in line.get("spans", []) if span.get("text"))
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
    return importlib.util.find_spec("pymupdf") is not None and shutil.which("tesseract") is not None


async def _ocr_pdf_pages(
    doc: Any,
    page_range: range | list[int],
    *,
    strategy: str | None = None,
) -> list[str] | None:
    """OCR scanned PDF pages via Tesseract. Returns None if unavailable.

    ``strategy="hi_fi"`` bumps DPI 300→600 (~4x pixel density) — slower
    but catches text missed at lower resolution (small print, faded
    scans, old faxes). The caller pays the extra CPU time because they
    already know the first pass was bad.
    """
    global _last_extraction_method, _last_ocr_page_regions
    global _last_ocr_used, _last_page_text_lengths, _last_page_results

    from cyrenza.config import get_settings
    from cyrenza.vault.ocr_quality import (
        SAFE_OCR_CONFIDENCE,
        ocr_candidate_confidence,
        page_state,
    )

    requested = list(page_range)
    page_cap = _ocr_page_cap()
    capped = requested[:page_cap]
    local_available = _ocr_available()
    vision_allowed = strategy == "hi_fi" or get_settings().ocr_vision_llm_fallback

    dpi = 600 if strategy == "hi_fi" else 300

    try:
        parts: list[str] = []
        for page_num in capped:
            page = doc[page_num]
            text = ""
            regions: list[dict[str, Any]] = []
            confidence = 0.0
            method = "ocr_unresolved"
            rotation_applied = 0.0
            warnings: list[str] = []
            if local_available:
                try:
                    (
                        text,
                        regions,
                        confidence,
                        method,
                        rotation_applied,
                    ) = await _local_ocr_page(
                        page,
                        dpi=dpi,
                        strategy=strategy,
                    )
                    if any(region.get("ensemble_disagreements") for region in regions):
                        warnings.append("OCR ensemble disagreed on material numeric text.")
                # rationale: native OCR engines expose unrelated parser and
                # subprocess failures; page-local isolation preserves siblings.
                except Exception as exc:
                    warnings.append(f"Local OCR failed for this page: {type(exc).__name__}.")
                    logger.warning(
                        "ocr_tesseract_page_failed",
                        page=page_num + 1,
                        error=str(exc)[:200],
                    )
            if confidence < SAFE_OCR_CONFIDENCE and vision_allowed:
                try:
                    pixmap = page.get_pixmap(dpi=300, alpha=False)
                    vision_text = await _vision_llm_extract(pixmap.tobytes("png"))
                # rationale: vision providers expose unrelated transport and
                # model errors; page-local isolation preserves sibling evidence.
                except Exception as exc:
                    warnings.append(f"Vision OCR failed for this page: {type(exc).__name__}.")
                    logger.warning(
                        "ocr_vision_page_failed",
                        page=page_num + 1,
                        error=str(exc)[:200],
                    )
                    vision_text = ""
                if vision_text.strip():
                    vision_regions = [
                        {
                            "bbox": [
                                0.0,
                                0.0,
                                round(float(page.rect.width), 2),
                                round(float(page.rect.height), 2),
                            ],
                            "text": vision_text.strip(),
                            "confidence": 0.72,
                            "kind": "ocr_vision_page",
                            "source_resolution": "page_only",
                        }
                    ]
                    vision_confidence = ocr_candidate_confidence(
                        vision_text,
                        vision_regions,
                        engine_confidence=0.72,
                    )
                    if vision_confidence > confidence:
                        text, regions = vision_text, vision_regions
                        confidence = vision_confidence
                        method = "ocr_vision"
                        rotation_applied = 0
            state = page_state(
                method=method,
                text=text,
                confidence=confidence,
            )
            if state != "ocr_complete":
                warnings.append("OCR output did not meet the authoritative page threshold.")
            _last_ocr_page_regions[page_num + 1] = regions
            _last_page_text_lengths[page_num + 1] = len(text.strip())
            _last_page_results[page_num + 1] = {
                "state": state,
                "method": method,
                "confidence": confidence,
                "text": text,
                "rotation_applied": rotation_applied,
                "warnings": warnings,
                "truncated": False,
            }
            parts.append(text)

        if any(p.strip() for p in parts):
            methods = {str(_last_page_results[page_num + 1]["method"]) for page_num in capped}
            _last_extraction_method = next(iter(methods)) if len(methods) == 1 else "ocr_ensemble_mixed"
            _last_ocr_used = True
            logger.info(
                "ocr_tesseract_success",
                pages=len(parts),
                dpi=dpi,
                strategy=strategy,
            )
            if len(requested) > page_cap:
                logger.warning(
                    "ocr_page_cap_truncation",
                    processed=len(capped),
                    total=len(requested),
                )
                for page_num in requested[page_cap:]:
                    _last_page_results[page_num + 1] = {
                        "state": "ocr_required",
                        "method": "ocr_page_cap",
                        "confidence": 0.0,
                        "text": "",
                        "rotation_applied": 0,
                        "warnings": ["Page was not processed because of the OCR cap."],
                        "truncated": True,
                    }
            return parts
        return None
    # rationale: document parser fallback; partial content beats no content
    except Exception as e:
        logger.warning("ocr_tesseract_failed", error=str(e))
        return await _vision_ocr_pdf_pages(
            doc,
            page_range,
            strategy=strategy,
        )


async def _local_ocr_page(
    page: Any,
    *,
    dpi: int,
    strategy: str | None,
) -> tuple[str, list[dict[str, Any]], float, str, float]:
    """Recover one page with calibrated word confidence and orientation search."""
    from cyrenza.vault.ocr_quality import (
        SAFE_OCR_CONFIDENCE,
        ocr_candidate_confidence,
    )

    text_page = page.get_textpage_ocr(language="eng", dpi=dpi, full=True)
    text = page.get_text(textpage=text_page)
    regions = _line_regions_from_pdf_words(
        page.get_text("words", textpage=text_page),
    )
    # PyMuPDF does not expose Tesseract's word confidences. Keep this pass as
    # a candidate, but do not cross the authoritative threshold on an assumed
    # engine score. The TSV ensemble supplies real word confidences and exact
    # token coordinates.
    confidence = min(
        ocr_candidate_confidence(text, regions, engine_confidence=0.80),
        SAFE_OCR_CONFIDENCE - 0.01,
    )
    method = "ocr_tesseract_uncalibrated"
    rotation_applied = 0.0
    try:
        rotated = await _ocr_page_at_best_rotation(page, dpi=dpi)
    except (AttributeError, TypeError, ValueError, OSError) as exc:
        logger.info(
            "ocr_rotation_ensemble_unavailable",
            error=str(exc)[:200],
        )
        rotated = None
    if rotated is not None:
        rotated_text, rotated_regions = rotated
        rotated_confidence = ocr_candidate_confidence(
            rotated_text,
            rotated_regions,
        )
        if any(region.get("ensemble_disagreements") for region in rotated_regions):
            rotated_confidence = min(
                rotated_confidence,
                SAFE_OCR_CONFIDENCE - 0.01,
            )
        if rotated_confidence > confidence:
            text, regions = rotated_text, rotated_regions
            confidence = rotated_confidence
            method = "ocr_tesseract_ensemble_hi_fi" if strategy == "hi_fi" else "ocr_tesseract_rotation"
            rotation_applied = float((rotated_regions[0].get("rotation_applied") or 0) if rotated_regions else 0)
    text = _normalize_financial_grouping(text)
    for region in regions:
        raw_region_text = str(region.get("text") or "")
        normalized_region_text = _normalize_financial_grouping(raw_region_text)
        if normalized_region_text != raw_region_text:
            region["raw_text"] = raw_region_text
            region["text"] = normalized_region_text
            if "currency_grouping" not in region.get("normalizations", ()):
                region["normalizations"] = [
                    *list(region.get("normalizations") or ()),
                    "currency_grouping",
                ]
    return text, regions, confidence, method, rotation_applied


def _line_regions_from_pdf_words(words: list[Any]) -> list[dict[str, Any]]:
    """Preserve OCR reading lines instead of emitting isolated word nodes."""
    grouped: dict[tuple[int, int], list[Any]] = {}
    for position, word in enumerate(words):
        if len(word) < 5 or not str(word[4]).strip():
            continue
        key = (int(word[5]), int(word[6])) if len(word) >= 7 else (position, 0)
        grouped.setdefault(key, []).append(word)
    regions = []
    for line_words in grouped.values():
        regions.append(
            {
                "bbox": [
                    round(min(float(word[0]) for word in line_words), 2),
                    round(min(float(word[1]) for word in line_words), 2),
                    round(max(float(word[2]) for word in line_words), 2),
                    round(max(float(word[3]) for word in line_words), 2),
                ],
                "text": " ".join(str(word[4]).strip() for word in line_words),
                "confidence": None,
                "kind": "ocr_line",
                "source_resolution": "line",
            }
        )
    return regions


def _page_dimensions(page: Any) -> tuple[float, float]:
    try:
        return float(page.rect.width), float(page.rect.height)
    except (AttributeError, TypeError, ValueError):
        return 0.0, 0.0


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
    page: Any,
    *,
    dpi: int,
) -> tuple[str, list[dict[str, Any]]] | None:
    """Run a bounded orientation, segmentation and preprocessing ensemble."""
    from PIL import Image, ImageFilter, ImageOps

    from cyrenza.vault.ocr_quality import ocr_candidate_confidence

    pixmap = page.get_pixmap(dpi=dpi, alpha=False)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    candidates: list[tuple[float, str, list[dict[str, Any]], float]] = []

    with tempfile.TemporaryDirectory(prefix="cyrenza-ocr-rotation-") as raw_dir:
        root = Path(raw_dir)
        for rotation in (0.0, 90.0, 180.0, 270.0):
            candidate = (
                image
                if rotation == 0
                else image.rotate(
                    rotation,
                    expand=True,
                    fillcolor="white",
                )
            )
            result = await _run_tesseract_candidate(
                candidate,
                root=root,
                label=f"raw-{rotation}",
                psm=3,
                dpi=dpi,
                rotation=rotation,
                original_image=image,
                page=page,
            )
            if result is not None:
                text, regions, engine_confidence = result
                candidates.append(
                    (
                        ocr_candidate_confidence(
                            text,
                            regions,
                            engine_confidence=engine_confidence,
                        ),
                        text,
                        regions,
                        rotation,
                    )
                )

        # Orthogonal rotation does not correct skew from scanners, phones, or
        # stamped originals. Probe small angles around the strongest coarse
        # orientation; a few degrees can otherwise turn 1 into 4 or 7.
        if candidates:
            coarse_rotation = max(candidates, key=lambda item: item[0])[3]
            for offset in (-5.0, -3.0, 3.0, 5.0):
                rotation = coarse_rotation + offset
                candidate = image.rotate(rotation, expand=True, fillcolor="white")
                result = await _run_tesseract_candidate(
                    candidate,
                    root=root,
                    label=f"deskew-{rotation:g}",
                    psm=3,
                    dpi=dpi,
                    rotation=rotation,
                    original_image=image,
                    page=page,
                )
                if result is None:
                    continue
                text, regions, engine_confidence = result
                candidates.append(
                    (
                        ocr_candidate_confidence(
                            text,
                            regions,
                            engine_confidence=engine_confidence,
                        ),
                        text,
                        regions,
                        rotation,
                    )
                )

        # Higher-fidelity retries probe the strongest orientation with
        # contrast, denoising, binarization and alternate page segmentation.
        if candidates and dpi >= 600:
            best_rotation = max(candidates, key=lambda item: item[0])[3]
            oriented = (
                image
                if best_rotation == 0
                else image.rotate(
                    best_rotation,
                    expand=True,
                    fillcolor="white",
                )
            )
            grayscale = ImageOps.grayscale(oriented)
            contrast = ImageOps.autocontrast(grayscale, cutoff=1)
            denoised = contrast.filter(ImageFilter.MedianFilter(size=3))
            threshold = denoised.point(
                lambda value: 255 if value > 170 else 0,
            )
            variants = (
                ("contrast", contrast),
                ("denoised", denoised),
                ("binary", threshold),
            )
            for label, variant in variants:
                for psm in (4, 6):
                    result = await _run_tesseract_candidate(
                        variant,
                        root=root,
                        label=f"{label}-{best_rotation}-{psm}",
                        psm=psm,
                        dpi=dpi,
                        rotation=best_rotation,
                        original_image=image,
                        page=page,
                    )
                    if result is None:
                        continue
                    text, regions, engine_confidence = result
                    candidates.append(
                        (
                            ocr_candidate_confidence(
                                text,
                                regions,
                                engine_confidence=engine_confidence,
                            ),
                            text,
                            regions,
                            best_rotation,
                        )
                    )
    if not candidates:
        return None
    selected, disagreements = _select_ocr_ensemble_candidate(
        candidates,
        page_width=float(page.rect.width),
    )
    _score, text, regions, _rotation = selected
    if regions:
        from cyrenza.vault.ocr_tables import ocr_table_likelihood

        regions[0]["ensemble_diagnostics"] = [
            {
                "rotation": rotation,
                "confidence": round(score, 4),
                "table_likelihood": ocr_table_likelihood(
                    candidate_regions,
                    page_width=float(page.rect.width),
                ),
            }
            for score, _candidate_text, candidate_regions, rotation in candidates
        ]
    selected_occurrences: dict[str, int] = {}
    for region in regions:
        signature = _numeric_line_signature(str(region.get("text") or ""))
        if signature is None:
            continue
        context = signature[0]
        occurrence = selected_occurrences.get(context, 0)
        selected_occurrences[context] = occurrence + 1
        disagreement_key = (context, occurrence)
        if disagreement_key not in disagreements:
            continue
        numeric_variants = disagreements[disagreement_key]
        region["ensemble_disagreements"] = [list(value) for value in numeric_variants]
        region["confidence"] = min(
            float(region.get("confidence") or 0),
            0.79,
        )
    for region in regions:
        raw_region_text = str(region.get("text") or "")
        normalized_region_text = _normalize_financial_grouping(raw_region_text)
        if normalized_region_text != raw_region_text:
            region["raw_text"] = raw_region_text
            region["text"] = normalized_region_text
            region["normalizations"] = [
                *list(region.get("normalizations") or ()),
                "currency_grouping",
            ]
    text = (
        "\n".join(str(region.get("text") or "").strip() for region in regions if str(region.get("text") or "").strip())
        or text
    )
    return text, regions


def _select_ocr_ensemble_candidate(
    candidates: list[tuple[float, str, list[dict[str, Any]], float]],
    *,
    page_width: float | None = None,
) -> tuple[
    tuple[float, str, list[dict[str, Any]], float],
    dict[tuple[str, int], tuple[tuple[str, ...], ...]],
]:
    """Prefer ensemble-supported numbers and expose unresolved disagreement."""
    from difflib import SequenceMatcher

    from cyrenza.vault.ocr_tables import ocr_table_likelihood

    def layout_score(
        candidate: tuple[float, str, list[dict[str, Any]], float],
    ) -> float:
        if page_width is None:
            return 0.0
        return ocr_table_likelihood(
            candidate[2],
            page_width=page_width,
        )

    def effective_score(
        candidate: tuple[float, str, list[dict[str, Any]], float],
    ) -> float:
        return candidate[0] + layout_score(candidate) * 0.08 + _financial_number_format_score(candidate[1]) * 0.02

    effective_scores = {position: effective_score(candidate) for position, candidate in enumerate(candidates)}
    best_score = max(effective_scores.values())
    scored_contenders = [
        candidate for candidate in candidates if effective_score(candidate) >= max(0.72, best_score - 0.08)
    ]
    base_candidate = max(
        scored_contenders,
        key=effective_score,
    )
    base_structure = _ocr_line_structure(base_candidate[1])
    contenders = [
        candidate
        for candidate in scored_contenders
        if SequenceMatcher(
            None,
            base_structure,
            _ocr_line_structure(candidate[1]),
            autojunk=False,
        ).ratio()
        >= 0.75
    ] or [base_candidate]
    observed: dict[tuple[str, int], list[tuple[str, ...]]] = {}
    by_candidate: list[dict[tuple[str, int], tuple[str, ...]]] = []
    repeated_contexts: set[str] = set()
    for _score, text, _regions, _rotation in contenders:
        candidate_values: dict[tuple[str, int], tuple[str, ...]] = {}
        occurrences: dict[str, int] = {}
        for line in text.splitlines():
            signature = _numeric_line_signature(line)
            if signature is None:
                continue
            context, values = signature
            values = _normalize_numeric_sequence(values)
            occurrence = occurrences.get(context, 0)
            occurrences[context] = occurrence + 1
            key = (context, occurrence)
            candidate_values[key] = values
            observed.setdefault(key, []).append(values)
        repeated_contexts.update(context for context, count in occurrences.items() if count > 1)
        by_candidate.append(candidate_values)
    disagreements: dict[tuple[str, int], tuple[tuple[str, ...], ...]] = {}
    for key, observations in observed.items():
        if key[0] in repeated_contexts:
            continue
        unresolved = _unresolved_numeric_positions(observations)
        if unresolved:
            disagreements[key] = unresolved
    if not disagreements:
        return max(
            candidates,
            key=effective_score,
        ), {}

    def supported_score(position: int) -> float:
        candidate = contenders[position]
        supports: list[float] = []
        for key in disagreements:
            value = by_candidate[position].get(key)
            if value is None:
                continue
            observations = observed[key]
            supports.append(observations.count(value) / len(observations))
        support = sum(supports) / len(supports) if supports else 0.0
        return effective_score(candidate) + support * 0.04

    selected_position = max(range(len(contenders)), key=supported_score)
    return contenders[selected_position], disagreements


def _ocr_line_structure(text: str) -> tuple[str, ...]:
    return tuple(
        context
        for line in text.splitlines()
        if (signature := _numeric_line_signature(line)) is not None
        for context in (signature[0],)
    )


def _normalize_numeric_sequence(values: tuple[str, ...]) -> tuple[str, ...]:
    normalized: list[str] = []
    position = 0
    while position < len(values):
        value = re.sub(r"[\s,]", "", values[position].upper())
        if (
            value[:1] in {"R", "$", "€", "£"}
            and position + 1 < len(values)
            and re.fullmatch(r"\d{3}", values[position + 1])
        ):
            value += values[position + 1]
            position += 1
        normalized.append(value)
        position += 1
    return tuple(normalized)


def _financial_number_format_score(text: str) -> float:
    values = re.findall(r"[R$€£]\s*\d[\d,]*(?:\.\d+)?", text.upper())
    if not values:
        return 0.0
    scores = []
    for raw_value in values:
        value = re.sub(r"\s", "", raw_value)
        numeric = value[1:]
        integer = numeric.split(".", 1)[0]
        if "," not in integer:
            scores.append(0.6)
        elif re.fullmatch(r"\d{1,3}(?:,\d{3})+", integer):
            scores.append(1.0)
        else:
            scores.append(0.0)
    return sum(scores) / len(scores)


def _normalize_financial_grouping(text: str) -> str:
    pattern = re.compile(r"(?<![A-Za-z])([R$€£][ \t]*-?)(\d[\d, ]*)(\.\d+)?")

    def normalize(match: re.Match[str]) -> str:
        prefix, raw_integer, decimal = match.groups()
        trailing_space = " " if raw_integer.endswith(" ") else ""
        digits = re.sub(r"[ ,]", "", raw_integer)
        if len(digits) < 4:
            return match.group(0)
        groups = []
        remaining = digits
        while remaining:
            groups.append(remaining[-3:])
            remaining = remaining[:-3]
        grouped = ",".join(reversed(groups))
        return f"{prefix}{grouped}{decimal or ''}{trailing_space}"

    return pattern.sub(normalize, text)


def _unresolved_numeric_positions(
    observations: list[tuple[str, ...]],
) -> tuple[tuple[str, ...], ...]:
    unresolved: list[tuple[str, ...]] = []
    maximum_length = max((len(values) for values in observations), default=0)
    for position in range(maximum_length):
        values = [observation[position] for observation in observations if position < len(observation)]
        variants = set(values)
        if len(variants) <= 1:
            continue
        majority = max(values.count(value) for value in variants) / len(values)
        if majority < 0.70:
            unresolved.extend((value,) for value in sorted(variants))
    return tuple(unresolved)


def _numeric_line_signature(line: str) -> tuple[str, tuple[str, ...]] | None:
    normalized = line.upper()
    number_pattern = re.compile(r"(?<![A-Z0-9])[R$€£]?[-+]?\d[\d,.%/-]*(?![A-Z0-9])")
    values = tuple(number_pattern.findall(normalized))
    if not values:
        return None
    context = " ".join(re.sub(number_pattern, " ", normalized).split())
    context = re.sub(r"[^A-Z]+", " ", context).strip()
    if len(context) < 3:
        return None
    return context, values


async def _run_tesseract_candidate(
    image: Any,
    *,
    root: Path,
    label: str,
    psm: int,
    dpi: int,
    rotation: float,
    original_image: Any,
    page: Any,
) -> tuple[str, list[dict[str, Any]], float] | None:
    image_path = root / f"{label}.png"
    await asyncio.to_thread(image.save, image_path, format="PNG")
    process = await asyncio.create_subprocess_exec(
        "tesseract",
        str(image_path),
        "stdout",
        "--dpi",
        str(dpi),
        "--psm",
        str(psm),
        "-l",
        "eng",
        "tsv",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    stdout, _ = await process.communicate()
    if process.returncode != 0:
        return None
    lines: dict[tuple[int, int, int], dict[str, Any]] = {}
    word_confidences: list[float] = []
    for raw_line in stdout.decode("utf-8", errors="replace").splitlines()[1:]:
        columns = raw_line.split("\t", 11)
        if len(columns) != 12:
            continue
        word = columns[11].strip()
        try:
            confidence = float(columns[10])
            left = float(columns[6])
            top = float(columns[7])
            width = float(columns[8])
            height = float(columns[9])
        except ValueError:
            continue
        if not word or confidence < 0:
            continue
        word_confidences.append(confidence / 100.0)
        key = (int(columns[2]), int(columns[3]), int(columns[4]))
        line = lines.setdefault(
            key,
            {
                "words": [],
                "confidences": [],
                "boxes": [],
            },
        )
        line["words"].append(word)
        line["confidences"].append(confidence / 100.0)
        line["boxes"].append((left, top, left + width, top + height))
    if not lines:
        return None
    scale_x = float(page.rect.width) / original_image.width
    scale_y = float(page.rect.height) / original_image.height
    regions: list[dict[str, Any]] = []
    text_lines: list[str] = []
    for line in lines.values():
        text = " ".join(line["words"])
        text_lines.append(text)
        tokens = []
        for word, confidence, box in zip(
            line["words"],
            line["confidences"],
            line["boxes"],
            strict=True,
        ):
            word_bbox = _inverse_rotated_bbox(
                *box,
                rotation=rotation,
                original_width=original_image.width,
                original_height=original_image.height,
                rotated_width=image.width,
                rotated_height=image.height,
            )
            tokens.append(
                {
                    "text": word,
                    "confidence": round(confidence, 4),
                    "bbox": [
                        round(word_bbox[0] * scale_x, 2),
                        round(word_bbox[1] * scale_y, 2),
                        round(word_bbox[2] * scale_x, 2),
                        round(word_bbox[3] * scale_y, 2),
                    ],
                }
            )
        regions.append(
            {
                "bbox": [
                    min(token["bbox"][0] for token in tokens),
                    min(token["bbox"][1] for token in tokens),
                    max(token["bbox"][2] for token in tokens),
                    max(token["bbox"][3] for token in tokens),
                ],
                "text": text,
                "confidence": round(sum(line["confidences"]) / len(line["confidences"]), 4),
                "kind": "ocr_line",
                "source_resolution": "line",
                "rotation_applied": rotation,
                "tokens": tokens,
            }
        )
    return (
        "\n".join(text_lines),
        regions,
        sum(word_confidences) / len(word_confidences),
    )


def _inverse_rotated_bbox(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    *,
    rotation: float,
    original_width: int,
    original_height: int,
    rotated_width: int | None = None,
    rotated_height: int | None = None,
) -> tuple[float, float, float, float]:
    import math

    angle = rotation % 360
    radians = math.radians(angle)
    cosine = math.cos(radians)
    sine = math.sin(radians)
    effective_width = float(
        rotated_width if rotated_width is not None else abs(original_width * cosine) + abs(original_height * sine)
    )
    effective_height = float(
        rotated_height if rotated_height is not None else abs(original_width * sine) + abs(original_height * cosine)
    )

    def inverse(x: float, y: float) -> tuple[float, float]:
        delta_x = x - effective_width / 2
        delta_y = y - effective_height / 2
        original_x = original_width / 2 + cosine * delta_x - sine * delta_y
        original_y = original_height / 2 + sine * delta_x + cosine * delta_y
        return (
            min(max(original_x, 0.0), float(original_width)),
            min(max(original_y, 0.0), float(original_height)),
        )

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
    doc: Any,
    page_range: range | list[int],
    *,
    strategy: str | None = None,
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
    global _last_extraction_method, _last_ocr_used, _last_page_results
    global _last_ocr_page_regions, _last_page_text_lengths
    from cyrenza.config import get_settings
    from cyrenza.vault.ocr_quality import ocr_candidate_confidence, page_state

    settings = get_settings()
    # Tier F2 — hi_fi strategy forces vision fallback on even when the
    # tenant default keeps it off. Low-confidence retry has already
    # opted into the extra LLM spend.
    if strategy != "hi_fi" and not settings.ocr_vision_llm_fallback:
        return None

    requested = list(page_range)
    page_cap = _ocr_page_cap()
    capped = requested[:page_cap]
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
            page_width, page_height = _page_dimensions(page)
            regions = (
                [
                    {
                        "bbox": [
                            0.0,
                            0.0,
                            round(page_width, 2),
                            round(page_height, 2),
                        ],
                        "text": text.strip(),
                        "confidence": 0.72,
                        "kind": "ocr_vision_page",
                        "source_resolution": "page_only",
                    }
                ]
                if text.strip()
                else []
            )
            confidence = ocr_candidate_confidence(
                text,
                regions,
                engine_confidence=0.72,
            )
            _last_ocr_page_regions[page_num + 1] = regions
            _last_page_text_lengths[page_num + 1] = len(text.strip())
            _last_page_results[page_num + 1] = {
                "state": page_state(
                    method="ocr_vision",
                    text=text,
                    confidence=confidence,
                ),
                "method": "ocr_vision",
                "confidence": confidence,
                "text": text,
                "rotation_applied": 0,
                "warnings": ["Vision OCR is page-localized and requires review before admission."],
                "truncated": False,
            }
            total_tokens += len(text) // 4  # rough char→token proxy

        content_pages = len(parts)
        if any(p.strip() for p in parts):
            _last_extraction_method = "ocr_vision_partial" if hit_cap else "ocr_vision"
            _last_ocr_used = True
            if hit_cap:
                logger.warning(
                    "ocr_vision_capped",
                    pages_processed=content_pages,
                    pages_skipped=pages_skipped,
                    approx_tokens=total_tokens,
                    max_tokens=max_tokens,
                )
                parts.append(_ocr_truncation_banner(content_pages, len(capped), "vision token budget"))
            else:
                logger.info("ocr_vision_success", pages=content_pages)
            if len(requested) > page_cap:
                logger.warning(
                    "ocr_page_cap_truncation",
                    processed=min(content_pages, page_cap),
                    total=len(requested),
                )
                parts.append(_ocr_truncation_banner(min(content_pages, page_cap), len(requested), "OCR page cap"))
            processed_ids = set(capped[:content_pages])
            for page_num in requested:
                if page_num in processed_ids:
                    continue
                _last_page_results[page_num + 1] = {
                    "state": "ocr_required",
                    "method": ("ocr_vision_token_cap" if hit_cap else "ocr_page_cap"),
                    "confidence": 0.0,
                    "text": "",
                    "rotation_applied": 0,
                    "warnings": ["Vision OCR did not process this page."],
                    "truncated": True,
                }
            return parts
        return None
    # rationale: document parser fallback; partial content beats no content
    except Exception as e:
        logger.warning("ocr_vision_failed", error=str(e))
        return None


async def _extract_image_text(
    data: bytes,
    *,
    strategy: str | None = None,
) -> str:
    """Extract text from an image file via OCR."""
    global _last_extraction_method, _last_ocr_page_regions
    global _last_ocr_used, _last_page_text_lengths, _last_page_results

    from cyrenza.vault.ocr_quality import (
        ocr_candidate_confidence,
        page_state,
    )

    _require_parser_process()

    try:
        import pymupdf as fitz

        # PyMuPDF detects the encoded image type from the stream, so PNG,
        # JPEG, GIF and WebP uploads share the same evidence coordinate space.
        doc = fitz.open(stream=data)
        page = doc[0]

        if _ocr_available():
            try:
                dpi = 600 if strategy == "hi_fi" else 300
                (
                    text,
                    regions,
                    confidence,
                    method,
                    rotation_applied,
                ) = await _local_ocr_page(
                    page,
                    dpi=dpi,
                    strategy=strategy,
                )
                if text.strip():
                    _last_extraction_method = method
                    _last_ocr_used = True
                    _last_ocr_page_regions[1] = regions
                    _last_page_text_lengths[1] = len(text.strip())
                    state = page_state(
                        method=method,
                        text=text,
                        confidence=confidence,
                    )
                    _last_page_results[1] = {
                        "state": state,
                        "method": method,
                        "confidence": confidence,
                        "text": text,
                        "rotation_applied": rotation_applied,
                        "warnings": [
                            *(
                                ["OCR ensemble disagreed on material numeric text."]
                                if any(region.get("ensemble_disagreements") for region in regions)
                                else []
                            ),
                            *(
                                []
                                if state == "ocr_complete"
                                else ["OCR output did not meet the authoritative page threshold."]
                            ),
                        ],
                        "truncated": False,
                    }
                    if state == "ocr_complete":
                        return text
            # rationale: document parser fallback; partial content beats no content
            except Exception as e:
                logger.warning("image_ocr_tesseract_failed", error=str(e))

        # Vision LLM fallback for images
        from cyrenza.config import get_settings

        if strategy == "hi_fi" or get_settings().ocr_vision_llm_fallback:
            text = await _vision_llm_extract(data)
            if text.strip():
                regions = [
                    {
                        "bbox": [
                            0.0,
                            0.0,
                            round(float(page.rect.width), 2),
                            round(float(page.rect.height), 2),
                        ],
                        "text": text.strip(),
                        "confidence": 0.72,
                        "kind": "ocr_vision_page",
                        "source_resolution": "page_only",
                    }
                ]
                confidence = ocr_candidate_confidence(
                    text,
                    regions,
                    engine_confidence=0.72,
                )
                vision_result = {
                    "state": page_state(
                        method="ocr_vision",
                        text=text,
                        confidence=confidence,
                    ),
                    "method": "ocr_vision",
                    "confidence": confidence,
                    "text": text,
                    "rotation_applied": 0,
                    "warnings": ["Vision OCR is page-localized and requires review before admission."],
                    "truncated": False,
                }
                current = _last_page_results.get(1)
                if current is None or confidence > float(current.get("confidence") or 0):
                    _last_extraction_method = "ocr_vision"
                    _last_ocr_used = True
                    _last_ocr_page_regions[1] = regions
                    _last_page_text_lengths[1] = len(text.strip())
                    _last_page_results[1] = vision_result
                    return text

        if current := _last_page_results.get(1):
            return str(current.get("text") or "")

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
    """Recover page text with the configured vision-capable model."""
    try:
        from cyrenza.llm.providers import BlockDelta, stream_with_fallback
        from cyrenza.llm.registry import resolve_model

        model = resolve_model("standard")

        b64 = base64.b64encode(image_bytes).decode()
        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/png", "data": b64},
                    },
                    {
                        "type": "text",
                        "text": (
                            "Transcribe every visible character exactly as shown. "
                            "Do not infer, correct, normalize, complete, summarize, "
                            "or calculate anything. Preserve headings, line breaks, "
                            "columns, table rows, punctuation, currency symbols, "
                            "negative signs, decimal places, dates, footnotes, and "
                            "page labels. Write [ILLEGIBLE] for any character or "
                            "span that cannot be read reliably. Return transcription "
                            "only and never add commentary."
                        ),
                    },
                ],
            }
        ]

        text = ""
        events, _, _ = await stream_with_fallback(
            model=model,
            system_prompt="You are a precise OCR system.",
            messages=messages,
            tools=None,
            temperature=0.0,
            max_tokens=12_000,
            egress_purpose="document_ocr",
        )
        async for event in events:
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


def _extract_pptx(data: bytes) -> str:
    """Extract slide text, native tables, charts, and speaker notes."""
    try:
        from pptx import Presentation

        presentation = Presentation(io.BytesIO(data))
        parts: list[str] = []
        for slide_index, slide in enumerate(presentation.slides, start=1):
            parts.append(f"=== Slide: {slide_index} ===")
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    text = str(shape.text or "").strip()
                    if text:
                        parts.append(text)
                if getattr(shape, "has_table", False):
                    for row in shape.table.rows:
                        values = [cell.text.strip() for cell in row.cells]
                        if any(values):
                            parts.append(" | ".join(values))
                if getattr(shape, "has_chart", False):
                    parts.append(f"[Chart: {getattr(shape, 'name', 'Chart')}]")
            try:
                notes = "\n".join(
                    shape.text.strip()
                    for shape in slide.notes_slide.shapes
                    if getattr(shape, "has_text_frame", False) and shape.text.strip()
                )
            except (AttributeError, ValueError):
                notes = ""
            if notes:
                parts.append("[Speaker notes]\n" + notes)
        return "\n\n".join(parts)
    except ImportError:
        return "[PPTX content — install python-pptx to extract]"


def _extract_eml(data: bytes) -> str:
    """Extract RFC email headers and readable MIME bodies."""
    from email import policy
    from email.parser import BytesParser

    message = BytesParser(policy=policy.default).parsebytes(data)
    parts = []
    for header in ("Subject", "From", "To", "Cc", "Date", "Message-ID"):
        value = str(message.get(header) or "").strip()
        if value:
            parts.append(f"{header}: {value}")
    attachments = []
    mime_parts = list(message.walk()) if message.is_multipart() else [message]
    for part in mime_parts:
        disposition = str(part.get_content_disposition() or "")
        filename = str(part.get_filename() or "").strip()
        if disposition == "attachment" or filename:
            attachments.append(filename or f"unnamed attachment ({part.get_content_type()})")
            continue
        if part.get_content_type() not in {"text/plain", "text/html"}:
            continue
        try:
            text = str(part.get_content() or "").strip()
        except (LookupError, UnicodeError):
            decoded_payload = part.get_payload(decode=True)
            payload = decoded_payload if isinstance(decoded_payload, bytes) else b""
            text = payload.decode(
                "utf-8",
                errors="replace",
            ).strip()
        if text:
            if part.get_content_type() == "text/html":
                from cyrenza.vault.native_structure import _html_visible_text

                text = _html_visible_text(text)
            parts.append(text)
    if attachments:
        parts.append("Attachments:\n" + "\n".join(f"- {name}" for name in attachments))
    return "\n\n".join(parts)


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
    global _last_table_coverage
    try:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        tables = []
        total_rows = 0
        emitted_rows = 0
        row_limit = 5000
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
            source_row_count = len(rows)
            total_rows += source_row_count
            bounded_rows = rows[:row_limit]
            emitted_rows += len(bounded_rows)
            if headers and rows:
                tables.append(
                    {
                        "sheet": sheet_name,
                        "headers": headers,
                        "rows": bounded_rows,
                        "row_count": source_row_count,
                        "truncated_rows": max(0, source_row_count - len(bounded_rows)),
                    }
                )
        _last_table_coverage = {
            "kind": "workbook_tables",
            "source_sheet_count": len(wb.sheetnames),
            "processed_sheet_count": len(wb.sheetnames),
            "source_row_count": total_rows,
            "processed_row_count": emitted_rows,
            "truncated_row_count": max(0, total_rows - emitted_rows),
            "complete": total_rows == emitted_rows,
        }
        return tables
    except ImportError:
        return []


def _tables_from_pdf(data: bytes) -> list[dict[str, Any]]:
    """Extract tables from PDF using PyMuPDF find_tables (handles borderless)."""
    global _last_table_coverage
    _require_parser_process()
    try:
        import pymupdf as fitz

        doc = fitz.open(stream=data, filetype="pdf")
        tables = []
        failed_pages = []
        for i in range(len(doc)):
            page = doc[i]
            try:
                tab_finder = page.find_tables()
                for tab in tab_finder.tables:
                    rows = tab.extract()
                    if rows and len(rows) > 1:
                        clean = [[cell or "" for cell in row] for row in rows]
                        tables.append(
                            {"page": i + 1, "headers": clean[0], "rows": clean[1:], "row_count": len(clean) - 1}
                        )
            # rationale: document parser fallback; partial content beats no content
            except Exception:
                failed_pages.append(i + 1)

        _last_table_coverage = {
            "kind": "pdf_tables",
            "source_page_count": len(doc),
            "processed_page_count": len(doc) - len(failed_pages),
            "failed_pages": failed_pages,
            "complete": not failed_pages,
        }

        if tables:
            return tables
        # Fallback to pdfplumber if find_tables found nothing
        return _tables_from_pdf_pdfplumber(data)
    except ImportError:
        return _tables_from_pdf_pdfplumber(data)


def _tables_from_pdf_pdfplumber(data: bytes) -> list[dict[str, Any]]:
    """Fallback: extract tables from PDF using pdfplumber."""
    global _last_table_coverage
    try:
        import pdfplumber

        tables = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            failed_pages = []
            for i, page in enumerate(pdf.pages):
                try:
                    for table in page.extract_tables() or []:
                        if table and len(table) > 1:
                            tables.append(
                                {"page": i + 1, "headers": table[0], "rows": table[1:], "row_count": len(table) - 1}
                            )
                # rationale: pdfplumber exposes page-specific parser failures from several dependency families; preserve sibling-page coverage
                except Exception:
                    failed_pages.append(i + 1)
            _last_table_coverage = {
                "kind": "pdf_tables",
                "source_page_count": len(pdf.pages),
                "processed_page_count": len(pdf.pages) - len(failed_pages),
                "failed_pages": failed_pages,
                "complete": not failed_pages,
            }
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
                tables.append(
                    {
                        "headers": rows[0] if rows else [],
                        "rows": rows[1:] if len(rows) > 1 else [],
                        "row_count": max(0, len(rows) - 1),
                    }
                )
        return tables
    except ImportError:
        return []


def _tables_from_pptx(data: bytes) -> list[dict[str, Any]]:
    """Extract every native PowerPoint table with slide provenance."""
    global _last_table_coverage
    try:
        from pptx import Presentation

        presentation = Presentation(io.BytesIO(data))
        tables = []
        for slide_index, slide in enumerate(presentation.slides, start=1):
            for shape_index, shape in enumerate(slide.shapes, start=1):
                if not getattr(shape, "has_table", False):
                    continue
                rows = [[cell.text.strip() for cell in row.cells] for row in shape.table.rows]
                if rows:
                    tables.append(
                        {
                            "slide": slide_index,
                            "shape": shape_index,
                            "headers": rows[0],
                            "rows": rows[1:],
                            "row_count": max(0, len(rows) - 1),
                        }
                    )
        _last_table_coverage = {
            "kind": "presentation_tables",
            "source_slide_count": len(presentation.slides),
            "processed_slide_count": len(presentation.slides),
            "complete": True,
        }
        return tables
    except ImportError:
        return []


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------


def _parse_page_range(pages: str | None, total: int) -> list[int]:
    """Parse one-based page selections such as ``1,3-5,9``."""
    if not pages:
        return list(range(total))
    try:
        selected: set[int] = set()
        for raw_part in pages.split(","):
            part = raw_part.strip()
            if not part:
                raise ValueError("empty page selection")
            if "-" in part:
                start_raw, end_raw = part.split("-", 1)
                start = int(start_raw)
                end = int(end_raw)
                if start < 1 or end < start:
                    raise ValueError("invalid page range")
                selected.update(range(start - 1, min(total, end)))
            else:
                page_number = int(part)
                if not 1 <= page_number <= total:
                    raise ValueError("page outside document")
                selected.add(page_number - 1)
        if selected:
            return sorted(selected)
    except ValueError:
        pass
    return list(range(total))
