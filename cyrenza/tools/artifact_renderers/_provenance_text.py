"""Shared provenance text-pass for non-rich renderers (Tranche 10 10B).

DOCX + PDF both currently delegate to the legacy markdown→docx /
markdown→pdf builders that don't natively support footnote primitives.
For T10 we get the citation visibility win by:

1. Replacing every ``[PROV:...]`` marker with a compact ``[N]``
   superscript-style ref.
2. Appending a ``Sources`` section that lists every cited source
   with its short ref + chunk_id + source_file_id + page.

Native DOCX footnote objects + PDF clickable anchors land in T11.
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.provenance import (
    ProvenanceRecord, parse_provenance, replace_markers,
)


def apply_provenance_text_pass(
    text: str, *, render_format: str = "unknown",
) -> str:
    """Return ``text`` with markers replaced + a Sources section
    appended. No-op when no markers are found.

    ``render_format`` is forwarded to :func:`replace_markers` for the
    orphan-marker counter label (Remediation A1). Callers should pass
    their own format (``docx`` / ``pdf``)."""
    if not text:
        return text
    pmap = parse_provenance(text)
    if not pmap.records:
        return text

    def _short(rec: ProvenanceRecord) -> str:
        return f"[{rec.short_ref()}]"

    body = replace_markers(
        text, pmap, formatter=_short, render_format=render_format,
    )
    sources_lines = [
        "",
        "## Sources",
        "",
    ] + [
        f"[{rec.short_ref()}] source_file_id={rec.source_file_id}, "
        f"chunk_id={rec.chunk_id}, page={rec.page}"
        for rec in pmap.records
    ]
    return body + "\n" + "\n".join(sources_lines)
