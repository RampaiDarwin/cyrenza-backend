"""T12.P7 — content-driven format suggestion + optional-section picker.

Two helpers consumed by ``create_artifact.execute``:

  * :func:`suggest_better_format` looks at the artifact request
    (format + findings + table_data + charts) and returns a
    ``{from, to, reason}`` tuple when a different format would
    render the content better than the one the caller chose.
    The suggestion surfaces via ``ToolResult.data.format_suggestion``;
    the FE offers a one-click re-render, no silent format swap.

  * :func:`pick_optional_sections` filters a resolved template's
    optional (``required=False``) sections down to the set whose
    heuristic keywords match the findings content. Required
    sections always render; the optional set shrinks when the
    findings don't warrant them.

Both helpers are deterministic — no LLM call. Per D6, the heuristic
is the shipping answer; LLM promotion waits on measured data
showing the heuristic's false-negative rate is unacceptably high.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class FormatSuggestion:
    from_format: str
    to_format: str
    reason: str

    def as_dict(self) -> dict[str, str]:
        return {
            "from": self.from_format,
            "to": self.to_format,
            "reason": self.reason,
        }


# Thresholds tuned so the suggestion fires on content shapes that
# really warrant a different renderer. Loose thresholds produce
# chatty suggestions the FE would train users to ignore; tight
# thresholds miss the real mismatches. These three cover the
# overwhelming majority of misfits without flooding the FE.
_TABLE_ROWS_THRESHOLD_FOR_XLSX = 20
_CHART_COUNT_THRESHOLD_FOR_PPTX = 3


def suggest_better_format(
    *,
    current_format: str,
    findings: dict[str, Any] | None,
    table_data: dict[str, Any] | None,
    charts: list[dict[str, Any]] | None,
) -> FormatSuggestion | None:
    """Return a format suggestion or None if the current format is
    fine. Three rules, deliberately few so the FE banner stays rare.

      1. Table-heavy content → xlsx. If table_data has > 20 rows and
         the caller asked for a text format, the table won't page
         well in DOCX/PDF; xlsx is the right output.
      2. Chart-heavy content → pptx companion. ≥ 3 charts on a
         DOCX or PDF usually read as disjointed figures; pptx
         spreads them across slides cleanly.
      3. Text-only findings → xlsx is wrong. No tables AND the
         caller chose xlsx → suggest docx.
    """
    current = (current_format or "").lower()
    findings = findings or {}
    charts = charts or []

    # Rule 1 — table-heavy → xlsx.
    if table_data:
        rows = table_data.get("rows") or []
        if (
            len(rows) > _TABLE_ROWS_THRESHOLD_FOR_XLSX
            and current in {"docx", "pdf", "markdown", "html", "txt"}
        ):
            return FormatSuggestion(
                from_format=current,
                to_format="xlsx",
                reason=(
                    f"{len(rows)} table rows don't page well in "
                    f"{current}; xlsx handles the volume cleanly."
                ),
            )

    # Rule 2 — chart-heavy → pptx companion.
    if (
        len(charts) >= _CHART_COUNT_THRESHOLD_FOR_PPTX
        and current in {"docx", "pdf"}
    ):
        return FormatSuggestion(
            from_format=current,
            to_format="pptx",
            reason=(
                f"{len(charts)} charts render as disjointed figures "
                f"in {current}; pptx lays one chart per slide."
            ),
        )

    # Rule 3 — empty table_data + xlsx → text format.
    if current == "xlsx":
        has_tables = bool(
            (table_data or {}).get("rows")
            or findings.get("tables")
        )
        has_text = bool(
            findings.get("key_metrics")
            or findings.get("risks")
            or findings.get("recommendations")
        )
        if not has_tables and has_text:
            return FormatSuggestion(
                from_format=current,
                to_format="docx",
                reason=(
                    "The findings are narrative (metrics / risks / "
                    "recommendations) without tabular data — docx "
                    "fits better than a blank spreadsheet."
                ),
            )
    return None


# ---------------------------------------------------------------------------
# Optional-section selection
# ---------------------------------------------------------------------------


# Heading-keyword → findings-bucket map. When a findings bucket is
# non-empty, optional sections whose normalised heading contains any
# of the mapped keywords get included. Keywords are substring-matched
# against the lowered heading so the map stays short.
_OPTIONAL_KEYWORD_TO_BUCKET: dict[str, tuple[str, ...]] = {
    "risk": ("risks", "risk_assessment"),
    "mitig": ("risks", "risk_assessment"),
    "recommend": ("recommendations",),
    "action": ("recommendations",),
    "next step": ("recommendations",),
    "assumption": ("assumptions",),
    "table": ("tables",),
    "compar": ("comparisons",),
    "benchmark": ("comparisons", "key_metrics"),
    "methodology": ("data_sources", "assumptions"),
    "appendix": ("extras",),
    "regulat": ("extras", "assumptions"),
    "legal": ("extras",),
}


def pick_optional_sections(
    template_sections: list,
    findings: dict[str, Any] | None,
) -> list:
    """Filter a template's optional sections based on findings
    content. Returns a new list containing all required sections +
    the subset of optional sections whose heading keywords match a
    non-empty findings bucket.

    ``template_sections`` is a list of SectionSpec-like objects
    (each with ``heading: str`` and ``required: bool``). The
    filter is non-destructive — the input list is unmodified.

    When no optional sections are present in the template, returns
    the list unchanged. When findings is None/empty, returns only
    the required sections (no optional content without source data
    to back it).
    """
    if not template_sections:
        return list(template_sections)
    findings = findings or {}

    required = [
        s for s in template_sections
        if getattr(s, "required", True)
    ]
    optional = [
        s for s in template_sections
        if not getattr(s, "required", True)
    ]
    if not optional:
        return list(template_sections)

    present_buckets: set[str] = {
        k for k, v in findings.items() if v
    }

    selected_optional = []
    for sec in optional:
        heading_low = (getattr(sec, "heading", "") or "").lower()
        matched = False
        for keyword, buckets in _OPTIONAL_KEYWORD_TO_BUCKET.items():
            if keyword not in heading_low:
                continue
            if any(b in present_buckets for b in buckets):
                matched = True
                break
        if matched:
            selected_optional.append(sec)

    # Preserve the original order so the resolver's ordering
    # intent is respected.
    selected_set = set(id(s) for s in (required + selected_optional))
    return [s for s in template_sections if id(s) in selected_set]


__all__ = [
    "FormatSuggestion",
    "pick_optional_sections",
    "suggest_better_format",
]
