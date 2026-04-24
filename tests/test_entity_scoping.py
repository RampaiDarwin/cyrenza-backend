"""Vertical-specific entity scoping tests (T-AE Phase 1 P1.1).

Covers:

  * ``ENTITY_TYPES_BY_INDUSTRY`` mapping — every production industry
    has a canonical entity-type tuple; engineering is prepped for v9.
  * ``validate_entity_pair`` — both-or-neither rule; incomplete
    pairs cleared; unknown types logged but not rejected.
  * ``store_memory`` persists entity_type + entity_id on MemoryRow.
  * ``recall_memories`` (keyword path) filters correctly:
      - matching entity → returned
      - different entity_id same type → filtered out
      - different entity_type → filtered out
      - unscoped (entity_type IS NULL) → always returned
      - no entity filter passed → all rows returned (legacy)
  * ``apply_vault_acl`` entity filter respects the same rules
    against ``VaultFileRow``.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from cyrenza.memory.entities import (
    ALL_ENTITY_TYPES,
    ENTITY_TYPES_BY_INDUSTRY,
    is_valid_entity_type,
    valid_entity_types_for_industry,
    validate_entity_pair,
)
from cyrenza.memory.recall import recall_memories
from cyrenza.memory.store import store_memory
from cyrenza.models import MemoryRow, TenantRow, UserRow, VaultFileRow
from cyrenza.vault.acl import apply_vault_acl


TENANT = "t-entity-scoping"
USER = "u-entity-scoping"
WORKSPACE = "ws-entity-scoping"


# ---------------------------------------------------------------------------
# Entity-type vocabulary.
# ---------------------------------------------------------------------------


class TestEntityTypeMapping:

    def test_every_production_industry_has_at_least_one_entity_type(self):
        for industry in (
            "legal", "finance", "insurance", "commercial_real_estate",
            "residential_real_estate", "consulting", "business", "marketing",
        ):
            assert valid_entity_types_for_industry(industry), (
                f"Industry {industry!r} has no entity types defined"
            )

    def test_legal_uses_matter(self):
        assert valid_entity_types_for_industry("legal") == ("matter",)

    def test_finance_uses_deal(self):
        assert valid_entity_types_for_industry("finance") == ("deal",)

    def test_insurance_uses_three_entity_types(self):
        got = set(valid_entity_types_for_industry("insurance"))
        assert got == {"policy", "claim", "treaty"}

    def test_residential_uses_listing_and_transaction(self):
        got = set(valid_entity_types_for_industry("residential_real_estate"))
        assert got == {"listing", "transaction"}

    def test_engineering_scaffolded_for_vertical_9(self):
        """Vertical 9 (AEC) ships Q2 2027 per the 7-at-10x plan; the
        entity vocabulary should be primed so the validator accepts
        project scoping on day one."""
        assert valid_entity_types_for_industry("engineering") == ("project",)

    def test_unknown_industry_returns_empty(self):
        assert valid_entity_types_for_industry("no-such-vertical") == ()

    def test_none_industry_returns_empty(self):
        assert valid_entity_types_for_industry(None) == ()

    def test_all_entity_types_flattens_correctly(self):
        assert "matter" in ALL_ENTITY_TYPES
        assert "deal" in ALL_ENTITY_TYPES
        assert "campaign" in ALL_ENTITY_TYPES


class TestIsValidEntityType:

    def test_none_is_valid(self):
        assert is_valid_entity_type(None) is True

    def test_known_type_is_valid(self):
        assert is_valid_entity_type("matter") is True

    def test_unknown_type_is_invalid(self):
        assert is_valid_entity_type("widget") is False


class TestValidateEntityPair:

    def test_both_none_passes_through(self):
        assert validate_entity_pair(None, None) == (None, None)

    def test_both_given_passes_through(self):
        assert validate_entity_pair("matter", "proj-x") == ("matter", "proj-x")

    def test_type_without_id_cleared(self):
        assert validate_entity_pair("matter", None) == (None, None)

    def test_id_without_type_cleared(self):
        assert validate_entity_pair(None, "proj-x") == (None, None)

    def test_unknown_type_with_id_passes_but_logs(self):
        """Vocabulary is permissive — callers can evolve it."""
        assert validate_entity_pair("new-concept", "x-123") == (
            "new-concept", "x-123"
        )


# ---------------------------------------------------------------------------
# Store + recall end-to-end (in-memory SQLite via conftest).
# ---------------------------------------------------------------------------


async def _seed_tenant_user(db_session):
    t = TenantRow(id=TENANT, name="T", slug="t-entity")
    u = UserRow(
        id=USER, tenant_id=TENANT, email="u@test",
        username="u", role="user", status="active",
    )
    db_session.add(t)
    db_session.add(u)
    await db_session.flush()


@pytest.mark.asyncio
async def test_store_memory_persists_entity_pair(db_session):
    await _seed_tenant_user(db_session)

    memory_id = await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Matter X has a change-of-control trigger on section 4.2",
        memory_type="fact",
        entity_type="matter",
        entity_id="matter-x",
        db=db_session,
    )
    await db_session.flush()

    row = (await db_session.execute(
        select(MemoryRow).where(MemoryRow.id == memory_id)
    )).scalar_one()
    assert row.entity_type == "matter"
    assert row.entity_id == "matter-x"


@pytest.mark.asyncio
async def test_store_memory_clears_incomplete_pair(db_session):
    """Incomplete pair (type without id) is cleared before persistence."""
    await _seed_tenant_user(db_session)

    memory_id = await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Unscoped observation",
        entity_type="matter",
        entity_id=None,
        db=db_session,
    )
    await db_session.flush()

    row = (await db_session.execute(
        select(MemoryRow).where(MemoryRow.id == memory_id)
    )).scalar_one()
    assert row.entity_type is None
    assert row.entity_id is None


@pytest.mark.asyncio
async def test_store_memory_unscoped_persists_null(db_session):
    await _seed_tenant_user(db_session)

    memory_id = await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Tenant-wide observation",
        db=db_session,
    )
    await db_session.flush()

    row = (await db_session.execute(
        select(MemoryRow).where(MemoryRow.id == memory_id)
    )).scalar_one()
    assert row.entity_type is None
    assert row.entity_id is None


@pytest.mark.asyncio
async def test_recall_with_entity_filter_returns_matching_and_unscoped(
    db_session,
):
    await _seed_tenant_user(db_session)

    # Matter A memory
    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Acme matter has change-of-control trigger",
        entity_type="matter", entity_id="matter-acme",
        db=db_session,
    )
    # Matter B memory — DIFFERENT entity_id, same type
    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Beta matter has termination rights change-of-control",
        entity_type="matter", entity_id="matter-beta",
        db=db_session,
    )
    # Unscoped memory — always visible
    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Firm-wide policy on change-of-control review cadence",
        db=db_session,
    )
    # Different-type memory (deal) — must not match a matter recall
    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Project Falcon deal change-of-control provision",
        entity_type="deal", entity_id="deal-falcon",
        db=db_session,
    )
    await db_session.flush()

    results = await recall_memories(
        tenant_id=TENANT, user_id=USER,
        query="change of control",
        db=db_session,
        entity_type="matter", entity_id="matter-acme",
    )

    contents = sorted(r.content for r in results)
    # Acme (matter-acme scope) + firm-wide (unscoped) ARE returned
    assert any("Acme matter" in c for c in contents)
    assert any("Firm-wide policy" in c for c in contents)
    # Beta (different matter) and Falcon (different type) are NOT
    assert not any("Beta matter" in c for c in contents), (
        "Matter-B leaked into Matter-A recall — ethical-wall violation"
    )
    assert not any("Project Falcon" in c for c in contents), (
        "Deal leaked into Matter recall — cross-entity violation"
    )


@pytest.mark.asyncio
async def test_recall_without_entity_filter_returns_everything(db_session):
    """Legacy behaviour preserved — no filter returns all memories."""
    await _seed_tenant_user(db_session)

    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Matter A content on policy",
        entity_type="matter", entity_id="matter-a",
        db=db_session,
    )
    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Matter B content on policy",
        entity_type="matter", entity_id="matter-b",
        db=db_session,
    )
    await db_session.flush()

    results = await recall_memories(
        tenant_id=TENANT, user_id=USER,
        query="policy",
        db=db_session,
        # No entity filter
    )
    contents = sorted(r.content for r in results)
    assert any("Matter A content" in c for c in contents)
    assert any("Matter B content" in c for c in contents)


# ---------------------------------------------------------------------------
# Vault ACL entity filter.
# ---------------------------------------------------------------------------


class _FakeAuth:
    def __init__(
        self, user_id: str, tenant_id: str,
        workspace_id: str | None = None, role: str = "member",
    ):
        self.user_id = user_id
        self.tenant_id = tenant_id
        self.workspace_id = workspace_id
        self.role = role


async def _seed_vault_file(
    db_session, *, file_id: str,
    entity_type: str | None, entity_id: str | None,
    workspace_id: str = WORKSPACE, owner_id: str = USER,
) -> VaultFileRow:
    f = VaultFileRow(
        id=file_id,
        tenant_id=TENANT,
        workspace_id=workspace_id,
        filename=f"{file_id}.pdf",
        document_type="pdf",
        size_bytes=1000,
        storage_path=f"artifacts/test/{file_id}.pdf",
        owner_id=owner_id,
        access_level="workspace",
        status="ready",
        entity_type=entity_type,
        entity_id=entity_id,
    )
    db_session.add(f)
    await db_session.flush()
    return f


@pytest.mark.asyncio
async def test_vault_acl_entity_filter_includes_matching_and_unscoped(
    db_session,
):
    await _seed_tenant_user(db_session)
    # Also need the workspace row for the vault FK — the test
    # conftest usually stubs this; we skip it here because the test
    # only checks the generated WHERE clause via SQL results.
    from cyrenza.models import WorkspaceRow
    db_session.add(WorkspaceRow(
        id=WORKSPACE, tenant_id=TENANT, name="ws", slug=WORKSPACE,
        description="", owner_id=USER,
    ))
    await db_session.flush()

    await _seed_vault_file(
        db_session, file_id="f-matter-a",
        entity_type="matter", entity_id="matter-a",
    )
    await _seed_vault_file(
        db_session, file_id="f-matter-b",
        entity_type="matter", entity_id="matter-b",
    )
    await _seed_vault_file(
        db_session, file_id="f-unscoped",
        entity_type=None, entity_id=None,
    )
    await _seed_vault_file(
        db_session, file_id="f-deal",
        entity_type="deal", entity_id="deal-falcon",
    )
    await db_session.flush()

    auth = _FakeAuth(user_id=USER, tenant_id=TENANT, workspace_id=WORKSPACE)
    stmt = select(VaultFileRow)
    stmt, py_filter = apply_vault_acl(
        stmt, auth,
        entity_type="matter", entity_id="matter-a",
    )
    rows = [
        r for r in (await db_session.execute(stmt)).scalars().all()
        if py_filter(r)
    ]
    ids = sorted(r.id for r in rows)
    assert "f-matter-a" in ids
    assert "f-unscoped" in ids
    assert "f-matter-b" not in ids, (
        "Matter-B file leaked into Matter-A query — ACL violation"
    )
    assert "f-deal" not in ids, (
        "Deal file leaked into Matter query — cross-entity ACL violation"
    )


@pytest.mark.asyncio
async def test_vault_acl_no_entity_filter_returns_everything(db_session):
    """Legacy behaviour — no entity filter returns every workspace row."""
    await _seed_tenant_user(db_session)
    from cyrenza.models import WorkspaceRow
    db_session.add(WorkspaceRow(
        id=WORKSPACE, tenant_id=TENANT, name="ws", slug=WORKSPACE,
        description="", owner_id=USER,
    ))
    await db_session.flush()

    await _seed_vault_file(
        db_session, file_id="f-1", entity_type="matter", entity_id="m-1",
    )
    await _seed_vault_file(
        db_session, file_id="f-2", entity_type="matter", entity_id="m-2",
    )
    await db_session.flush()

    auth = _FakeAuth(user_id=USER, tenant_id=TENANT, workspace_id=WORKSPACE)
    stmt = select(VaultFileRow)
    stmt, py_filter = apply_vault_acl(stmt, auth)  # no entity filter
    rows = [
        r for r in (await db_session.execute(stmt)).scalars().all()
        if py_filter(r)
    ]
    ids = sorted(r.id for r in rows)
    assert ids == ["f-1", "f-2"]
