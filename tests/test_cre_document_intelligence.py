"""End-to-end document intelligence, admission and authority tests."""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from tests.conftest import auth_headers


async def _seed_document(
    test_client,
    *,
    suffix: str,
    document_kind: str,
    filename: str,
    document_type: str,
    deal_id: str | None = None,
) -> tuple[str, str]:
    from cyrenza.models import DealDocumentRow, DealRow, PropertyRow, VaultFileRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        if deal_id is None:
            property_row = PropertyRow(
                id=f"property-intelligence-{suffix}",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                name=f"{suffix.title()} Property",
                asset_class="office",
                currency="ZAR",
                created_by_user_id="test-user-123",
            )
            deal = DealRow(
                id=f"deal-intelligence-{suffix}",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                property_id=property_row.id,
                name=f"{suffix.title()} Deal",
                deal_type="acquisition",
                currency="ZAR",
                created_by_user_id="test-user-123",
            )
            session.add_all([property_row, deal])
            deal_id = deal.id
        file_row = VaultFileRow(
            id=f"file-intelligence-{suffix}",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename=filename,
            document_type=document_type,
            size_bytes=1024,
            storage_path=f"test/{filename}",
            content_hash=(suffix * 64)[:64],
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        document = DealDocumentRow(
            id=f"document-intelligence-{suffix}",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal_id,
            vault_file_id=file_row.id,
            document_kind=document_kind,
            effective_date=date(2026, 8, 1),
            linked_by_user_id="test-user-123",
        )
        session.add_all([file_row, document])
        await session.commit()
    return deal_id, document.id


def test_evidence_contracts_cover_the_complete_document_taxonomy() -> None:
    from cyrenza.cre.evidence_contracts import (
        SYSTEM_EVIDENCE_CONTRACT_VERSION,
        SYSTEM_EVIDENCE_CONTRACTS,
    )
    from cyrenza.cre.taxonomy import DOCUMENT_KINDS

    assert set(SYSTEM_EVIDENCE_CONTRACTS) == set(DOCUMENT_KINDS)
    assert len(SYSTEM_EVIDENCE_CONTRACTS) == 33
    assert all(
        contract.version == SYSTEM_EVIDENCE_CONTRACT_VERSION
        and contract.fields
        for contract in SYSTEM_EVIDENCE_CONTRACTS.values()
    )
    assert SYSTEM_EVIDENCE_CONTRACTS["lease"].authority_rules
    assert SYSTEM_EVIDENCE_CONTRACTS["lease_amendment"].relationship_types
    assert "default.events" in SYSTEM_EVIDENCE_CONTRACTS[
        "default_notice"
    ].required_keys


def test_canonical_structure_preserves_exact_spreadsheet_cells_and_pdf_regions() -> None:
    from cyrenza.cre.document_structure import build_canonical_document
    from cyrenza.models import VaultFileRow

    spreadsheet = VaultFileRow(
        id="structure-sheet",
        tenant_id="tenant",
        workspace_id="workspace",
        filename="tenant-schedule.xlsx",
        document_type="xlsx",
        storage_path="test/tenant-schedule.xlsx",
        size_bytes=10,
        status="ready",
        security_status="clean",
        owner_id="user",
    )
    canonical = build_canonical_document(
        file_row=spreadsheet,
        extraction={
            "text": "Tenant Schedule",
            "quality": {"method": "digital", "confidence": 0.95},
            "tables": [{
                "sheet": "Occupancy",
                "headers": ["Lessee", "Monthly Rental"],
                "rows": [["North Quay", "R125000"]],
            }],
        },
    )
    cell = canonical.by_id["table:1:row:2:cell:2"]
    assert canonical.status == "complete"
    assert cell["locator"] == {
        "sheet": "Occupancy",
        "table": 1,
        "row": 2,
        "column": 2,
        "column_label": "Monthly Rental",
        "cell_range": "B2",
    }
    assert len(cell["source_hash"]) == 64

    pdf = VaultFileRow(
        id="structure-pdf",
        tenant_id="tenant",
        workspace_id="workspace",
        filename="loan-agreement.pdf",
        document_type="pdf",
        storage_path="test/loan-agreement.pdf",
        size_bytes=10,
        status="ready",
        security_status="clean",
        owner_id="user",
    )
    canonical = build_canonical_document(
        file_row=pdf,
        extraction={
            "text": "LOAN AGREEMENT",
            "quality": {"method": "digital", "confidence": 0.95},
            "pages": [{
                "page_number": 1,
                "state": "native_text",
                "confidence": 0.95,
                "layout_regions": [{
                    "bbox": [10, 20, 300, 60],
                    "text": "Borrower: Atlantic Owner LLC",
                    "kind": "native_block",
                }],
            }],
        },
    )
    region = canonical.by_id["page:1:region:1"]
    assert region["locator"] == {
        "page": 1, "bounding_box": [10, 20, 300, 60],
    }

    canonical = build_canonical_document(
        file_row=pdf,
        extraction={
            "text": "Tenant Suite Rent\nNorth Quay G01 R125000",
            "quality": {"method": "ocr_tesseract_rotation", "confidence": 0.92},
            "pages": [{
                "page_number": 2,
                "state": "ocr_complete",
                "confidence": 0.92,
                "text": "Tenant Suite Rent\nNorth Quay G01 R125000",
            }],
            "tables": [{
                "page": 2,
                "headers": ["Tenant", "Suite", "Rent"],
                "rows": [["North Quay", "G01", "R125000"]],
                "cell_boxes": [[
                    [10, 120, 90, 140],
                    [150, 120, 180, 140],
                    [230, 120, 300, 140],
                ]],
                "cell_confidences": [[0.96, 0.79, 0.94]],
                "confidence": 0.93,
                "source_resolution": "cell",
                "extraction_method": "ocr_layout",
            }],
        },
    )
    ocr_cell = canonical.by_id["table:1:row:2:cell:3"]
    assert ocr_cell["locator"]["bounding_box"] == [230, 120, 300, 140]
    assert ocr_cell["attributes"] == {
        "header": "Rent",
        "confidence": 0.94,
        "source_resolution": "cell",
        "extraction_method": "ocr_layout",
    }


def test_document_structure_selects_recovered_high_fidelity_ocr() -> None:
    from cyrenza.cre.document_structure import _select_extraction

    primary = {
        "text": "thin",
        "quality": {"method": "digital", "confidence": 0.50},
        "pages": [{"page_number": 1, "state": "ocr_required"}],
    }
    retry = {
        "text": "Recovered rent roll with complete tenant rows and totals.",
        "quality": {"method": "ocr_vision", "confidence": 0.90},
        "pages": [{"page_number": 1, "state": "ocr_complete"}],
    }

    selected = _select_extraction(primary, retry)

    assert selected["text"] == retry["text"]
    assert selected["quality"]["high_fidelity_retry_attempted"] is True
    assert selected["quality"]["high_fidelity_retry_selected"] is True
    assert selected["quality"]["retry_quality_score"] \
        > selected["quality"]["primary_quality_score"]


def test_document_structure_keeps_stronger_primary_after_bounded_retry() -> None:
    from cyrenza.cre.document_structure import _select_extraction

    primary = {
        "text": "Complete native document text.",
        "quality": {"method": "digital", "confidence": 0.95},
        "pages": [{"page_number": 1, "state": "native_text"}],
    }
    retry = {
        "text": "fragment",
        "quality": {"method": "ocr_tesseract", "confidence": 0.80},
        "pages": [{"page_number": 1, "state": "ocr_required"}],
    }

    selected = _select_extraction(primary, retry)

    assert selected["text"] == primary["text"]
    assert selected["quality"]["high_fidelity_retry_attempted"] is True
    assert selected["quality"]["high_fidelity_retry_selected"] is False


@pytest.mark.asyncio
async def test_unseen_semantic_table_is_typed_sourced_and_admitted(
    test_client,
) -> None:
    from cyrenza.cre.document_interpretation import interpret_deal_document
    from cyrenza.models import (
        DocumentCandidateFactRow,
        DocumentCandidateFactSourceRow,
        ExtractedFieldRow,
    )

    deal_id, document_id = await _seed_document(
        test_client,
        suffix="semantic-rent",
        document_kind="rent_roll",
        filename="tenant-schedule.xlsx",
        document_type="xlsx",
    )
    factory = test_client._transport.app.state.session_factory_test
    result = await interpret_deal_document(
        document_id,
        session_factory=factory,
        extraction={
            "text": "Tenant Schedule",
            "quality": {"method": "digital", "confidence": 0.95},
            "tables": [{
                "sheet": "Occupancy Ledger",
                "headers": ["Lessee", "Monthly Rental", "Lease Expiry"],
                "rows": [["North Quay Market", "R125000", "30 June 2031"]],
            }],
        },
        allow_model=False,
    )
    assert result.outcome == "interpreted"
    assert result.candidate_count == 3
    assert result.admitted_count == 3
    assert result.exception_count == 0

    async with factory() as session:
        candidates = list((await session.scalars(select(DocumentCandidateFactRow).where(
            DocumentCandidateFactRow.deal_document_id == document_id,
        ))).all())
        assert {candidate.canonical_key for candidate in candidates} == {
            "lease.tenant_name", "lease.base_rent_monthly", "lease.expiration_date",
        }
        assert all(candidate.admission_status == "admitted" for candidate in candidates)
        rent = next(
            candidate for candidate in candidates
            if candidate.canonical_key == "lease.base_rent_monthly"
        )
        source = await session.scalar(select(DocumentCandidateFactSourceRow).where(
            DocumentCandidateFactSourceRow.candidate_fact_id == rent.id,
        ))
        assert source.sheet_name == "Occupancy Ledger"
        assert source.cell_range == "B2"
        assert source.quoted_text == "R125000"
        admitted = list((await session.scalars(select(ExtractedFieldRow).where(
            ExtractedFieldRow.deal_id == deal_id,
            ExtractedFieldRow.is_current.is_(True),
        ))).all())
        assert len(admitted) == 3
        assert all(field.review_status == "system_validated" for field in admitted)


@pytest.mark.asyncio
async def test_low_confidence_ocr_cannot_admit_authoritative_deal_evidence(
    test_client,
) -> None:
    from cyrenza.cre.document_interpretation import interpret_deal_document
    from cyrenza.models import (
        DealProductionExceptionRow,
        DocumentCandidateFactRow,
        ExtractedFieldRow,
    )

    deal_id, document_id = await _seed_document(
        test_client,
        suffix="unsafe-ocr-loan",
        document_kind="loan_agreement",
        filename="executed-loan-agreement.pdf",
        document_type="pdf",
    )
    text = (
        "LOAN AGREEMENT\nBorrower: Atlantic Owner LLC\n"
        "Lender: Cape Credit Fund\nOriginal loan amount: R100,000,000"
    )
    factory = test_client._transport.app.state.session_factory_test
    result = await interpret_deal_document(
        document_id,
        session_factory=factory,
        extraction={
            "text": text,
            "quality": {
                "method": "ocr_vision", "confidence": 0.71,
                "complete": False, "ocr_used": True,
            },
            "pages": [{
                "page_number": 1,
                "state": "ocr_low_confidence",
                "confidence": 0.71,
                "method": "ocr_vision",
                "text": text,
                "layout_regions": [{
                    "bbox": [0, 0, 600, 800],
                    "text": text,
                    "kind": "ocr_vision_page",
                    "source_resolution": "page_only",
                    "confidence": 0.71,
                }],
            }],
        },
        allow_model=False,
    )

    assert result.outcome == "interpreted_with_exceptions"
    assert result.candidate_count == 3
    assert result.admitted_count == 0
    async with factory() as session:
        candidates = list((await session.scalars(select(
            DocumentCandidateFactRow,
        ).where(
            DocumentCandidateFactRow.deal_document_id == document_id,
        ))).all())
        assert all(candidate.validation_status == "requires_review" for candidate in candidates)
        assert all(any(
            finding["code"] == "document_quality_requires_review"
            for finding in candidate.validation_findings
        ) for candidate in candidates)
        admitted = list((await session.scalars(select(
            ExtractedFieldRow,
        ).where(ExtractedFieldRow.deal_id == deal_id))).all())
        assert admitted == []
        blocked_candidate_id = candidates[0].id
        exception = await session.scalar(select(DealProductionExceptionRow).where(
            DealProductionExceptionRow.deal_document_id == document_id,
            DealProductionExceptionRow.category == "candidate_review",
        ))
        assert exception is not None
        assert exception.route == "system_production"

    override = await test_client.patch(
        f"/v1/deals/{deal_id}/documents/{document_id}/candidate-facts/"
        f"{blocked_candidate_id}",
        headers=auth_headers(),
        json={"decision": "approved"},
    )
    assert override.status_code == 409, override.text
    assert "customer approval cannot override" in override.text


@pytest.mark.asyncio
async def test_scanned_table_admits_safe_cells_and_blocks_uncertain_cells(
    test_client,
) -> None:
    from cyrenza.cre.document_interpretation import interpret_deal_document
    from cyrenza.models import (
        DocumentCandidateFactRow,
        DocumentCandidateFactSourceRow,
        ExtractedFieldRow,
    )

    deal_id, document_id = await _seed_document(
        test_client,
        suffix="scanned-rent-roll",
        document_kind="rent_roll",
        filename="scanned-rent-roll.pdf",
        document_type="pdf",
    )
    factory = test_client._transport.app.state.session_factory_test
    result = await interpret_deal_document(
        document_id,
        session_factory=factory,
        extraction={
            "text": "Lessee Monthly Rental\nNorth Quay R125000",
            "quality": {
                "method": "ocr_tesseract_rotation",
                "confidence": 0.91,
                "complete": True,
                "ocr_used": True,
            },
            "pages": [{
                "page_number": 3,
                "state": "ocr_complete",
                "confidence": 0.91,
                "method": "ocr_tesseract_rotation",
                "text": "Lessee Monthly Rental\nNorth Quay R125000",
            }],
            "tables": [{
                "page": 3,
                "headers": ["Lessee", "Monthly Rental"],
                "rows": [["North Quay", "R125000"]],
                "cell_boxes": [[
                    [35, 140, 120, 160], [330, 140, 410, 160],
                ]],
                "cell_confidences": [[0.96, 0.79]],
                "confidence": 0.92,
                "source_resolution": "cell",
                "extraction_method": "ocr_layout",
            }],
        },
        allow_model=False,
    )

    assert result.candidate_count == 2
    assert result.admitted_count == 1
    async with factory() as session:
        candidates = list((await session.scalars(select(
            DocumentCandidateFactRow,
        ).where(
            DocumentCandidateFactRow.deal_document_id == document_id,
        ))).all())
        by_key = {candidate.canonical_key: candidate for candidate in candidates}
        assert by_key["lease.tenant_name"].admission_status == "admitted"
        rent = by_key["lease.base_rent_monthly"]
        assert rent.admission_status == "needs_review"
        assert any(
            finding["code"] == "ocr_region_confidence_below_admission_threshold"
            for finding in rent.validation_findings
        )
        rent_source = await session.scalar(select(
            DocumentCandidateFactSourceRow,
        ).where(
            DocumentCandidateFactSourceRow.candidate_fact_id == rent.id,
        ))
        assert rent_source.page_number == 3
        assert rent_source.bounding_box == {
            "coordinates": [330, 140, 410, 160],
        }
        admitted = list((await session.scalars(select(
            ExtractedFieldRow,
        ).where(ExtractedFieldRow.deal_id == deal_id))).all())
        assert [field.canonical_key for field in admitted] == [
            "lease.tenant_name",
        ]


@pytest.mark.asyncio
async def test_long_form_contract_reserves_material_clause_for_review(
    test_client,
) -> None:
    from cyrenza.cre.document_interpretation import interpret_deal_document
    from cyrenza.models import DocumentCandidateFactRow, ExtractedFieldRow

    deal_id, document_id = await _seed_document(
        test_client,
        suffix="long-loan",
        document_kind="loan_agreement",
        filename="executed-loan-agreement.pdf",
        document_type="pdf",
    )
    text = (
        "LOAN AGREEMENT\nBorrower: Atlantic Owner LLC\n"
        "Lender: Cape Credit Fund\nOriginal loan amount: R100,000,000\n"
        "Minimum DSCR shall be 1.25x."
    )
    factory = test_client._transport.app.state.session_factory_test
    result = await interpret_deal_document(
        document_id,
        session_factory=factory,
        extraction={
            "text": text,
            "quality": {"method": "digital", "confidence": 0.95},
            "pages": [{
                "page_number": 1,
                "state": "native_text",
                "confidence": 0.95,
                "layout_regions": [{
                    "bbox": [20, 20, 550, 700],
                    "text": text,
                    "kind": "native_block",
                }],
            }],
        },
        model_candidates=[{
            "canonical_key": "loan.covenants",
            "value": "Minimum DSCR shall be 1.25x",
            "source_node_id": "page:1",
            "quoted_text": "Minimum DSCR shall be 1.25x.",
            "confidence": 0.98,
        }],
        allow_model=False,
    )
    assert result.outcome == "interpreted_with_exceptions"
    assert result.admitted_count >= 3

    async with factory() as session:
        covenant = await session.scalar(select(DocumentCandidateFactRow).where(
            DocumentCandidateFactRow.deal_document_id == document_id,
            DocumentCandidateFactRow.canonical_key == "loan.covenants",
        ))
        assert covenant.validation_status == "requires_review"
        assert covenant.admission_status == "needs_review"
        assert any(
            finding["code"] == "professional_interpretation_required"
            for finding in covenant.validation_findings
        )
        admitted_keys = set((await session.scalars(select(
            ExtractedFieldRow.canonical_key,
        ).where(ExtractedFieldRow.deal_id == deal_id))).all())
        assert {
            "loan.borrower", "loan.lender", "loan.original_amount",
        } <= admitted_keys

    listed = await test_client.get(
        f"/v1/deals/{deal_id}/documents/{document_id}/candidate-facts",
        headers=auth_headers(),
        params={"admission_status": "needs_review"},
    )
    assert listed.status_code == 200, listed.text
    assert any(
        candidate["canonical_key"] == "loan.covenants"
        and candidate["sources"][0]["page_number"] == 1
        for candidate in listed.json()["candidates"]
    )


@pytest.mark.asyncio
async def test_confirmed_amendment_can_supersede_reviewed_effective_term(
    test_client,
) -> None:
    from cyrenza.cre.document_interpretation import interpret_deal_document
    from cyrenza.models import (
        DealDocumentRelationshipRow,
        DocumentCandidateFactRow,
        ExtractedFieldRow,
    )

    deal_id, lease_document_id = await _seed_document(
        test_client,
        suffix="base-lease",
        document_kind="lease",
        filename="executed-lease-agreement.pdf",
        document_type="pdf",
    )
    factory = test_client._transport.app.state.session_factory_test
    base_text = (
        "LEASE AGREEMENT\nTenant: North Quay Pharmacy\n"
        "Expiration date: 30 June 2030"
    )
    await interpret_deal_document(
        lease_document_id,
        session_factory=factory,
        extraction={
            "text": base_text,
            "quality": {"method": "digital", "confidence": 0.95},
            "pages": [{
                "page_number": 1,
                "state": "native_text",
                "confidence": 0.95,
                "layout_regions": [{
                    "bbox": [10, 10, 500, 500], "text": base_text,
                    "kind": "native_block",
                }],
            }],
        },
        allow_model=False,
    )
    _same_deal, amendment_document_id = await _seed_document(
        test_client,
        suffix="lease-amendment",
        document_kind="lease_amendment",
        filename="second-lease-amendment.pdf",
        document_type="pdf",
        deal_id=deal_id,
    )
    amendment_text = (
        "SECOND LEASE AMENDMENT\nTenant: North Quay Pharmacy\n"
        "Amendment date: 1 August 2026\n"
        "Revised expiration date: 30 June 2032\n"
        "Changed terms: The term is extended by two years."
    )
    await interpret_deal_document(
        amendment_document_id,
        session_factory=factory,
        extraction={
            "text": amendment_text,
            "quality": {"method": "digital", "confidence": 0.95},
            "pages": [{
                "page_number": 1,
                "state": "native_text",
                "confidence": 0.95,
                "layout_regions": [{
                    "bbox": [10, 10, 500, 700], "text": amendment_text,
                    "kind": "native_block",
                }],
            }],
        },
        model_candidates=[{
            "canonical_key": "amendment.changed_terms",
            "value": "The term is extended by two years",
            "source_node_id": "page:1",
            "quoted_text": "Changed terms: The term is extended by two years.",
            "confidence": 0.98,
        }],
        allow_model=False,
    )
    async with factory() as session:
        relationship = await session.scalar(select(DealDocumentRelationshipRow).where(
            DealDocumentRelationshipRow.from_document_id == amendment_document_id,
        ))
        assert relationship.relationship_type == "amends"
        assert relationship.status == "proposed"
        relationship_id = relationship.id
        expiration = await session.scalar(select(DocumentCandidateFactRow).where(
            DocumentCandidateFactRow.deal_document_id == amendment_document_id,
            DocumentCandidateFactRow.canonical_key == "lease.expiration_date",
        ))
        assert expiration.admission_status == "needs_review"
        expiration_id = expiration.id

    confirmed = await test_client.patch(
        f"/v1/deals/{deal_id}/document-relationships/{relationship_id}",
        headers=auth_headers(),
        json={"decision": "confirmed"},
    )
    assert confirmed.status_code == 200, confirmed.text
    approved = await test_client.patch(
        f"/v1/deals/{deal_id}/documents/{amendment_document_id}/candidate-facts/{expiration_id}",
        headers=auth_headers(),
        json={"decision": "approved"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["candidate"]["admission_status"] == "admitted"

    async with factory() as session:
        expirations = list((await session.scalars(select(ExtractedFieldRow).where(
            ExtractedFieldRow.deal_id == deal_id,
            ExtractedFieldRow.canonical_key == "lease.expiration_date",
        ).order_by(ExtractedFieldRow.created_at))).all())
        assert len(expirations) == 2
        assert [field.is_current for field in expirations] == [False, True]
        assert expirations[1].supersedes_field_id == expirations[0].id
        assert expirations[1].review_status == "approved"


@pytest.mark.asyncio
async def test_amendment_authority_uses_subject_evidence_and_blocks_ambiguity(
    test_client,
) -> None:
    from cyrenza.cre.document_interpretation import interpret_deal_document
    from cyrenza.models import DealDocumentRelationshipRow, DealProductionExceptionRow

    deal_id, lease_a_id = await _seed_document(
        test_client,
        suffix="authority-lease-a",
        document_kind="lease",
        filename="tenant-a-lease-agreement.pdf",
        document_type="pdf",
    )
    _deal, lease_b_id = await _seed_document(
        test_client,
        suffix="authority-lease-b",
        document_kind="lease",
        filename="tenant-b-lease-agreement.pdf",
        document_type="pdf",
        deal_id=deal_id,
    )
    factory = test_client._transport.app.state.session_factory_test

    async def interpret(document_id: str, text: str) -> None:
        await interpret_deal_document(
            document_id,
            session_factory=factory,
            extraction={
                "text": text,
                "quality": {"method": "digital", "confidence": 0.98},
                "pages": [{
                    "page_number": 1,
                    "state": "native_text",
                    "confidence": 0.98,
                    "layout_regions": [{
                        "bbox": [10, 10, 500, 700],
                        "text": text,
                        "kind": "native_block",
                    }],
                }],
            },
            allow_model=False,
        )

    await interpret(
        lease_a_id,
        "LEASE AGREEMENT\nTenant: Alpha Stores LLC\nExpiration date: 30 June 2030",
    )
    await interpret(
        lease_b_id,
        "LEASE AGREEMENT\nTenant: Beta Market LLC\nExpiration date: 30 June 2031",
    )
    _deal, amendment_id = await _seed_document(
        test_client,
        suffix="authority-amendment-b",
        document_kind="lease_amendment",
        filename="beta-market-first-amendment.pdf",
        document_type="pdf",
        deal_id=deal_id,
    )
    await interpret(
        amendment_id,
        "FIRST LEASE AMENDMENT\nTenant: Beta Market LLC\n"
        "Amendment date: 1 August 2026\nChanged terms: Expiration date revised.",
    )

    async with factory() as session:
        relationship = await session.scalar(select(DealDocumentRelationshipRow).where(
            DealDocumentRelationshipRow.from_document_id == amendment_id,
        ))
        assert relationship is not None
        assert relationship.to_document_id == lease_b_id
        assert relationship.confidence == 0.94

    _deal, ambiguous_id = await _seed_document(
        test_client,
        suffix="authority-amendment-unknown",
        document_kind="lease_amendment",
        filename="unmatched-first-amendment.pdf",
        document_type="pdf",
        deal_id=deal_id,
    )
    await interpret(
        ambiguous_id,
        "FIRST LEASE AMENDMENT\nTenant: Unmatched Tenant LLC\n"
        "Amendment date: 2 August 2026\nChanged terms: Rent revised.",
    )

    async with factory() as session:
        relationship = await session.scalar(select(DealDocumentRelationshipRow).where(
            DealDocumentRelationshipRow.from_document_id == ambiguous_id,
        ))
        assert relationship is None
        exception = await session.scalar(select(DealProductionExceptionRow).where(
            DealProductionExceptionRow.deal_document_id == ambiguous_id,
            DealProductionExceptionRow.category
            == "document_relationship_ambiguous",
        ))
        assert exception is not None
        assert exception.route == "professional_judgment"


@pytest.mark.asyncio
async def test_unsupported_document_has_explicit_terminal_outcome_and_exception(
    test_client,
) -> None:
    from cyrenza.cre.document_interpretation import interpret_deal_document
    from cyrenza.models import DealProductionExceptionRow

    _deal_id, document_id = await _seed_document(
        test_client,
        suffix="unsupported-drawing",
        document_kind="survey",
        filename="boundary-survey.dwg",
        document_type="dwg",
    )
    factory = test_client._transport.app.state.session_factory_test
    result = await interpret_deal_document(
        document_id,
        session_factory=factory,
        extraction={},
        allow_model=False,
    )
    assert result.status == "completed"
    assert result.outcome == "unsupported"
    assert result.exception_count == 1
    async with factory() as session:
        exception = await session.scalar(select(DealProductionExceptionRow).where(
            DealProductionExceptionRow.deal_document_id == document_id,
            DealProductionExceptionRow.status == "open",
        ))
        assert exception.category == "unsupported"
        assert exception.route == "system_production"


@pytest.mark.asyncio
async def test_human_relevance_decision_produces_irrelevant_terminal_outcome(
    test_client,
) -> None:
    from cyrenza.cre.document_interpretation import interpret_deal_document
    from cyrenza.models import (
        DealDocumentInterpretationRunRow,
        DealDocumentRow,
        VaultDocumentStructureRow,
    )

    _deal_id, document_id = await _seed_document(
        test_client,
        suffix="irrelevant-brochure",
        document_kind="other",
        filename="unrelated-company-brochure.pdf",
        document_type="pdf",
    )
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        document = await session.get(DealDocumentRow, document_id)
        document.relevance_status = "irrelevant"
        document.relevance_reason = "No relationship to the property or assignment."
        document.relevance_reviewed_by_user_id = "test-user-123"
        await session.commit()

    result = await interpret_deal_document(
        document_id,
        session_factory=factory,
        extraction={"text": "This content must not be interpreted."},
        allow_model=False,
    )
    assert result.status == "completed"
    assert result.outcome == "irrelevant"
    assert result.candidate_count == 0
    assert result.exception_count == 0

    async with factory() as session:
        run = await session.scalar(select(DealDocumentInterpretationRunRow).where(
            DealDocumentInterpretationRunRow.deal_document_id == document_id,
        ))
        structures = list((await session.scalars(select(
            VaultDocumentStructureRow,
        ).where(
            VaultDocumentStructureRow.vault_file_id == (
                select(DealDocumentRow.vault_file_id).where(
                    DealDocumentRow.id == document_id,
                ).scalar_subquery()
            ),
        ))).all())
        document = await session.get(DealDocumentRow, document_id)
        assert run.outcome == "irrelevant"
        assert structures == []
        assert document.extraction_status == "not_applicable"
        assert document.metadata_["document_interpretation"]["metrics"][
            "relevance"
        ]["reason"] == "No relationship to the property or assignment."


@pytest.mark.asyncio
async def test_document_kind_is_predicted_when_link_request_omits_it(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import DealRow, PropertyRow, VaultFileRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id="property-auto-classification",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Auto Classification Property",
            asset_class="office",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-auto-classification",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Auto Classification Deal",
            deal_type="lease_transaction",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        file_row = VaultFileRow(
            id="file-auto-classification",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="second-lease-amendment.pdf",
            document_type="pdf",
            size_bytes=512,
            storage_path="test/second-lease-amendment.pdf",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        session.add_all([property_row, deal, file_row])
        await session.commit()
    monkeypatch.setattr(
        "cyrenza.routers.cre_deals.schedule_deal_document_ingestion",
        lambda document, vault_file, **_kwargs: None,
    )
    response = await test_client.post(
        "/v1/deals/deal-auto-classification/documents",
        headers=auth_headers(),
        json={"vault_file_id": "file-auto-classification"},
    )
    assert response.status_code == 201, response.text
    document = response.json()["document"]
    assert document["document_kind"] == "lease_amendment"
    assert document["metadata"]["document_classification"]["source"] == (
        "automatic_filename"
    )
    assert document["metadata"]["document_classification"]["confirmed"] is False
