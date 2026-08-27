"""Read-only workbook capability inspection and canonical source locations."""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table


def _model_workbook() -> bytes:
    workbook = Workbook()
    assumptions = workbook.active
    assumptions.title = "Assumptions"
    assumptions.append(["Input", "Value"])
    assumptions.append(["NOI", 1_000_000])
    assumptions.append(["Cap rate", 0.08])
    assumptions.add_table(Table(displayName="Inputs", ref="A1:B3"))
    validation = DataValidation(type="decimal", operator="between", formula1=0, formula2=1)
    assumptions.add_data_validation(validation)
    validation.add(assumptions["B3"])
    assumptions.merge_cells("D1:E1")

    model = workbook.create_sheet("Model")
    model["A1"] = "Value"
    model["B1"] = "=Assumptions!B2/Assumptions!B3"
    audit = workbook.create_sheet("Audit")
    audit.sheet_state = "hidden"
    audit["A1"] = "=SUM(Model!B1)"
    workbook.defined_names.add(DefinedName(
        "PropertyNOI", attr_text="Assumptions!$B$2",
    ))
    payload = io.BytesIO()
    workbook.save(payload)
    return payload.getvalue()


def test_workbook_inspection_exposes_formulas_names_and_hidden_sheets() -> None:
    from cyrenza.vault.workbook_inspection import inspect_workbook_bytes

    result = inspect_workbook_bytes(_model_workbook(), document_type="xlsx")

    assert result["status"] == "inspected"
    assert result["round_trip_status"] == "not_attempted"
    assert result["evidence_use"] == "candidate_extraction_allowed"
    assert result["formula_count"] == 2
    assert {item["cell_range"] for item in result["formula_locators"]} == {
        "B1", "A1",
    }
    assert result["defined_names"][0]["name"] == "PropertyNOI"
    assert next(
        sheet for sheet in result["sheets"] if sheet["name"] == "Audit"
    )["state"] == "hidden"
    assumptions = next(
        sheet for sheet in result["sheets"] if sheet["name"] == "Assumptions"
    )
    assert assumptions["tables"] == [{"name": "Inputs", "range": "A1:B3"}]
    assert assumptions["data_validation_count"] == 1
    assert assumptions["merged_ranges"] == ["D1:E1"]


def test_workbook_formulas_become_exact_canonical_nodes() -> None:
    from cyrenza.cre.document_structure import build_canonical_document
    from cyrenza.models import VaultFileRow
    from cyrenza.vault.workbook_inspection import inspect_workbook_bytes

    workbook = inspect_workbook_bytes(_model_workbook(), document_type="xlsx")
    file_row = VaultFileRow(
        id="workbook-structure",
        tenant_id="tenant",
        workspace_id="workspace",
        filename="underwriting.xlsx",
        document_type="xlsx",
        storage_path="test/underwriting.xlsx",
        size_bytes=100,
        status="ready",
        security_status="clean",
        owner_id="user",
    )
    canonical = build_canonical_document(
        file_row=file_row,
        extraction={
            "text": "Workbook model",
            "quality": {"method": "digital", "confidence": 0.95},
            "workbook": workbook,
        },
    )

    formulas = [node for node in canonical.nodes if node["kind"] == "formula_cell"]
    assert canonical.status == "complete"
    assert canonical.metrics["formula_count"] == 2
    assert {tuple(node["locator"].values()) for node in formulas} == {
        ("Model", "B1"), ("Audit", "A1"),
    }
    assert canonical.metrics["workbook_round_trip_status"] == "not_attempted"


def test_legacy_binary_workbooks_fail_explicitly() -> None:
    from cyrenza.vault.workbook_inspection import inspect_workbook_bytes

    result = inspect_workbook_bytes(b"legacy-binary", document_type="xls")

    assert result["status"] == "unsupported_legacy_binary"
    assert result["evidence_use"] == "blocked"
    assert result["unsupported_features"] == ["legacy_binary_workbook"]
