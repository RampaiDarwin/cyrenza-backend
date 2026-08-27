"""Bounded, read-only inspection of uploaded Excel workbooks.

This module describes a workbook before Cyrenza treats its cells as evidence.
It deliberately does not edit or round-trip customer files: formula engines,
macros, external links and Excel-only features require explicit handling, not
an optimistic openpyxl save.
"""
from __future__ import annotations

import io
import zipfile
from typing import Any

_MAX_FORMULA_LOCATORS = 5_000
_MAX_INSPECTED_CELLS = 250_000


def inspect_workbook_bytes(
    raw_bytes: bytes,
    *,
    document_type: str,
) -> dict[str, Any]:
    """Return a JSON-safe capability and structure report for a workbook."""
    kind = str(document_type or "").lower()
    if kind == "xls":
        return {
            "status": "unsupported_legacy_binary",
            "format": "xls",
            "sheets": [],
            "formula_count": 0,
            "defined_names": [],
            "unsupported_features": ["legacy_binary_workbook"],
            "round_trip_status": "not_attempted",
            "evidence_use": "blocked",
        }
    if kind != "xlsx":
        return {
            "status": "not_a_workbook",
            "format": kind or "unknown",
            "sheets": [],
            "formula_count": 0,
            "defined_names": [],
            "unsupported_features": [],
            "round_trip_status": "not_attempted",
            "evidence_use": "not_applicable",
        }

    archive_features = _archive_features(raw_bytes)
    try:
        import openpyxl

        workbook = openpyxl.load_workbook(
            io.BytesIO(raw_bytes),
            read_only=False,
            data_only=False,
            keep_links=True,
        )
    # rationale: openpyxl and ZIP/XML parsers expose unrelated exception
    # families; inspection must normalize malformed workbooks into one report.
    except Exception as exc:
        return {
            "status": "unreadable",
            "format": "xlsx",
            "sheets": [],
            "formula_count": 0,
            "defined_names": [],
            "unsupported_features": archive_features,
            "round_trip_status": "not_attempted",
            "evidence_use": "blocked",
            "error": f"{type(exc).__name__}: {exc}"[:1000],
        }

    formula_count = 0
    formula_locators: list[dict[str, str]] = []
    inspected_cells = 0
    truncated = False
    sheets: list[dict[str, Any]] = []
    for worksheet in workbook.worksheets:
        sheet_formula_count = 0
        populated_cells = list(getattr(worksheet, "_cells", {}).values())
        for cell in populated_cells:
            if inspected_cells >= _MAX_INSPECTED_CELLS:
                truncated = True
                break
            inspected_cells += 1
            if cell.data_type != "f" and not (
                isinstance(cell.value, str) and cell.value.startswith("=")
            ):
                continue
            formula_count += 1
            sheet_formula_count += 1
            if len(formula_locators) < _MAX_FORMULA_LOCATORS:
                formula_locators.append({
                    "sheet": worksheet.title,
                    "cell_range": cell.coordinate,
                    "formula": str(cell.value)[:2000],
                })
        tables = [
            {
                "name": str(
                    getattr(worksheet.tables[name], "displayName", None) or name
                ),
                "range": str(getattr(worksheet.tables[name], "ref", "")),
            }
            for name in worksheet.tables
        ]
        validations = getattr(
            getattr(worksheet, "data_validations", None),
            "dataValidation",
            (),
        )
        sheets.append({
            "name": worksheet.title,
            "state": worksheet.sheet_state,
            "max_row": worksheet.max_row,
            "max_column": worksheet.max_column,
            "populated_cell_count": len(populated_cells),
            "formula_count": sheet_formula_count,
            "merged_ranges": [str(value) for value in worksheet.merged_cells.ranges],
            "tables": tables,
            "data_validation_count": len(validations),
            "pivot_table_count": len(getattr(worksheet, "_pivots", ()) or ()),
        })
        if truncated:
            break

    defined_names = []
    for name, definition in workbook.defined_names.items():
        defined_names.append({
            "name": str(getattr(definition, "name", None) or name),
            "reference": str(getattr(definition, "attr_text", "") or "")[:2000],
            "type": str(getattr(definition, "type", "") or ""),
            "hidden": bool(getattr(definition, "hidden", False)),
            "local_sheet_id": getattr(definition, "localSheetId", None),
        })

    calculation = getattr(workbook, "calculation", None)
    unsupported = list(archive_features)
    if truncated:
        unsupported.append("inspection_cell_limit_exceeded")
    status = "partial" if unsupported or truncated else "inspected"
    evidence_use = "review_required" if unsupported else "candidate_extraction_allowed"
    return {
        "status": status,
        "format": "xlsx",
        "sheets": sheets,
        "formula_count": formula_count,
        "formula_locators": formula_locators,
        "formula_inventory_truncated": formula_count > len(formula_locators),
        "defined_names": defined_names,
        "external_link_count": len(getattr(workbook, "_external_links", ()) or ()),
        "calculation_mode": getattr(calculation, "calcMode", None),
        "full_calculation_on_load": getattr(calculation, "fullCalcOnLoad", None),
        "inspected_cell_count": inspected_cells,
        "inspection_truncated": truncated,
        "unsupported_features": sorted(set(unsupported)),
        "round_trip_status": "not_attempted",
        "evidence_use": evidence_use,
    }


def _archive_features(raw_bytes: bytes) -> list[str]:
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as archive:
            names = {name.lower() for name in archive.namelist()}
    except (OSError, zipfile.BadZipFile):
        return ["invalid_openxml_package"]

    features: list[str] = []
    if any(name.endswith("vbaproject.bin") for name in names):
        features.append("vba_macros")
    if any(name.startswith("xl/externallinks/") for name in names):
        features.append("external_links")
    if "xl/connections.xml" in names:
        features.append("data_connections")
    if any(name.startswith("xl/pivotcache/") for name in names):
        features.append("pivot_cache")
    if any("slicer" in name for name in names):
        features.append("slicers")
    if "xl/calcchain.xml" in names:
        features.append("calculation_chain")
    if any(name.startswith("xl/embeddings/") for name in names):
        features.append("embedded_objects")
    return features


__all__ = ["inspect_workbook_bytes"]
