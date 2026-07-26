"""Deterministic table normalization for messy CRE spreadsheets.

The capability diagnosis found the tabular path assumed row 0 is the header and
passed merged-cell blanks, title rows, and embedded TOTAL rows straight through
— so a broker rent roll ("every format imaginable") reached the agent as a
malformed grid. This module turns a raw grid into an analyzable table, purely
and deterministically:

  * header-row detection — skips title/date/blank rows above the real header
  * two-row header merge — "Monthly | Rent" style stacked headers collapse
  * forward-fill of merged-cell blanks in the first (identifier) column
  * TOTAL / SUBTOTAL rows separated out of the data
  * numeric coercion ($1,450.00 / R4,200 / (1,200) -> -1200.0)
  * "totals must tie" — every stated total is recomputed from the data rows
    and any mismatch is reported, never silently accepted

No LLM, no I/O. The vault tabular reader attaches the result additively (raw
grid stays untouched) so downstream consumers keep working.
"""

from __future__ import annotations

import re
from typing import Any

_HEADER_TOKENS = (
    "unit", "suite", "tenant", "name", "sq", "sf", "gla", "area", "rent",
    "rate", "lease", "start", "end", "expir", "type", "status", "deposit",
    "escalat", "market", "monthly", "annual", "psf", "share", "pro rata",
    "occup", "bed", "bath", "term", "option", "recovery", "cam", "vacan",
)
_TOTAL_RE = re.compile(r"^\s*(sub\s*-?\s*)?(grand\s+)?total[s]?\b|^\s*sum\b", re.I)
_NUM_RE = re.compile(r"^\(?-?[\d\s,.]+\)?%?$")
_TIE_TOLERANCE = 0.005  # 0.5% — stated vs recomputed totals must tie inside this


