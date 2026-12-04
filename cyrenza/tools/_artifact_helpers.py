"""Pure helpers + tabular renderers extracted from create_artifact.py
(Remediation Phase 7 / B6 partial).

The Phase 7 plan originally proposed splitting ``create_artifact.py``
into six sibling modules. The full split requires characterisation
tests for the DOCX / PDF / PPTX renderers (byte-equality pre- and
post-split) which exceed the scope of this PR. This file takes the
low-risk half of the split: pure helpers and the tabular renderers
(XLSX, CSV, JSON) — all of which are self-contained pure functions
of their inputs, with existing test coverage that exercises them
end-to-end.

After this extract:
  * create_artifact.py is ~450 lines smaller.
  * All external callers keep working via a re-export line inside
    create_artifact.py — ``from cyrenza.tools._artifact_helpers
    import *`` hoists every function back into the old module
    namespace, so ``cyrenza.tools.create_artifact._create_xlsx`` and
    ``_should_run_synthesis`` stay callable by their historical paths.

Anything requiring careful byte-diff validation (the large DOCX /
PDF / PPTX builders, the inline synthesis orchestrator) stays in
create_artifact.py for a follow-up PR that lands alongside
characterisation tests.
"""

from __future__ import annotations

import io
import json
from typing import Any

# ---------------------------------------------------------------------------
# Synthesis routing helper
# ---------------------------------------------------------------------------


def _should_run_synthesis(args: dict[str, Any]) -> bool:
    """Decide whether to route this call through the synthesis engine.

    We synthesize when ANY of the following is true:
      * The caller supplied structured findings
      * The caller supplied an artifact_type or audience (signals intent)
      * Neither explicit content NOR hand-authored sections were provided
        (the legacy "just reformat my chat" path is exactly what synthesis
        replaces — so we route it through the engine with the narrative
        as the agent's chat and an empty findings dict)

    We SKIP synthesis when:
      * The caller supplied an explicit `sections` list (they want hand
        authoring; we respect it — that bypass is documented in the schema)
      * The caller supplied explicit `content` AND explicit `sections`
        (same — hand-authored)
    """
    # Hand-authored sections — respect the opt-out.
    raw_sections = args.get("sections")
    if isinstance(raw_sections, list) and raw_sections:
        return False

    # Findings present → synthesize.
    findings = args.get("findings")
    if isinstance(findings, dict) and findings:
        return True

    # Explicit intent signals → synthesize.
    if args.get("artifact_type") or args.get("audience"):
        return True

    # Default: legacy call with just title/format. Route through synthesis
    # anyway — this is the duplication fix. The engine uses the agent's chat
    # as narrative and the empty findings bucket degrades to a generic
    # report template.
    return True


# ---------------------------------------------------------------------------
# Legacy markdown splitter (used by the PPTX legacy path)
# ---------------------------------------------------------------------------


def _legacy_split_markdown(content: str) -> list[tuple[str, str]]:
    """Split a markdown blob into (heading, body) tuples using ## / # as the
    split boundary. Used only by the legacy PPTX path where no structured
    sections list was supplied (e.g. very old callers that bypass the Phase 1
    synthesis engine)."""
    if not content or not content.strip():
        return [("", "")]
    import re as _re
    parts = _re.split(r"(?m)^(#{1,2})\s+(.+)$", content)
    # parts shape: [pre, '##', 'title', body, '##', 'title', body, ...]
    blocks: list[tuple[str, str]] = []
    pre = parts[0].strip()
    if pre:
        blocks.append(("Overview", pre))
    i = 1
    while i + 2 < len(parts):
        title = parts[i + 1].strip()
        body = parts[i + 2].strip()
        blocks.append((title or f"Section {len(blocks) + 1}", body))
        i += 3
    if not blocks:
        blocks.append(("Overview", content))
    return blocks


# ---------------------------------------------------------------------------
# XLSX renderer (tabular, pure)
# ---------------------------------------------------------------------------


