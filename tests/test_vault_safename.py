"""Phase 7 vault remediation — B1 filename sanitisation tests.

Covers every attack class the audit called out plus the happy path and
a regression pin on the byte-length cap.
"""

from __future__ import annotations

import pytest

from cyrenza.vault.safename import (
    UnsafeFilenameError,
    content_disposition,
    sanitize_filename,
)

# ---------------------------------------------------------------------------
# Happy paths — must survive untouched
# ---------------------------------------------------------------------------


def test_plain_filename_passes_through():
    assert sanitize_filename("report.pdf") == "report.pdf"


def test_unicode_filename_preserved():
    assert sanitize_filename("Résumé_2026.docx") == "Résumé_2026.docx"


def test_dotted_filename_preserved():
    assert sanitize_filename("analysis.v2.final.xlsx") == "analysis.v2.final.xlsx"


def test_long_extension_preserved_when_under_cap():
    result = sanitize_filename("report.confidential")
    assert result == "report.confidential"


# ---------------------------------------------------------------------------
# Path traversal — every major separator convention
# ---------------------------------------------------------------------------


def test_posix_traversal_stripped():
    assert sanitize_filename("../../../etc/passwd") == "passwd"


def test_windows_traversal_stripped():
    assert sanitize_filename("..\\..\\..\\windows\\system32\\cmd.exe") == "cmd.exe"


def test_mixed_separator_traversal_stripped():
    assert sanitize_filename("a/b\\..\\c/d.txt") == "d.txt"


def test_unc_path_stripped():
    # UNC path \\?\C:\evil.exe should not reach the upload.
    assert sanitize_filename("\\\\?\\C:\\evil.exe") == "evil.exe"


def test_absolute_path_stripped():
    assert sanitize_filename("/etc/shadow") == "shadow"


def test_drive_prefix_stripped():
    assert sanitize_filename("C:Users/attacker/payload.zip") == "payload.zip"


# ---------------------------------------------------------------------------
# Byte-level injection — null bytes, control chars, BIDI overrides
# ---------------------------------------------------------------------------


def test_null_byte_stripped():
    # ``report\x00.exe`` used to bypass extension checks.
    assert sanitize_filename("report\x00.exe") == "report.exe"


def test_control_chars_stripped():
    assert sanitize_filename("a\x01b\x1fc.txt") == "abc.txt"


def test_rtl_override_stripped():
    # Classic disguise: report[U+202E]fdp.exe renders as reportexe.pdf.
    assert sanitize_filename("report\u202Efdp.exe") == "reportfdp.exe"


def test_zero_width_bidi_chars_stripped():
    assert sanitize_filename("a\u200eb\u200fc.txt") == "abc.txt"


# ---------------------------------------------------------------------------
# Unrecoverable inputs — must raise
# ---------------------------------------------------------------------------


def test_empty_string_rejected():
    with pytest.raises(UnsafeFilenameError):
        sanitize_filename("")


def test_whitespace_only_rejected():
    with pytest.raises(UnsafeFilenameError):
        sanitize_filename("   ")


def test_dots_only_rejected():
    with pytest.raises(UnsafeFilenameError):
        sanitize_filename("...")


def test_pure_traversal_rejected():
    # ``../`` alone reduces to empty via Step 3 then triggers the empty
    # check.
    with pytest.raises(UnsafeFilenameError):
        sanitize_filename("../")


def test_non_string_rejected():
    with pytest.raises(UnsafeFilenameError):
        sanitize_filename(b"bytes-not-str")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Windows reserved device names
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["CON.txt", "PRN.log", "AUX.data",
                                   "NUL.md", "COM1.bin", "LPT9.out"])
def test_windows_reserved_names_rejected(name):
    with pytest.raises(UnsafeFilenameError):
        sanitize_filename(name)


def test_lowercase_reserved_names_rejected():
    with pytest.raises(UnsafeFilenameError):
        sanitize_filename("con.txt")


def test_reserved_name_in_stem_only():
    # ``CONservative.pdf`` is fine — reserved check is on the exact stem.
    assert sanitize_filename("CONservative.pdf") == "CONservative.pdf"


# ---------------------------------------------------------------------------
# Byte-length cap — preserve extension, UTF-8 safe truncation
# ---------------------------------------------------------------------------


def test_over_length_truncated_preserving_extension():
    # 300-character stem + .pdf → truncated stem, .pdf preserved.
    long_name = ("a" * 300) + ".pdf"
    result = sanitize_filename(long_name)
    assert result.endswith(".pdf")
    assert len(result.encode("utf-8")) <= 255


def test_over_length_multibyte_safe():
    # Each emoji is 4 UTF-8 bytes. 100 emojis = 400 bytes → must truncate
    # without splitting a codepoint.
    long_name = ("😀" * 100) + ".txt"
    result = sanitize_filename(long_name)
    assert len(result.encode("utf-8")) <= 255
    # No mojibake replacement chars from a mid-byte split.
    assert "\ufffd" not in result


def test_pathological_extension_dropped():
    # ``report.<250 chars>`` — we can't preserve the extension if it's
    # longer than our budget, so drop it and keep as much of the stem
    # as possible.
    name = "report." + ("x" * 250)
    result = sanitize_filename(name)
    assert len(result.encode("utf-8")) <= 255


# ---------------------------------------------------------------------------
# Whitespace normalisation
# ---------------------------------------------------------------------------


def test_multiple_spaces_collapsed():
    assert sanitize_filename("a    b.txt") == "a b.txt"


def test_leading_trailing_whitespace_stripped():
    assert sanitize_filename("  report.pdf  ") == "report.pdf"


def test_tab_and_newline_stripped_as_control_chars():
    # Tab (0x09) and newline (0x0A) are control characters, stripped
    # BEFORE whitespace collapsing. Safer than collapsing to space —
    # tabs/newlines in filenames are never legitimate.
    assert sanitize_filename("a\tb\nc.txt") == "abc.txt"


def test_content_disposition_preserves_unicode_without_invalid_header_bytes():
    header = content_disposition("attachment", "Q2 Update — Résumé.pdf")

    assert 'filename="Q2 Update  Resume.pdf"' in header
    assert "filename*=UTF-8''Q2%20Update%20%E2%80%94%20R%C3%A9sum%C3%A9.pdf" in header
    header.encode("latin-1")


def test_content_disposition_neutralises_quoted_filename_fallback():
    header = content_disposition("inline", 'Borrower "Final".pdf')

    assert 'filename="Borrower \'Final\'.pdf"' in header
    assert "%22Final%22" in header
