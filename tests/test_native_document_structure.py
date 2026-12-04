"""Native Office/email recovery keeps structure and source-native locators."""
from __future__ import annotations

import io
import subprocess
from email.message import EmailMessage
from types import SimpleNamespace


def _file(document_type: str, filename: str):
    return SimpleNamespace(
        document_type=document_type,
        filename=filename,
        content_hash="a" * 64,
        storage_path=f"test/{filename}",
    )


def test_docx_recovers_sections_headers_tables_and_canonical_locators() -> None:
    from docx import Document

    from cyrenza.cre.document_structure import build_canonical_document
    from cyrenza.vault.native_structure import inspect_native_structure

    document = Document()
    document.sections[0].header.paragraphs[0].text = "Confidential"
    document.sections[0].footer.paragraphs[0].text = "Cyrenza evidence"
    document.add_heading("Lease economics", level=1)
    document.add_paragraph("Tenant: North Quay Market")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Term"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Monthly rent"
    table.cell(1, 1).text = "R125,000"
    stream = io.BytesIO()
    document.save(stream)

    native = inspect_native_structure(stream.getvalue(), "docx")
    canonical = build_canonical_document(
        file_row=_file("docx", "lease.docx"),
        extraction={
            "text": "Lease economics\nTenant: North Quay Market",
            "quality": {"method": "digital", "confidence": 0.99},
            "native_structure": native,
        },
    )

    assert native["status"] == "complete"
    assert canonical.status == "complete"
    assert canonical.by_id["docx:table:1:row:2:cell:2"]["locator"] == {
        "table": 1, "row": 2, "column": 2,
    }
    assert canonical.by_id["docx:section:1:header"]["text"] == "Confidential"
    assert canonical.by_id["docx:section:1:footer"]["text"] == "Cyrenza evidence"


def test_pptx_recovers_slide_geometry_tables_and_notes() -> None:
    from pptx import Presentation
    from pptx.util import Inches

    from cyrenza.cre.document_structure import build_canonical_document
    from cyrenza.vault.native_structure import inspect_native_structure

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text = "Debt terms"
    table = slide.shapes.add_table(
        2, 2, Inches(1), Inches(2), Inches(6), Inches(1),
    ).table
    table.cell(0, 0).text = "Lender"
    table.cell(0, 1).text = "Rate"
    table.cell(1, 0).text = "First Bank"
    table.cell(1, 1).text = "6.25%"
    slide.notes_slide.notes_text_frame.text = "Confirm against executed term sheet."
    stream = io.BytesIO()
    presentation.save(stream)

    native = inspect_native_structure(stream.getvalue(), "pptx")
    canonical = build_canonical_document(
        file_row=_file("pptx", "terms.pptx"),
        extraction={
            "text": "Debt terms",
            "quality": {"method": "digital", "confidence": 0.99},
            "native_structure": native,
        },
    )

    cells = [node for node in canonical.nodes if node["kind"] == "table_cell"]
    assert any(
        node["text"] == "6.25%"
        and node["locator"]["slide"] == 1
        and node["locator"]["row"] == 2
        and node["locator"]["column"] == 2
        for node in cells
    )
    assert any(
        node["kind"] == "speaker_notes"
        and "executed term sheet" in node["text"]
        for node in canonical.nodes
    )