def _create_xlsx(
    title: str,
    table_data: dict | None,
    content: str,
    *,
    branding: dict | None = None,
    locale: str | None = None,
) -> bytes:
    """Generate a CFO-grade XLSX spreadsheet (Phase G.4, 2026-05-16).

    The pre-G.4 builder handled a flat ``(headers, rows)`` shape with
    a single hard-coded styling pass. This rebuild is a multi-sheet
    model template engine driven by the chrome helpers in
    ``artifact_renderers/_xlsx_chrome.py``.

    Accepted ``table_data`` shapes (all back-compat with the
    pre-G.4 shape):

      * ``{"headers": [...], "rows": [...]}`` — single-sheet (legacy).
      * ``{"sheets": [{"sheet_name", "headers", "rows", **opts}]}`` —
        multi-sheet (legacy).
      * ``{"sheets": [{..., "kind": "cover|assumptions|inputs|calculations|output|sources|data", ...}]}`` —
        Phase G.4 model-template shape, where each sheet can carry:

          - ``table_style``: openpyxl Table style name
            (default "TableStyleMedium2") — produces a formal Table.
          - ``freeze_pane``: cell ref like "A2".
          - ``conditional_formats``: list of
            ``{"column": "B", "rule": "color_scale_3" | "data_bars"}``.
          - ``named_ranges``: dict of ``{name: range_ref}``.
          - ``data_validation``: list of
            ``{"cell_range": "B2:B10", "options": [...]}``.
          - ``column_groups``: list of
            ``{"start": "C", "end": "F", "level": 1}``.
          - ``print_setup``: dict overriding defaults from
            :func:`apply_print_setup`.
          - ``tab_color``: hex string for the sheet tab.
          - ``hyperlinks``: dict of
            ``{"cell": {"target_sheet": "X", "target_cell": "A1", "display_text": "..."}}``.

    Plus workbook-level fields:

      * ``cover_sheet``: bool — when True (default for multi-sheet
        workbooks), prepend an auto-generated Cover sheet linking to
        every other sheet via cross-sheet hyperlinks.
      * ``sources_sheet``: list of citation rows for the Sources
        sheet — when set, an extra sheet is appended.

    Citation markers in cell strings are stripped from the displayed
    text and preserved as cell comments via
    :func:`apply_citation_comment`.

    All number formats are locale-aware (de / es / fr / ja / pt / zh /
    en) via :func:`locale_formats` reading the tenant ``locale``.
    """
    import openpyxl
    from openpyxl.styles import (
        Alignment,
        Border,
        Font,
        PatternFill,
        Side,
    )
    from openpyxl.utils import get_column_letter

    from cyrenza.tools.artifact_renderers._xlsx_chrome import (
        add_named_range,
        apply_citation_comment,
        apply_color_scale,
        apply_data_bars,
        apply_dropdown,
        apply_print_setup,
        coerce_date,
        coerce_numeric,
        compute_totals_row,
        extract_citation_markers,
        group_columns,
        locale_formats,
        make_formal_table,
        number_format_for,
        set_internal_hyperlink,
    )

    brand = dict(branding or {})
    primary_hex = (brand.get("primary_color") or "1a73e8").lstrip("#")
    primary_dark_hex = _darken_hex(primary_hex)
    fmt = locale_formats(locale or brand.get("locale"))
    prefer_european = (locale or "").lower().startswith(("de", "fr", "es", "pt"))

    # --- Style palette (rebuilt per call so each sheet picks up the
    # tenant brand colour rather than the pre-G.4 hard-coded blue).
    header_fill = PatternFill(
        start_color=primary_hex, end_color=primary_hex, fill_type="solid",
    )
    header_font = Font(bold=True, color="FFFFFF", size=11, name="Calibri")
    header_align = Alignment(
        horizontal="center", vertical="center", wrap_text=True,
    )
    data_font = Font(size=11, name="Calibri")
    stripe_fill = PatternFill(
        start_color="F0F4FF", end_color="F0F4FF", fill_type="solid",
    )
    thin_border = Border(
        left=Side(style="thin", color="D0D0D0"),
        right=Side(style="thin", color="D0D0D0"),
        top=Side(style="thin", color="D0D0D0"),
        bottom=Side(style="thin", color="D0D0D0"),
    )
    header_border = Border(
        left=Side(style="thin", color=primary_hex),
        right=Side(style="thin", color=primary_hex),
        top=Side(style="thin", color=primary_hex),
        bottom=Side(style="medium", color=primary_dark_hex),
    )

    def _write_cell(
        ws: Any, row_idx: int, col_idx: int, value: Any,
        *, preserve_types: bool = False,
    ) -> Any:
        """Coerce + style one cell. Returns the openpyxl Cell."""
        # Extract any citation markers first so they don't end up
        # rendered as raw bracket tokens inside the cell text.
        stripped_text = value
        markers: list[str] = []
        if isinstance(value, str) and not preserve_types:
            stripped_text, markers = extract_citation_markers(value)
            if not stripped_text:
                stripped_text = value  # nothing remained — keep original
        # Date detection.
        d = None if preserve_types else coerce_date(stripped_text, prefer_european=prefer_european)
        if d is not None:
            cell = ws.cell(row=row_idx, column=col_idx, value=d)
            cell.number_format = fmt.date_format
            cell.font = data_font
            cell.border = thin_border
            if row_idx % 2 == 0:
                cell.fill = stripe_fill
            if markers:
                apply_citation_comment(cell, markers)
            return cell
        # Numeric coercion.
        coerced, kind = (stripped_text, None) if preserve_types else coerce_numeric(stripped_text)
        cell = ws.cell(row=row_idx, column=col_idx, value=coerced)
        cell.font = data_font
        cell.border = thin_border
        if row_idx % 2 == 0:
            cell.fill = stripe_fill
        nf = number_format_for(kind, fmt)
        if nf:
            cell.number_format = nf
            cell.alignment = Alignment(horizontal="right")
        if markers:
            apply_citation_comment(cell, markers)
        return cell

    def _write_sheet(
        ws: Any,
        headers: list[Any],
        rows: list[list[Any]],
        *,
        kind: str | None = None,
        opts: dict[str, Any] | None = None,
        wb: Any = None,
    ) -> None:
        """Write headers + rows with the full chrome palette."""
        opts = opts or {}
        # Column widths track the widest content per column.
        col_widths = [len(str(h)) + 4 for h in headers] if headers else []
        # Header row.
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = header_border
        # Body rows.
        for row_idx, row_data in enumerate(rows, 2):
            for col_idx, value in enumerate(row_data, 1):
                _write_cell(ws, row_idx, col_idx, value, preserve_types=bool(opts.get("preserve_types")))
                display = str(value) if value is not None else ""
                if col_idx <= len(col_widths):
                    col_widths[col_idx - 1] = max(
                        col_widths[col_idx - 1], len(display) + 2,
                    )
                else:
                    col_widths.append(len(display) + 2)
        # Column widths (capped at 50).
        for col_idx, width in enumerate(col_widths, 1):
            ws.column_dimensions[get_column_letter(col_idx)].width = min(
                width, 50,
            )
        # Deterministic totals row — append a bold =SUM(...) row beneath the
        # data so financial workbooks (rent rolls, cash flows) ship as LIVE
        # spreadsheets, not static value dumps. Model-independent; suppress
        # per-sheet with opts["totals_row"] = False. compute_totals_row
        # returns None (and we add nothing) when no column is additively
        # summable, so Cover / Sources / non-financial sheets are untouched.
        if opts.get("totals_row", True) and headers and rows:
            totals = compute_totals_row(headers, rows, first_data_row=2)
            if totals:
                total_row_idx = len(rows) + 2
                totals_font = Font(bold=True, size=11, name="Calibri")
                totals_border = Border(
                    top=Side(style="medium", color=primary_dark_hex),
                    bottom=Side(style="double", color=primary_dark_hex),
                )
                for col_idx, (value, kind) in enumerate(totals, 1):
                    cell = ws.cell(
                        row=total_row_idx, column=col_idx, value=value,
                    )
                    cell.font = totals_font
                    cell.border = totals_border
                    nf = number_format_for(kind, fmt)
                    if nf:
                        cell.number_format = nf
                        cell.alignment = Alignment(horizontal="right")
        # Freeze header row (override via opts.freeze_pane).
        ws.freeze_panes = opts.get("freeze_pane") or "A2"
        # Auto-filter on the header + data range only (a totals row, if
        # appended above, sits below this range so the filter never spans it).
        if headers and rows:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"
        ws.row_dimensions[1].height = 28
        # Tab colour from brand palette.
        tab_color = opts.get("tab_color") or primary_hex
        try:
            ws.sheet_properties.tabColor = tab_color
        # rationale: tab-colour is decorative.
        except Exception:
            pass
        # Formal Excel Table over the data range (skip for sheets
        # that explicitly opt out — Cover / Sources are list-shaped,
        # not tabular).
        if headers and rows and opts.get("table_style", "TableStyleMedium2"):
            last_col = get_column_letter(len(headers))
            ref = f"A1:{last_col}{len(rows) + 1}"
            make_formal_table(
                ws, display_name=f"{ws.title}_data", ref=ref,
                style=opts.get("table_style", "TableStyleMedium2"),
            )
        # Conditional formatting.
        for cf in (opts.get("conditional_formats") or []):
            col = cf.get("column", "B")
            rule = cf.get("rule")
            if not headers or not rows:
                continue
            first_row = cf.get("first_row", 2)
            last_row = cf.get("last_row", len(rows) + 1)
            cf_range = f"{col}{first_row}:{col}{last_row}"
            if rule in ("color_scale_3", "color_scale"):
                apply_color_scale(ws, range_ref=cf_range)
            elif rule == "color_scale_2":
                apply_color_scale(ws, range_ref=cf_range, mid_color=None)
            elif rule == "data_bars":
                apply_data_bars(ws, range_ref=cf_range)
        # Data validation dropdowns.
        for dv in (opts.get("data_validation") or []):
            apply_dropdown(
                ws,
                cell_range=dv.get("cell_range", "A2"),
                options=dv.get("options", []),
                prompt=dv.get("prompt"),
                error_title=dv.get("error_title"),
            )
        # Column grouping.
        for grp in (opts.get("column_groups") or []):
            group_columns(
                ws,
                start_col=grp.get("start", "B"),
                end_col=grp.get("end", "B"),
                level=int(grp.get("level", 1)),
                hidden=bool(grp.get("hidden", False)),
            )
        # Named ranges (workbook-scoped).
        for name, cell_range in (opts.get("named_ranges") or {}).items():
            if wb is not None:
                add_named_range(
                    wb, name=name, sheet_name=ws.title,
                    cell_range=cell_range,
                )
        # Internal hyperlinks (cover sheet typically writes these).
        for cell_ref, link in (opts.get("hyperlinks") or {}).items():
            cell = ws[cell_ref]
            set_internal_hyperlink(
                cell,
                target_sheet=link.get("target_sheet", ""),
                target_cell=link.get("target_cell", "A1"),
                display_text=link.get("display_text"),
            )
        # Print setup (per-sheet; defaults match :func:`apply_print_setup`).
        ps = opts.get("print_setup", {}) or {}
        apply_print_setup(
            ws,
            orientation=ps.get("orientation", "landscape"),
            fit_to_page=ps.get("fit_to_page", True),
            print_title_rows=ps.get("print_title_rows", "1:1"),
            header_left=ps.get("header_left", ""),
            header_center=str(ps.get(
                "header_center", brand.get("company_name", "") or "",
            ) or ""),
            header_right=ps.get("header_right", title),
            footer_left=ps.get("footer_left", ""),
            footer_center=ps.get("footer_center", "Page &P of &N"),
            footer_right=ps.get("footer_right", "&D"),
        )

    # Phase G.5 — locale-aware Cover + Sources sheet labels.
    from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
        appendix_labels as _xlsx_appendix_labels,
    )
    _xlsx_labels = _xlsx_appendix_labels(locale)

    def _build_cover_sheet(ws: Any, sheet_titles: list[str]) -> None:
        """Auto-generated Cover sheet with the workbook title +
        click-through links to every other sheet."""
        ws.title = _xlsx_labels["cover"]
        # Workbook title row.
        title_cell = ws.cell(row=1, column=1, value=title)
        title_cell.font = Font(bold=True, size=20, name="Calibri", color=primary_hex)
        # Tenant company on row 2 if branded.
        company = brand.get("company_name") or ""
        if company:
            company_cell = ws.cell(row=2, column=1, value=company)
            company_cell.font = Font(
                size=12, name="Calibri", color="666666",
            )
        # Header for the contents table.
        ws.cell(row=4, column=1, value=_xlsx_labels["contents"]).font = Font(
            bold=True, size=14, name="Calibri", color=primary_hex,
        )
        # Link rows.
        for i, sheet_title in enumerate(sheet_titles, start=5):
            cell = ws.cell(row=i, column=1)
            set_internal_hyperlink(
                cell, target_sheet=sheet_title,
                target_cell="A1", display_text=sheet_title,
            )
        ws.column_dimensions["A"].width = 50
        # Tab colour.
        try:
            ws.sheet_properties.tabColor = primary_hex
        # rationale: tool path best-effort — wrapped by ToolResult.error at the outer boundary
        except Exception:
            pass
        apply_print_setup(
            ws,
            header_center=brand.get("company_name", "") or "",
            header_right=title,
        )

    wb = openpyxl.Workbook()
    # Remove the default blank sheet — we'll add named ones below.
    default_sheet = wb.active
    if default_sheet is None:
        default_sheet = wb.create_sheet("Sheet")

    if table_data:
        sheets_data = table_data.get("sheets")
        if sheets_data and isinstance(sheets_data, list) and len(sheets_data) > 0:
            # Multi-sheet workbook.
            cover_requested = table_data.get("cover_sheet", True) and len(sheets_data) > 1
            if cover_requested:
                cover_ws = default_sheet
                cover_ws.title = "Cover"
            for i, sheet_def in enumerate(sheets_data):
                sheet_name = sheet_def.get("sheet_name") or f"Sheet{i + 1}"
                if i == 0 and not cover_requested:
                    ws = default_sheet
                    ws.title = sheet_name
                else:
                    ws = wb.create_sheet(title=sheet_name)
                _write_sheet(
                    ws,
                    sheet_def.get("headers", []),
                    sheet_def.get("rows", []),
                    kind=sheet_def.get("kind"),
                    opts=sheet_def,
                    wb=wb,
                )
            if cover_requested:
                sheet_titles = [
                    s.get("sheet_name") or f"Sheet{idx + 1}"
                    for idx, s in enumerate(sheets_data)
                ]
                _build_cover_sheet(default_sheet, sheet_titles)
                # Move Cover to the front.
                wb.move_sheet(default_sheet, offset=-len(wb.sheetnames) + 1)
        else:
            # Single-sheet workbook (legacy shape).
            ws = default_sheet
            ws.title = table_data.get("sheet_name", "Sheet1")
            _write_sheet(
                ws,
                table_data.get("headers", []),
                table_data.get("rows", []),
                opts=table_data,
                wb=wb,
            )
        # Optional auto-generated Sources sheet.
        sources_rows = table_data.get("sources_sheet")
        if sources_rows and isinstance(sources_rows, list):
            # Phase G.5 — Sources sheet name is locale-aware.
            src_ws = wb.create_sheet(title=_xlsx_labels["sources"])
            _write_sheet(
                src_ws,
                ["#", _xlsx_labels["sources"]],
                [[i + 1, str(s)] for i, s in enumerate(sources_rows)],
                opts={"table_style": "TableStyleLight9"},
                wb=wb,
            )
    elif content:
        # 2026-06-10 (four-format audit): the old fallback dumped the entire
        # narrative one-line-per-row into column A of a sheet still named
        # "Sheet" — a memo wearing a spreadsheet costume. Now:
        #   * genuinely tabular text (tab-separated) keeps the cell-split path;
        #   * markdown-ish narrative ("## " sections) becomes a readable
        #     Document workbook — one named sheet per section, wrapped text;
        #   * either way the default sheet never ships named "Sheet".
        stripped = content.strip()
        if "\t" in stripped:
            ws = default_sheet
            ws.title = (title or "Data")[:31] or "Data"
            for row_idx, line in enumerate(stripped.split("\n"), 1):
                for col_idx, cell_value in enumerate(line.split("\t"), 1):
                    _write_cell(ws, row_idx, col_idx, cell_value.strip())
        else:
            import re as _re
            parts = _re.split(r"^##\s+", stripped, flags=_re.M)
            preamble = parts[0].strip()
            sections: list[tuple[str, str]] = []
            for chunk in parts[1:]:
                head, _, body_txt = chunk.partition("\n")
                sections.append((head.strip(), body_txt.strip()))
            if not sections:
                sections = [((title or "Document")[:31], preamble)]
                preamble = ""
            used: set[str] = set()
            first = True
            for head, body_txt in sections:
                name = _re.sub(r"[\\/*?\[\]:]", "", head)[:31] or "Section"
                base, n = name, 2
                while name in used:
                    name = f"{base[:28]}_{n}"
                    n += 1
                used.add(name)
                if first:
                    ws = default_sheet
                    ws.title = name
                    first = False
                else:
                    ws = wb.create_sheet(title=name)
                row_idx = 1
                tcell = _write_cell(ws, row_idx, 1, head)
                tcell.font = Font(bold=True, size=13, name="Calibri")
                row_idx += 2
                source_text = (
                    (preamble + "\n\n" + body_txt) if preamble else body_txt
                )
                preamble = ""
                for para in source_text.split("\n\n"):
                    para = para.strip()
                    if not para:
                        continue
                    cell = _write_cell(ws, row_idx, 1, para)
                    cell.alignment = Alignment(
                        wrap_text=True, vertical="top",
                    )
                    row_idx += 1
                ws.column_dimensions["A"].width = 110

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _darken_hex(hex_color: str, *, factor: float = 0.65) -> str:
    """Return a darker variant of a 6-digit hex colour for the header
    underline accent. Pure helper, no openpyxl dependency."""
    hex_color = hex_color.lstrip("#")
    try:
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
    except (ValueError, IndexError):
        return "0D47A1"
    r = int(r * factor)
    g = int(g * factor)
    b = int(b * factor)
    return f"{r:02X}{g:02X}{b:02X}"


