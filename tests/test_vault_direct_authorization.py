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