def test_eml_recovers_headers_bodies_and_attachment_inventory() -> None:
    from cyrenza.cre.document_classification import classify_cre_document
    from cyrenza.cre.document_interpretation import _extract_deterministic_candidates
    from cyrenza.cre.document_structure import build_canonical_document
    from cyrenza.cre.evidence_contracts import evidence_contract
    from cyrenza.vault.native_structure import inspect_native_structure

    message = EmailMessage()
    message["Subject"] = "Revised acquisition terms"
    message["From"] = "broker@example.com"
    message["To"] = "investments@example.com"
    message["Date"] = "Mon, 24 Aug 2026 10:30:00 +0200"
    message.set_content("The seller revised the closing date to 30 September 2026.")
    attachment = b"source package"
    message.add_attachment(
        attachment,
        maintype="application",
        subtype="pdf",
        filename="term-sheet.pdf",
    )

    native = inspect_native_structure(message.as_bytes(), "eml")
    canonical = build_canonical_document(
        file_row=_file("eml", "broker.eml"),
        extraction={
            "text": "Revised acquisition terms",
            "quality": {"method": "digital", "confidence": 0.99},
            "native_structure": native,
        },
    )

    assert canonical.by_id["eml:header:subject"]["locator"] == {
        "header": "subject",
    }
    attachment_node = next(
        node for node in canonical.nodes if node["kind"] == "email_attachment"
    )
    assert attachment_node["text"] == "term-sheet.pdf"
    assert attachment_node["attributes"]["size_bytes"] == len(attachment)
    assert len(attachment_node["attributes"]["sha256"]) == 64
    predictions = classify_cre_document(
        filename="broker.eml", text=canonical.text,
    )
    candidates = _extract_deterministic_candidates(
        canonical, evidence_contract("broker_correspondence"),
    )
    by_key = {candidate.canonical_key: candidate for candidate in candidates}
    assert predictions[0].document_kind == "broker_correspondence"
    assert by_key["correspondence.sender"].value == "broker@example.com"
    assert by_key["correspondence.date"].value == "2026-08-24"


def test_model_node_batching_covers_the_tail_without_silent_limits() -> None:
    from cyrenza.cre.document_interpretation import _batch_model_nodes

    nodes = [
        {"id": f"paragraph:{index}", "kind": "paragraph", "text": "x" * 500}
        for index in range(1, 902)
    ]

    batches = _batch_model_nodes(nodes, max_nodes=100, max_characters=20_000)

    flattened = [node for batch in batches for node in batch]
    assert flattened == nodes
    assert flattened[-1]["id"] == "paragraph:901"
    assert len(batches) > 9


def test_long_form_semantics_resolve_sections_terms_and_cross_references() -> None:
    from cyrenza.cre.document_semantics import derive_semantic_nodes

    source = [{
        "id": "page:4:region:2",
        "kind": "region",
        "text": (
            "SECTION 3.2 Financial Covenants\n"
            '"Debt Yield" means Net Operating Income divided by Loan Balance.\n'
            "3.3) Borrower shall comply with Section 3.2 and Exhibit A.\n"
            "EXHIBIT A Covenant Calculations"
        ),
        "locator": {"page": 4, "bounding_box": [10, 20, 500, 700]},
        "parent_id": "page:4",
    }]

    nodes, metrics = derive_semantic_nodes(source)

    defined_term = next(node for node in nodes if node["kind"] == "defined_term")
    section_reference = next(
        node for node in nodes
        if node["kind"] == "cross_reference"
        and node["attributes"]["label"] == "section 3 2"
    )
    exhibit_reference = next(
        node for node in nodes
        if node["kind"] == "cross_reference"
        and node["attributes"]["label"] == "exhibit a"
    )
    assert defined_term["attributes"]["term"] == "Debt Yield"
    assert defined_term["locator"]["page"] == 4
    assert section_reference["attributes"]["target_node_id"].endswith(":section")
    assert exhibit_reference["attributes"]["target_node_id"].endswith(":exhibit")
    assert metrics["defined_term_count"] == 1
    assert metrics["resolved_cross_reference_count"] == 2


