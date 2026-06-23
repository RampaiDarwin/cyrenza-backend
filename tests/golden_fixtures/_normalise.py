"""Per-format byte-stream normalisation (T12.P4a).

Document formats smuggle nondeterminism into their byte output:

  * DOCX / PPTX / XLSX — zip archives with embedded
    ``/word/core.xml`` (or equivalent) that carries
    ``dc:created`` + ``dcterms:modified`` timestamps; ``rId``
    ordering that changes with chart ordering; ``docProps/app.xml``
    modification stamps.
  * PDF — ``/CreationDate``, ``/ModDate``, and ``/ID`` byte
    arrays vary per run.
  * HTML / Markdown / JSON / CSV / TXT — plain text; no
    normalisation needed (they are deterministic under fixed
    input).

This module is the single source of truth for the stripping rules.
Every characterisation-test comparison routes through
:func:`normalise` before hashing so a byte diff reflects a
semantic change, not a timestamp refresh.
"""

from __future__ import annotations

import io
import re
import zipfile


def normalise(fmt: str, data: bytes) -> bytes:
    """Return ``data`` with per-format nondeterminism stripped so
    re-rendering an unchanged fixture produces the same bytes.
    Unknown formats are returned unchanged."""
    if fmt in ("docx", "pptx", "xlsx"):
        return _normalise_ooxml(data)
    if fmt == "pdf":
        return _normalise_pdf(data)
    # markdown / html / json / csv / txt — already deterministic.
    return data


# --- OOXML (docx / pptx / xlsx) ---------------------------------

# Strip the dc:created + dcterms:modified + lastModifiedBy from
# core.xml. These are UTC timestamps that change on every render.
_OOXML_CREATED_RE = re.compile(
    rb'<dcterms:created[^>]*>[^<]+</dcterms:created>'
)
_OOXML_MODIFIED_RE = re.compile(
    rb'<dcterms:modified[^>]*>[^<]+</dcterms:modified>'
)
_OOXML_LAST_MOD_BY_RE = re.compile(
    rb'<cp:lastModifiedBy>[^<]+</cp:lastModifiedBy>'
)
_OOXML_REVISION_RE = re.compile(
    rb'<cp:revision>[^<]+</cp:revision>'
)
# app.xml has a TotalTime / Application / AppVersion that also
# drifts by minor version; strip defensively.
_OOXML_APP_TOTALTIME_RE = re.compile(
    rb'<TotalTime>[^<]+</TotalTime>'
)

# PPTX title + divider slides render ``date.today().isoformat()``
# directly into a text run (pptx_builder.py byline + divider date),
# so the slide body carries a YYYY-MM-DD that changes every day the
# test runs. The normaliser strips ``core.xml`` metadata timestamps
# but not in-body slide text, so this date is the one remaining
# source of time-varying byte drift in the pptx golden. We canonicalise
# any text run that is *exactly* a bare ISO date (``<a:t>2026-06-23</a:t>``).
# This is safe: across every shipped fixture the only bare-ISO-date
# text runs are the rendered today()-stamp — content dates (web-source
# published_at, statute dates, etc.) always appear inside a larger run
# (``[WEB:...:2026-04-18]`` / "April 18, 2026"), never as a standalone
# ``<a:t>`` date. Without this, re-blessing the pptx golden only passes
# on the day it was blessed and silently re-breaks the next day.
_OOXML_BODY_ISODATE_RE = re.compile(
    rb'<a:t>\d{4}-\d{2}-\d{2}</a:t>'
)


def _normalise_ooxml(data: bytes) -> bytes:
    """Rewrite a docx/pptx/xlsx zip archive with timestamps stripped
    from core.xml + app.xml. The archive structure is preserved
    (same file list, same per-file order); only the XML contents
    of the property files are rewritten."""
    try:
        inp = zipfile.ZipFile(io.BytesIO(data), mode="r")
    except zipfile.BadZipFile:
        # Not a valid OOXML — return unchanged so the test's byte
        # diff surfaces the real problem rather than a silent
        # normaliser failure.
        return data
    out = io.BytesIO()
    with zipfile.ZipFile(
        out, mode="w", compression=zipfile.ZIP_DEFLATED,
    ) as zout:
        for info in inp.infolist():
            raw = inp.read(info.filename)
            # Bare-ISO-date text runs (the rendered today()-stamp on
            # pptx title/divider slides) are time-varying body content;
            # canonicalise wherever they appear (slide parts, not core.xml).
            raw = _OOXML_BODY_ISODATE_RE.sub(
                b'<a:t>NORMALIZED-DATE</a:t>', raw,
            )
            if info.filename in ("docProps/core.xml", "docProps/app.xml"):
                raw = _OOXML_CREATED_RE.sub(
                    b'<dcterms:created xsi:type="dcterms:W3CDTF">NORMALIZED</dcterms:created>',
                    raw,
                )
                raw = _OOXML_MODIFIED_RE.sub(
                    b'<dcterms:modified xsi:type="dcterms:W3CDTF">NORMALIZED</dcterms:modified>',
                    raw,
                )
                raw = _OOXML_LAST_MOD_BY_RE.sub(
                    b'<cp:lastModifiedBy>NORMALIZED</cp:lastModifiedBy>',
                    raw,
                )
                raw = _OOXML_REVISION_RE.sub(
                    b'<cp:revision>1</cp:revision>', raw,
                )
                raw = _OOXML_APP_TOTALTIME_RE.sub(
                    b'<TotalTime>0</TotalTime>', raw,
                )
            # Zero the per-file mtime so the archive's central
            # directory byte order doesn't drift per render.
            new_info = zipfile.ZipInfo(
                filename=info.filename,
                date_time=(2024, 1, 1, 0, 0, 0),
            )
            new_info.compress_type = info.compress_type
            zout.writestr(new_info, raw)
    inp.close()
    return out.getvalue()


# --- PDF --------------------------------------------------------

# reportlab emits /CreationDate + /ModDate + /ID arrays that drift
# per render. Strip the date metadata and the ID array.
_PDF_CREATION_RE = re.compile(rb"/CreationDate \([^)]+\)")
_PDF_MOD_RE = re.compile(rb"/ModDate \([^)]+\)")
_PDF_ID_RE = re.compile(rb"/ID \[<[^>]+><[^>]+>\]")
_PDF_TRAILER_ID_RE = re.compile(
    rb"/ID\s*\[\s*<[a-fA-F0-9]+>\s*<[a-fA-F0-9]+>\s*\]"
)


def _normalise_pdf(data: bytes) -> bytes:
    """Replace reportlab's per-render timestamp + ID bytes with
    fixed placeholders so a re-render against the same spec
    produces byte-identical output after normalisation."""
    data = _PDF_CREATION_RE.sub(b"/CreationDate (D:NORMALIZED)", data)
    data = _PDF_MOD_RE.sub(b"/ModDate (D:NORMALIZED)", data)
    data = _PDF_TRAILER_ID_RE.sub(b"/ID [<NORMALIZED><NORMALIZED>]", data)
    data = _PDF_ID_RE.sub(b"/ID [<NORMALIZED><NORMALIZED>]", data)
    return data


__all__ = ["normalise"]
