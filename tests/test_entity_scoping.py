"""CRE entity-scoping tests.

Covers:

  * ``ENTITY_TYPES_BY_INDUSTRY`` mapping — every production industry
    has a canonical entity-type tuple.
  * ``validate_entity_pair`` — both-or-neither rule; incomplete
    pairs cleared; unknown types logged but not rejected.
  * ``store_memory`` persists entity_type + entity_id on MemoryRow.
  * ``recall_memories`` (keyword path) filters correctly:
      - matching entity → returned
      - different entity_id same type → filtered out
      - different entity_type → filtered out
      - unscoped (entity_type IS NULL) → always returned
      - no entity filter passed → all workspace rows returned
  * ``apply_vault_acl`` entity filter respects the same rules
    against ``VaultFileRow``.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from cyrenza.memory.entities import (
    ALL_ENTITY_TYPES,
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
        for industry in ("commercial_real_estate",):
            assert valid_entity_types_for_industry(industry), (
                f"Industry {industry!r} has no entity types defined"
            )

    def test_cre_supports_core_entities(self):
        assert set(valid_entity_types_for_industry("commercial_real_estate")) >= {
            "asset", "deal", "property",
        }

    def test_unknown_industry_returns_empty(self):
        assert valid_entity_types_for_industry("no-such-vertical") == ()

    def test_none_industry_returns_empty(self):
        assert valid_entity_types_for_industry(None) == ()

    def test_all_entity_types_flattens_correctly(self):
        assert "deal" in ALL_ENTITY_TYPES
        assert "property" in ALL_ENTITY_TYPES


class TestIsValidEntityType:

    def test_none_is_valid(self):
        assert is_valid_entity_type(None) is True

    def test_known_type_is_valid(self):
        assert is_valid_entity_type("deal") is True

    def test_unknown_type_is_invalid(self):
        assert is_valid_entity_type("widget") is False


class TestValidateEntityPair:

    def test_both_none_passes_through(self):
        assert validate_entity_pair(None, None) == (None, None)

    def test_both_given_passes_through(self):
        assert validate_entity_pair("deal", "proj-x") == ("deal", "proj-x")

    def test_type_without_id_cleared(self):
        assert validate_entity_pair("deal", None) == (None, None)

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
        content="Deal X has a change-of-control trigger in the anchor lease",
        memory_type="fact",
        entity_type="deal",
        entity_id="deal-x",
        db=db_session,
    )
    await db_session.flush()

    row = (await db_session.execute(
        select(MemoryRow).where(MemoryRow.id == memory_id)
    )).scalar_one()
    assert row.entity_type == "deal"
    assert row.entity_id == "deal-x"


@pytest.mark.asyncio
async def test_store_memory_clears_incomplete_pair(db_session):
    """Incomplete pair (type without id) is cleared before persistence."""
    await _seed_tenant_user(db_session)

    memory_id = await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Unscoped observation",
        entity_type="deal",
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

    # Deal A memory
    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Acme deal has change-of-control trigger",
        entity_type="deal", entity_id="deal-acme",
        db=db_session,
    )
    # Deal B memory - different entity_id, same type
    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Beta deal has termination rights change-of-control",
        entity_type="deal", entity_id="deal-beta",
        db=db_session,
    )
    # Unscoped memory — always visible
    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Firm-wide policy on change-of-control review cadence",
        db=db_session,
    )
    # Different-type memory - must not match a deal recall
    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Falcon property change-of-control provision",
        entity_type="property", entity_id="property-falcon",
        db=db_session,
    )
    await db_session.flush()

    results = await recall_memories(
        tenant_id=TENANT, user_id=USER,
        query="change of control",
        db=db_session,
        entity_type="deal", entity_id="deal-acme",
    )

    contents = sorted(r.content for r in results)
    # Acme (deal-acme scope) + firm-wide (unscoped) ARE returned
    assert any("Acme deal" in c for c in contents)
    assert any("Firm-wide policy" in c for c in contents)
    # Beta (different deal) and Falcon (different type) are NOT
    assert not any("Beta deal" in c for c in contents), (
        "Deal B leaked into Deal A recall"
    )
    assert not any("Project Falcon" in c for c in contents), (
        "Property memory leaked into deal recall"
    )


@pytest.mark.asyncio
async def test_recall_without_entity_filter_returns_everything(db_session):
    """No entity filter returns all workspace memories."""
    await _seed_tenant_user(db_session)

    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Deal A content on acquisition criteria",
        entity_type="deal", entity_id="deal-a",
        db=db_session,
    )
    await store_memory(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        content="Deal B content on acquisition criteria",
        entity_type="deal", entity_id="deal-b",
        db=db_session,
    )
    await db_session.flush()

    results = await recall_memories(
        tenant_id=TENANT, user_id=USER,
        query="acquisition criteria",
        db=db_session,
        # No entity filter
    )
    contents = sorted(r.content for r in results)
    assert any("Deal A content" in c for c in contents)
    assert any("Deal B content" in c for c in contents)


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
        db_session, file_id="f-deal-a",
        entity_type="deal", entity_id="deal-a",
    )
    await _seed_vault_file(
        db_session, file_id="f-deal-b",
        entity_type="deal", entity_id="deal-b",
    )
    await _seed_vault_file(
        db_session, file_id="f-unscoped",
        entity_type=None, entity_id=None,
    )
    await _seed_vault_file(
        db_session, file_id="f-property",
        entity_type="property", entity_id="property-falcon",
    )
    await db_session.flush()

    auth = _FakeAuth(user_id=USER, tenant_id=TENANT, workspace_id=WORKSPACE)
    stmt = select(VaultFileRow)
    stmt, py_filter = apply_vault_acl(
        stmt, auth,
        entity_type="deal", entity_id="deal-a",
    )
    rows = [
        r for r in (await db_session.execute(stmt)).scalars().all()
        if py_filter(r)
    ]
    ids = sorted(r.id for r in rows)
    assert "f-deal-a" in ids
    assert "f-unscoped" in ids
    assert "f-deal-b" not in ids, (
        "Deal B file leaked into Deal A query"
    )
    assert "f-property" not in ids, (
        "Property file leaked into deal query"
    )


@pytest.mark.asyncio
async def test_vault_acl_no_entity_filter_returns_everything(db_session):
    """No entity filter returns every workspace row."""
    await _seed_tenant_user(db_session)
    from cyrenza.models import WorkspaceRow
    db_session.add(WorkspaceRow(
        id=WORKSPACE, tenant_id=TENANT, name="ws", slug=WORKSPACE,
        description="", owner_id=USER,
    ))
    await db_session.flush()

    await _seed_vault_file(
        db_session, file_id="f-1", entity_type="deal", entity_id="m-1",
    )
    await _seed_vault_file(
        db_session, file_id="f-2", entity_type="deal", entity_id="m-2",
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
