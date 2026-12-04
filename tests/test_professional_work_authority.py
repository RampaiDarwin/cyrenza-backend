"""Executable constitution for independent Professional Work authority."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from tests.conftest import auth_headers


async def _seed_subjects(test_client) -> dict[str, str]:
    from cyrenza.models import (
        DealDocumentRow,
        DealRow,
        LeaseRecordRow,
        LeaseRow,
        PropertyRow,
        VaultFileRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        first = PropertyRow(
            id="work-property-one",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Northbank Logistics",
            asset_class="industrial",
            currency="USD",
            created_by_user_id="test-user-123",
        )
        second = PropertyRow(
            id="work-property-two",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Southbank Logistics",
            asset_class="industrial",
            currency="USD",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="work-acquisition-deal",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=first.id,
            name="Northbank acquisition",
            deal_type="acquisition",
            stage="underwriting",
            status="active",
            currency="USD",
            created_by_user_id="test-user-123",
        )
        file_row = VaultFileRow(
            id="work-lease-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Northbank Lease.pdf",
            document_type="pdf",
            size_bytes=1024,
            storage_path="vault/northbank-lease.pdf",
            content_hash="a" * 64,
            version=3,
            owner_id="test-user-123",
            status="ready",
            security_status="clean",
            indexing_status="indexed",
            access_level="workspace",
        )
        document = DealDocumentRow(
            id="work-lease-document",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=file_row.id,
            document_kind="lease",
            extraction_status="completed",
            review_status="approved",
            is_primary=True,
        )
        lease = LeaseRecordRow(
            id="work-lease-record",
            tenant_id="test-tenant-456",
            deal_id=deal.id,
            deal_document_id=document.id,
            record_key="tenant-a-base",
            record_type="base_lease",
            tenant_name="Tenant A",
            amendment_sequence=0,
            is_current=True,
            validation_status="valid",
            review_status="approved",
        )
        authority_lease = LeaseRow(
            id="work-authority-lease",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=first.id,
            tenant_name="Tenant A",
            premises="Suite 100",
            created_by_user_id="test-user-123",
        )
        session.add_all([
            first, second, deal, file_row, document, lease, authority_lease,
        ])
        await session.commit()
    return {
        "deal_id": deal.id,
        "property_id": first.id,
        "second_property_id": second.id,
        "lease_id": authority_lease.id,
        "file_id": file_row.id,
    }


def _responsibility_manifest() -> dict[str, object]:
    return {
        "cyrenza_produces": ["source-connected reviewable work"],
        "client_provides": ["complete evidence", "approved assumptions"],
        "client_retains": ["professional judgment", "final authority"],
    }


def _complete_page_extraction(text: str) -> dict[str, object]:
    return {
        "text": text,
        "quality": {"complete": True, "confidence": 0.99},
        "pages": [{
            "page_number": 1,
            "state": "native_text",
            "confidence": 0.99,
            "text": text,
            "layout_regions": [{
                "text": text,
                "bbox": [0, 0, 1000, 1000],
                "kind": "text",
                "confidence": 0.99,
            }],
        }],
        "coverage": {"complete": True},
    }


def _model_fact(
    canonical_key: str,
    value: str,
    quoted_text: str,
    *,
    effective_date: str | None = None,
) -> dict[str, object]:
    return {
        "canonical_key": canonical_key,
        "value": value,
        "source_node_id": "page:1:region:1",
        "quoted_text": quoted_text,
        "confidence": 0.99,
        "effective_date": effective_date,
    }


@pytest.mark.asyncio
async def test_assistant_confirmation_establishes_property_work_without_a_deal(
    test_client,
):
    from sqlalchemy import func, select

    from cyrenza.models import (
        ConversationRow,
        DealRow,
        UserActionRequestRow,
    )

    seeded = await _seed_subjects(test_client)
    proposal = {
        "workspace_id": "test-ws-001",
        "assignment_type": "asset_strategy_review",
        "title": "Northbank operating review",
        "purpose": "Establish current operating performance for the Property.",
        "subjects": [{
            "subject_type": "property",
            "subject_id": seeded["property_id"],
            "role": "primary",
        }],
        "expected_outputs": ["operating review"],
        "responsibility_manifest": _responsibility_manifest(),
    }
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        conversation = ConversationRow(
            id="property-work-confirm-conversation",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            title="Review Northbank",
        )
        action = UserActionRequestRow(
            id="property-work-confirmation",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            conversation_id=conversation.id,
            action_kind="confirmation",
            reason="reserved_authority",
            prompt_text="Establish Professional Work: Northbank operating review?",
            options=[
                {"id": "confirm", "label": "Establish Work"},
                {"id": "cancel", "label": "Cancel"},
            ],
            request_payload={"proposal_version": 1, "proposal": proposal},
            target={
                "object_type": "professional_work_proposal",
                "object_id": "property-work-confirmation",
                "capability": "confirm_professional_work",
                "proposal_version": 1,
            },
            status="pending",
            requested_by_user_id="test-user-123",
        )
        session.add_all([conversation, action])
        await session.commit()
        before = int(await session.scalar(select(func.count()).select_from(DealRow)) or 0)

    body = {
        "workspace_id": "test-ws-001",
        "conversation_id": "property-work-confirm-conversation",
        "user_action_request_id": "property-work-confirmation",
        "decision": "confirm",
        "proposal_version": 1,
    }
    confirmed = await test_client.post(
        "/v1/professional-work/confirm",
        headers=auth_headers(),
        json=body,
    )
    assert confirmed.status_code == 200, confirmed.text
    payload = confirmed.json()
    assert payload["status"] == "confirmed"
    assert "compatibility_professional_work_id" not in payload
    assert payload["professional_work"]["deal_context_id"] is None
    assert payload["professional_work"]["subjects"][0]["subject_type"] == "property"

    repeated = await test_client.post(
        "/v1/professional-work/confirm",
        headers=auth_headers(),
        json=body,
    )
    assert repeated.status_code == 200, repeated.text
    assert (
        repeated.json()["professional_work"]["professional_work_id"]
        == payload["professional_work"]["professional_work_id"]
    )
    async with factory() as session:
        after = int(await session.scalar(select(func.count()).select_from(DealRow)) or 0)
    assert after == before, "Property Work confirmation must not fabricate a Deal"


@pytest.mark.asyncio
async def test_work_is_independent_and_deal_is_one_typed_subject(test_client):
    seeded = await _seed_subjects(test_client)
    headers = auth_headers()

    acquisition = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "assignment_type": "acquisition_analysis",
            "title": "Northbank acquisition underwriting reconstruction",
            "purpose": "Reconstruct the acquisition case from admitted evidence.",
            "subjects": [
                {"subject_type": "deal", "subject_id": seeded["deal_id"], "role": "primary"},
            ],
            "expected_outputs": ["underwriting model", "underwriting memorandum"],
            "responsibility_manifest": _responsibility_manifest(),
            "deal_context_id": seeded["deal_id"],
        },
    )
    assert acquisition.status_code == 201, acquisition.text
    assert acquisition.json()["professional_work"]["deal_context_id"] == seeded["deal_id"]
    assert acquisition.json()["professional_work"]["subjects"][0]["subject_type"] == "deal"

    property_work = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "assignment_type": "asset_strategy_review",
            "title": "Northbank quarterly covenant review",
            "purpose": "Establish covenant performance for the reporting period.",
            "subjects": [
                {"subject_type": "property", "subject_id": seeded["property_id"], "role": "primary"},
            ],
            "expected_outputs": ["covenant review"],
            "responsibility_manifest": _responsibility_manifest(),
        },
    )
    assert property_work.status_code == 201, property_work.text
    assert property_work.json()["professional_work"]["deal_context_id"] is None

    lease_work = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "assignment_type": "lease_review",
            "title": "Tenant A current-effective terms",
            "purpose": "Establish current-effective terms across the lease chain.",
            "subjects": [
                {"subject_type": "lease", "subject_id": seeded["lease_id"], "role": "primary"},
            ],
            "evidence": [
                {"vault_file_id": seeded["file_id"], "role": "primary"},
            ],
            "expected_outputs": ["current-effective lease schedule"],
            "responsibility_manifest": _responsibility_manifest(),
        },
    )
    assert lease_work.status_code == 201, lease_work.text
    assert lease_work.json()["professional_work"]["deal_context_id"] is None
    assert lease_work.json()["professional_work"]["evidence"][0]["vault_file_version"] == 3

    multi_subject = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "assignment_type": "asset_strategy_review",
            "title": "Two-property operating review",
            "purpose": "Compare operating performance across both properties.",
            "subjects": [
                {"subject_type": "property", "subject_id": seeded["property_id"], "role": "primary"},
                {"subject_type": "property", "subject_id": seeded["second_property_id"], "role": "supporting"},
            ],
            "expected_outputs": ["property comparison"],
            "responsibility_manifest": _responsibility_manifest(),
        },
    )
    assert multi_subject.status_code == 201, multi_subject.text
    assert len(multi_subject.json()["professional_work"]["subjects"]) == 2

    listed = await test_client.get(
        "/v1/professional-work?workspace_id=test-ws-001", headers=headers,
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 4

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        from sqlalchemy import func, select

        from cyrenza.models import DealRow

        deal_count = int(await session.scalar(select(func.count()).select_from(DealRow)) or 0)
    assert deal_count == 1, "Non-transaction Work must not fabricate another Deal"


@pytest.mark.asyncio
async def test_lease_and_amendment_become_accepted_current_terms_without_deal(
    test_client,
):
    from sqlalchemy import func, select

    from cyrenza.cre.work_authority import (
        WorkAuthorityConflictError,
        create_work,
        decide_work_acceptance,
        list_evidence,
        submit_work,
        update_work,
    )
    from cyrenza.cre.work_document_interpretation import (
        decide_work_document_relationship,
        interpret_work_evidence,
        list_work_facts,
        review_work_candidate,
    )
    from cyrenza.models import (
        DealRow,
        LeaseRow,
        ProfessionalWorkCandidateFactRow,
        ProfessionalWorkDocumentRelationshipRow,
        VaultFileRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        lease = LeaseRow(
            id="authority-lease-no-deal",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            tenant_name="Tenant A",
            premises="Suite 100",
            created_by_user_id="test-user-123",
        )
        base_file = VaultFileRow(
            id="authority-base-lease-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Tenant A Executed Lease.pdf",
            document_type="pdf",
            size_bytes=1024,
            storage_path="vault/tenant-a-base.pdf",
            content_hash="c" * 64,
            version=1,
            owner_id="test-user-123",
            status="ready",
            security_status="clean",
            indexing_status="indexed",
            access_level="workspace",
        )
        amendment_file = VaultFileRow(
            id="authority-lease-amendment-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Tenant A First Amendment.pdf",
            document_type="pdf",
            size_bytes=1024,
            storage_path="vault/tenant-a-amendment.pdf",
            content_hash="d" * 64,
            version=1,
            owner_id="test-user-123",
            status="ready",
            security_status="clean",
            indexing_status="indexed",
            access_level="workspace",
        )
        session.add_all([lease, base_file, amendment_file])
        await session.flush()
        work = await create_work(
            session,
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            assignment_type="lease_review",
            title="Tenant A current-effective lease terms",
            purpose="Establish the controlling terms across the executed lease chain.",
            subjects=[{
                "subject_type": "lease",
                "subject_id": lease.id,
                "role": "primary",
            }],
            evidence=[
                {
                    "vault_file_id": base_file.id,
                    "role": "primary",
                    "declared_document_kind": "lease",
                },
                {
                    "vault_file_id": amendment_file.id,
                    "role": "primary",
                    "declared_document_kind": "lease_amendment",
                    "effective_date": date(2025, 1, 1),
                },
            ],
            expected_outputs=["current-effective lease schedule"],
            responsibility_manifest=_responsibility_manifest(),
        )
        evidence = await list_evidence(session, work=work)
        by_file = {item.vault_file_id: item for item in evidence}
        before_deals = int(
            await session.scalar(select(func.count()).select_from(DealRow)) or 0
        )

        base_text = (
            "COMMERCIAL LEASE\nTenant: Tenant A\n"
            "Base Rent: $100,000\nExpiration date: December 31, 2030"
        )
        base_result = await interpret_work_evidence(
            session,
            work=work,
            evidence=by_file[base_file.id],
            extraction=_complete_page_extraction(base_text),
            model_candidates=[
                _model_fact("lease.tenant_name", "Tenant A", "Tenant: Tenant A"),
                _model_fact("lease.base_rent", "$100,000", "Base Rent: $100,000"),
                _model_fact(
                    "lease.expiration_date",
                    "December 31, 2030",
                    "Expiration date: December 31, 2030",
                ),
            ],
            allow_model=False,
        )
        assert base_result.outcome == "interpreted"

        amendment_text = (
            "FIRST AMENDMENT TO COMMERCIAL LEASE\nTenant: Tenant A\n"
            "Amendment date: January 1, 2025\nRevised base rent: $120,000"
        )
        amendment_result = await interpret_work_evidence(
            session,
            work=work,
            evidence=by_file[amendment_file.id],
            extraction=_complete_page_extraction(amendment_text),
            model_candidates=[
                _model_fact("lease.tenant_name", "Tenant A", "Tenant: Tenant A"),
                _model_fact(
                    "amendment.execution_date",
                    "January 1, 2025",
                    "Amendment date: January 1, 2025",
                    effective_date="2025-01-01",
                ),
                _model_fact(
                    "lease.base_rent",
                    "$120,000",
                    "Revised base rent: $120,000",
                ),
            ],
            allow_model=False,
        )
        assert amendment_result.outcome == "interpreted_with_exceptions"

        relationship = await session.scalar(
            select(ProfessionalWorkDocumentRelationshipRow).where(
                ProfessionalWorkDocumentRelationshipRow.professional_work_id
                == work.id,
            )
        )
        assert relationship is not None
        assert relationship.relationship_type == "amends"
        await decide_work_document_relationship(
            session,
            work=work,
            relationship=relationship,
            decision="confirmed",
            user_id="test-user-123",
        )
        changed_rent = await session.scalar(
            select(ProfessionalWorkCandidateFactRow).where(
                ProfessionalWorkCandidateFactRow.interpretation_run_id
                == amendment_result.run_id,
                ProfessionalWorkCandidateFactRow.canonical_key == "lease.base_rent",
            )
        )
        assert changed_rent is not None
        assert {
            item["code"] for item in changed_rent.validation_findings
        } <= {"authoritative_value_conflict"}, changed_rent.validation_findings
        await review_work_candidate(
            session,
            work=work,
            candidate=changed_rent,
            decision="approved",
            user_id="test-user-123",
        )
        facts = await list_work_facts(session, work=work)
        current_rent = [
            item for item in facts
            if item["canonical_key"] == "lease.base_rent" and item["is_current"]
        ]
        assert len(current_rent) == 1
        assert current_rent[0]["value"] == 120000.0
        assert current_rent[0]["supersedes_fact_id"] is not None
        assert current_rent[0]["sources"][0]["vault_file_id"] == amendment_file.id

        await update_work(
            session,
            work=work,
            user_id="test-user-123",
            expected_version=work.version,
            change_summary="Current-effective lease terms established",
            changes={"status": "in_progress"},
        )
        await submit_work(
            session,
            work=work,
            user_id="test-user-123",
            expected_version=work.version,
            note="Source-connected current-effective terms ready for review.",
        )
        await decide_work_acceptance(
            session,
            work=work,
            user_id="test-user-123",
            expected_version=work.version,
            decision="accepted",
            note="Accepted as the current-effective lease position.",
            unresolved_material_matters=[],
            reviewer_role="authorized professional",
            authority_source="Workspace assignment authority",
        )
        after_deals = int(
            await session.scalar(select(func.count()).select_from(DealRow)) or 0
        )
        assert work.status == "accepted"
        assert after_deals == before_deals
        with pytest.raises(WorkAuthorityConflictError, match="correction"):
            await review_work_candidate(
                session, work=work, candidate=changed_rent,
                decision="rejected", user_id="test-user-123",
            )
        with pytest.raises(WorkAuthorityConflictError, match="correction"):
            await interpret_work_evidence(
                session, work=work, evidence=by_file[base_file.id],
            )
        with pytest.raises(WorkAuthorityConflictError, match="correction"):
            await decide_work_document_relationship(
                session, work=work, relationship=relationship,
                decision="rejected", user_id="test-user-123",
            )
        await session.commit()

    position = await test_client.get(
        f"/v1/leases/{lease.id}/current-position",
        headers=auth_headers(),
    )
    assert position.status_code == 200, position.text
    payload = position.json()
    assert payload["position"]["purpose"] == work.purpose
    assert [
        item["value"] for item in payload["facts"]
        if item["canonical_key"] == "lease.base_rent"
    ] == [120000.0]

    vault_evidence = await test_client.get(
        f"/v1/vault/files/{amendment_file.id}/evidence",
        headers=auth_headers(),
    )
    assert vault_evidence.status_code == 200, vault_evidence.text
    inspection = vault_evidence.json()
    assert inspection["professional_work_uses"] == [{
        "professional_work_id": work.id,
        "deal_id": None,
        "title": "Tenant A current-effective lease terms",
        "assignment_type": "lease_review",
        "status": "accepted",
    }]
    assert inspection["processing"]["professional_work_evidence"][0][
        "latest_interpretation"
    ]["outcome"] == "interpreted_with_exceptions"
    assert any(
        item.get("professional_work_id") == work.id
        and item["canonical_key"] == "lease.base_rent"
        for item in inspection["admitted_facts"]
    )
    assert any(
        item.get("scope") == "professional_work"
        and item["relationship_type"] == "amends"
        for item in inspection["document_relationships"]
    )


@pytest.mark.asyncio
async def test_restricted_work_evidence_fails_closed_for_derived_access(test_client):
    from cyrenza.models import (
        PropertyRow,
        UserRow,
        VaultFileRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        second_user = UserRow(
            id="restricted-work-viewer",
            tenant_id="test-tenant-456",
            email="viewer@cyrenza.com",
            username="restrictedviewer",
            password_hash="not-used-in-jwt-test",
            role="user",
            status="active",
            email_verified=True,
        )
        workspace = WorkspaceRow(
            id="work-shared-workspace",
            tenant_id="test-tenant-456",
            name="Shared Work",
            slug="shared-work",
            owner_id="test-user-123",
            is_personal=False,
        )
        membership = WorkspaceMemberRow(
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            user_id=second_user.id,
            role="viewer",
        )
        prop = PropertyRow(
            id="restricted-work-property",
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            name="Restricted Property",
            asset_class="office",
            currency="USD",
            created_by_user_id="test-user-123",
        )
        file_row = VaultFileRow(
            id="restricted-work-file",
            tenant_id="test-tenant-456",
            workspace_id=workspace.id,
            filename="Restricted actuals.xlsx",
            document_type="xlsx",
            size_bytes=2048,
            storage_path="vault/restricted-actuals.xlsx",
            content_hash="b" * 64,
            version=1,
            owner_id="test-user-123",
            status="ready",
            security_status="clean",
            indexing_status="indexed",
            access_level="restricted",
            allowed_users=[],
        )
        session.add_all([second_user, workspace, membership, prop, file_row])
        await session.commit()

    created = await test_client.post(
        "/v1/professional-work",
        headers=auth_headers(),
        json={
            "workspace_id": "work-shared-workspace",
            "assignment_type": "asset_strategy_review",
            "title": "Restricted Property performance review",
            "purpose": "Establish performance using restricted firm evidence.",
            "subjects": [
                {"subject_type": "property", "subject_id": "restricted-work-property", "role": "primary"},
            ],
            "evidence": [
                {"vault_file_id": "restricted-work-file", "role": "primary"},
            ],
            "expected_outputs": ["performance review"],
            "responsibility_manifest": _responsibility_manifest(),
        },
    )
    assert created.status_code == 201, created.text
    work_id = created.json()["professional_work"]["professional_work_id"]

    denied = await test_client.get(
        f"/v1/professional-work/{work_id}",
        headers=auth_headers(user_id="restricted-work-viewer", role="user"),
    )
    assert denied.status_code == 403
    assert "evidence" in denied.json()["detail"].lower()


@pytest.mark.asyncio
async def test_work_acceptance_is_immutable_and_correction_creates_new_revision(test_client):
    from cyrenza.models import ArtifactRow

    seeded = await _seed_subjects(test_client)
    headers = auth_headers()
    created = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "assignment_type": "asset_strategy_review",
            "title": "Northbank quarterly review",
            "purpose": "Establish current performance against the accepted case.",
            "subjects": [
                {"subject_type": "property", "subject_id": seeded["property_id"], "role": "primary"},
            ],
            "expected_outputs": ["performance review"],
            "responsibility_manifest": _responsibility_manifest(),
        },
    )
    work_id = created.json()["professional_work"]["professional_work_id"]

    started = await test_client.patch(
        f"/v1/professional-work/{work_id}",
        headers=headers,
        json={
            "expected_version": 1,
            "change_summary": "Begin production.",
            "status": "in_progress",
        },
    )
    assert started.status_code == 200, started.text
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(ArtifactRow(
            id="immutable-work-review-output",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            title="Northbank Quarterly Performance Review",
            format="pdf",
            artifact_type="asset_management_report",
            storage_path="artifacts/northbank-quarterly-performance.pdf",
            size_bytes=2048,
            version=1,
            is_latest=True,
        ))
        await session.commit()
    output = await test_client.post(
        f"/v1/professional-work/{work_id}/outputs",
        headers=headers,
        json={
            "artifact_id": "immutable-work-review-output",
            "produced_by": "cyrenza",
            "production_metadata": {"method": "asset-review-v1"},
            "submit_for_review": True,
        },
    )
    assert output.status_code == 201, output.text
    assert output.json()["status"] == "in_review"
    submitted = await test_client.post(
        f"/v1/professional-work/{work_id}/submit",
        headers=headers,
        json={"expected_version": 2, "note": "Ready for client review."},
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["professional_work"]["version"] == 3

    accepted = await test_client.post(
        f"/v1/professional-work/{work_id}/acceptances",
        headers=headers,
        json={
            "expected_version": 3,
            "decision": "accepted",
            "note": "Accepted for the reporting process.",
            "unresolved_material_matters": [],
            "reviewer_role": "Asset manager",
            "authority_source": "Workspace role and assigned reviewer",
        },
    )
    assert accepted.status_code == 201, accepted.text
    accepted_record = accepted.json()["acceptance"]
    assert accepted_record["work_version"] == 3
    assert accepted.json()["professional_work"]["status"] == "accepted"
    revisions = await test_client.get(
        f"/v1/professional-work/{work_id}/revisions", headers=headers,
    )
    assert revisions.status_code == 200, revisions.text
    accepted_snapshot = revisions.json()[0]["snapshot"]
    assert accepted_snapshot["outputs"][0]["artifact_id"] == (
        "immutable-work-review-output"
    )
    assert accepted_snapshot["components"][0]["component_type"] == "work_output"

    forbidden_mutation = await test_client.patch(
        f"/v1/professional-work/{work_id}",
        headers=headers,
        json={
            "expected_version": 3,
            "change_summary": "Attempt to rewrite accepted work.",
            "title": "Rewritten title",
        },
    )
    assert forbidden_mutation.status_code == 409

    correction = await test_client.post(
        f"/v1/professional-work/{work_id}/corrections",
        headers=headers,
        json={
            "expected_version": 3,
            "reason": "A corrected source statement was admitted.",
        },
    )
    assert correction.status_code == 201, correction.text
    assert correction.json()["professional_work"]["version"] == 4
    assert correction.json()["professional_work"]["status"] == "in_progress"

    decisions = await test_client.get(
        f"/v1/professional-work/{work_id}/acceptances", headers=headers,
    )
    assert decisions.status_code == 200, decisions.text
    assert decisions.json()[0]["acceptance_id"] == accepted_record["acceptance_id"]
    assert decisions.json()[0]["work_version"] == 3


@pytest.mark.asyncio
async def test_typed_work_exceptions_block_submission_and_system_failures_cannot_be_waived(
    test_client,
):
    from cyrenza.cre.work_authority import upsert_work_exception
    from cyrenza.models import ProfessionalWorkRow

    seeded = await _seed_subjects(test_client)
    headers = auth_headers()
    created = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "assignment_type": "asset_strategy_review",
            "title": "Northbank evidence review",
            "purpose": "Establish current performance from admitted evidence.",
            "subjects": [{
                "subject_type": "property",
                "subject_id": seeded["property_id"],
                "role": "primary",
            }],
            "expected_outputs": ["performance review"],
            "responsibility_manifest": _responsibility_manifest(),
        },
    )
    work_id = created.json()["professional_work"]["professional_work_id"]
    started = await test_client.patch(
        f"/v1/professional-work/{work_id}",
        headers=headers,
        json={
            "expected_version": 1,
            "change_summary": "Begin evidence production.",
            "status": "in_progress",
        },
    )
    assert started.status_code == 200, started.text

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        work = await session.get(ProfessionalWorkRow, work_id)
        client_exception = await upsert_work_exception(
            session,
            work=work,
            exception_key="evidence:missing-period",
            category="required_evidence_missing",
            responsibility="client_evidence",
            severity="high",
            blocking=True,
            title="Current operating statement is missing",
            detail="The reporting-period operating statement has not been supplied.",
        )
        system_exception = await upsert_work_exception(
            session,
            work=work,
            exception_key="ocr:unreadable-page",
            category="source_recovery_failed",
            responsibility="system_production",
            severity="high",
            blocking=True,
            title="A source page could not be recovered",
            detail="Cyrenza did not recover a complete source page.",
        )
        await session.commit()
        client_exception_id = client_exception.id
        system_exception_id = system_exception.id

    blocked = await test_client.post(
        f"/v1/professional-work/{work_id}/submit",
        headers=headers,
        json={"expected_version": 2, "note": "Ready for review."},
    )
    assert blocked.status_code == 409
    assert "blocking exceptions" in blocked.text

    resolved_client = await test_client.post(
        f"/v1/professional-work/{work_id}/exceptions/{client_exception_id}/decision",
        headers=headers,
        json={
            "decision": "resolved",
            "resolution": "The client supplied the missing statement.",
        },
    )
    assert resolved_client.status_code == 200, resolved_client.text

    system_waiver = await test_client.post(
        f"/v1/professional-work/{work_id}/exceptions/{system_exception_id}/decision",
        headers=headers,
        json={
            "decision": "resolved",
            "resolution": "Proceed despite the unreadable page.",
        },
    )
    assert system_waiver.status_code == 409
    assert "product" in system_waiver.text


@pytest.mark.asyncio
async def test_empty_work_cannot_be_submitted_as_completed_production(test_client):
    seeded = await _seed_subjects(test_client)
    headers = auth_headers()
    created = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "assignment_type": "asset_strategy_review",
            "title": "Northbank empty review",
            "purpose": "Prove that scope alone is not completed professional work.",
            "subjects": [{
                "subject_type": "property",
                "subject_id": seeded["property_id"],
                "role": "primary",
            }],
            "expected_outputs": ["performance review"],
            "responsibility_manifest": _responsibility_manifest(),
        },
    )
    assert created.status_code == 201, created.text
    work_id = created.json()["professional_work"]["professional_work_id"]
    started = await test_client.patch(
        f"/v1/professional-work/{work_id}",
        headers=headers,
        json={
            "expected_version": 1,
            "change_summary": "Begin production.",
            "status": "in_progress",
        },
    )
    assert started.status_code == 200, started.text
    readiness = started.json()["professional_work"]["submission_readiness"]
    assert readiness["ready"] is False
    assert readiness["reviewable_unit_count"] == 0
    assert readiness["blocking_reasons"] == [
        "no source-connected facts, reviewed components or reviewable outputs exist",
    ]

    submitted = await test_client.post(
        f"/v1/professional-work/{work_id}/submit",
        headers=headers,
        json={"expected_version": 2, "note": "Nothing has actually been produced."},
    )
    assert submitted.status_code == 409
    assert "no source-connected facts" in submitted.text


@pytest.mark.asyncio
async def test_property_work_produces_and_accepts_an_output_without_a_deal(test_client):
    from cyrenza.models import ArtifactRow

    seeded = await _seed_subjects(test_client)
    headers = auth_headers()
    created = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "assignment_type": "asset_strategy_review",
            "title": "Northbank quarterly operating review",
            "purpose": "Establish actual performance for the current quarter.",
            "subjects": [{
                "subject_type": "property",
                "subject_id": seeded["property_id"],
                "role": "primary",
            }],
            "expected_outputs": ["quarterly operating review"],
            "responsibility_manifest": _responsibility_manifest(),
        },
    )
    assert created.status_code == 201, created.text
    work_id = created.json()["professional_work"]["professional_work_id"]
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(ArtifactRow(
            id="property-work-output-artifact",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=None,
            title="Northbank Quarterly Operating Review",
            format="pdf",
            artifact_type="asset_management_report",
            storage_path="artifacts/northbank-quarterly-review.pdf",
            size_bytes=4096,
            version=1,
            is_latest=True,
        ))
        await session.commit()

    output = await test_client.post(
        f"/v1/professional-work/{work_id}/outputs",
        headers=headers,
        json={
            "artifact_id": "property-work-output-artifact",
            "produced_by": "cyrenza",
            "production_metadata": {"method": "asset-review-v1"},
        },
    )
    assert output.status_code == 201, output.text
    output_id = output.json()["output_id"]
    assert output.json()["status"] == "draft"

    submitted_output = await test_client.post(
        f"/v1/professional-work/{work_id}/outputs/{output_id}/submit",
        headers=headers,
    )
    assert submitted_output.status_code == 200, submitted_output.text
    assert submitted_output.json()["status"] == "in_review"
    accepted_output = await test_client.post(
        f"/v1/professional-work/{work_id}/outputs/{output_id}/acceptances",
        headers=headers,
        json={
            "decision": "accepted",
            "note": "Accepted as the quarterly reporting output.",
            "reviewer_role": "Asset manager",
            "authority_source": "Workspace role",
        },
    )
    assert accepted_output.status_code == 201, accepted_output.text
    assert accepted_output.json()["output"]["status"] == "accepted"

    work = await test_client.get(
        f"/v1/professional-work/{work_id}", headers=headers,
    )
    assert work.status_code == 200, work.text
    state = work.json()["professional_work"]
    assert state["deal_context_id"] is None
    assert state["status"] == "in_progress", (
        "Output acceptance must not silently become whole-Work acceptance"
    )
    assert state["outputs"][0]["output_id"] == output_id


@pytest.mark.asyncio
async def test_deal_archival_does_not_destroy_independent_work(test_client):
    seeded = await _seed_subjects(test_client)
    headers = auth_headers()
    created = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "assignment_type": "acquisition_analysis",
            "title": "Northbank acquisition analysis",
            "purpose": "Produce the reviewable acquisition case.",
            "subjects": [
                {"subject_type": "deal", "subject_id": seeded["deal_id"], "role": "primary"},
            ],
            "deal_context_id": seeded["deal_id"],
            "expected_outputs": ["underwriting model"],
            "responsibility_manifest": _responsibility_manifest(),
        },
    )
    work_id = created.json()["professional_work"]["professional_work_id"]
    current = await test_client.get(f"/v1/deals/{seeded['deal_id']}", headers=headers)
    archived = await test_client.patch(
        f"/v1/deals/{seeded['deal_id']}",
        headers=headers,
        json={"status": "archived", "expected_updated_at": current.json()["deal"]["updated_at"]},
    )
    assert archived.status_code == 200, archived.text
    retained = await test_client.get(f"/v1/professional-work/{work_id}", headers=headers)
    assert retained.status_code == 200, retained.text
    assert retained.json()["professional_work"]["professional_work_id"] == work_id


@pytest.mark.asyncio
async def test_work_economics_are_assignment_events_not_token_billing(test_client):
    seeded = await _seed_subjects(test_client)
    headers = auth_headers()
    created = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "assignment_type": "lease_review",
            "title": "Tenant A lease review",
            "purpose": "Establish the controlling lease terms.",
            "subjects": [
                {"subject_type": "lease", "subject_id": seeded["lease_id"], "role": "primary"},
            ],
            "expected_outputs": ["lease schedule"],
            "responsibility_manifest": _responsibility_manifest(),
        },
    )
    work_id = created.json()["professional_work"]["professional_work_id"]
    event = await test_client.post(
        f"/v1/professional-work/{work_id}/economics-events",
        headers=headers,
        json={
            "event_type": "customer_review",
            "quantity": "18.5",
            "unit": "minutes",
            "amount": None,
            "currency": None,
            "metadata": {"review_layer": "work_acceptance"},
            "occurred_at": datetime.now(UTC).isoformat(),
        },
    )
    assert event.status_code == 201, event.text
    metrics = await test_client.get(
        f"/v1/professional-work/{work_id}/economics", headers=headers,
    )
    assert metrics.status_code == 200, metrics.text
    assert metrics.json()["events"][0]["unit"] == "minutes"
    assert "token" not in metrics.json()["events"][0]["event_type"]
