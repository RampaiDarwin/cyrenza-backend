"""Permission-first retrieval and fail-closed wall regression tests."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from cyrenza.models import (
    TenantRow,
    UserRow,
    VaultFileRow,
    WallRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from cyrenza.security.walls import excluded_entity_ids_for_user
from cyrenza.vault.acl import authorized_vault_files


@pytest.mark.asyncio
async def test_wall_registry_failure_propagates() -> None:
    db = AsyncMock()
    db.execute.side_effect = RuntimeError("database unavailable")

    with pytest.raises(RuntimeError, match="database unavailable"):
        await excluded_entity_ids_for_user(
            user_id="user",
            tenant_id="tenant",
            entity_type="deal",
            db=db,
        )


@pytest.mark.asyncio
async def test_authorized_vault_files_enforces_membership_acl_and_all_walls(
    db_session,
) -> None:
    tenant_id = "retrieval-auth-tenant"
    workspace_id = "retrieval-auth-workspace"
    owner_id = "retrieval-auth-owner"
    member_id = "retrieval-auth-member"
    db_session.add(TenantRow(id=tenant_id, name="Tenant", slug=tenant_id))
    db_session.add_all([
        UserRow(
            id=owner_id,
            tenant_id=tenant_id,
            email="owner@retrieval.test",
            username="owner",
            role="user",
            status="active",
        ),
        UserRow(
            id=member_id,
            tenant_id=tenant_id,
            email="member@retrieval.test",
            username="member",
            role="user",
            status="active",
        ),
    ])
    db_session.add(WorkspaceRow(
        id=workspace_id,
        tenant_id=tenant_id,
        name="Workspace",
        slug=workspace_id,
        owner_id=owner_id,
        is_active=True,
    ))
    db_session.add(WorkspaceMemberRow(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        user_id=member_id,
        role="member",
    ))
    db_session.add(WallRow(
        tenant_id=tenant_id,
        name="Deal wall",
        entity_type="deal",
        side_a_user_ids=[member_id],
        side_a_entity_ids=["deal-visible"],
        side_b_user_ids=[owner_id],
        side_b_entity_ids=["deal-hidden"],
        active=True,
    ))
    for file_id, access_level, entity_id, allowed_users in (
        ("visible", "workspace", "deal-visible", []),
        ("walled", "workspace", "deal-hidden", []),
        ("confidential", "confidential", "deal-visible", []),
        ("restricted", "restricted", "deal-visible", []),
        ("allowed", "restricted", "deal-visible", [member_id]),
    ):
        db_session.add(VaultFileRow(
            id=f"retrieval-{file_id}",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            filename=f"{file_id}.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path=f"vault/{file_id}.pdf",
            owner_id=owner_id,
            access_level=access_level,
            allowed_users=allowed_users,
            status="ready",
            is_latest=True,
            is_indexed=True,
            entity_type="deal",
            entity_id=entity_id,
        ))
    await db_session.flush()

    rows = await authorized_vault_files(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        user_id=member_id,
        db=db_session,
        indexed_only=True,
    )

    assert {row.id for row in rows} == {
        "retrieval-visible",
        "retrieval-allowed",
    }


@pytest.mark.asyncio
async def test_assistant_rag_receives_only_authorized_source_ids(monkeypatch) -> None:
    from cyrenza.pipeline import context

    authorized = AsyncMock(return_value=["source-authorized"])
    semantic = AsyncMock(return_value=[])
    monkeypatch.setattr(
        "cyrenza.vault.acl.authorized_vault_source_ids",
        authorized,
    )
    monkeypatch.setattr("cyrenza.rag.query.semantic_search", semantic)

    await context._fetch_rag_context(
        "rent roll",
        "tenant",
        "workspace",
        "user",
        AsyncMock(),
    )

    semantic.assert_awaited_once()
    assert semantic.await_args.kwargs["source_ids"] == ["source-authorized"]


@pytest.mark.asyncio
async def test_assistant_discards_vector_hits_outside_authorized_scope(monkeypatch) -> None:
    from cyrenza.pipeline import context

    monkeypatch.setattr("cyrenza.vault.acl.authorized_vault_source_ids",
                        AsyncMock(return_value=["source-authorized"]))
    monkeypatch.setattr("cyrenza.rag.query.semantic_search", AsyncMock(return_value=[
        {"source_id": "source-authorized", "chunk_id": "allowed-chunk", "content": "The rent is supported.", "score": 0.9},
        {"source_id": "source-other", "chunk_id": "restricted-chunk", "content": "Restricted tenant figures.", "score": 0.99},
        {"chunk_id": "unidentified-chunk", "content": "Unattributed figures.", "score": 0.9},
    ]))

    result = await context._fetch_rag_context("rent", "tenant", "workspace", "user", AsyncMock())
    assert result.state is context.ContextProviderState.DEGRADED
    assert [fragment.provenance.document_id for fragment in result.fragments] == ["source-authorized"]
    assert "Restricted tenant figures" not in str(result.fragments)
    assert "Unattributed figures" not in str(result.fragments)


@pytest.mark.asyncio
async def test_explicit_attachment_retrieval_also_discards_out_of_scope_hits(monkeypatch) -> None:
    from cyrenza.pipeline import context

    file = VaultFileRow(id="attached-source", filename="Budget.pdf", document_type="pdf",
        size_bytes=100, version=1, content_hash="a" * 64, is_indexed=True, chunk_count=1,
        indexing_status="indexed", is_latest=True)
    monkeypatch.setattr("cyrenza.vault.acl.authorized_vault_files", AsyncMock(return_value=[file]))
    monkeypatch.setattr("cyrenza.rag.query.semantic_search", AsyncMock(return_value=[
        {"source_id": file.id, "chunk_id": "attached-chunk", "content": "Authorized budget input.", "score": 0.8},
        {"source_id": "other-collection-source", "chunk_id": "restricted-chunk", "content": "Restricted budget input.", "score": 0.9},
        {"source_id": ["bad-provider-id"], "content": "Unattributed provider content.", "score": 0.9},
    ]))
    result = await context._fetch_vault_documents([file.id], "tenant", "workspace", "user", AsyncMock(), "budget")
    assert result.state is context.ContextProviderState.DEGRADED
    chunks = [fragment for fragment in result.fragments if fragment.fragment_type is context.FragmentType.SOURCE]
    assert [fragment.provenance.document_id for fragment in chunks] == [file.id]
    assert "Restricted budget input" not in str(result.fragments)
    assert "Unattributed provider content" not in str(result.fragments)
