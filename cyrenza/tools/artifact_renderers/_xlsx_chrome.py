"""openpyxl primitives for partner / CFO-grade XLSX output (Phase G.4,
2026-05-16).

The pre-G.4 ``_create_xlsx`` was 200 lines that handled a single
``(headers, rows)`` table shape with hard-coded blue headers, ad-hoc
number-format detection from string prefixes, and no model-shape
awareness at all. CFO-quality models need:

  * a multi-sheet architecture (Cover / Assumptions / Inputs /
    Calculations / Output / Sources),
  * locale-aware date and currency formatting (de / fr / ja vs. en),
  * conditional formatting (colour scales / data bars / icon sets),
  * named ranges + formal Excel Tables that survive copy-paste,
  * print setup (fit-to-page, repeat title rows, page header /
    footer with sheet name + Page X of Y),
  * data validation dropdowns on input cells,
  * citation markers preserved as cell comments rather than stripped,
  * cross-sheet hyperlinks (Cover ↔ each sheet),
  * column grouping / outlining for quarterly-under-yearly columns,
  * tenant branding (primary colour for headers + tab strips).

Design notes:

  * ``XlsxChrome`` is a pure helper — no I/O, no class state across
    workbooks. Every operation takes the workbook (or worksheet) it
    should mutate as an arg. This keeps the helper testable per
    primitive and keeps ``_create_xlsx`` orchestration linear.
  * Locale lookups go through
    ``cyrenza.tools.artifact_synthesis.locale_dictionaries`` to stay
    consistent with the DOCX / PDF / PPTX cross-format polish.
  * Date detection runs once per cell at coercion time; the recognised
    formats are ISO-8601 (``YYYY-MM-DD``), US (``MM/DD/YYYY``), and
    European (``DD/MM/YYYY`` / ``DD.MM.YYYY``). Coerced cells get a
    locale-correct ``number_format`` so the workbook reads correctly
    in any Excel installation.
  * Citation markers are extracted via the same
    ``MARKER_REGISTRY`` other renderers use; the body text is
    stripped and the original marker reappears as a yellow cell
    comment with the source detail (chunk_id, url_hash, etc.). The
    comment's author is "Cyrenza" so reviewers can filter on it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

# ---------------------------------------------------------------------------
# Locale-aware number / date formats.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LocaleFormats:
    """Locale-specific number-format strings for openpyxl.

    Excel ``number_format`` strings vary in:

      * decimal separator (``.`` vs ``,``),
      * thousand separator (``,`` vs ``.`` vs space),
      * date order (``YYYY-MM-DD`` vs ``MM/DD/YYYY`` vs ``DD.MM.YYYY``),
      * currency symbol placement (prefix vs suffix).

    The locale dictionary modules ship the symbols; this struct maps
    them onto openpyxl-ready format strings.
    """
    date_format: str
    currency_format: str
    integer_format: str
    decimal_format: str
    percent_format: str
    decimal_sep: str
    thousand_sep: str


_LOCALE_FALLBACK = LocaleFormats(
    date_format="yyyy-mm-dd",
    currency_format='"$"#,##0.00',
    integer_format="#,##0",
    decimal_format="#,##0.00",
    percent_format="0.0%",
    decimal_sep=".",
    thousand_sep=",",
)


def locale_formats(locale: str | None) -> LocaleFormats:
    """Return :class:`LocaleFormats` for the given locale code.

    Recognises the seven shipped locales (``en`` / ``de`` / ``es`` /
    ``fr`` / ``ja`` / ``pt`` / ``zh``). Anything else falls back to
    English. The mapping uses openpyxl format-string vocabulary so
    every entry is a string you can hand straight to
    ``cell.number_format``.
    """
    code = (locale or "en").strip().lower()[:2]
    if code in ("en",):
        return _LOCALE_FALLBACK
    if code in ("de",):
        return LocaleFormats(
            date_format="dd.mm.yyyy",
            currency_format='#,##0.00 "€"',
            integer_format="#,##0",
            decimal_format="#,##0.00",
            percent_format="0,0%",
            decimal_sep=",",
            thousand_sep=".",
        )
    if code in ("fr",):
        return LocaleFormats(
            date_format="dd/mm/yyyy",
            currency_format='#,##0.00 "€"',
            integer_format="#,##0",
            decimal_format="#,##0.00",
            percent_format="0,0%",
            decimal_sep=",",
            thousand_sep=" ",
        )
    if code in ("es",):
        return LocaleFormats(
            date_format="dd/mm/yyyy",
            currency_format='#,##0.00 "€"',
            integer_format="#,##0",
            decimal_format="#,##0.00",
            percent_format="0,0%",
            decimal_sep=",",
            thousand_sep=".",
        )
    if code in ("pt",):
        return LocaleFormats(
            date_format="dd/mm/yyyy",
            currency_format='"R$ "#,##0.00',
            integer_format="#,##0",
            decimal_format="#,##0.00",
            percent_format="0,0%",
            decimal_sep=",",
            thousand_sep=".",
        )
    if code in ("ja",):
        return LocaleFormats(
            date_format="yyyy/mm/dd",
            currency_format='"¥"#,##0',
            integer_format="#,##0",
            decimal_format="#,##0.00",
            percent_format="0.0%",
            decimal_sep=".",
            thousand_sep=",",
        )
    if code in ("zh",):
        return LocaleFormats(
            date_format="yyyy/m/d",
            currency_format='"¥"#,##0.00',
            integer_format="#,##0",
            decimal_format="#,##0.00",
            percent_format="0.0%",
            decimal_sep=".",
            thousand_sep=",",
        )
    return _LOCALE_FALLBACK


# ---------------------------------------------------------------------------
# Date + numeric coercion.
# ---------------------------------------------------------------------------


_DATE_RE_ISO = re.compile(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$")
_DATE_RE_US = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$")
_DATE_RE_EU = re.compile(r"^\s*(\d{1,2})[./](\d{1,2})[./](\d{4})\s*$")


def coerce_date(value: str, *, prefer_european: bool = False) -> date | None:
    """Try ISO / US / European date patterns; return a ``datetime.date``
    on match or ``None`` when no pattern fits.

    The ambiguity case is the M/D vs D/M order — ``03/04/2026`` is
    March 4 in the US and April 3 in Europe. ``prefer_european``
    drives that choice; default ``False`` matches the ISO + US
    biases of the existing renderer.
    """
    if not isinstance(value, str):
        return None
    m = _DATE_RE_ISO.match(value)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    if prefer_european:
        m = _DATE_RE_EU.match(value)
        if m:
            try:
                return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            except ValueError:
                return None
    m = _DATE_RE_US.match(value)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    return None


_CURRENCY_PREFIX = ("$", "€", "£", "¥", "₹", "R$")


def coerce_numeric(value: Any) -> tuple[Any, str | None]:
    """Coerce a cell value to its native type for Excel.

    Returns a ``(coerced_value, detected_format_kind)`` tuple. The
    kind is one of ``"currency"`` / ``"percent"`` / ``"integer"`` /
    ``"decimal"`` / ``None`` and drives the caller's choice of
    ``number_format`` (locale-aware). Pre-G.4 the renderer guessed
    a format from the original string; G.4 returns the *kind* so the
    caller can apply a locale-correct format string instead.
    """
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and value != int(value):
            return value, "decimal"
        return value, "integer"
    if not isinstance(value, str):
        return value, None
    v = value.strip()
    if not v:
        return value, None
    # Formula passthrough.
    if v.startswith("="):
        return v, None
    # Currency prefix.
    for sym in _CURRENCY_PREFIX:
        if v.startswith(sym):
            tail = v[len(sym):].strip().replace(",", "").replace(" ", "")
            try:
                return float(tail), "currency"
            except ValueError:
                return value, None
    # ZAR-style "R1,234" prefix — only when followed by a digit.
    if v.startswith("R") and len(v) > 1 and (v[1].isdigit() or v[1] == " "):
        tail = v[1:].strip().replace(",", "").replace(" ", "")
        try:
            return float(tail), "currency"
        except ValueError:
            return value, None
    # Percent suffix.
    if v.endswith("%"):
        try:
            return float(v[:-1].strip()) / 100.0, "percent"
        except ValueError:
            return value, None
    # Plain number, with thousand separators.
    cleaned = v.replace(",", "")
    try:
        if "." in cleaned:
            return float(cleaned), "decimal"
        return int(cleaned), "integer"
    except ValueError:
        return value, None


def number_format_for(kind: str | None, fmt: LocaleFormats) -> str | None:
    """Pick the locale-aware ``number_format`` string for a kind tag."""
    if kind == "currency":
        return fmt.currency_format
    if kind == "percent":
        return fmt.percent_format
    if kind == "integer":
        return fmt.integer_format
    if kind == "decimal":
        return fmt.decimal_format
    return None


# ---------------------------------------------------------------------------
# Deterministic totals row (live =SUM formulas).
# ---------------------------------------------------------------------------

_SUMMABLE_KINDS = frozenset({"currency", "integer", "decimal"})

# Header fragments that mark a numeric column as NON-additive: summing a
# column of years, rates, ratios, %s, or per-unit metrics yields a
# meaningless total, so these are never summed even when the cells parse
# as numbers. CRE-aware (WALT / LTV / DSCR / cap rate / occupancy / /sqm).
_NON_ADDITIVE_HEADER_HINTS = (
    "year", "date", "rate", "ratio", "%", "percent", "cap rate", "caprate",
    "yield", "occupanc", "escalation", "/sqm", "per sqm", "per sq ", "psf",
    "walt", "wault", "ltv", "dscr", "icr", "irr", " multiple", "margin",
    "identifier",
)
_NON_ADDITIVE_HEADER_EXACT = frozenset({"id", "no", "no.", "#", "yr"})


def _header_is_additive(header: Any) -> bool:
    """True unless the header reads as a non-additive metric (a column of
    years / rates / ratios / per-unit values that must never be summed)."""
    h = str(header or "").strip().lower()
    if h in _NON_ADDITIVE_HEADER_EXACT:
        return False
    return not any(hint in h for hint in _NON_ADDITIVE_HEADER_HINTS)


def compute_totals_row(
    headers: list[Any],
    rows: list[list[Any]],
    *,
    first_data_row: int = 2,
) -> list[tuple[Any, str | None]] | None:
    """Build a deterministic totals row of live ``=SUM(...)`` formulas.

    Returns a list of ``(value, kind)`` tuples aligned to ``headers``:

      * a summable numeric column → ``("=SUM(B2:B7)", kind)`` where ``kind``
        (currency / decimal / integer) drives the cell's number format;
      * the first (label) column → ``("Total", None)`` unless it is itself
        summable;
      * every other column → ``("", None)``.

    A column is summed only when (a) its header is additive — see
    :func:`_header_is_additive`, which excludes years / rates / ratios /
    per-unit metrics — and (b) the majority of its non-empty body cells
    coerce to a currency / integer / decimal number. Returns ``None`` when
    no column qualifies, so callers never append a pointless all-blank
    total row (Cover / Sources sheets stay untouched).

    Deterministic and model-independent: it operates on whatever rows the
    pipeline already produced, so a static value dump becomes a live
    workbook even when the underlying model never emits a formula itself.
    """
    from openpyxl.utils import get_column_letter

    if not headers or not rows:
        return None
    n_cols = len(headers)
    last_data_row = first_data_row + len(rows) - 1

    summable: list[str | None] = [None] * n_cols  # per-column dominant kind
    for col in range(n_cols):
        if col < len(headers) and not _header_is_additive(headers[col]):
            continue
        non_empty = 0
        numeric = 0
        kinds: dict[str, int] = {}
        for row in rows:
            if col >= len(row):
                continue
            cell = row[col]
            if cell is None or (isinstance(cell, str) and not cell.strip()):
                continue
            non_empty += 1
            _coerced, kind = coerce_numeric(cell)
            if kind in _SUMMABLE_KINDS:
                numeric += 1
                kinds[kind] = kinds.get(kind, 0) + 1
        # Majority of non-empty cells must be summable-numeric.
        if non_empty and numeric > 0 and numeric * 2 >= non_empty:
            for pref in ("currency", "decimal", "integer"):
                if pref in kinds:
                    summable[col] = pref
                    break

    if not any(summable):
        return None

    out: list[tuple[Any, str | None]] = []
    for col in range(n_cols):
        kind = summable[col]
        if kind is not None:
            letter = get_column_letter(col + 1)
            out.append(
                (f"=SUM({letter}{first_data_row}:{letter}{last_data_row})", kind),
            )
        elif col == 0:
            out.append(("Total", None))
        else:
            out.append(("", None))
    return out


# ---------------------------------------------------------------------------
# Cell-comment citation extraction.
# ---------------------------------------------------------------------------


def extract_citation_markers(text: str) -> tuple[str, list[str]]:
    """Strip every registered citation marker from ``text`` and
    return ``(stripped, markers)``.

    The markers list preserves the original tokens (``[PROV:abc:def:1]``,
    ``[WEB:hash:reuters.com:2026-05-01]``, etc.) so the caller can
    attach them to the cell as a comment. Pre-G.4 these tokens were
    stripped + discarded; the citation history lived only in the
    artifact_provenance rows, not on the cell itself.
    """
    if not isinstance(text, str) or not text:
        return text, []
    from cyrenza.tools.artifact_synthesis.provenance import (
        FLAG_RE,
        MARKER_REGISTRY,
    )

    markers: list[str] = []
    out = text
    for marker_type in MARKER_REGISTRY:
        for match in marker_type.regex.finditer(out):
            markers.append(match.group(0))
        out = marker_type.regex.sub("", out)

    # 2026-06-11 — uncertainty flags get the same professional treatment
    # in workbook cells the other formats already have: the raw bracket
    # token never ships. "[ESTIMATE]" → " (est.)", "[ASSUMPTION: basis]"
    # → " (assumption)", "[UNVERIFIED]" → " (unverified)"; the full flag
    # token joins the cell comment alongside citations so a reviewer can
    # read the basis on hover.
    def _flag_sub(m) -> str:
        inner = m.group(0)[1:-1].strip().upper()
        if inner.startswith("ASSUMPTION"):
            return " (assumption)"
        if inner == "UNVERIFIED":
            return " (unverified)"
        return " (est.)"

    for match in FLAG_RE.finditer(out):
        markers.append(match.group(0))
    out = FLAG_RE.sub(_flag_sub, out)
    out = " ".join(out.split())
    return out.strip(), markers


def apply_citation_comment(cell: Any, markers: Iterable[str]) -> None:
    """Attach the citation markers as a yellow cell comment on
    ``cell``. No-op when the markers list is empty.

    The comment author is ``Cyrenza`` so reviewers can filter on it
    via Excel's comment review feature.
    """
    from openpyxl.comments import Comment

    lines = list(markers)
    if not lines:
        return
    text = "Citations:\n" + "\n".join(lines)
    cell.comment = Comment(text, "Cyrenza")


# ---------------------------------------------------------------------------
# Formal Excel Tables (TableStyleInfo).
# ---------------------------------------------------------------------------


def make_formal_table(
    worksheet: Any,
    *,
    display_name: str,
    ref: str,
    style: str = "TableStyleMedium2",
) -> Any | None:
    """Attach a formal Excel Table over ``ref`` on ``worksheet``.

    A formal Table gives the data the structured-reference treatment
    (``=Table1[@Revenue]`` etc.) and the banded-row styling Excel
    expects. ``display_name`` must be a unique workbook-wide
    identifier — collisions cause Excel to silently drop the table on
    open. We sanitise it to alphanumeric + underscore and prefix
    with ``tbl_`` for namespace safety.
    """
    from openpyxl.worksheet.table import Table, TableStyleInfo

    safe_name = re.sub(r"[^A-Za-z0-9_]", "_", display_name).strip("_") or "Table"
    safe_name = f"tbl_{safe_name}"[:255]
    try:
        tbl = Table(displayName=safe_name, ref=ref)
        tbl.tableStyleInfo = TableStyleInfo(
            name=style, showFirstColumn=False, showLastColumn=False,
            showRowStripes=True, showColumnStripes=False,
        )
        worksheet.add_table(tbl)
        return tbl
    # rationale: openpyxl raises on dup names; the caller's batch
    # write already produced cell data, the table is decorative.
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Conditional formatting helpers.
# ---------------------------------------------------------------------------


def apply_color_scale(
    worksheet: Any,
    *,
    range_ref: str,
    start_color: str = "F8696B",
    mid_color: str | None = "FFEB84",
    end_color: str = "63BE7B",
) -> None:
    """Apply a 2- or 3-stop colour scale over ``range_ref``.

    Used on KPI / output columns where red = bad, green = good. The
    middle stop is optional; passing ``mid_color=None`` produces a
    2-stop scale (binary good/bad). All colours are 6-digit hex
    without the ``#`` prefix to match openpyxl's API.
    """
    from openpyxl.formatting.rule import ColorScaleRule

    if mid_color is None:
        rule = ColorScaleRule(
            start_type="min", start_color=start_color,
            end_type="max", end_color=end_color,
        )
    else:
        rule = ColorScaleRule(
            start_type="min", start_color=start_color,
            mid_type="percentile", mid_value=50, mid_color=mid_color,
            end_type="max", end_color=end_color,
        )
    worksheet.conditional_formatting.add(range_ref, rule)


def apply_data_bars(
    worksheet: Any,
    *,
    range_ref: str,
    color: str = "638EC6",
) -> None:
    """Apply a DataBarRule over ``range_ref``. Useful on revenue /
    spend columns where the magnitude itself is the takeaway."""
    from openpyxl.formatting.rule import DataBarRule

    rule = DataBarRule(
        start_type="min", end_type="max",
        color=color, showValue=True,
    )
    worksheet.conditional_formatting.add(range_ref, rule)


# ---------------------------------------------------------------------------
# Page setup + print configuration.
# ---------------------------------------------------------------------------


def apply_print_setup(
    worksheet: Any,
    *,
    orientation: str = "landscape",
    fit_to_page: bool = True,
    print_title_rows: str | None = "1:1",
    header_left: str = "",
    header_center: str = "&\"Calibri,Bold\"&14 &A",  # sheet name
    header_right: str = "",
    footer_left: str = "",
    footer_center: str = "Page &P of &N",
    footer_right: str = "&D",  # date
    margins: tuple[float, float, float, float] = (0.7, 0.7, 0.75, 0.75),
) -> None:
    """Apply a sensible print layout: fit-to-page landscape, repeat
    title row on every page, page-N-of-M footer.

    ``margins`` is ``(left, right, top, bottom)`` in inches.
    """
    try:
        worksheet.page_setup.orientation = orientation
        if fit_to_page:
            worksheet.page_setup.fitToWidth = 1
            worksheet.page_setup.fitToHeight = 0
            worksheet.sheet_properties.pageSetUpPr.fitToPage = True
        if print_title_rows:
            worksheet.print_title_rows = print_title_rows
        # openpyxl HeaderFooterItem serialises ONLY when at least one
        # non-text attribute is set alongside the text — setting just
        # ``.text`` round-trips as None. We set font + size on every
        # populated section so the round-trip preserves the payload.
        _set_hf_part(worksheet.oddHeader.left, header_left)
        _set_hf_part(worksheet.oddHeader.center, header_center)
        _set_hf_part(worksheet.oddHeader.right, header_right)
        _set_hf_part(worksheet.oddFooter.left, footer_left)
        _set_hf_part(worksheet.oddFooter.center, footer_center)
        _set_hf_part(worksheet.oddFooter.right, footer_right)
        worksheet.page_margins.left = margins[0]
        worksheet.page_margins.right = margins[1]
        worksheet.page_margins.top = margins[2]
        worksheet.page_margins.bottom = margins[3]
    # rationale: print-setup is decorative — failure to attach a header
    # shouldn't blow up the workbook write.
    except Exception:
        return


def _set_hf_part(part: Any, text: str) -> None:
    """Helper for :func:`apply_print_setup` — sets a header / footer
    section's text + font + size so the openpyxl serialiser keeps the
    payload across a save / reload cycle.

    A bare ``part.text = "..."`` round-trips as None because openpyxl
    flags the section as "default" when no font / size attributes
    are present. Setting size = 10 + font = Calibri marks the section
    as user-modified so the writer emits it.
    """
    if not text:
        return
    part.text = text
    part.size = 10
    part.font = "Calibri"


# ---------------------------------------------------------------------------
# Data validation dropdowns.
# ---------------------------------------------------------------------------


def apply_dropdown(
    worksheet: Any,
    *,
    cell_range: str,
    options: list[str],
    prompt: str | None = None,
    error_title: str | None = None,
) -> None:
    """Attach an Excel data-validation dropdown over ``cell_range`` with
    ``options`` as the allowed values.

    ``options`` are joined into a comma-separated list per the
    openpyxl convention (``"yes,no,maybe"``). Strings with embedded
    commas need an alternate path; that's intentionally out of scope
    here (CFO inputs rarely have commas in the value).
    """
    from openpyxl.worksheet.datavalidation import DataValidation

    if not options:
        return
    safe_opts = [o.replace('"', "").replace(",", " ") for o in options]
    formula = '"' + ",".join(safe_opts) + '"'
    dv = DataValidation(
        type="list", formula1=formula, allow_blank=True,
        showDropDown=False,
    )
    if prompt:
        dv.prompt = prompt
        dv.promptTitle = "Allowed values"
        dv.showInputMessage = True
    if error_title:
        dv.errorTitle = error_title
        dv.showErrorMessage = True
    dv.add(cell_range)
    worksheet.add_data_validation(dv)


# ---------------------------------------------------------------------------
# Named ranges.
# ---------------------------------------------------------------------------


def add_named_range(
    workbook: Any,
    *,
    name: str,
    sheet_name: str,
    cell_range: str,
) -> None:
    """Attach a workbook-scoped named range pointing at
    ``sheet_name!cell_range``.

    Name must match Excel's identifier rules: starts with a letter,
    no spaces, no Excel-reserved words. We do minimal sanitisation;
    a clashing name silently no-ops via the openpyxl API.
    """
    from openpyxl.workbook.defined_name import DefinedName

    safe = re.sub(r"[^A-Za-z0-9_]", "_", name).strip("_") or "Range"
    safe = re.sub(r"^[^A-Za-z]+", "n_", safe)[:255]
    ref = f"'{sheet_name}'!{cell_range}"
    try:
        workbook.defined_names[safe] = DefinedName(name=safe, attr_text=ref)
    # rationale: defined-name collisions are best-effort — already-existing
    # name keeps its prior pointer; user can re-author.
    except Exception:
        return


# ---------------------------------------------------------------------------
# Hyperlinks (internal cross-sheet + external).
# ---------------------------------------------------------------------------


def set_internal_hyperlink(
    cell: Any, *, target_sheet: str, target_cell: str = "A1",
    display_text: str | None = None,
) -> None:
    """Make ``cell`` a clickable jump to ``target_sheet!target_cell``.

    Visual cue: blue underlined font. Excel's ``Hyperlink`` style
    isn't reliably available on every template, so we set the font
    directly.
    """
    from openpyxl.styles import Font

    if display_text is not None:
        cell.value = display_text
    cell.hyperlink = f"#'{target_sheet}'!{target_cell}"
    cell.font = Font(
        color="1A73E8", underline="single",
        name=cell.font.name or "Calibri",
        size=cell.font.size or 11,
    )


# ---------------------------------------------------------------------------
# Column grouping (outline).
# ---------------------------------------------------------------------------


def group_columns(
    worksheet: Any,
    *,
    start_col: str,
    end_col: str,
    level: int = 1,
    hidden: bool = False,
) -> None:
    """Group columns ``start_col``..``end_col`` into an outline at
    ``level``. Used for quarterly columns under a yearly heading."""
    try:
        worksheet.column_dimensions.group(
            start_col, end_col, outline_level=level, hidden=hidden,
        )
    # rationale: outline grouping is best-effort decoration; on
    # malformed range we drop the group silently.
    except Exception:
        return


__all__ = [
    "LocaleFormats",
    "add_named_range",
    "apply_citation_comment",
    "apply_color_scale",
    "apply_data_bars",
    "apply_dropdown",
    "apply_print_setup",
    "coerce_date",
    "coerce_numeric",
    "extract_citation_markers",
    "group_columns",
    "locale_formats",
    "make_formal_table",
    "number_format_for",
    "set_internal_hyperlink",
]