def parse_number(cell: str) -> float | None:
    """Coerce a spreadsheet cell to a number, or None.

    Handles currency prefixes ($ R £ €), thousands separators (commas or
    spaces), accounting negatives "(1,200)", and trailing %. Returns the raw
    percentage number (12.5 for "12.5%") — percent columns aren't summable
    anyway and the tie-check compares like with like.
    """
    if cell is None:
        return None
    s = str(cell).replace("\u00a0", " ").strip()
    if not s:
        return None
    if s.lower() in {"-", "--", "n/a", "na", "nil", "none"}:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").strip()
    debit = bool(re.search(r"\s*dr\.?\s*$", s, re.I))
    credit = bool(re.search(r"\s*cr\.?\s*$", s, re.I))
    s = re.sub(r"\s*(dr|cr)\.?\s*$", "", s, flags=re.I).strip()
    s = re.sub(r"^(zar|usd|eur|gbp)\s*", "", s, flags=re.I)
    s = re.sub(r"^[\$£€]|^R(?=[\d\s.,])", "", s).strip()
    s = re.sub(r"[\s*]+$", "", s)
    pct = s.endswith("%")
    s = s.rstrip("%").replace(" ", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        decimal_comma = bool(re.search(r",\d{1,2}$", s))
        s = s.replace(",", "." if decimal_comma else "")
    if not s or not re.fullmatch(r"-?\d+(\.\d+)?", s):
        return None
    val = float(s)
    if neg or debit:
        val = -val
    elif credit:
        val = abs(val)
    return val if not pct else val


def _header_score(row: list[str]) -> float:
    """How header-ish a row looks: fraction of non-empty cells that carry a
    known header token and no number. Rows with <3 non-empty cells score 0
    (titles, dates, blanks)."""
    cells = [str(c).strip().lower() for c in row]
    filled = [c for c in cells if c]
    if len(filled) < 3:
        return 0.0
    hits = sum(
        1 for c in filled
        if any(t in c for t in _HEADER_TOKENS) and parse_number(c) is None
    )
    return hits / len(filled)


def _is_blank(row: list[str]) -> bool:
    return all(not str(c).strip() for c in row)


def normalize_table(grid: list[list[str]]) -> dict[str, Any]:
    """Normalize a raw grid (all rows, headers included) into an analyzable
    table. Returns::

        {"headers": [...], "rows": [[...]], "row_count": N,
         "header_row_index": i, "merged_header": bool,
         "forward_filled": K, "dropped_blank": K,
         "totals_rows": [[...]], "totals_check": [
             {"column": "Monthly Rent", "stated": 27500.0,
              "computed": 27500.0, "delta": 0.0, "ties": True}, ...],
         "notes": ["..."]}
    """
    notes: list[str] = []
    if not grid:
        return {"headers": [], "rows": [], "row_count": 0, "notes": ["empty grid"]}

    # 1. Find the real header row in the first 10 rows.
    scan = min(len(grid), 10)
    scores = [_header_score(grid[i]) for i in range(scan)]
    header_idx = max(range(scan), key=lambda i: scores[i])
    if scores[header_idx] < 0.34:
        header_idx = 0  # nothing convincingly header-ish — keep the naive choice
    elif header_idx > 0:
        notes.append(f"skipped {header_idx} title/preamble row(s) above the header")

    headers = [str(c).strip() for c in grid[header_idx]]
    body_start = header_idx + 1

    # 2. Two-row (stacked / merged) header: the next row is also header-ish
    #    and carries no numbers -> merge the pair cell-wise.
    merged_header = False
    if body_start < len(grid):
        nxt = grid[body_start]
        nxt_cells = [str(c).strip() for c in nxt]
        if (
            not _is_blank(nxt_cells)
            and _header_score(nxt_cells) >= 0.25
            and all(parse_number(c) is None for c in nxt_cells if c)
        ):
            headers = [
                (f"{a} {b}".strip() if a and b else (a or b))
                for a, b in zip(headers, nxt_cells, strict=False)
            ]
            body_start += 1
            merged_header = True
            notes.append("merged a two-row stacked header")

    width = len(headers)

    # 3. Walk the data rows: pad/trim to width, drop blanks, pull out totals,
    #    forward-fill merged-away identifier cells.
    rows: list[list[str]] = []
    totals_rows: list[list[str]] = []
    dropped_blank = 0
    forward_filled = 0
    dropped_repeated_headers = 0
    for raw in grid[body_start:]:
        row = [str(c).strip() for c in raw]
        row = row[:width] + [""] * max(0, width - len(row))
        if _is_blank(row):
            dropped_blank += 1
            continue
        if _is_repeated_header(row, headers):
            dropped_repeated_headers += 1
            continue
        first_filled = next((c for c in row if c), "")
        if _TOTAL_RE.match(first_filled):
            totals_rows.append(row)
            continue
        if not row[0] and rows and any(row[1:]):
            row[0] = rows[-1][0]  # merged-cell continuation inherits the id
            forward_filled += 1
        rows.append(row)
    if forward_filled:
        notes.append(f"forward-filled {forward_filled} merged identifier cell(s)")
    if dropped_repeated_headers:
        notes.append(f"dropped {dropped_repeated_headers} repeated header row(s)")

    # 4. Totals must tie: recompute every numeric stated total from the data.
    totals_check: list[dict[str, Any]] = []
    for trow in totals_rows:
        for col in range(width):
            stated = parse_number(trow[col])
            if stated is None:
                continue
            col_vals = [parse_number(r[col]) for r in rows]
            nums = [v for v in col_vals if v is not None]
            if not nums:
                continue
            computed = sum(nums)
            base = abs(stated) or 1.0
            delta = computed - stated
            totals_check.append({
                "column": headers[col] if col < len(headers) else f"col_{col}",
                "stated": round(stated, 2),
                "computed": round(computed, 2),
                "delta": round(delta, 2),
                "ties": abs(delta) / base <= _TIE_TOLERANCE,
            })
    broken = [t for t in totals_check if not t["ties"]]
    if broken:
        notes.append(
            "TOTALS DO NOT TIE: " + "; ".join(
                f"{t['column']} stated {t['stated']} vs computed {t['computed']}"
                for t in broken
            )
        )

    return {
        "headers": headers,
        "rows": rows,
        "row_count": len(rows),
        "header_row_index": header_idx,
        "merged_header": merged_header,
        "forward_filled": forward_filled,
        "dropped_blank": dropped_blank,
        "dropped_repeated_headers": dropped_repeated_headers,
        "totals_rows": totals_rows,
        "totals_check": totals_check,
        "notes": notes,
    }


def normalization_applies(result: dict[str, Any]) -> bool:
    """True when normalization actually changed/learned something worth
    attaching (keeps clean-file payloads unchanged)."""
    return bool(
        result.get("header_row_index")
        or result.get("merged_header")
        or result.get("forward_filled")
        or result.get("totals_rows")
        or result.get("dropped_blank")
        or result.get("dropped_repeated_headers")
    )


def _is_repeated_header(row: list[str], headers: list[str]) -> bool:
    comparable = [
        (str(value).strip().lower(), str(header).strip().lower())
        for value, header in zip(row, headers, strict=False)
        if str(value).strip() and str(header).strip()
    ]
    if len(comparable) < 2:
        return False
    matches = sum(value == header for value, header in comparable)
    return matches / len(comparable) >= 0.6


__all__ = ["normalize_table", "normalization_applies", "parse_number"]
