"""Phase H/I follow-on — matter-preferential retrieval.

Closes the gap between matter-aware chat / async / memory and the
tenant-wide RAG, vault-search, and firm-knowledge surfaces.

Locks:
  * ``resolve_matter_source_ids`` returns the matter's vault file IDs.
  * ``matter_preferential_retrieve`` does two-pass retrieval: matter-
    scoped first, then tenant-wide to fill, with dedup against pass 1.
  * Falls through to tenant-wide-only when no matter context exists.
  * Pass-stats are reported so callers can audit which path produced
    each hit.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from cyrenza.matters import resolve_matter
from cyrenza.matters.retrieval_scoping import (
    matter_context_from_tool_context,
    matter_preferential_retrieve,
    resolve_matter_source_ids,
)
from cyrenza.models import (
    TenantRow,
    UserRow,
    VaultFileRow,
    WorkspaceRow,
)
from datetime import UTC


async def _seed(db_session) -> None:
    db_session.add(TenantRow(
        id="t1", name="t", slug="t1",
        plan="enterprise",
        enabled_industries=["legal"],
    ))
    db_session.add(UserRow(
        id="u1", tenant_id="t1",
        email="u@cyrenza.com", username="u",
        password_hash="x", role="admin", status="active",
        email_verified=True,
    ))
    db_session.add(WorkspaceRow(
        id="ws-1", tenant_id="t1", name="ws", slug="ws",
        owner_id="u1", is_personal=True,
    ))


# =============================================================================
# resolve_matter_source_ids
# =============================================================================


@pytest.mark.asyncio
async def test_resolve_matter_source_ids_returns_matter_files(
    db_session,
) -> None:
    """Vault files tagged with a matter's entity scope come back from
    the resolver."""
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    # Three files on this matter; two on another; one unscoped.
    db_session.add(VaultFileRow(
        id="vf-1", tenant_id="t1", workspace_id="ws-1",
        filename="aurora-deposition.pdf", document_type="pdf",
        size_bytes=1000, storage_path="/x/1",
        entity_type="matter", entity_id="aurora",
        status="ready", owner_id="u1",
    ))
    db_session.add(VaultFileRow(
        id="vf-2", tenant_id="t1", workspace_id="ws-1",
        filename="aurora-exhibit-list.docx", document_type="docx",
        size_bytes=1000, storage_path="/x/2",
        entity_type="matter", entity_id="aurora",
        status="ready", owner_id="u1",
    ))
    db_session.add(VaultFileRow(
        id="vf-3", tenant_id="t1", workspace_id="ws-1",
        filename="aurora-motion.docx", document_type="docx",
        size_bytes=1000, storage_path="/x/3",
        entity_type="matter", entity_id="aurora",
        status="ready", owner_id="u1",
    ))
    db_session.add(VaultFileRow(
        id="vf-other", tenant_id="t1", workspace_id="ws-1",
        filename="polaris-deal.pdf", document_type="pdf",
        size_bytes=1000, storage_path="/x/4",
        entity_type="matter", entity_id="polaris",
        status="ready", owner_id="u1",
    ))
    db_session.add(VaultFileRow(
        id="vf-unscoped", tenant_id="t1", workspace_id="ws-1",
        filename="firm-policy.docx", document_type="docx",
        size_bytes=1000, storage_path="/x/5",
        # No entity scope — firm-wide research.
        status="ready", owner_id="u1",
    ))
    await db_session.commit()

    ids = await resolve_matter_source_ids(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    assert set(ids) == {"vf-1", "vf-2", "vf-3"}


@pytest.mark.asyncio
async def test_resolve_matter_source_ids_skips_deleted_and_unready(
    db_session,
) -> None:
    """Soft-deleted + non-ready files are excluded — same as production
    vault ACL."""
    from datetime import datetime, timezone

    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    # ready + on matter — should appear.
    db_session.add(VaultFileRow(
        id="vf-ok", tenant_id="t1", workspace_id="ws-1",
        filename="ok.pdf", document_type="pdf",
        size_bytes=1, storage_path="/x/ok",
        entity_type="matter", entity_id="aurora",
        status="ready", owner_id="u1",
    ))
    # soft-deleted — must not appear.
    db_session.add(VaultFileRow(
        id="vf-deleted", tenant_id="t1", workspace_id="ws-1",
        filename="deleted.pdf", document_type="pdf",
        size_bytes=1, storage_path="/x/d",
        entity_type="matter", entity_id="aurora",
        status="ready", owner_id="u1",
        deleted_at=datetime.now(UTC),
    ))
    # pending status — must not appear.
    db_session.add(VaultFileRow(
        id="vf-pending", tenant_id="t1", workspace_id="ws-1",
        filename="pending.pdf", document_type="pdf",
        size_bytes=1, storage_path="/x/p",
        entity_type="matter", entity_id="aurora",
        status="pending", owner_id="u1",
    ))
    await db_session.commit()

    ids = await resolve_matter_source_ids(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    assert ids == ["vf-ok"]


@pytest.mark.asyncio
async def test_resolve_returns_empty_when_no_matter_files(
    db_session,
) -> None:
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    await db_session.commit()
    ids = await resolve_matter_source_ids(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    assert ids == []


@pytest.mark.asyncio
async def test_resolve_returns_empty_for_invalid_args() -> None:
    # Empty entity_id, missing tenant — return empty cleanly.
    ids = await resolve_matter_source_ids(
        tenant_id="", entity_type="matter",
        entity_id="aurora", db=None,
    )
    assert ids == []


# =============================================================================
# matter_preferential_retrieve
# =============================================================================


@pytest.mark.asyncio
async def test_preferential_returns_only_matter_when_enough() -> None:
    """When matter-scoped retrieval already meets top_k, no
    tenant-wide fetch happens."""
    matter_calls = 0
    tenant_calls = 0

    async def matter_fetch(file_ids, k):
        nonlocal matter_calls
        matter_calls += 1
        return [{"id": f"m-{i}"} for i in range(k)]

    async def tenant_fetch(k):
        nonlocal tenant_calls
        tenant_calls += 1
        return [{"id": f"t-{i}"} for i in range(k)]

    results, stats = await matter_preferential_retrieve(
        matter_source_ids=["vf-1", "vf-2"],
        top_k=5,
        matter_scoped_fetch=matter_fetch,
        tenant_wide_fetch=tenant_fetch,
        dedup_key=lambda r: r["id"],
    )
    assert len(results) == 5
    assert all(r["id"].startswith("m-") for r in results)
    assert stats["matter_scoped_count"] == 5
    assert stats["tenant_wide_count"] == 0
    assert tenant_calls == 0


@pytest.mark.asyncio
async def test_preferential_fills_with_tenant_wide_when_short() -> None:
    """When matter-scoped only returns 2 of 5 requested, the helper
    fills with tenant-wide hits (deduped against matter results)."""
    async def matter_fetch(file_ids, k):
        return [{"id": "m-1"}, {"id": "m-2"}]

    async def tenant_fetch(k):
        # Includes one duplicate of m-1.
        return [
            {"id": "t-1"}, {"id": "m-1"}, {"id": "t-2"},
            {"id": "t-3"}, {"id": "t-4"}, {"id": "t-5"},
        ]

    results, stats = await matter_preferential_retrieve(
        matter_source_ids=["vf-1"],
        top_k=5,
        matter_scoped_fetch=matter_fetch,
        tenant_wide_fetch=tenant_fetch,
        dedup_key=lambda r: r["id"],
    )
    # Matter results lead; tenant fills the rest; dedup drops m-1.
    assert results[0]["id"] == "m-1"
    assert results[1]["id"] == "m-2"
    assert stats["matter_scoped_count"] == 2
    assert stats["tenant_wide_count"] == 3
    assert stats["deduped_count"] == 1
    # Total = 5; first two from matter, last three from tenant.
    assert len(results) == 5


@pytest.mark.asyncio
async def test_preferential_skips_matter_pass_when_no_source_ids() -> None:
    """No matter context (empty source_ids) → pass 1 is a no-op,
    everything comes from tenant-wide."""
    matter_calls = 0
    tenant_calls = 0

    async def matter_fetch(file_ids, k):
        nonlocal matter_calls
        matter_calls += 1
        return []

    async def tenant_fetch(k):
        nonlocal tenant_calls
        tenant_calls += 1
        return [{"id": f"t-{i}"} for i in range(k)]

    results, stats = await matter_preferential_retrieve(
        matter_source_ids=[],
        top_k=3,
        matter_scoped_fetch=matter_fetch,
        tenant_wide_fetch=tenant_fetch,
        dedup_key=lambda r: r["id"],
    )
    assert len(results) == 3
    assert all(r["id"].startswith("t-") for r in results)
    assert matter_calls == 0
    assert tenant_calls == 1
    assert stats["matter_scoped_count"] == 0
    assert stats["tenant_wide_count"] == 3


# =============================================================================
# matter_context_from_tool_context
# =============================================================================


def test_context_helper_reads_phase_h_attrs() -> None:
    """Helper reads (entity_type, entity_id) off the ToolContext
    when both are set; returns (None, None) otherwise."""
    from types import SimpleNamespace

    # Both set → returns the pair (lowercased entity_type).
    ctx = SimpleNamespace(
        _phase_h_entity_type="MATTER",
        _phase_h_entity_id="aurora",
    )
    assert matter_context_from_tool_context(ctx) == ("matter", "aurora")

    # Missing one → returns (None, None) — the caller must skip the
    # matter-scoped path entirely rather than silently scope on a half.
    ctx2 = SimpleNamespace(_phase_h_entity_type="matter", _phase_h_entity_id="")
    assert matter_context_from_tool_context(ctx2) == (None, None)

    # Both unset → (None, None).
    ctx3 = SimpleNamespace()
    assert matter_context_from_tool_context(ctx3) == (None, None)
