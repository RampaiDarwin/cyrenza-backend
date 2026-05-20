"""Phase H — workplan loader + writer with optimistic locking.

The workplan is the agent's view of a matter at any moment: open items,
blockers, decisions, deadlines, recent artifacts, delegated work in
flight. The pipeline reads it at the start of every turn and writes
back at the end. Async work cycles read + write the same row.

Concurrency model: optimistic locking via the ``revision`` integer
column. Every write reads ``revision``, computes the new state, then
writes back with ``WHERE revision = old_revision``. If a concurrent
turn beat us, :func:`update_workplan` raises
:class:`WorkplanConflictError` so the caller can decide whether to
merge-and-retry or accept the stale state.

The narrative fields (``summary``, ``next_planned_move``) are
**replaced** on every write — they reflect the latest state of the
matter. The structured lists (``open_items``, ``blockers``, etc.) are
**merged** by item_id / blocker_id / decision_id with caps documented
in :class:`MatterWorkplanRow`.

Decision ID derivation (Tier-1 fix) — every decision gets a
deterministic content-hash id via :func:`derive_decision_id`. The agent
tool path AND the memory→workplan promoter both run incoming decisions
through this derivation before merge, so the same decision text
collapses to one row regardless of which write path produced it.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import MatterWorkplanRow

logger = structlog.get_logger(__name__)


_WHITESPACE_RE = re.compile(r"\s+")


def derive_decision_id(decision_text: str) -> str:
    """Compute a deterministic, content-derived id for a decision row
    in :class:`MatterWorkplanRow.decisions`.

    Both the agent tool (``update_matter_workplan``) and the memory→
    workplan promoter (``decision_promotion.promote_decisions_for_matter``)
    run their incoming decisions through this helper, so the same
    decision text always lands at the same ``decision_id``. The merge
    layer dedups on id, which makes "same decision recorded twice from
    two write paths" structurally impossible.

    The hash is computed over the lowercased + whitespace-normalised
    decision text. Different phrasings of the same idea won't collide
    (intentional — that's a semantic-equivalence problem outside the
    write layer's scope), but trivially-different writes (trailing
    space, capitalisation drift) will.

    Returns a stable 16-character hex prefix. The ``dec:`` prefix on
    the returned value is a marker for FE / audit so a content-derived
    id can be told apart from any legacy id.
    """
    normalised = _WHITESPACE_RE.sub(" ", (decision_text or "").strip().lower())
    digest = hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:16]
    return f"dec:{digest}"


# Caps on the structured-list fields. Mirror the column docstrings in
# models.py — drift here is a contract violation.
_MAX_DECISIONS = 50
_MAX_ARTIFACTS_PRODUCED = 20
_MAX_OPEN_ITEMS = 100  # generous; matters with > 100 open items signal a workplan-management bug
_MAX_BLOCKERS = 50
_MAX_DEADLINES = 100
_MAX_DELEGATED_WORK = 50


class WorkplanConflictError(Exception):
    """Raised when an optimistic-locked write loses to a concurrent writer.

    The caller has three options:
      1. Re-read the workplan, merge their changes, retry the write.
      2. Accept the conflict and ship the user turn with the older state
         (the workplan re-syncs naturally on the next turn).
      3. Surface as an audit-grade error if the caller is the async
         work loop and the conflict is unexpected.

    The ``current_revision`` attribute is the revision the conflict
    occurred AT (i.e. what the writer expected). The new revision after
    the conflicting write is unknown without a fresh read.
    """

    def __init__(self, matter_id: str, expected_revision: int) -> None:
        super().__init__(
            f"Workplan write for matter {matter_id!r} lost to a "
            f"concurrent writer (expected revision {expected_revision})"
        )
        self.matter_id = matter_id
        self.expected_revision = expected_revision


@dataclass
class WorkplanUpdate:
    """The shape callers pass to :func:`update_workplan`.

    Fields that are ``None`` mean "don't touch that part of the
    workplan." Fields that are a list mean "merge these entries by
    their stable id, replacing duplicates and capping at the documented
    maximum."

    Narrative fields:
      ``summary`` and ``next_planned_move`` REPLACE the existing values
      when set. Pass an empty string to clear, or ``None`` to leave alone.

    Structured fields:
      Each list MERGES into the existing list:
        * Items with a matching id field replace the existing entry
        * Items without a match are appended
        * The merged list is capped at the documented maximum (oldest dropped)

    The id fields used for matching:
      open_items:         ``item_id``
      blockers:           ``blocker_id``
      decisions:          ``decision_id``
      upcoming_deadlines: ``deadline_id``
      artifacts_produced: ``artifact_id``
      delegated_work:     ``delegation_id``
    """

    summary: str | None = None
    next_planned_move: str | None = None

    open_items: list[dict[str, Any]] | None = None
    blockers: list[dict[str, Any]] | None = None
    decisions: list[dict[str, Any]] | None = None
    upcoming_deadlines: list[dict[str, Any]] | None = None
    artifacts_produced: list[dict[str, Any]] | None = None
    delegated_work: list[dict[str, Any]] | None = None

    # Items to REMOVE by id. Useful for closing items or resolving blockers.
    remove_open_item_ids: list[str] = field(default_factory=list)
    remove_blocker_ids: list[str] = field(default_factory=list)
    remove_deadline_ids: list[str] = field(default_factory=list)
    remove_delegation_ids: list[str] = field(default_factory=list)


async def load_workplan(
    matter_id: str, *, db: AsyncSession,
) -> MatterWorkplanRow | None:
    """Return the workplan for ``matter_id`` or ``None`` if not yet created."""
    stmt = (
        select(MatterWorkplanRow)
        .where(MatterWorkplanRow.matter_id == matter_id)
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def load_or_create_workplan(
    *, matter_id: str, tenant_id: str, db: AsyncSession,
) -> MatterWorkplanRow:
    """Return the workplan for ``matter_id``, creating an empty row if needed.

    Idempotent. Safe to call from any path — the created row has empty
    narrative fields and empty lists for all structured state."""
    existing = await load_workplan(matter_id, db=db)
    if existing is not None:
        return existing

    row = MatterWorkplanRow(
        matter_id=matter_id,
        tenant_id=tenant_id,
        summary="",
        next_planned_move="",
        open_items=[],
        blockers=[],
        decisions=[],
        upcoming_deadlines=[],
        artifacts_produced=[],
        delegated_work=[],
        revision=0,
    )
    db.add(row)
    await db.flush()
    logger.info(
        "matter_workplan_created",
        matter_id=matter_id, tenant_id=tenant_id,
    )
    return row


async def update_workplan(
    *,
    matter_id: str,
    expected_revision: int,
    update_payload: WorkplanUpdate,
    db: AsyncSession,
) -> int:
    """Apply ``update_payload`` to the workplan with optimistic locking.

    Args:
      matter_id:          The matter to update.
      expected_revision:  The revision the caller read. Must match the
                          row's current revision in the database.
      update_payload:     The :class:`WorkplanUpdate` describing what to
                          change. ``None`` fields are left alone; list
                          fields merge; ``remove_*_ids`` lists drop entries.
      db:                 AsyncSession scoped to the caller.

    Returns:
      The new revision number after this write.

    Raises:
      WorkplanConflictError: if a concurrent writer beat us — the
                              workplan's current revision is no longer
                              ``expected_revision``.
      ValueError:            if the workplan doesn't exist (call
                              :func:`load_or_create_workplan` first).
    """
    # Read current state — we need to merge the lists.
    current = await load_workplan(matter_id, db=db)
    if current is None:
        raise ValueError(
            f"Workplan for matter {matter_id!r} does not exist; "
            "call load_or_create_workplan first"
        )

    if current.revision != expected_revision:
        raise WorkplanConflictError(matter_id, expected_revision)

    # Compute the new column values.
    new_values: dict[str, Any] = {}

    if update_payload.summary is not None:
        new_values["summary"] = update_payload.summary
    if update_payload.next_planned_move is not None:
        new_values["next_planned_move"] = update_payload.next_planned_move

    new_values["open_items"] = _merge_list(
        current.open_items or [],
        update_payload.open_items,
        update_payload.remove_open_item_ids,
        id_field="item_id",
        cap=_MAX_OPEN_ITEMS,
    )
    new_values["blockers"] = _merge_list(
        current.blockers or [],
        update_payload.blockers,
        update_payload.remove_blocker_ids,
        id_field="blocker_id",
        cap=_MAX_BLOCKERS,
    )
    new_values["decisions"] = _merge_list(
        _normalise_decision_ids(current.decisions or []),
        _normalise_decision_ids(update_payload.decisions),
        [],  # decisions are append-only; never removed
        id_field="decision_id",
        cap=_MAX_DECISIONS,
    )
    new_values["upcoming_deadlines"] = _merge_list(
        current.upcoming_deadlines or [],
        update_payload.upcoming_deadlines,
        update_payload.remove_deadline_ids,
        id_field="deadline_id",
        cap=_MAX_DEADLINES,
    )
    new_values["artifacts_produced"] = _merge_list(
        current.artifacts_produced or [],
        update_payload.artifacts_produced,
        [],  # artifacts are append-only
        id_field="artifact_id",
        cap=_MAX_ARTIFACTS_PRODUCED,
    )
    new_values["delegated_work"] = _merge_list(
        current.delegated_work or [],
        update_payload.delegated_work,
        update_payload.remove_delegation_ids,
        id_field="delegation_id",
        cap=_MAX_DELEGATED_WORK,
    )

    new_revision = expected_revision + 1
    new_values["revision"] = new_revision

    # Optimistic-locked UPDATE — guard on revision in WHERE clause.
    stmt = (
        update(MatterWorkplanRow)
        .where(MatterWorkplanRow.matter_id == matter_id)
        .where(MatterWorkplanRow.revision == expected_revision)
        .values(**new_values)
    )
    result = await db.execute(stmt)
    if result.rowcount == 0:
        # Lost the race between our read and the write.
        raise WorkplanConflictError(matter_id, expected_revision)

    return new_revision


def _normalise_decision_ids(
    decisions: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Tier-1 fix — apply :func:`derive_decision_id` to every decision
    entry's ``decision_id`` so writes from different paths collapse to
    one row when their decision text matches.

    Idempotent: an entry that already has a content-derived id (`dec:`
    prefix) gets re-derived (no-op when text unchanged). Entries
    without a ``decision`` text field are passed through with whatever
    id they had — caller bug, surfaced rather than masked.
    """
    if not decisions:
        return []
    out: list[dict[str, Any]] = []
    for d in decisions:
        if not isinstance(d, dict):
            continue
        text = (d.get("decision") or "").strip()
        if text:
            d = dict(d)  # copy — never mutate caller's dict
            d["decision_id"] = derive_decision_id(text)
        out.append(d)
    return out


