from __future__ import annotations

import json
from decimal import Decimal

import pytest

from cyrenza.cre.context import build_active_context_manifest, build_deal_context
from cyrenza.models import (
    DealDocumentRow,
    DealRow,
    DealVarianceRow,
    ProfessionalWorkContext,
    ProfessionalWorkRow,
    PropertyRow,
    UserRow,
    VaultFileRow,
    WorkspaceMemberRow,
)


@pytest.mark.asyncio
async def test_deal_context_exposes_current_cre_state(
    test_client,
):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db_session:
        property_row = PropertyRow(
            id="context-property",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Lund Pointe",
            asset_class="retail",
            currency="ZAR",
        )
        deal = DealRow(
            id="context-deal",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Lund Pointe Acquisition",
            deal_type="acquisition",
            stage="due_diligence",
            currency="ZAR",
            target_price=Decimal("125000000"),
        )
        db_session.add_all([property_row, deal])
        await db_session.flush()
        document = DealDocumentRow(
            id="context-rent-roll",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            vault_file_id="context-vault-file",
            document_kind="rent_roll",
            extraction_status="completed",
            review_status="unreviewed",
        )
        db_session.add(document)
        db_session.add(DealVarianceRow(
            id="context-variance",
            tenant_id=deal.tenant_id,
            deal_id=deal.id,
            source_document_id=document.id,
            category="lease_to_rent_roll",
            canonical_key="suite-100:base_rent",
            left_label="Lease",
            right_label="Rent roll",
            left_value="100000",
            right_value="95000",
            materiality="material",
            status="open",
        ))
        await db_session.flush()

        text = await build_deal_context(
            db_session,
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
        )
        payload = json.loads(text.splitlines()[-1])

    assert payload["deal"]["stage"] == "due_diligence"
    assert payload["property"]["asset_class"] == "retail"
    assert payload["evidence"]["by_kind"] == {"rent_roll": 1}
    assert payload["evidence"]["processing_count"] == 0
    assert payload["material_attention"]["open_variances"][0]["materiality"] == "material"


@pytest.mark.asyncio
async def test_deal_context_carries_bounded_professional_work_focus(test_client):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db_session:
        property_row = PropertyRow(
            id="focused-property",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Focused Logistics Park",
            asset_class="industrial",
            currency="ZAR",
        )
        deal = DealRow(
            id="focused-deal",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Focused Logistics Acquisition",
            deal_type="acquisition",
            stage="due_diligence",
            currency="ZAR",
        )
        authority_work = ProfessionalWorkRow(
            id="focused-authority-work",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_context_id=deal.id,
            assignment_type="lease_review",
            title="Current-Effective Lease Review",
            purpose="Establish current-effective terms.",
            status="in_progress",
            responsibility_manifest={
                "cyrenza_produces": ["source-connected lease review"],
                "client_provides": ["complete lease evidence"],
                "client_retains": ["professional judgment and authority"],
            },
            owner_user_id="test-user-123",
            reviewer_user_id="test-user-123",
            next_action="Confirm the remaining amendment chains.",
            created_by_user_id="test-user-123",
        )
        db_session.add_all([property_row, deal, authority_work])
        await db_session.flush()
        focus = ProfessionalWorkContext(
            professional_work_id=authority_work.id,
            surface="tabular",
        )

        text = await build_deal_context(
            db_session,
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            user_id="test-user-123",
            professional_context=focus,
        )
        payload = json.loads(text.splitlines()[-1])
        manifest = await build_active_context_manifest(
            db_session,
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            user_id="test-user-123",
            professional_context=focus,
        )

    assert "professional_work" not in payload
    assert "current_focus" not in payload
    assert manifest["firm"]["firm_id"] == deal.tenant_id
    assert manifest["deal"]["deal_id"] == deal.id
    assert "professional_work" not in manifest
    assert manifest["surface"]["name"] == "tabular"


@pytest.mark.asyncio
async def test_deal_context_does_not_disclose_restricted_file_metadata(test_client):
    from cyrenza.models import WorkspaceRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        workspace = await session.get(WorkspaceRow, "test-ws-001")
        workspace.is_personal = False
        deal = DealRow(
            id="restricted-context-deal",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Restricted Matter",
            deal_type="acquisition",
            created_by_user_id="test-user-123",
        )
        other_user = UserRow(
            id="restricted-context-owner",
            tenant_id=deal.tenant_id,
            email="restricted-context-owner@example.com",
            username="restricted-context-owner",
        )
        viewer = UserRow(
            id="restricted-context-viewer",
            tenant_id=deal.tenant_id,
            email="restricted-context-viewer@example.com",
            username="restricted-context-viewer",
        )
        membership = WorkspaceMemberRow(
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            user_id=viewer.id,
            role="viewer",
        )
        file = VaultFileRow(
            id="restricted-context-file",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            filename="Secret lender proposal.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path="restricted.pdf",
            storage_backend="local",
            content_hash="f" * 64,
            status="ready",
            security_status="clean",
            indexing_status="indexed",
            owner_id=other_user.id,
            access_level="restricted",
            allowed_users=[other_user.id],
            is_latest=True,
        )
        document = DealDocumentRow(
            id="restricted-context-document",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            vault_file_id=file.id,
            document_kind="lender_term_sheet",
            extraction_status="completed",
        )
        session.add_all([deal, other_user, viewer, membership, file, document])
        await session.flush()

        text = await build_deal_context(
            session,
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            user_id=viewer.id,
            query="What evidence supports this Deal?",
        )
        payload = json.loads(text.splitlines()[-1])

    assert payload["evidence"] == {
        "count": 0,
        "by_kind": {},
        "processing_count": 0,
        "documents": [],
    }
    assert "Secret lender proposal" not in text
    assert "lender_term_sheet" not in text
