"""Valuation is deterministic, evidence-governed and pending human review."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from cyrenza.models import (
    DealDocumentRow,
    DealRow,
    DealValuationRunRow,
    ExtractedFieldRow,
    ExtractedFieldSourceRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkRow,
    VaultFileRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.deal_valuation import DealValuationTool
from tests.conftest import auth_headers


async def _seed_valuation(db_session, *, review_status: str = "approved"):
    from cyrenza.models import TenantRow, UserRow, WorkspaceRow

    db_session.add(TenantRow(id=f"valuation-tenant-{review_status}", name="Valuation firm", slug=f"valuation-{review_status}"))
    await db_session.flush()
    db_session.add(UserRow(id=f"valuation-user-{review_status}", tenant_id=f"valuation-tenant-{review_status}",
        email=f"{review_status}@example.test", status="active", role="user"))
    await db_session.flush()
    db_session.add(WorkspaceRow(id=f"valuation-workspace-{review_status}", tenant_id=f"valuation-tenant-{review_status}",
        name="Valuation", slug=f"valuation-{review_status}", owner_id=f"valuation-user-{review_status}"))
    await db_session.flush()
    deal = DealRow(
        id=f"valuation-deal-{review_status}",
        tenant_id=f"valuation-tenant-{review_status}",
        workspace_id=f"valuation-workspace-{review_status}",
        name="Governed Valuation Deal",
        deal_type="acquisition",
        stage="underwriting",
        currency="USD",
        created_by_user_id=f"valuation-user-{review_status}",
    )
    authority_work = ProfessionalWorkRow(
        id=f"valuation-authority-work-{review_status}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_context_id=deal.id,
        assignment_type="valuation_analysis",
        title="Value the admitted property economics",
        purpose="Produce a governed valuation conclusion for review.",
        status="scoped",
        scope={}, exclusions=[], expected_outputs=["valuation analysis"],
        responsibility_manifest={
            "cyrenza_produces": ["governed valuation"],
            "client_provides": ["approved evidence and assumptions"],
            "client_retains": ["professional judgment and authority"],
        },
        owner_user_id=deal.created_by_user_id,
        created_by_user_id=deal.created_by_user_id,
    )
    file_row = VaultFileRow(
        id=f"valuation-file-{review_status}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        filename="Approved NOI.xlsx",
        document_type="xlsx",
        size_bytes=1024,
        storage_path=f"vault/valuation-{review_status}.xlsx",
        owner_id=deal.created_by_user_id,
        status="ready",
        security_status="clean",
        indexing_status="indexed",
    )
    document = DealDocumentRow(
        id=f"valuation-document-{review_status}",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        vault_file_id=file_row.id,
        document_kind="operating_statement",
        extraction_status="completed",
        review_status="approved",
        is_primary=True,
    )
    field = ExtractedFieldRow(
        id=f"valuation-noi-{review_status}",
        tenant_id=deal.tenant_id,
        deal_id=deal.id,
        canonical_key="operating_statement.normalized_noi",
        scope_type="deal",
        value="7500000",
        data_type="currency",
        currency="USD",
        review_status=review_status,
        is_current=True,
        reviewed_by_user_id=(
            deal.created_by_user_id if review_status == "approved" else None
        ),
        reviewed_at=(datetime.now(UTC) if review_status == "approved" else None),
    )
    source = ExtractedFieldSourceRow(
        id=f"valuation-source-{review_status}",
        tenant_id=deal.tenant_id,
        deal_id=deal.id,
        extracted_field_id=field.id,
        deal_document_id=document.id,
        sheet_name="NOI Reconstruction",
        cell_range="B42",
        source_hash="b" * 64,
    )
    db_session.add_all([deal, authority_work, file_row, document, field, source])
    await db_session.commit()
    return deal, authority_work, field


@pytest.mark.asyncio
async def test_valuation_preserves_exact_source_revocation_even_with_a_cached_work_record(db_session, mock_redis):
    from fastapi import HTTPException

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.models import WallRow
    from cyrenza.security.derived_access import (
        evidence_references,
        require_analysis_evidence_access,
        require_material_access,
    )

    deal, work, field = await _seed_valuation(db_session)
    ctx = ToolContext(tenant_id=deal.tenant_id, workspace_id=deal.workspace_id, user_id=deal.created_by_user_id,
        db=db_session, redis=mock_redis, deal_id=deal.id, professional_work_id=work.id)
    arguments = {"action": "run", "valuation_date": "2026-09-08", "currency": "USD",
        "methods": ["direct_capitalization"], "direct_capitalization": {
            "noi_field_id": field.id, "cap_rate": "0.075", "cap_rate_basis": "Explicit controlled assumption",
        }}
    result = await DealValuationTool().safe_execute(arguments, ctx)
    assert not result.is_error, result.error_message
    identifier = result.data["run"]["valuation_run_id"]
    run = await db_session.get(DealValuationRunRow, identifier)
    auth = AuthContext(tenant_id=deal.tenant_id, user_id=ctx.user_id, role="user")
    await require_analysis_evidence_access(run=run, auth=auth, session=db_session)
    db_session.add(DealRow(id="valuation-hidden", tenant_id=deal.tenant_id, workspace_id=deal.workspace_id,
        name="Restricted matter", deal_type="acquisition", created_by_user_id=ctx.user_id))
    await db_session.flush()
    db_session.add(DealDocumentRow(tenant_id=deal.tenant_id, workspace_id=deal.workspace_id,
        deal_id="valuation-hidden", vault_file_id="valuation-file-approved", document_kind="other",
        linked_by_user_id=ctx.user_id))
    db_session.add(WallRow(tenant_id=deal.tenant_id, name="Restrict source document", entity_type="deal",
        side_a_user_ids=[ctx.user_id], side_a_entity_ids=[], side_b_user_ids=[],
        side_b_entity_ids=["valuation-hidden"], active=True))
    await db_session.commit()
    checked = set()
    refs = list(evidence_references(run.source_snapshot))
    for _ in range(2):
        with pytest.raises(HTTPException):
            await require_material_access(references=refs, auth=auth, session=db_session, checked=checked)
        assert ("deal_document", "valuation-document-approved") not in checked
    with pytest.raises(HTTPException):
        await require_analysis_evidence_access(run=run, auth=auth, session=db_session)
    blocked = await DealValuationTool().safe_execute(arguments, ctx)
    assert blocked.is_error


@pytest.mark.asyncio
async def test_direct_capitalization_uses_admitted_noi_and_current_market_evidence(
    db_session, mock_redis,
) -> None:
    deal, work, field = await _seed_valuation(db_session)
    market_ref = "costar:sale-comps-office:as-of-2026-08-24"
    ctx = ToolContext(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        user_id=deal.created_by_user_id,
        db=db_session,
        redis=mock_redis,
        deal_id=deal.id,
        professional_work_id=work.id,
        enforce_authorization=False,
        tool_results_this_turn={
            "market_data": [{
                "provider": "costar",
                "resource_id": "sale-comps-office",
                "qualifier": "as-of-2026-08-24",
                "citation": "[COSTAR:sale-comps-office:as-of-2026-08-24]",
            }],
        },
    )
    payload = {
        "action": "run",
        "valuation_date": "2026-08-24",
        "currency": "USD",
        "methods": ["direct_capitalization"],
        "direct_capitalization": {
            "noi_field_id": field.id,
            "cap_rate": "0.075",
            "cap_rate_basis": "Current comparable transactions retrieved for this run.",
            "market_reference_ids": [market_ref],
        },
    }
    result = await DealValuationTool().safe_execute(payload, ctx)
    assert result.is_error is False, result.error_message
    run = result.data["run"]
    assert run["conclusion"]["reconciled_value"] == "100000000.00"
    assert run["review_status"] == "pending"
    assert run["source_snapshot"]["field_ids"] == [field.id]
    assert run["market_evidence"][0]["reference_id"] == market_ref

    component = await db_session.scalar(select(ProfessionalWorkComponentRow).where(
        ProfessionalWorkComponentRow.professional_work_id == work.id,
        ProfessionalWorkComponentRow.valuation_run_id
        == run["valuation_run_id"],
    ))
    assert component is not None
    stored = await db_session.get(DealValuationRunRow, run["valuation_run_id"])
    assert stored.input_hash
    assert stored.reviewed_by_user_id is None

    repeated = await DealValuationTool().safe_execute(payload, ctx)
    assert repeated.is_error is False, repeated.error_message
    assert repeated.data["run"]["valuation_run_id"] == run["valuation_run_id"]
    assert len(list((await db_session.scalars(select(
        DealValuationRunRow,
    ).where(
        DealValuationRunRow.professional_work_id == work.id,
    ))).all())) == 1


@pytest.mark.asyncio
async def test_valuation_refuses_unadmitted_fact_and_unretrieved_market_reference(
    db_session, mock_redis,
) -> None:
    deal, work, field = await _seed_valuation(
        db_session, review_status="unreviewed",
    )
    ctx = ToolContext(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        user_id=deal.created_by_user_id,
        db=db_session,
        redis=mock_redis,
        deal_id=deal.id,
        professional_work_id=work.id,
        enforce_authorization=False,
    )
    result = await DealValuationTool().safe_execute({
        "action": "run",
        "valuation_date": "2026-08-24",
        "currency": "USD",
        "methods": ["direct_capitalization"],
        "direct_capitalization": {
            "noi_field_id": field.id,
            "cap_rate": "0.075",
            "cap_rate_basis": "Unverified assumption.",
            "market_reference_ids": ["web:not-retrieved"],
        },
    }, ctx)
    assert result.is_error is True
    assert "admitted evidence" in result.error_message


@pytest.mark.asyncio
async def test_authenticated_professional_reviews_valuation_without_accepting_work(
    test_client,
) -> None:
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        deal = DealRow(
            id="valuation-api-deal",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Valuation API Deal",
            deal_type="acquisition",
            stage="underwriting",
            currency="USD",
            created_by_user_id="test-user-123",
        )
        authority_work = ProfessionalWorkRow(
            id="valuation-api-authority-work",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_context_id=deal.id,
            assignment_type="valuation_analysis",
            title="Review the governed valuation",
            purpose="Apply professional judgment to the valuation conclusion.",
            status="in_progress",
            scope={}, exclusions=[], expected_outputs=["valuation analysis"],
            responsibility_manifest={
                "cyrenza_produces": ["governed valuation"],
                "client_provides": ["approved evidence and assumptions"],
                "client_retains": ["professional judgment and authority"],
            },
            owner_user_id="test-user-123",
            created_by_user_id="test-user-123",
            started_at=datetime.now(UTC),
        )
        run = DealValuationRunRow(
            id="valuation-api-run",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            professional_work_id=authority_work.id,
            status="completed",
            review_status="pending",
            valuation_date=datetime.now(UTC).date(),
            currency="USD",
            methods=["direct_capitalization"],
            source_snapshot={"field_ids": ["noi"]},
            assumptions={"cap_rate": "0.075"},
            market_evidence=[],
            method_results=[{"indicated_value": "100000000.00"}],
            conclusion={"reconciled_value": "100000000.00"},
            warnings=[],
            input_hash="d" * 64,
            created_by_user_id="test-user-123",
            completed_at=datetime.now(UTC),
        )
        component = ProfessionalWorkComponentRow(
            id="valuation-api-component",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            professional_work_id=authority_work.id,
            component_type="valuation_run",
            valuation_run_id=run.id,
            role="primary",
            created_by_user_id="test-user-123",
        )
        session.add_all([deal, authority_work, run, component])
        await session.commit()

    listed = await test_client.get(
        f"/v1/deals/{deal.id}/valuation/runs",
        headers=auth_headers(),
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["review_status"] == "pending"

    invalid_rejection = await test_client.post(
        f"/v1/deals/{deal.id}/valuation/runs/{run.id}/review",
        headers=auth_headers(),
        json={"review_status": "rejected", "note": "Too short"},
    )
    assert invalid_rejection.status_code == 409

    reviewed = await test_client.post(
        f"/v1/deals/{deal.id}/valuation/runs/{run.id}/review",
        headers=auth_headers(),
        json={
            "review_status": "approved",
            "note": "Reviewed source NOI, cap-rate basis and method reconciliation.",
        },
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["review_status"] == "approved"
    assert reviewed.json()["reviewed_by_user_id"] == "test-user-123"

    async with factory() as session:
        stored_authority = await session.get(
            ProfessionalWorkRow, authority_work.id,
        )
        assert stored_authority.status == "in_progress"

    repeated = await test_client.post(
        f"/v1/deals/{deal.id}/valuation/runs/{run.id}/review",
        headers=auth_headers(),
        json={"review_status": "approved"},
    )
    assert repeated.status_code == 409
