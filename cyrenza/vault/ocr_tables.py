"""Conservative table recovery from coordinate-bearing OCR tokens.

This module deliberately prefers a missed table over a fabricated one.  It
only emits a table when several adjacent OCR lines have stable column geometry,
an identifiable header, and data-shaped rows.  Every recovered cell retains
its page box and the weakest OCR-token confidence used to construct it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from statistics import median
from typing import Any

from cyrenza.vault.ocr_quality import page_is_authoritative

_NUMBER = re.compile(r"(?:^|\s)[($+-]?\d[\d,.%$()/-]*(?:\s|$)")
_HEADER_TEXT = re.compile(r"[A-Za-z]")


@dataclass(frozen=True)
class _Cell:
    text: str
    bbox: tuple[float, float, float, float]
    confidence: float


@dataclass(frozen=True)
class _Row:
    cells: tuple[_Cell, ...]
    top: float
    bottom: float


def tables_from_ocr_pages(
    pages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return high-confidence OCR-layout tables with cell-level provenance."""
    tables: list[dict[str, Any]] = []
    for page in pages:
        if not page_is_authoritative(page):
            continue
        page_number = int(page.get("page_number") or 1)
        width = max(float(page.get("width") or 0), 1.0)
        rows = _candidate_rows(page, page_width=width)
        for block in _row_blocks(rows):
            recovered = _recover_table(block, page_number=page_number)
            if recovered is not None:
                tables.append(recovered)
    return tables


def ocr_table_likelihood(
    regions: list[dict[str, Any]],
    *,
    page_width: float,
) -> float:
    """Score stable row/column geometry without claiming a recovered table."""
    rows = _candidate_rows(
        {"layout_regions": regions}, page_width=max(page_width, 1.0),
    )
    best = 0.0
    for block in _row_blocks(rows):
        if _recover_table(block, page_number=1) is not None:
            return 1.0
        counts = [len(row.cells) for row in block]
        if not counts:
            continue
        column_count = max(
            set(counts), key=lambda count: (counts.count(count), count),
        )
        consistency = counts.count(column_count) / len(counts)
        if column_count >= 3 and len(block) >= 3:
            # Geometry that cannot pass the table admission rules remains a
            # weak hint; it must not outrank an actually recoverable table.
            best = max(best, consistency * 0.35)
    return round(best, 4)


def _candidate_rows(page: dict[str, Any], *, page_width: float) -> list[_Row]:
    rows: list[_Row] = []
    for region in page.get("layout_regions") or ():
        if region.get("kind") != "ocr_line":
            continue
        tokens = [
            token for token in region.get("tokens") or ()
            if str(token.get("text") or "").strip()
            and len(token.get("bbox") or ()) == 4
        ]
        if len(tokens) < 3:
            continue
        cells = _split_line(tokens, page_width=page_width)
        if len(cells) < 3 or len(cells) > 16:
            continue
        rows.append(_Row(
            cells=tuple(cells),
            top=min(cell.bbox[1] for cell in cells),
            bottom=max(cell.bbox[3] for cell in cells),
        ))
    return sorted(rows, key=lambda row: (row.top, row.cells[0].bbox[0]))


def _split_line(
    tokens: list[dict[str, Any]],
    *,
    page_width: float,
) -> list[_Cell]:
    ordered = sorted(tokens, key=lambda token: float(token["bbox"][0]))
    character_widths = [
        max(0.1, (float(token["bbox"][2]) - float(token["bbox"][0]))
            / max(len(str(token.get("text") or "")), 1))
        for token in ordered
    ]
    gap_threshold = max(
        page_width * 0.018,
        median(character_widths) * 3.25,
        8.0,
    )
    groups: list[list[dict[str, Any]]] = [[ordered[0]]]
    for token in ordered[1:]:
        gap = float(token["bbox"][0]) - float(groups[-1][-1]["bbox"][2])
        if gap > gap_threshold:
            groups.append([token])
        else:
            groups[-1].append(token)
    return [_cell_from_tokens(group) for group in groups]


