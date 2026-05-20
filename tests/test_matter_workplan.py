"""Phase H Week 1 — workplan loader / writer tests.

Locks the contract for ``cyrenza.matters.workplan``:

  * load_workplan returns None for matters without a workplan row
  * load_or_create_workplan is idempotent and creates with empty defaults
  * update_workplan applies the WorkplanUpdate dataclass fields correctly
  * Optimistic locking raises WorkplanConflictError on stale revision
  * List merging by id field works (replace existing, append new, drop removed)
  * Caps on structured-list fields enforced (decisions=50, artifacts=20, etc.)
"""
from __future__ import annotations

import pytest

from cyrenza.matters import (
    WorkplanConflictError,
    WorkplanUpdate,
    load_or_create_workplan,
    load_workplan,
    resolve_matter,
    update_workplan,
)
from cyrenza.matters.workplan import (
    _MAX_ARTIFACTS_PRODUCED,
    _MAX_DECISIONS,
    _merge_list,
)


# =============================================================================
# load_workplan + load_or_create_workplan
# =============================================================================


@pytest.mark.asyncio
async def test_load_workplan_returns_none_when_missing(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    workplan = await load_workplan(matter.id, db=db_session)
    assert workplan is None


@pytest.mark.asyncio
async def test_load_or_create_creates_with_empty_defaults(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    workplan = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    assert workplan.matter_id == matter.id
    assert workplan.tenant_id == "t1"
    assert workplan.summary == ""
    assert workplan.next_planned_move == ""
    assert workplan.open_items == []
    assert workplan.blockers == []
    assert workplan.decisions == []
    assert workplan.upcoming_deadlines == []
    assert workplan.artifacts_produced == []
    assert workplan.delegated_work == []
    assert workplan.revision == 0


@pytest.mark.asyncio
async def test_load_or_create_is_idempotent(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    a = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    b = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    assert a.matter_id == b.matter_id


# =============================================================================
# update_workplan — basic shape
# =============================================================================


@pytest.mark.asyncio
async def test_update_writes_summary_and_next_move(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )

    new_rev = await update_workplan(
        matter_id=matter.id,
        expected_revision=0,
        update_payload=WorkplanUpdate(
            summary="Reserve adequacy review in progress.",
            next_planned_move="Pull the defense budget and re-run the bridge.",
        ),
        db=db_session,
    )
    assert new_rev == 1

    refreshed = await load_workplan(matter.id, db=db_session)
    assert refreshed.summary == "Reserve adequacy review in progress."
    assert refreshed.next_planned_move == (
        "Pull the defense budget and re-run the bridge."
    )
    assert refreshed.revision == 1


@pytest.mark.asyncio
async def test_update_skips_none_fields(db_session) -> None:
    """Fields set to None mean 'don't touch' — existing values survive."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )

    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(summary="initial state"),
        db=db_session,
    )
    # Second update touches only next_planned_move; summary must survive.
    await update_workplan(
        matter_id=matter.id, expected_revision=1,
        update_payload=WorkplanUpdate(next_planned_move="next step"),
        db=db_session,
    )
    refreshed = await load_workplan(matter.id, db=db_session)
    assert refreshed.summary == "initial state"
    assert refreshed.next_planned_move == "next step"


@pytest.mark.asyncio
async def test_update_raises_when_workplan_missing(db_session) -> None:
    """update_workplan refuses to silently create — caller must
    load_or_create first."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    with pytest.raises(ValueError, match="does not exist"):
        await update_workplan(
            matter_id=matter.id, expected_revision=0,
            update_payload=WorkplanUpdate(summary="x"),
            db=db_session,
        )


# =============================================================================
# Optimistic locking
# =============================================================================


@pytest.mark.asyncio
async def test_update_with_stale_revision_raises_conflict(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )

    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(summary="A"),
        db=db_session,
    )
    # Caller still thinks revision is 0 (didn't refresh) — must raise.
    with pytest.raises(WorkplanConflictError) as exc_info:
        await update_workplan(
            matter_id=matter.id, expected_revision=0,
            update_payload=WorkplanUpdate(summary="B"),
            db=db_session,
        )
    assert exc_info.value.matter_id == matter.id
    assert exc_info.value.expected_revision == 0


# =============================================================================
# List merging
# =============================================================================


def test_merge_list_appends_new_items_at_end() -> None:
    out = _merge_list(
        existing=[{"item_id": "a", "description": "first"}],
        incoming=[{"item_id": "b", "description": "second"}],
        remove_ids=[],
        id_field="item_id", cap=10,
    )
    assert len(out) == 2
    assert out[0]["item_id"] == "a"
    assert out[1]["item_id"] == "b"


def test_merge_list_replaces_matching_id_in_place() -> None:
    """When an incoming item has the same id as an existing one, it
    REPLACES the existing entry — so 'updating' an open item doesn't
    duplicate."""
    out = _merge_list(
        existing=[
            {"item_id": "a", "description": "old"},
            {"item_id": "b", "description": "untouched"},
        ],
        incoming=[{"item_id": "a", "description": "new"}],
        remove_ids=[],
        id_field="item_id", cap=10,
    )
    assert len(out) == 2
    # Replacement is in-place — order preserved.
    assert out[0] == {"item_id": "a", "description": "new"}
    assert out[1] == {"item_id": "b", "description": "untouched"}


def test_merge_list_drops_remove_ids() -> None:
    out = _merge_list(
        existing=[
            {"item_id": "a"},
            {"item_id": "b"},
            {"item_id": "c"},
        ],
        incoming=None,
        remove_ids=["b"],
        id_field="item_id", cap=10,
    )
    assert [i["item_id"] for i in out] == ["a", "c"]


def test_merge_list_caps_drops_oldest() -> None:
    """The cap on a list drops items from the FRONT (oldest) so the
    most recent N survive."""
    out = _merge_list(
        existing=[{"item_id": str(i)} for i in range(5)],
        incoming=[{"item_id": str(i)} for i in range(5, 12)],
        remove_ids=[],
        id_field="item_id", cap=5,
    )
    assert len(out) == 5
    # Newest 5 (7..11) survive
    assert [i["item_id"] for i in out] == ["7", "8", "9", "10", "11"]


def test_merge_list_passes_through_items_without_id_silently() -> None:
    out = _merge_list(
        existing=[{"item_id": "a"}],
        incoming=[{"description": "no id"}],
        remove_ids=[],
        id_field="item_id", cap=10,
    )
    # The id-less item is appended; not deduplicated against anything.
    assert len(out) == 2


# =============================================================================
# Per-field caps end-to-end
# =============================================================================


@pytest.mark.asyncio
async def test_decisions_capped_at_50(db_session) -> None:
    """Decisions list is capped at _MAX_DECISIONS (50). Older decisions
    drop out of the list as new ones land — by design they roll into
    the summary instead."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )

    decisions = [
        {"decision_id": f"d-{i}", "decision": f"choice {i}"}
        for i in range(_MAX_DECISIONS + 5)
    ]
    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(decisions=decisions),
        db=db_session,
    )
    refreshed = await load_workplan(matter.id, db=db_session)
    assert len(refreshed.decisions) == _MAX_DECISIONS
    # Newest decisions survive. Tier-1 fix — decision_id is now the
    # content-hashed derivation, not whatever the caller passed.
    from cyrenza.matters.workplan import derive_decision_id
    expected_last_id = derive_decision_id(f"choice {_MAX_DECISIONS + 4}")
    assert refreshed.decisions[-1]["decision_id"] == expected_last_id
    assert refreshed.decisions[-1]["decision"] == f"choice {_MAX_DECISIONS + 4}"


@pytest.mark.asyncio
async def test_artifacts_produced_capped_at_20(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )

    artifacts = [
        {"artifact_id": f"art-{i}", "title": f"Memo {i}"}
        for i in range(_MAX_ARTIFACTS_PRODUCED + 3)
    ]
    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(artifacts_produced=artifacts),
        db=db_session,
    )
    refreshed = await load_workplan(matter.id, db=db_session)
    assert len(refreshed.artifacts_produced) == _MAX_ARTIFACTS_PRODUCED


@pytest.mark.asyncio
async def test_remove_open_item_ids_drops_those_items(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )

    # Seed three open items.
    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(open_items=[
            {"item_id": "i1", "description": "first"},
            {"item_id": "i2", "description": "second"},
            {"item_id": "i3", "description": "third"},
        ]),
        db=db_session,
    )
    # Remove i2.
    await update_workplan(
        matter_id=matter.id, expected_revision=1,
        update_payload=WorkplanUpdate(remove_open_item_ids=["i2"]),
        db=db_session,
    )
    refreshed = await load_workplan(matter.id, db=db_session)
    assert [i["item_id"] for i in refreshed.open_items] == ["i1", "i3"]