def _merge_list(
    existing: list[dict[str, Any]],
    incoming: list[dict[str, Any]] | None,
    remove_ids: list[str],
    *,
    id_field: str,
    cap: int,
) -> list[dict[str, Any]]:
    """Merge ``incoming`` into ``existing`` by ``id_field``.

    Rules:
      * Items in ``existing`` whose id is in ``remove_ids`` are dropped.
      * Items in ``incoming`` whose id matches an existing item REPLACE
        the existing entry (in-place by index — order preserved).
      * Items in ``incoming`` with a new id are appended to the end.
      * When ``incoming`` is ``None``, just apply ``remove_ids`` and cap.
      * The merged list is capped at ``cap`` entries (oldest at the
        front are dropped).
      * Items without an id field are passed through silently — the
        caller is responsible for shaping their entries correctly.
    """
    remove_set = set(remove_ids or [])
    out = [
        item for item in existing
        if not (isinstance(item, dict) and item.get(id_field) in remove_set)
    ]

    if incoming:
        existing_index: dict[str, int] = {}
        for idx, item in enumerate(out):
            if isinstance(item, dict):
                key = item.get(id_field)
                if key:
                    existing_index[key] = idx

        for new_item in incoming:
            if not isinstance(new_item, dict):
                continue
            key = new_item.get(id_field)
            if key and key in existing_index:
                out[existing_index[key]] = new_item
            else:
                out.append(new_item)

    # Apply the cap — drop oldest from the front.
    if cap > 0 and len(out) > cap:
        out = out[-cap:]
    return out


__all__ = [
    "WorkplanConflictError",
    "WorkplanUpdate",
    "load_workplan",
    "load_or_create_workplan",
    "update_workplan",
]
