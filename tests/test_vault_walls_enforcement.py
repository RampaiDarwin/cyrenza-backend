"""Phase F (2026-05-15) — vault tool wall + ACL enforcement.

Pre-Phase F audit identified three concrete gaps:

  1. ``vault_search`` filename leg called ``apply_vault_acl`` (sync)
     directly — no wall integration. A walled file's name and folder
     path were still in the result set.
  2. ``vault_search`` semantic leg goes through Weaviate, which has no
     concept of walls — a walled file's chunks would surface in the
     hit list.
  3. ``vault_fetch_chunks`` only verified ``tenant_id`` and
     ``workspace_id``. A confidential file (access_level=confidential,
     owner_id != caller) or a walled file's chunks were reachable by
     anyone in the workspace who knew the file_id.

This test module exercises the live tool entry points end-to-end, with
realistic seed data, to prove all three gaps are now closed.

Out of scope for this file (already covered elsewhere):

  * Pure wall resolver semantics — ``test_ethical_walls.py``.
  * ``apply_vault_acl_with_walls`` helper itself — same file.
  * Memory recall wall enforcement — ``test_ethical_walls.py``.
"""
from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest

from cyrenza.models import (
    TenantRow,
    UserRow,
    VaultFileRow,
    WallRow,
    WorkspaceRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.vault_fetch_chunks import VaultFetchChunksTool
from cyrenza.tools.vault_search import VaultSearchTool

# ---------------------------------------------------------------------------
# Shared seed.
# ---------------------------------------------------------------------------

TENANT = "t-walls-vault"
USER_A = "u-walls-vault-a"
USER_B = "u-walls-vault-b"
WORKSPACE = "ws-walls-vault"

# Three matters: side-A user can see ALPHA, is walled off from HELIOS,
# and OMEGA is unscoped (visible to everyone).
MATTER_ALPHA = "matter-alpha"
MATTER_HELIOS = "matter-helios"


async def _seed_tenant_users(db_session):
    db_session.add(TenantRow(id=TENANT, name="T", slug="t-walls-vault"))
    for uid in (USER_A, USER_B):
        db_session.add(UserRow(
            id=uid, tenant_id=TENANT, email=f"{uid}@test.com",
            username=uid, role="user", status="active",
        ))
    db_session.add(WorkspaceRow(
        id=WORKSPACE, tenant_id=TENANT, name="ws",
        slug=WORKSPACE, description="", owner_id=USER_A,
    ))
    await db_session.flush()


async def _seed_wall(db_session):
    """USER_A on side A → walled from MATTER_HELIOS.
    USER_B on side B → walled from MATTER_ALPHA."""
    db_session.add(WallRow(
        id=str(uuid.uuid4()),
        tenant_id=TENANT,
        name="Alpha vs. Helios",
        entity_type="matter",
        side_a_user_ids=[USER_A],
        side_a_entity_ids=[MATTER_ALPHA],
        side_b_user_ids=[USER_B],
        side_b_entity_ids=[MATTER_HELIOS],
        active=True,
    ))
    await db_session.flush()


async def _seed_files(db_session, *, indexed: bool = True):
    """Three files:

      * alpha-pleading.pdf — entity=matter-alpha
      * helios-pleading.pdf — entity=matter-helios
      * firm-policy.pdf — unscoped (entity_type IS NULL)

    Same workspace, same owner, same access_level. The wall is the
    only thing that should differentiate visibility.
    """
    files = [
        ("f-alpha", "alpha-pleading.pdf", "matter", MATTER_ALPHA),
        ("f-helios", "helios-pleading.pdf", "matter", MATTER_HELIOS),
        ("f-unscoped", "firm-policy.pdf", None, None),
    ]
    for file_id, fname, etype, eid in files:
        db_session.add(VaultFileRow(
            id=file_id,
            tenant_id=TENANT, workspace_id=WORKSPACE,
            filename=fname, document_type="pdf",
            size_bytes=10_000,
            storage_path=f"vault/{TENANT}/{WORKSPACE}/{file_id}/{fname}",
            owner_id=USER_A,
            access_level="workspace",
            status="ready",
            is_indexed=indexed,
            indexing_status="indexed" if indexed else "pending",
            entity_type=etype, entity_id=eid,
        ))
    await db_session.flush()


def _ctx(db_session, mock_redis, *, user_id: str,
         entity_type: str | None = None,
         entity_id: str | None = None) -> ToolContext:
    """Build a ToolContext for the seeded tenant+workspace, with the
    matter context the agent's chat turn would have carried."""
    ctx = ToolContext(
        tenant_id=TENANT, user_id=user_id,
        workspace_id=WORKSPACE,
        db=db_session, redis=mock_redis,
    )
    # The Phase H matter binding is what
    # matter_context_from_tool_context() reads.
    if entity_type and entity_id:
        ctx._phase_h_entity_type = entity_type
        ctx._phase_h_entity_id = entity_id
    # role attribute is on the ToolContext for ACL — non-admin so we
    # don't bypass walls.
    setattr(ctx, "role", "member")
    return ctx


# ---------------------------------------------------------------------------
# vault_search — filename leg.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_vault_search_filename_leg_drops_walled_files(
    db_session, mock_redis,
):
    """USER_A queries 'pleading' with matter-alpha context. Filename
    leg matches alpha + helios + zero unscoped. The wall must drop
    helios; alpha must survive."""
    await _seed_tenant_users(db_session)
    await _seed_wall(db_session)
    await _seed_files(db_session)
    await db_session.commit()

    ctx = _ctx(
        db_session, mock_redis, user_id=USER_A,
        entity_type="matter", entity_id=MATTER_ALPHA,
    )
    tool = VaultSearchTool()

    # Force filename-only to take semantic out of the picture for this
    # case (a separate test below covers the semantic leg).
    result = await tool.execute(
        {"query": "pleading", "semantic": False}, ctx,
    )

    assert not result.is_error, f"vault_search errored: {result}"
    ids = sorted(r["file_id"] for r in result.data["results"])
    assert "f-alpha" in ids, "Alpha file (caller's side) should be visible"
    assert "f-helios" not in ids, (
        "WALL VIOLATION — helios pleading leaked via vault_search "
        "filename leg despite the user being walled off from "
        "matter-helios"
    )