def test_non_controlling_notes_and_truncated_nodes_cannot_admit_facts() -> None:
    from cyrenza.cre.document_interpretation import (
        CandidateInput,
        _candidate_findings,
    )
    from cyrenza.cre.evidence_contracts import EvidenceFieldSpec

    item = CandidateInput(
        canonical_key="loan.interest_rate",
        value=0.0625,
        display_value="6.25%",
        data_type="percentage",
        source_node_id="pptx:slide:1:notes",
        quoted_text="Interest rate: 6.25%",
        extraction_method="model_contract",
        confidence=0.99,
    )
    spec = EvidenceFieldSpec(
        key="loan.interest_rate",
        label="Interest rate",
        data_type="percentage",
        aliases=("interest rate",),
    )

    findings = _candidate_findings(
        item,
        node={
            "text": "Interest rate: 6.25%",
            "attributes": {"review_required": True, "text_truncated": True},
        },
        spec=spec,
    )

    assert {finding["code"] for finding in findings} >= {
        "non_controlling_source_context_requires_review",
        "source_node_text_is_truncated",
    }


def test_cross_candidate_rules_block_impossible_dates_percentages_and_totals() -> None:
    from cyrenza.cre.document_interpretation import _apply_cross_candidate_checks

    def candidate(key: str, value):
        return SimpleNamespace(
            canonical_key=key,
            value=value,
            scope_type="document_row",
            scope_id="row-1",
            validation_status="passed",
            admission_status="candidate",
            validation_findings=[],
        )

    candidates = [
        candidate("lease.commencement_date", "2032-01-01"),
        candidate("lease.expiration_date", "2031-01-01"),
        candidate("loan.interest_rate", 1.25),
        candidate("budget.original", 100),
        candidate("budget.approved_changes", 20),
        candidate("budget.revised", 150),
    ]

    _apply_cross_candidate_checks([
        (item, None, None) for item in candidates
    ])

    findings = {
        finding["code"]
        for item in candidates
        for finding in item.validation_findings
    }
    assert findings >= {
        "lease_term_date_order_invalid",
        "percentage_outside_valid_range",
        "revised_budget_does_not_reconcile",
    }
    assert all(item.admission_status == "needs_review" for item in candidates)


def _fake_soffice(command, **_kwargs):
    from pathlib import Path

    source = Path(command[-1])
    output_dir = Path(command[command.index("--outdir") + 1])
    target_type = command[command.index("--convert-to") + 1]
    target = output_dir / f"{source.stem}.{target_type}"
    if target_type == "docx":
        from docx import Document

        document = Document()
        document.add_paragraph("Tenant: Converted Market LLC")
        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Term"
        table.cell(0, 1).text = "Value"
        table.cell(1, 0).text = "Rent"
        table.cell(1, 1).text = "$125,000"
        document.save(target)
    else:
        import openpyxl

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Rent Roll"
        sheet.append(["Tenant", "Monthly Rent"])
        sheet.append(["Converted Market LLC", 125000])
        workbook.save(target)
    return subprocess.CompletedProcess(command, 0, stdout=b"", stderr=b"")


async def _legacy_read(document_type: str, monkeypatch):
    from cyrenza.vault.reader import _extract_content_from_bytes

    monkeypatch.setattr("cyrenza.vault.reader.shutil.which", lambda _name: "/soffice")
    monkeypatch.setattr("cyrenza.vault.reader.subprocess.run", _fake_soffice)
    with monkeypatch.context() as context:
        context.setenv("CYRENZA_PARSER_MODE", "quality")
        return await _extract_content_from_bytes(b"legacy-ole", document_type)


def test_legacy_doc_and_xls_use_isolated_conversion_without_losing_tables(
    monkeypatch,
) -> None:
    import asyncio

    from cyrenza.vault.reader import _extract_tables_from_bytes

    doc_text = asyncio.run(_legacy_read("doc", monkeypatch))
    doc_tables = _extract_tables_from_bytes(b"legacy-ole", "doc")
    assert "Converted Market LLC" in doc_text
    assert doc_tables[0]["rows"][0] == ["Rent", "$125,000"]

    xls_text = asyncio.run(_legacy_read("xls", monkeypatch))
    xls_tables = _extract_tables_from_bytes(b"legacy-ole", "xls")
    assert "Converted Market LLC" in xls_text
    assert xls_tables[0]["sheet"] == "Rent Roll"
    assert xls_tables[0]["rows"][0] == ["Converted Market LLC", "125000"]
