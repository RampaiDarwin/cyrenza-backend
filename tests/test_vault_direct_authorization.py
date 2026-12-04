"""Direct Vault and citation endpoints share retrieval authorization."""

from __future__ import annotations

import uuid

import pytest

from cyrenza.models import (
    DealDocumentRow,
    DealRow,
    UserRow,
    VaultFileRow,
    VaultFolderRow,
    WallRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from cyrenza.security.citation_handle import sign_citation_handle
from cyrenza.vault.signed_urls import issue_signed_url_token
from tests.conftest import auth_headers

TENANT_ID = "test-tenant-456"
OWNER_ID = "test-user-123"
OTHER_USER_ID = "vault-direct-other"
WORKSPACE_ID = "vault-direct-shared"
VISIBLE_DEAL_ID = "vault-direct-visible-deal"
HIDDEN_DEAL_ID = "vault-direct-hidden-deal"
SHARED_FILE_ID = "vault-direct-multi-deal-file"
UNSCOPED_FILE_ID = "vault-direct-unscoped-file"
CONFIDENTIAL_FILE_ID = "vault-direct-confidential-file"
WALLED_FOLDER_ID = "vault-direct-walled-folder"
CONFIDENTIAL_FOLDER_ID = "vault-direct-confidential-folder"
OTHER_FILE_ID = "vault-direct-other-owned-file"


async def _seed_direct_authorization_boundary(test_client) -> None:
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        owner_user = await session.get(UserRow, OWNER_ID)
        assert owner_user is not None
        owner_user.role = "admin"
        session.add_all([
            UserRow(
                id=OTHER_USER_ID,
                tenant_id=TENANT_ID,
                email="vault-direct-other@cyrenza.test",
                username=OTHER_USER_ID,
                role="user",
                status="active",
                email_verified=True,
            ),
            WorkspaceRow(
                id=WORKSPACE_ID,
                tenant_id=TENANT_ID,
                name="Direct authorization",
                slug="vault-direct-authorization",
                description="",
                owner_id=OWNER_ID,
                is_personal=False,
            ),
        ])
        await session.flush()
        session.add(WorkspaceMemberRow(
            tenant_id=TENANT_ID,
            workspace_id=WORKSPACE_ID,
            user_id=OTHER_USER_ID,
            role="editor",
        ))
        session.add_all([
            VaultFolderRow(
                id=WALLED_FOLDER_ID,
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                name="Restricted transaction",
                path="Restricted transaction",
                owner_id=OWNER_ID,
                access_level="workspace",
            ),
            VaultFolderRow(
                id=CONFIDENTIAL_FOLDER_ID,
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                name="Confidential folder",
                path="Confidential folder",
                owner_id=OWNER_ID,
                access_level="confidential",
            ),
        ])
        for deal_id, name in (
            (VISIBLE_DEAL_ID, "Visible acquisition"),
            (HIDDEN_DEAL_ID, "Restricted acquisition"),
        ):
            session.add(DealRow(
                id=deal_id,
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                name=name,
                deal_type="acquisition",
                stage="underwriting",
                status="active",
                currency="USD",
                created_by_user_id=OWNER_ID,
            ))
        session.add(WallRow(
            id=str(uuid.uuid4()),
            tenant_id=TENANT_ID,
            name="Visible versus restricted",
            entity_type="deal",
            side_a_user_ids=[OWNER_ID],
            side_a_entity_ids=[VISIBLE_DEAL_ID],
            side_b_user_ids=[OTHER_USER_ID],
            side_b_entity_ids=[HIDDEN_DEAL_ID],
            active=True,
        ))
        session.add_all([
            VaultFileRow(
                id=SHARED_FILE_ID,
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                filename="shared-underwriting.pdf",
                document_type="pdf",
                content_type="application/pdf",
                size_bytes=100,
                storage_path=f"vault/{SHARED_FILE_ID}.pdf",
                storage_backend="local",
                folder_id=WALLED_FOLDER_ID,
                owner_id=OWNER_ID,
                access_level="workspace",
                status="ready",
                is_latest=True,
            ),
            VaultFileRow(
                id=UNSCOPED_FILE_ID,
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                filename="unscoped.pdf",
                document_type="pdf",
                content_type="application/pdf",
                size_bytes=100,
                storage_path=f"vault/{UNSCOPED_FILE_ID}.pdf",
                storage_backend="local",
                owner_id=OWNER_ID,
                access_level="workspace",
                status="ready",
                is_latest=True,
            ),
            VaultFileRow(
                id=CONFIDENTIAL_FILE_ID,
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                filename="confidential.pdf",
                document_type="pdf",
                content_type="application/pdf",
                size_bytes=100,
                storage_path=f"vault/{CONFIDENTIAL_FILE_ID}.pdf",
                storage_backend="local",
                owner_id=OWNER_ID,
                access_level="confidential",
                status="ready",
                is_latest=True,
            ),
            VaultFileRow(
                id=OTHER_FILE_ID,
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                filename="other-owned.pdf",
                document_type="pdf",
                content_type="application/pdf",
                size_bytes=100,
                storage_path=f"vault/{OTHER_FILE_ID}.pdf",
                storage_backend="local",
                owner_id=OTHER_USER_ID,
                access_level="workspace",
                status="ready",
                is_latest=True,
            ),
        ])
        await session.flush()
        session.add_all([
            DealDocumentRow(
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                deal_id=VISIBLE_DEAL_ID,
                vault_file_id=SHARED_FILE_ID,
                document_kind="other",
                linked_by_user_id=OWNER_ID,
            ),
            DealDocumentRow(
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                deal_id=HIDDEN_DEAL_ID,
                vault_file_id=SHARED_FILE_ID,
                document_kind="other",
                linked_by_user_id=OWNER_ID,
            ),
        ])
        await session.commit()


@pytest.mark.asyncio
async def test_vault_search_without_deal_focus_cannot_reveal_walled_evidence(test_client, monkeypatch):
    from unittest.mock import AsyncMock

    await _seed_direct_authorization_boundary(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(WorkspaceRow(id="other-search-space", tenant_id=TENANT_ID, name="Other private files",
            slug="other-search-space", owner_id=OTHER_USER_ID, is_personal=True))
        await db.flush()
        db.add(VaultFileRow(id="other-space-search-file", tenant_id=TENANT_ID, workspace_id="other-search-space",
            owner_id=OTHER_USER_ID, filename="shared-other-space.pdf", document_type="pdf", size_bytes=1,
            storage_path="controlled", status="ready", security_status="clean", is_indexed=True))
        await db.commit()
    monkeypatch.setattr("cyrenza.tools.vault.hybrid_search._semantic_should_skip", lambda: True)
    response = await test_client.get("/v1/vault/search", headers=auth_headers(user_id=OWNER_ID),
        params={"workspace_id": WORKSPACE_ID, "q": "shared"})
    assert response.status_code == 200, response.text
    assert SHARED_FILE_ID not in response.text
    assert "shared-across-deals.pdf" not in response.text
    assert "other-space-search-file" not in response.text and "shared-other-space.pdf" not in response.text
    monkeypatch.setattr("cyrenza.tools.vault.hybrid_search._semantic_should_skip", lambda: False)
    returned = AsyncMock(return_value=[{"source_id": SHARED_FILE_ID, "source_name": "Restricted file",
        "content": "Must never be returned", "score": 0.99, "chunk_id": "private-chunk"}])
    monkeypatch.setattr("cyrenza.rag.query.semantic_search", returned)
    semantic = await test_client.get("/v1/vault/search", headers=auth_headers(user_id=OWNER_ID),
        params={"workspace_id": WORKSPACE_ID, "q": "terms", "semantic_only": True})
    assert semantic.status_code == 200, semantic.text
    assert "Must never be returned" not in semantic.text and SHARED_FILE_ID not in semantic.text


@pytest.mark.asyncio
async def test_saved_analysis_cannot_disclose_evidence_after_revocation(test_client):
    from cyrenza.models import (
        DealDecisionPackageRow,
        DealProductionDeliverableRow,
        DealUnderwritingRunRow,
        ProductionDeliverableVersionRow,
        ProfessionalWorkRow,
    )

    await _seed_direct_authorization_boundary(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(ProfessionalWorkRow(id="protected-analysis-work", tenant_id=TENANT_ID,
            workspace_id=WORKSPACE_ID, deal_context_id=VISIBLE_DEAL_ID,
            assignment_type="acquisition_analysis", title="Protected analysis", purpose="Controlled proof",
            created_by_user_id=OWNER_ID))
        await session.flush()
        session.add(DealUnderwritingRunRow(id="protected-analysis", tenant_id=TENANT_ID,
            workspace_id=WORKSPACE_ID, deal_id=VISIBLE_DEAL_ID, status="completed",
            professional_work_id="protected-analysis-work",
            source_snapshot={"operating_statement": {"vault_file_id": UNSCOPED_FILE_ID}},
            metrics={"restricted_noi": 984321}, created_by_user_id=OTHER_USER_ID))
        await session.flush()
        session.add(DealDecisionPackageRow(id="protected-decision", tenant_id=TENANT_ID,
            workspace_id=WORKSPACE_ID, deal_id=VISIBLE_DEAL_ID, underwriting_run_id="protected-analysis",
            recommendation="approve", executive_summary="Restricted NOI is 984321", submitted_by_user_id=OWNER_ID))
        session.add(DealProductionDeliverableRow(id="protected-deliverable", tenant_id=TENANT_ID,
            workspace_id=WORKSPACE_ID, deal_id=VISIBLE_DEAL_ID, professional_work_id="protected-analysis-work",
            deliverable_type="underwriting_memo", title="Private economics", created_by_user_id=OWNER_ID))
        await session.flush()
        session.add(ProductionDeliverableVersionRow(id="protected-deliverable-version", tenant_id=TENANT_ID,
            workspace_id=WORKSPACE_ID, deliverable_id="protected-deliverable", version=1,
            source_snapshot={"vault_file_id": UNSCOPED_FILE_ID}, output_snapshot={"noi": 984321},
            created_by_user_id=OWNER_ID))
        await session.commit()
    headers = auth_headers(user_id=OWNER_ID)
    path = f"/v1/deals/{VISIBLE_DEAL_ID}/analysis/runs/protected-analysis"
    allowed = await test_client.get(path, headers=headers)
    assert allowed.status_code == 200, allowed.text
    decision_path = f"/v1/deals/{VISIBLE_DEAL_ID}/decision-packages/protected-decision"
    decision_allowed = await test_client.get(decision_path, headers=headers)
    assert decision_allowed.status_code == 200, decision_allowed.text
    deliverable_path = f"/v1/deals/{VISIBLE_DEAL_ID}/production-deliverables/protected-deliverable"
    output_allowed = await test_client.get(deliverable_path, headers=headers)
    assert output_allowed.status_code == 200, output_allowed.text
    async with factory() as session:
        # The reader remains on the visible Deal, but its underlying evidence
        # gains a protected relationship to the other side of the wall.
        session.add(DealDocumentRow(tenant_id=TENANT_ID, workspace_id=WORKSPACE_ID,
            deal_id=HIDDEN_DEAL_ID, vault_file_id=UNSCOPED_FILE_ID,
            document_kind="operating_statement", linked_by_user_id=OTHER_USER_ID))
        await session.commit()
    denied = await test_client.get(path, headers=headers)
    assert denied.status_code == 404, denied.text
    assert "984321" not in denied.text and UNSCOPED_FILE_ID not in denied.text
    listed = await test_client.get(f"/v1/deals/{VISIBLE_DEAL_ID}/analysis/runs", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["runs"] == [] and listed.json()["count"] == 0
    reviewed = await test_client.post(path + "/review", headers=headers,
        json={"review_status": "approved", "note": "Cannot review hidden evidence"})
    assert reviewed.status_code == 404, reviewed.text
    from unittest.mock import AsyncMock

    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.deal_analysis import DealAnalysisTool

    async with factory() as session:
        ctx = ToolContext(tenant_id=TENANT_ID, user_id=OWNER_ID, workspace_id=WORKSPACE_ID,
            tenant_role="admin", deal_id=VISIBLE_DEAL_ID, db=session, redis=AsyncMock(),
            enforce_authorization=True)
        result = await DealAnalysisTool().safe_execute({"action": "get_run", "run_id": "protected-analysis"}, ctx)
        assert result.is_error and "984321" not in str(result)
        listed_result = await DealAnalysisTool().safe_execute({"action": "list_runs"}, ctx)
        assert not listed_result.is_error and listed_result.data["runs"] == []
    new_run = await test_client.post(f"/v1/deals/{VISIBLE_DEAL_ID}/analysis/runs", headers=headers, json={})
    assert new_run.status_code == 404, new_run.text
    decision_denied = await test_client.get(decision_path, headers=headers)
    assert decision_denied.status_code == 404, decision_denied.text
    decision_list = await test_client.get(f"/v1/deals/{VISIBLE_DEAL_ID}/decision-packages", headers=headers)
    assert decision_list.status_code == 200, decision_list.text
    assert decision_list.json()["packages"] == [] and decision_list.json()["total"] == 0
    assert "984321" not in decision_denied.text
    output_denied = await test_client.get(deliverable_path, headers=headers)
    assert output_denied.status_code == 404, output_denied.text
    output_list = await test_client.get(f"/v1/deals/{VISIBLE_DEAL_ID}/production-deliverables", headers=headers)
    assert output_list.status_code == 200, output_list.text
    assert output_list.json()["deliverables"] == [] and output_list.json()["total"] == 0
    retired = await test_client.get("/v1/professional-work/old-owner/analysis/runs/protected-analysis",
        headers=headers)
    assert retired.status_code == 404


@pytest.mark.asyncio
async def test_direct_vault_surfaces_hide_multi_deal_walled_file(test_client):
    await _seed_direct_authorization_boundary(test_client)
    headers = auth_headers(user_id=OWNER_ID)

    handle = sign_citation_handle(
        tenant_id=TENANT_ID,
        kind="prov",
        chunk_id="chunk-direct-wall",
        source_file_id=SHARED_FILE_ID,
        page=2,
    )
    paths = [
        f"/v1/vault/files/{SHARED_FILE_ID}",
        f"/v1/vault/files/{SHARED_FILE_ID}/versions",
        f"/v1/vault/files/{SHARED_FILE_ID}/evidence",
        f"/v1/vault/files/{SHARED_FILE_ID}/signed-url",
        f"/v1/vault/files/{SHARED_FILE_ID}/download",
        f"/v1/citations/{handle}/preview-url",
    ]
    for path in paths:
        response = await test_client.get(path, headers=headers)
        assert response.status_code == 404, (path, response.text)

    listing = await test_client.get(
        "/v1/vault/files",
        params={"workspace_id": WORKSPACE_ID},
        headers=headers,
    )
    assert listing.status_code == 200, listing.text
    assert SHARED_FILE_ID not in {
        row["file_id"] for row in listing.json()["files"]
    }


@pytest.mark.asyncio
async def test_signed_download_token_cannot_be_redeemed_by_another_user(test_client):
    await _seed_direct_authorization_boundary(test_client)
    token, _ = issue_signed_url_token(
        tenant_id=TENANT_ID,
        user_id=OWNER_ID,
        file_id=UNSCOPED_FILE_ID,
    )

    response = await test_client.get(
        f"/v1/vault/files/{UNSCOPED_FILE_ID}/download",
        params={"signed": token},
        headers=auth_headers(user_id=OTHER_USER_ID),
    )
    assert response.status_code == 401
    assert "user mismatch" in response.text


@pytest.mark.asyncio
async def test_direct_vault_surfaces_hide_confidential_file_from_non_owner(
    test_client,
):
    await _seed_direct_authorization_boundary(test_client)
    headers = auth_headers(user_id=OTHER_USER_ID)
    handle = sign_citation_handle(
        tenant_id=TENANT_ID,
        kind="prov",
        chunk_id="chunk-direct-confidential",
        source_file_id=CONFIDENTIAL_FILE_ID,
        page=1,
    )
    paths = [
        f"/v1/vault/files/{CONFIDENTIAL_FILE_ID}",
        f"/v1/vault/files/{CONFIDENTIAL_FILE_ID}/versions",
        f"/v1/vault/files/{CONFIDENTIAL_FILE_ID}/evidence",
        f"/v1/vault/files/{CONFIDENTIAL_FILE_ID}/signed-url",
        f"/v1/vault/files/{CONFIDENTIAL_FILE_ID}/download",
        f"/v1/citations/{handle}/preview-url",
    ]
    for path in paths:
        response = await test_client.get(path, headers=headers)
        assert response.status_code == 404, (path, response.text)


@pytest.mark.asyncio
async def test_known_confidential_file_id_cannot_be_attached_to_visible_deal(
    test_client,
) -> None:
    """Deal edit authority never substitutes for source-file authority."""
    await _seed_direct_authorization_boundary(test_client)
    response = await test_client.post(
        f"/v1/deals/{HIDDEN_DEAL_ID}/documents",
        headers=auth_headers(user_id=OTHER_USER_ID),
        json={
            "vault_file_id": CONFIDENTIAL_FILE_ID,
            "document_kind": "other",
        },
    )
    assert response.status_code == 404
    assert "Vault file not found" in response.text


@pytest.mark.asyncio
async def test_establish_context_duplicate_check_never_identifies_a_walled_deal(test_client):
    await _seed_direct_authorization_boundary(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        hidden = await session.get(DealRow,HIDDEN_DEAL_ID)
        name = hidden.name
    response = await test_client.post("/v1/deals/context",
        headers={**auth_headers(user_id=OWNER_ID),"Idempotency-Key":"controlled-context-wall"},
        json={"workspace_id":WORKSPACE_ID,"name":name,"deal_type":"acquisition"})
    assert response.status_code == 201, response.text
    assert HIDDEN_DEAL_ID not in response.text


@pytest.mark.asyncio
async def test_uuid_label_cleanup_cannot_disclose_restricted_filename(test_client):
    from types import SimpleNamespace

    from cyrenza.pipeline.stream import _scrub_visible_file_ids

    await _seed_direct_authorization_boundary(test_client)
    factory=test_client._transport.app.state.session_factory_test
    identifier="70d12561-2373-4ae6-9f2c-d6b144961bfb"
    async with factory() as session:
        session.add(VaultFileRow(id=identifier,tenant_id=TENANT_ID,workspace_id=WORKSPACE_ID,
            filename="Restricted lender name.txt",document_type="txt",size_bytes=1,
            storage_path="controlled",owner_id=OWNER_ID,access_level="confidential",status="ready"))
        await session.commit()
        text=await _scrub_visible_file_ids(f"Use {identifier}",TENANT_ID,session,
            auth=SimpleNamespace(tenant_id=TENANT_ID,user_id=OTHER_USER_ID,role="user"))
        assert "Restricted lender" not in text and identifier not in text


@pytest.mark.asyncio
async def test_direct_mutations_cannot_operate_on_multi_deal_walled_file(
    test_client,
) -> None:
    """Known identifiers never bypass the canonical read boundary on writes."""
    await _seed_direct_authorization_boundary(test_client)
    headers = auth_headers(user_id=OWNER_ID, role="admin")
    requests = [
        ("delete", f"/v1/vault/files/{SHARED_FILE_ID}", None),
        ("patch", f"/v1/vault/files/{SHARED_FILE_ID}", {"folder_id": None}),
        (
            "put",
            f"/v1/vault/files/{SHARED_FILE_ID}/access",
            {"access_level": "workspace", "allowed_users": []},
        ),
        ("post", f"/v1/vault/files/{SHARED_FILE_ID}/reindex", None),
    ]
    for method, path, body in requests:
        response = await getattr(test_client, method)(
            path,
            headers=headers,
            **({"json": body} if body is not None else {}),
        )
        assert response.status_code == 404, (method, path, response.text)


@pytest.mark.asyncio
async def test_folder_cascade_cannot_delete_walled_file(test_client) -> None:
    await _seed_direct_authorization_boundary(test_client)
    response = await test_client.delete(
        f"/v1/vault/folders/{WALLED_FOLDER_ID}",
        headers=auth_headers(user_id=OWNER_ID),
    )
    assert response.status_code == 404

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        folder = await session.get(VaultFolderRow, WALLED_FOLDER_ID)
        file_row = await session.get(VaultFileRow, SHARED_FILE_ID)
        assert folder is not None and folder.deleted_at is None
        assert file_row is not None and file_row.deleted_at is None


@pytest.mark.asyncio
async def test_folder_counts_do_not_reveal_walled_files(test_client) -> None:
    await _seed_direct_authorization_boundary(test_client)
    response = await test_client.get(
        "/v1/vault/folders",
        params={"workspace_id": WORKSPACE_ID},
        headers=auth_headers(user_id=OWNER_ID),
    )
    assert response.status_code == 200, response.text
    folder = next(row for row in response.json() if row["id"] == WALLED_FOLDER_ID)
    assert folder["file_count"] == 0


@pytest.mark.asyncio
async def test_folder_metadata_and_destinations_enforce_folder_acl(test_client) -> None:
    await _seed_direct_authorization_boundary(test_client)
    headers = auth_headers(user_id=OTHER_USER_ID)

    listing = await test_client.get(
        "/v1/vault/folders",
        params={"workspace_id": WORKSPACE_ID},
        headers=headers,
    )
    assert listing.status_code == 200, listing.text
    assert CONFIDENTIAL_FOLDER_ID not in {row["id"] for row in listing.json()}

    detail = await test_client.get(
        f"/v1/vault/folders/{CONFIDENTIAL_FOLDER_ID}",
        headers=headers,
    )
    assert detail.status_code == 404

    child = await test_client.post(
        "/v1/vault/folders",
        headers=headers,
        json={
            "workspace_id": WORKSPACE_ID,
            "parent_id": CONFIDENTIAL_FOLDER_ID,
            "name": "Known-id child",
        },
    )
    assert child.status_code == 404

    move = await test_client.patch(
        f"/v1/vault/files/{OTHER_FILE_ID}",
        headers=headers,
        json={"folder_id": CONFIDENTIAL_FOLDER_ID},
    )
    assert move.status_code == 404
