"""Post-render integrity gate for the ``create_artifact`` tool (Tranche 6).

Fixes the "announces but no artifact" bug by converting silent
empty-output paths into explicit ``ToolResult.error`` results. Every
``create_artifact`` invocation is checked against two criteria before
it's allowed to return success:

1. **Minimum payload**: the rendered bytes must be at least 500 bytes.
   Below that, whatever the caller got was almost certainly an
   empty document wrapper (default template with no content).
2. **Minimum content when synthesis ran**: if the synthesis engine
   was used, the synthesised content must be at least 100 words.
   Synthesis producing < 100 words is always a bug — the model
   collapsed / refused / hit the quality gate without recovery.

Both thresholds are conservative; they catch the pathological cases
without flagging legitimate minimal artifacts (a 2-row spreadsheet
is ~600 bytes of XLSX, a one-paragraph memo is ~1.5 KB of DOCX).

The gate returns a :class:`IntegrityCheck` describing the outcome so
the caller can surface a precise error message to the agent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Minimum artifact size (bytes) before we consider the rendered
# output "real." XLSX / DOCX empty wrappers are ~2 KB on their own
# (zip container + relationships) but we pick 500 as a floor that
# catches truly empty + near-empty output without flagging legitimate
# tiny spreadsheets.
MIN_ARTIFACT_BYTES = 500

# Minimum word count when synthesis was used. The synthesis engine's
# contract is to expand structured findings into a 3-10× narrative;
# < 100 words means the model refused or collapsed.
MIN_SYNTHESIS_WORDS = 100


@dataclass
class IntegrityCheck:
    """Outcome of :func:`verify_artifact_produced`.

    ``ok`` means the artifact is real enough to surface to the user.
    Otherwise ``reason`` carries a short machine-readable label and
    ``detail`` carries a human-readable sentence the tool layer can
    splice into its ``ToolResult.error`` message.
    """
    ok: bool
    reason: str = ""
    detail: str = ""
    measured_bytes: int = 0
    measured_words: int = 0


# Formats where the rendered output is plain text and a legitimate
# 2-row file can be < 100 bytes. The bytes floor doesn't catch real
# bugs here; the synthesis word count gate (when applicable) does.
_RAW_TEXT_FORMATS = frozenset(
    {"csv", "txt", "markdown", "html", "json"}
)


def verify_artifact_produced(
    *,
    file_bytes: bytes | bytearray | None,
    synthesis_used: bool,
    synthesis_word_count: int | None = None,
    format: str = "",
) -> IntegrityCheck:
    """Check that the rendered artifact has real content.

    Parameters mirror what ``create_artifact.execute`` already has in
    scope at the end of its render step: the raw ``file_bytes``
    produced by ``_create_docx`` / ``_create_pdf`` / etc., whether the
    synthesis engine was used, and the word count from
    ``synthesis_result.total_words()`` when available.

    Returns an :class:`IntegrityCheck`. The caller should splice
    ``check.detail`` into its error message when ``check.ok`` is
    ``False``.

    The bytes floor is only enforced for **binary container formats**
    (docx, pdf, pptx, xlsx). Plain-text outputs (csv, txt, markdown,
    html, json) can legitimately be tiny — a 2-row CSV is 30 bytes —
    so we skip the bytes check for those and rely on the
    synthesis-word-count gate (when synthesis was used) and the
    existing input-validation that rejects truly empty content.
    """
    size = len(file_bytes) if file_bytes else 0
    fmt = (format or "").lower()
    is_binary_format = fmt not in _RAW_TEXT_FORMATS

    if is_binary_format and size < MIN_ARTIFACT_BYTES:
        return IntegrityCheck(
            ok=False,
            reason="empty_output",
            detail=(
                f"Artifact generation produced only {size} bytes "
                f"(minimum {MIN_ARTIFACT_BYTES} for binary format "
                f"{fmt!r}). The document is effectively empty. Likely "
                f"causes: synthesis failed and legacy renderer had no "
                f"content to fall back on, OR the caller passed no "
                f"findings/sections/content. Retry with a populated "
                f"'findings' dict or explicit 'sections' list."
            ),
            measured_bytes=size,
            measured_words=synthesis_word_count or 0,
        )

    # Zero-byte output is always wrong, regardless of format.
    if size == 0:
        return IntegrityCheck(
            ok=False, reason="empty_output",
            detail="Artifact generation produced 0 bytes.",
            measured_bytes=0,
            measured_words=synthesis_word_count or 0,
        )

    if synthesis_used:
        words = synthesis_word_count if synthesis_word_count is not None else -1
        if 0 <= words < MIN_SYNTHESIS_WORDS:
            return IntegrityCheck(
                ok=False,
                reason="empty_synthesis_output",
                detail=(
                    f"Synthesis produced only {words} words "
                    f"(minimum {MIN_SYNTHESIS_WORDS}). The synthesis "
                    f"engine returned successfully but the output is "
                    f"unusably short — likely a quality-gate miss or a "
                    f"model refusal. Investigate the findings shape "
                    f"and retry."
                ),
                measured_bytes=size,
                measured_words=words,
            )

    # 2026-06-10 (four-format audit): a structurally hollow XLSX — a
    # workbook whose only sheet is the unrenamed default "Sheet" with
    # almost no populated cells — is ~14KB of zip container and sails
    # past the bytes floor while delivering nothing. Open it and check
    # for actual cells. Renderer-side fixes make legitimate output
    # always carry named sheets + content; this is the backstop.
    if fmt == "xlsx" and file_bytes:
        try:
            import io as _io

            from openpyxl import load_workbook
            wb = load_workbook(_io.BytesIO(bytes(file_bytes)), read_only=True)
            # 2026-06-11 (XLSX live proof round 6): a forced create_artifact
            # call shipped a 2-cell "Sheet1" workbook past the old <2 floor.
            # A real deliverable schedule has dozens of cells; 8 is the
            # boundary that still admits a legitimate tiny 2-row table.
            _XLSX_MIN_CELLS = 8
            populated = 0
            for ws in wb.worksheets:
                for row in ws.iter_rows():
                    for c in row:
                        if c.value not in (None, ""):
                            populated += 1
                            if populated >= _XLSX_MIN_CELLS:
                                break
                    if populated >= _XLSX_MIN_CELLS:
                        break
                if populated >= _XLSX_MIN_CELLS:
                    break
            if populated < _XLSX_MIN_CELLS:
                return IntegrityCheck(
                    ok=False,
                    reason="hollow_workbook",
                    detail=(
                        "The XLSX workbook has effectively no populated "
                        "cells. Likely cause: no table_data was supplied "
                        "and the content was empty. Pass table_data "
                        "(headers/rows or sheets) for spreadsheet output, "
                        "or use docx/pdf for narrative documents."
                    ),
                    measured_bytes=size,
                    measured_words=synthesis_word_count or 0,
                )
        # rationale: integrity backstop is best-effort — an unparseable-but-nonempty workbook should not crash the gate; the bytes floor already passed
        except Exception:
            pass

    return IntegrityCheck(
        ok=True,
        measured_bytes=size,
        measured_words=synthesis_word_count or 0,
    )


def count_words(text: str | None) -> int:
    """Cheap word-counter used by the legacy-renderer path when we
    don't have ``synthesis_result.total_words()``. Splits on
    whitespace and drops zero-length tokens so markdown punctuation
    doesn't inflate the count."""
    if not text:
        return 0
    return len([t for t in re.split(r"\s+", text) if t])