# ---------------------------------------------------------------------------
# CSV + JSON renderers (tabular, pure)
# ---------------------------------------------------------------------------


def _create_csv(table_data: dict | None, content: str) -> bytes:
    """Generate CSV content."""
    import csv

    buffer = io.StringIO()
    writer = csv.writer(buffer)

    if table_data:
        headers = table_data.get("headers", [])
        rows = table_data.get("rows", [])
        if headers:
            writer.writerow(headers)
        for row in rows:
            writer.writerow(row)
    elif content:
        buffer.write(content)

    return buffer.getvalue().encode("utf-8")


def _create_json(content: str, table_data: dict | None) -> bytes:
    """Generate JSON content."""
    if table_data:
        data = table_data
    else:
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            data = {"content": content}

    return json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")


# ---------------------------------------------------------------------------
# Content restructuring (markdown → sectioned document model)
# ---------------------------------------------------------------------------


def _restructure_content(content: str) -> dict:
    """Parse markdown content into structured document components.

    Returns a dict with:
      - executive_summary: str (first paragraph or Summary/Overview section)
      - sections: list of {title, content, level}
      - appendix_sections: list of {title, content}
    """
    import re

    if not content or not content.strip():
        return {"executive_summary": "", "sections": [], "appendix_sections": []}

    # Strip fenced code blocks to avoid '#' inside code being parsed as headings.
    # Store them and restore after parsing.
    code_blocks: list[str] = []

    def _stash_code(m: re.Match) -> str:
        code_blocks.append(m.group(0))
        return f"\x00CODEBLOCK{len(code_blocks) - 1}\x00"

    working = re.sub(r"```[\s\S]*?```", _stash_code, content)

    def _restore_code(text: str) -> str:
        for i, block in enumerate(code_blocks):
            text = text.replace(f"\x00CODEBLOCK{i}\x00", block)
        return text

    # Split by H1/H2 headings, keeping the heading line
    parts = re.split(r"^(#{1,2}\s+.+)$", working, flags=re.MULTILINE)

    summary_keywords = {"summary", "executive summary", "overview", "introduction"}
    appendix_keywords = {
        "appendix", "appendices", "references", "methodology",
        "notes", "disclaimer", "disclaimers", "sources",
    }

    executive_summary = ""
    sections: list[dict] = []
    appendix_sections: list[dict] = []

    # parts[0] is text before the first heading (preamble)
    preamble = parts[0].strip() if parts else ""

    # Process heading+content pairs
    i = 1
    while i < len(parts):
        heading_line = parts[i].strip()
        body = parts[i + 1].strip() if i + 1 < len(parts) else ""
        i += 2

        level_match = re.match(r"^(#{1,2})\s+(.+)$", heading_line)
        if not level_match:
            continue
        level = len(level_match.group(1))
        heading_text = level_match.group(2).strip()
        heading_lower = heading_text.lower().strip("*_")

        if heading_lower in summary_keywords:
            executive_summary = _restore_code(body)
        elif heading_lower in appendix_keywords or heading_lower.startswith("appendix"):
            appendix_sections.append({
                "title": heading_text,
                "content": _restore_code(body),
            })
        else:
            sections.append({
                "title": heading_text,
                "content": _restore_code(body),
                "level": level,
            })

    # If no explicit summary section found, use preamble (text before first heading)
    if not executive_summary and preamble:
        # Use first paragraph of preamble
        paragraphs = preamble.split("\n\n")
        executive_summary = _restore_code(paragraphs[0])
        # If preamble has more content after the first paragraph, prepend it to sections
        if len(paragraphs) > 1:
            remaining = "\n\n".join(paragraphs[1:])
            if remaining.strip():
                sections.insert(0, {
                    "title": "",
                    "content": _restore_code(remaining),
                    "level": 2,
                })

    # If no headings at all, split into exec summary (first paragraph) + body
    if not sections and not appendix_sections and not executive_summary:
        paragraphs = content.strip().split("\n\n")
        executive_summary = paragraphs[0] if paragraphs else ""
        if len(paragraphs) > 1:
            sections.append({
                "title": "Analysis",
                "content": "\n\n".join(paragraphs[1:]),
                "level": 1,
            })

    return {
        "executive_summary": executive_summary,
        "sections": sections,
        "appendix_sections": appendix_sections,
    }


# ---------------------------------------------------------------------------
# Slug helper (filesystem-safe filenames)
# ---------------------------------------------------------------------------


def _slugify(text: str) -> str:
    """Create a filesystem-safe slug from text."""
    import re
    slug = re.sub(r'[^\w\s-]', '', text.lower())
    slug = re.sub(r'[-\s]+', '_', slug)
    return slug[:100]


__all__ = [
    "_should_run_synthesis",
    "_legacy_split_markdown",
    "_create_xlsx",
    "_create_csv",
    "_create_json",
    "_restructure_content",
    "_slugify",
]
