"""Fail-closed quality contracts for OCR and native page recovery."""
from __future__ import annotations

import math
import re
from statistics import mean
from typing import Any

SAFE_OCR_CONFIDENCE = 0.82
REVIEW_OCR_CONFIDENCE = 0.68
SAFE_NATIVE_CONFIDENCE = 0.90

_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9$€£%.,'()/\-]{1,}")
_MOJIBAKE = re.compile(r"(?:\ufffd|Ã.|Â.|â€|\x00)")


def text_quality_score(text: str) -> float:
    """Score readable information, not merely the amount of OCR output."""
    stripped = text.strip()
    compact = "".join(stripped.split())
    if not compact:
        return 0.0
    words = _WORD.findall(stripped)
    covered = sum(len(word) for word in words) / max(1, len(compact))
    printable = sum(character.isprintable() for character in stripped) / len(stripped)
    replacement_penalty = min(1.0, len(_MOJIBAKE.findall(stripped)) / 3)
    illegible_penalty = min(
        1.0, stripped.upper().count("[ILLEGIBLE]") / 3,
    )
    unique_ratio = len({word.lower() for word in words}) / max(1, len(words))
    average_word_length = sum(len(word) for word in words) / max(1, len(words))
    word_length_score = max(0.0, min(1.0, (average_word_length - 1.5) / 3.5))
    nonempty_lines = [line for line in stripped.splitlines() if line.strip()]
    substantive_lines = sum(
        len(_WORD.findall(line)) >= 2 for line in nonempty_lines
    )
    line_structure_score = substantive_lines / max(1, len(nonempty_lines))
    length_score = min(1.0, math.log1p(len(compact)) / math.log1p(500))
    token_score = min(1.0, len(words) / 20)
    score = (
        length_score * 0.22
        + token_score * 0.18
        + min(1.0, covered / 0.72) * 0.32
        + printable * 0.18
        + min(1.0, unique_ratio / 0.45) * 0.10
        - replacement_penalty * 0.35
        - illegible_penalty * 0.30
    )
    structure_factor = 0.50 + word_length_score * 0.30 + line_structure_score * 0.20
    return round(max(0.0, min(1.0, score * structure_factor)), 4)


def ocr_candidate_confidence(
    text: str,
    regions: list[dict[str, Any]],
    *,
    engine_confidence: float | None = None,
) -> float:
    region_confidences = [
        float(region["confidence"])
        for region in regions
        if region.get("confidence") is not None
        and 0 <= float(region["confidence"]) <= 1
    ]
    observed_engine = (
        float(engine_confidence)
        if engine_confidence is not None
        else (mean(region_confidences) if region_confidences else 0.55)
    )
    quality = text_quality_score(text)
    region_coverage = min(1.0, len(regions) / 8)
    confidence = observed_engine * 0.52 + quality * 0.40 + region_coverage * 0.08
    return round(max(0.0, min(0.99, confidence)), 4)


def page_state(*, method: str, text: str, confidence: float) -> str:
    if not text.strip():
        return "ocr_required" if method.startswith("ocr") else "unreadable"
    threshold = (
        SAFE_NATIVE_CONFIDENCE if method == "digital" else SAFE_OCR_CONFIDENCE
    )
    if confidence >= threshold:
        return "native_text" if method == "digital" else "ocr_complete"
    if confidence >= REVIEW_OCR_CONFIDENCE:
        return "native_low_confidence" if method == "digital" else "ocr_low_confidence"
    return "ocr_required"


def page_is_authoritative(page: dict[str, Any]) -> bool:
    return (
        page.get("state") in {"native_text", "ocr_complete"}
        and float(page.get("confidence") or 0) >= (
            SAFE_NATIVE_CONFIDENCE
            if page.get("state") == "native_text"
            else SAFE_OCR_CONFIDENCE
        )
        and not page.get("truncated")
    )


def document_quality(pages: list[dict[str, Any]]) -> dict[str, Any]:
    if not pages:
        return {
            "confidence": None,
            "minimum_page_confidence": None,
            "authoritative_page_count": 0,
            "unresolved_page_count": 0,
            "low_confidence_page_count": 0,
            "complete": True,
        }
    confidences = [float(page.get("confidence") or 0) for page in pages]
    authoritative = sum(page_is_authoritative(page) for page in pages)
    unresolved = sum(
        page.get("state") in {"ocr_required", "unreadable"} for page in pages
    )
    low_confidence = sum(
        page.get("state") in {"ocr_low_confidence", "native_low_confidence"}
        for page in pages
    )
    truncated = sum(bool(page.get("truncated")) for page in pages)
    return {
        # The weakest page controls evidence safety. An average can conceal a
        # missing signature page inside an otherwise clean 100-page document.
        "confidence": round(min(confidences), 4),
        "average_page_confidence": round(mean(confidences), 4),
        "minimum_page_confidence": round(min(confidences), 4),
        "authoritative_page_count": authoritative,
        "unresolved_page_count": unresolved,
        "low_confidence_page_count": low_confidence,
        "truncated_page_count": truncated,
        "complete": authoritative == len(pages) and not truncated,
    }


__all__ = [
    "REVIEW_OCR_CONFIDENCE",
    "SAFE_NATIVE_CONFIDENCE",
    "SAFE_OCR_CONFIDENCE",
    "document_quality",
    "ocr_candidate_confidence",
    "page_is_authoritative",
    "page_state",
    "text_quality_score",
]