def _cell_from_tokens(tokens: list[dict[str, Any]]) -> _Cell:
    return _Cell(
        text=" ".join(str(token.get("text") or "").strip() for token in tokens),
        bbox=(
            min(float(token["bbox"][0]) for token in tokens),
            min(float(token["bbox"][1]) for token in tokens),
            max(float(token["bbox"][2]) for token in tokens),
            max(float(token["bbox"][3]) for token in tokens),
        ),
        confidence=min(float(token.get("confidence") or 0) for token in tokens),
    )


def _row_blocks(rows: list[_Row]) -> list[list[_Row]]:
    if not rows:
        return []
    heights = [max(row.bottom - row.top, 1.0) for row in rows]
    # Schedules commonly use generous leading; a blank-space threshold based
    # on ordinary prose line height would split every row into its own block.
    # Column stability is validated separately before a block is emitted.
    maximum_gap = max(median(heights) * 6.0, 10.0)
    blocks: list[list[_Row]] = [[rows[0]]]
    for row in rows[1:]:
        previous = blocks[-1][-1]
        if row.top - previous.bottom > maximum_gap:
            blocks.append([row])
        else:
            blocks[-1].append(row)
    return [block for block in blocks if len(block) >= 3]


def _recover_table(
    block: list[_Row],
    *,
    page_number: int,
) -> dict[str, Any] | None:
    # A supported block must expose one stable column count. Rows with a
    # different count are not padded or guessed into alignment.
    counts = [len(row.cells) for row in block]
    column_count = max(set(counts), key=lambda count: (counts.count(count), count))
    stable = [row for row in block if len(row.cells) == column_count]
    if column_count < 3 or len(stable) < 3:
        return None
    consistency = len(stable) / len(block)
    if consistency < 0.80:
        return None

    header = stable[0]
    headers = [cell.text.strip() for cell in header.cells]
    if (
        len(set(value.casefold() for value in headers)) != len(headers)
        or sum(bool(_HEADER_TEXT.search(value)) for value in headers)
        < max(2, column_count - 1)
    ):
        return None

    data_rows = stable[1:]
    numeric_rows = sum(
        any(_NUMBER.search(cell.text) for cell in row.cells)
        for row in data_rows
    )
    if numeric_rows < max(2, len(data_rows) - 1):
        return None

    header_starts = [cell.bbox[0] for cell in header.cells]
    distances = []
    for row in data_rows:
        for index, cell in enumerate(row.cells):
            distances.append(abs(cell.bbox[0] - header_starts[index]))
    column_span = max(
        header.cells[-1].bbox[2] - header.cells[0].bbox[0],
        1.0,
    )
    normalized_alignment_error = median(distances) / column_span
    if normalized_alignment_error > 0.025:
        return None

    cell_boxes = [
        [[round(value, 2) for value in cell.bbox] for cell in row.cells]
        for row in data_rows
    ]
    cell_confidences = [
        [round(cell.confidence, 4) for cell in row.cells]
        for row in data_rows
    ]
    # Preserve low-confidence cells so they can be reviewed individually.
    # Rejecting the whole structure would also discard high-confidence cells;
    # admitting those weak cells would be unsafe. The canonical cell nodes
    # below retain their own confidence and the admission gate blocks them.
    observed_confidence = median(
        cell.confidence for row in stable for cell in row.cells
    )
    confidence = min(
        observed_confidence,
        0.90 + min(consistency, 1.0) * 0.05
        - min(normalized_alignment_error * 2, 0.08),
    )
    if confidence < 0.82:
        return None
    return {
        "page": page_number,
        "headers": headers,
        "header_boxes": [
            [round(value, 2) for value in cell.bbox] for cell in header.cells
        ],
        "header_confidences": [
            round(cell.confidence, 4) for cell in header.cells
        ],
        "rows": [[cell.text for cell in row.cells] for row in data_rows],
        "cell_boxes": cell_boxes,
        "cell_confidences": cell_confidences,
        "extraction_method": "ocr_layout",
        "source_resolution": "cell",
        "confidence": round(confidence, 4),
    }
