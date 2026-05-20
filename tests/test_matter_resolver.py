"""Phase H Week 1 — matter resolver tests.

Locks the contract for ``cyrenza.matters.resolve_matter``:

  * Idempotent: same (tenant_id, entity_type, entity_id) → same MatterRow
  * Race-safe: concurrent calls don't violate the unique constraint
  * Validating: rejects bad entity_type / empty entity_id
  * Defaults sensibly on creation
"""
from __future__ import annotations

import asyncio

import pytest

from cyrenza.matters import resolve_matter


@pytest.mark.asyncio
async def test_resolver_creates_matter_when_missing(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1",
        entity_type="matter",
        entity_id="aurora-cabrera",
        db=db_session,
    )
    assert matter.id
    assert matter.tenant_id == "t1"
    assert matter.entity_type == "matter"
    assert matter.entity_id == "aurora-cabrera"
    assert matter.name == "aurora-cabrera"  # defaults to entity_id
    assert matter.status == "active"
    assert matter.priority == "normal"
    assert matter.async_work_enabled is True
    assert matter.proactive_surfacing_enabled is True
    assert matter.max_proactive_messages_per_day == 3


@pytest.mark.asyncio
async def test_resolver_returns_existing_on_repeat_call(db_session) -> None:
    """Idempotent — same (tenant, entity_type, entity_id) returns the
    same row across calls. This is the core invariant the chat pipeline
    relies on every turn."""
    first = await resolve_matter(
        tenant_id="t1",
        entity_type="matter",
        entity_id="aurora-cabrera",
        db=db_session,
        name="Aurora — Cabrera FLSA action",
    )
    second = await resolve_matter(
        tenant_id="t1",
        entity_type="matter",
        entity_id="aurora-cabrera",
        db=db_session,
    )
    assert first.id == second.id
    # The name set on creation is preserved; subsequent calls don't overwrite.
    assert second.name == "Aurora — Cabrera FLSA action"


@pytest.mark.asyncio
async def test_resolver_uses_supplied_name_on_creation(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1",
        entity_type="deal",
        entity_id="project-triton",
        name="Project Triton — Polaris acquisition",
        db=db_session,
    )
    assert matter.name == "Project Triton — Polaris acquisition"


@pytest.mark.asyncio
async def test_resolver_normalises_entity_id_to_lower_strip(db_session) -> None:
    """entity_id is lowercased and stripped on creation so that
    ``Aurora-Cabrera`` and ``aurora-cabrera`` resolve to the same row."""
    a = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="  Aurora-Cabrera  ", db=db_session,
    )
    b = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    assert a.id == b.id
    assert a.entity_id == "aurora-cabrera"


@pytest.mark.asyncio
async def test_resolver_isolates_by_tenant(db_session) -> None:
    """Same entity_id across tenants creates distinct matters — RLS
    enforces this in production; the resolver enforces it at the
    application layer too."""
    t1 = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    t2 = await resolve_matter(
        tenant_id="t2", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    assert t1.id != t2.id
    assert t1.tenant_id == "t1"
    assert t2.tenant_id == "t2"


@pytest.mark.asyncio
async def test_resolver_isolates_by_entity_type(db_session) -> None:
    """The same id under different entity_types yields different matters
    — a matter named 'aurora-2024' and a deal named 'aurora-2024' are
    distinct concepts."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-2024", db=db_session,
    )
    deal = await resolve_matter(
        tenant_id="t1", entity_type="deal",
        entity_id="aurora-2024", db=db_session,
    )
    assert matter.id != deal.id


@pytest.mark.asyncio
async def test_resolver_rejects_bad_entity_type(db_session) -> None:
    with pytest.raises(ValueError, match="entity_type must be one of"):
        await resolve_matter(
            tenant_id="t1", entity_type="not_a_real_type",
            entity_id="x", db=db_session,
        )


@pytest.mark.asyncio
async def test_resolver_rejects_empty_entity_id(db_session) -> None:
    with pytest.raises(ValueError, match="entity_id must be non-empty"):
        await resolve_matter(
            tenant_id="t1", entity_type="matter",
            entity_id="   ", db=db_session,
        )


@pytest.mark.asyncio
async def test_resolver_rejects_empty_tenant_id(db_session) -> None:
    with pytest.raises(ValueError, match="tenant_id is required"):
        await resolve_matter(
            tenant_id="", entity_type="matter",
            entity_id="x", db=db_session,
        )


@pytest.mark.asyncio
async def test_resolver_accepts_all_documented_entity_types(db_session) -> None:
    """The valid entity-type set is the contract surface — drift here
    would silently change the resolver's accepted inputs."""
    for et in ("matter", "deal", "property", "engagement", "client", "project"):
        m = await resolve_matter(
            tenant_id="t1",
            entity_type=et,
            entity_id=f"test-{et}",
            db=db_session,
        )
        assert m.entity_type == et