@pytest.mark.asyncio
async def test_vault_search_filename_leg_reverse_side_drops_alpha(
    db_session, mock_redis,
):
    """Symmetric check — USER_B on side B is walled from matter-alpha.
    Filename search must drop alpha."""
    await _seed_tenant_users(db_session)
    await _seed_wall(db_session)
    await _seed_files(db_session)
    await db_session.commit()

    ctx = _ctx(
        db_session, mock_redis, user_id=USER_B,
        entity_type="matter", entity_id=MATTER_HELIOS,
    )
    tool = VaultSearchTool()

    result = await tool.execute(
        {"query": "pleading", "semantic": False}, ctx,
    )

    assert not result.is_error
    ids = sorted(r["file_id"] for r in result.data["results"])
    assert "f-helios" in ids, "Helios file (caller's side) should be visible"
    assert "f-alpha" not in ids, (
        "WALL VIOLATION — alpha pleading leaked to USER_B who is "
        "walled off from matter-alpha"
    )


# ---------------------------------------------------------------------------
# vault_search — semantic leg post-filter.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_vault_search_semantic_leg_post_filters_walled_files(
    db_session, mock_redis,
):
    """Weaviate has no wall integration; a chunk match for helios will
    come back to hybrid_search. The new post-filter must drop it before
    it reaches the agent.

    We mock semantic_search to return chunks for all three files —
    that's the worst-case shape from Weaviate's perspective.
    """
    await _seed_tenant_users(db_session)
    await _seed_wall(db_session)
    await _seed_files(db_session)
    await db_session.commit()

    # Mock semantic_search at the import site used by
    # _semantic_search_with_latency.
    async def _fake_semantic_search(
        *, query, tenant_id, top_k, source_ids, min_score,
    ):
        return [
            {
                "source_id": "f-alpha",
                "source_name": "alpha-pleading.pdf",
                "content": "Alpha matter argument — change of control",
                "score": 0.85,
            },
            {
                "source_id": "f-helios",
                "source_name": "helios-pleading.pdf",
                "content": "Helios matter argument — counter-strategy",
                "score": 0.84,
            },
            {
                "source_id": "f-unscoped",
                "source_name": "firm-policy.pdf",
                "content": "Firm-wide policy on change of control",
                "score": 0.80,
            },
        ]

    ctx = _ctx(
        db_session, mock_redis, user_id=USER_A,
        entity_type="matter", entity_id=MATTER_ALPHA,
    )
    tool = VaultSearchTool()

    with patch(
        "cyrenza.rag.query.semantic_search", _fake_semantic_search,
    ):
        result = await tool.execute(
            {"query": "change of control", "semantic": True}, ctx,
        )

    assert not result.is_error, f"vault_search errored: {result}"
    ids = sorted(r["file_id"] for r in result.data["results"])
    assert "f-alpha" in ids
    assert "f-unscoped" in ids
    assert "f-helios" not in ids, (
        "WALL VIOLATION — semantic-leg returned helios chunk despite "
        "the caller being walled off from matter-helios. The "
        "Weaviate post-filter is broken."
    )


# ---------------------------------------------------------------------------
# vault_fetch_chunks — direct file_id access.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_vault_fetch_chunks_walled_file_returns_permission_denied(
    db_session, mock_redis,
):
    """User who's walled off can't fetch a walled file's chunks even
    if they know the file_id. The pre-Phase F gap: vault_fetch_chunks
    only checked tenant_id + workspace_id, so the file_id was reachable
    bypassing vault_search."""
    await _seed_tenant_users(db_session)
    await _seed_wall(db_session)
    await _seed_files(db_session)
    await db_session.commit()

    ctx = _ctx(
        db_session, mock_redis, user_id=USER_A,
        entity_type="matter", entity_id=MATTER_ALPHA,
    )
    tool = VaultFetchChunksTool()

    result = await tool.execute(
        {"file_id": "f-helios", "query": "anything"}, ctx,
    )

    assert result.is_error, (
        "WALL VIOLATION — vault_fetch_chunks succeeded for a file the "
        "caller is walled off from. The fix that routes through "
        "apply_vault_acl_with_walls is not active."
    )
    # We intentionally return PERMISSION (not NOT_FOUND) when the row
    # exists in the tenant but the caller can't see it. Either is
    # acceptable for compliance but PERMISSION is the audit-friendly
    # signal.
    assert result.error_code in ("permission_denied", "not_found"), (
        f"Unexpected error code on walled fetch: {result.error_code}"
    )


@pytest.mark.asyncio
async def test_vault_fetch_chunks_confidential_file_drops_non_owner(
    db_session, mock_redis,
):
    """access_level=confidential means only the owner can read.
    Pre-Phase F, this check didn't exist on vault_fetch_chunks — any
    workspace member who knew the file_id could fetch the chunks."""
    await _seed_tenant_users(db_session)
    # Confidential file owned by USER_A.
    db_session.add(VaultFileRow(
        id="f-confidential",
        tenant_id=TENANT, workspace_id=WORKSPACE,
        filename="board-deck.pdf", document_type="pdf", size_bytes=10_000,
        storage_path=f"vault/{TENANT}/{WORKSPACE}/f-confidential/board-deck.pdf",
        owner_id=USER_A,
        access_level="confidential",
        status="ready", is_indexed=True, indexing_status="indexed",
    ))
    await db_session.commit()

    # USER_B (not the owner, no special role) tries to fetch.
    ctx = _ctx(db_session, mock_redis, user_id=USER_B)
    tool = VaultFetchChunksTool()

    result = await tool.execute(
        {"file_id": "f-confidential", "query": "strategy"}, ctx,
    )

    assert result.is_error, (
        "CONFIDENTIAL FILE LEAK — vault_fetch_chunks served a "
        "confidential file to a non-owner. apply_vault_acl_with_walls "
        "is not enforcing the file-level ACL."
    )
    assert result.error_code in ("permission_denied", "not_found")


@pytest.mark.asyncio
async def test_vault_fetch_chunks_owner_can_read_own_confidential_file(
    db_session, mock_redis,
):
    """Sanity — owner of a confidential file still gets chunks back.
    Catches regressions where we over-tighten and lock the owner out."""
    await _seed_tenant_users(db_session)
    db_session.add(VaultFileRow(
        id="f-owner-confidential",
        tenant_id=TENANT, workspace_id=WORKSPACE,
        filename="my-deck.pdf", document_type="pdf", size_bytes=10_000,
        storage_path=(
            f"vault/{TENANT}/{WORKSPACE}/f-owner-confidential/my-deck.pdf"
        ),
        owner_id=USER_A,
        access_level="confidential",
        status="ready", is_indexed=True, indexing_status="indexed",
    ))
    await db_session.commit()

    ctx = _ctx(db_session, mock_redis, user_id=USER_A)
    tool = VaultFetchChunksTool()

    # Stub top_chunks_for_query + get_download_url so we don't need
    # Weaviate + storage backend for this assertion.
    async def _fake_chunks(*, file_id, query, tenant_id, k):
        return [{"chunk_id": "c1", "content": "sample", "score": 0.9}]

    async def _fake_download(*args, **kwargs):
        return "https://example.com/download/test"

    with patch(
        "cyrenza.tools.vault.chunk_select.top_chunks_for_query", _fake_chunks,
    ), patch(
        "cyrenza.vault.storage.get_download_url", _fake_download,
    ):
        result = await tool.execute(
            {"file_id": "f-owner-confidential", "query": "anything"}, ctx,
        )

    assert not result.is_error, (
        f"Owner was blocked from own confidential file: {result}"
    )
    assert result.data["file_id"] == "f-owner-confidential"
    assert len(result.data["chunks"]) >= 1


@pytest.mark.asyncio
async def test_vault_fetch_chunks_happy_path_unscoped_file(
    db_session, mock_redis,
):
    """Unscoped (entity_type IS NULL) files are visible to every
    workspace member regardless of wall membership. Important sanity
    check — walls must not over-apply."""
    await _seed_tenant_users(db_session)
    await _seed_wall(db_session)
    await _seed_files(db_session)
    await db_session.commit()

    ctx = _ctx(
        db_session, mock_redis, user_id=USER_A,
        entity_type="matter", entity_id=MATTER_ALPHA,
    )
    tool = VaultFetchChunksTool()

    async def _fake_chunks(*, file_id, query, tenant_id, k):
        return [{"chunk_id": "c1", "content": "firm policy line", "score": 0.9}]

    async def _fake_download(*args, **kwargs):
        return "https://example.com/download/test"

    with patch(
        "cyrenza.tools.vault.chunk_select.top_chunks_for_query", _fake_chunks,
    ), patch(
        "cyrenza.vault.storage.get_download_url", _fake_download,
    ):
        result = await tool.execute(
            {"file_id": "f-unscoped", "query": "policy"}, ctx,
        )

    assert not result.is_error, (
        f"Unscoped file blocked by wall enforcement: {result}"
    )
    assert result.data["file_id"] == "f-unscoped"
