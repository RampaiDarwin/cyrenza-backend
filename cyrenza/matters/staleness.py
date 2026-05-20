"""Phase H.6 — stale-check for prior assistant messages.

Each assistant message anchored to a matter carries
``MessageRow.matter_revision_at_write`` (the workplan revision at write
time). When the matter has since moved past that revision in
material ways, the message may be giving outdated guidance.

This module produces a structured *stale check* for one or more
messages — pure reads, no LLM call. The FE renders the result as a
"may be stale" badge with the structured reasons; the user can hit
the re-evaluate endpoint to ask the agent to reassess.

Default rules:

  * ``deadline_moved_into_48h`` — any active deadline crossed into the
    48-hour window AFTER the message was written.
  * ``new_blocker_added``       — a blocker was added after the message
    that wasn't on the workplan when the message was written.
  * ``open_item_closed``        — an item that was open at write time
    has since been closed (the message may have been advising work
    that's no longer needed).
  * ``new_decision_recorded``   — a decision was added to the workplan
    after the message; the recommendation may now contradict the
    record.
  * ``revision_delta``          — the workplan revision has moved by
    at least ``revision_delta_threshold`` (default 3) since the
    message's stamp; some change happened, even if no specific rule
    fired.

The first four are *content-aware*; the fifth is a fallback that fires
when generic activity has been heavy. The output is the union — a
message can be stale for multiple reasons.

Memory tie-in: the staleness module also reads the
``MemoryRow(memory_type='correction')`` rows scoped to the message's
matter that were created after the message. A new correction implies
the agent's prior output may have violated the corrected pattern.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    ConversationRow,
    MatterConversationLinkRow,
    MatterRow,
    MatterWorkplanRow,
    MemoryRow,
    MessageRow,
)


@dataclass
class StalenessReason:
    """One specific reason the message is flagged as may-be-stale."""

    code: str  # one of the rule codes documented above
    description: str

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "description": self.description}


@dataclass
class StalenessReport:
    """Output of :func:`check_message_staleness`.

    ``is_stale`` is True iff at least one rule fired. ``reasons`` is the
    list of structured rule hits. ``revision_delta`` shows how far the
    matter has moved since the message's stamp (None when no stamp
    exists, e.g. pre-H.6 messages or non-matter chats).
    """

    message_id: str
    is_stale: bool
    reasons: list[StalenessReason] = field(default_factory=list)
    revision_at_write: int | None = None
    current_revision: int | None = None

    @property
    def revision_delta(self) -> int | None:
        if self.revision_at_write is None or self.current_revision is None:
            return None
        return self.current_revision - self.revision_at_write

    def to_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "is_stale": self.is_stale,
            "reasons": [r.to_dict() for r in self.reasons],
            "revision_at_write": self.revision_at_write,
            "current_revision": self.current_revision,
            "revision_delta": self.revision_delta,
        }


async def check_message_staleness(
    *,
    message: MessageRow,
    db: AsyncSession,
    revision_delta_threshold: int = 3,
) -> StalenessReport:
    """Compute the stale-check for one assistant message.

    Returns a :class:`StalenessReport` whose ``is_stale=False`` when:
      * the message isn't anchored to a matter (no stamp), OR
      * the matter has no workplan (the stamp existed but the workplan
        was deleted; no signal to evaluate against), OR
      * no rule fired against the current state.

    The function is **pure read** — never writes, never calls an LLM,
    never modifies state. Cheap to run on every conversation render.
    """
    report = StalenessReport(
        message_id=message.id,
        is_stale=False,
        revision_at_write=message.matter_revision_at_write,
    )
    if message.matter_revision_at_write is None:
        return report

    # Find the matter linked to this message's conversation.
    link_stmt = (
        select(MatterConversationLinkRow.matter_id)
        .where(
            MatterConversationLinkRow.conversation_id
            == message.conversation_id
        )
        .where(MatterConversationLinkRow.tenant_id == message.tenant_id)
        .limit(1)
    )
    matter_id = (await db.execute(link_stmt)).scalar_one_or_none()
    if matter_id is None:
        return report

    # Load the workplan.
    wp_stmt = select(MatterWorkplanRow).where(
        MatterWorkplanRow.matter_id == matter_id,
    )
    workplan = (await db.execute(wp_stmt)).scalar_one_or_none()
    if workplan is None:
        return report

    report.current_revision = int(workplan.revision)
    delta = report.current_revision - report.revision_at_write
    if delta <= 0:
        return report

    # Each helper produces zero or more StalenessReason entries.
    reasons: list[StalenessReason] = []
    reasons.extend(_check_deadline_moved_into_48h(workplan, message))
    reasons.extend(
        _check_new_blockers_or_decisions(
            workplan, message, list_field="blockers",
            code="new_blocker_added",
            label_template="A new blocker was added after this response: {desc}",
            id_field="blocker_id",
            desc_field="description",
        )
    )
    reasons.extend(
        _check_new_blockers_or_decisions(
            workplan, message, list_field="decisions",
            code="new_decision_recorded",
            label_template="A new decision was recorded after this response: {desc}",
            id_field="decision_id",
            desc_field="decision",
        )
    )
    # Open-item-closed needs the message metadata to know what was open
    # at write time; if not stored, fall back to: any item closed since
    # the stamp counts as a soft signal.
    reasons.extend(_check_open_item_closed(workplan, message))
    # Memory-driven: corrections after the message, scoped to this matter.
    reasons.extend(
        await _check_memory_corrections(
            message=message, matter_id=matter_id, db=db,
        )
    )

    # Generic revision-delta fallback — only fires if no content-aware
    # rule did. Avoids "stale + revision_delta" double-flagging.
    if not reasons and delta >= revision_delta_threshold:
        reasons.append(StalenessReason(
            code="revision_delta",
            description=(
                f"The matter has moved {delta} revisions since this "
                f"response was written; specific changes weren't detected "
                f"but enough activity has occurred to warrant a re-check."
            ),
        ))

    report.reasons = reasons
    report.is_stale = len(reasons) > 0
    return report


# =============================================================================
# Rule helpers — pure functions over a workplan + a message's stamp
# =============================================================================


def _check_deadline_moved_into_48h(
    workplan: MatterWorkplanRow, message: MessageRow,
) -> list[StalenessReason]:
    """Any deadline whose ``when_utc`` is now within 48h of ``now``
    AND was not within 48h at write-time. Approximation — we don't store
    the historical state of the deadline list per message; we infer:
    if a deadline is currently within 48h AND the message was written
    > 48h ago, the deadline crossed into the window.
    """
    out: list[StalenessReason] = []
    deadlines = workplan.upcoming_deadlines or []
    if not deadlines:
        return out
    now = datetime.now(timezone.utc)
    msg_age_seconds = (
        now - message.created_at.replace(tzinfo=timezone.utc)
        if message.created_at and message.created_at.tzinfo is None
        else now - (message.created_at or now)
    ).total_seconds()
    for d in deadlines:
        if not isinstance(d, dict):
            continue
        when_raw = d.get("when_utc")
        if not when_raw:
            continue
        try:
            when = datetime.fromisoformat(when_raw.replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
        except (ValueError, AttributeError):
            continue
        seconds_until = (when - now).total_seconds()
        if 0 < seconds_until <= 48 * 3600 and msg_age_seconds > 48 * 3600:
            out.append(StalenessReason(
                code="deadline_moved_into_48h",
                description=(
                    f"Deadline now within 48 hours: "
                    f"{d.get('what', '(unspecified)')} on "
                    f"{d.get('when_utc')}"
                ),
            ))
    return out


def _check_new_blockers_or_decisions(
    workplan: MatterWorkplanRow,
    message: MessageRow,
    *,
    list_field: str,
    code: str,
    label_template: str,
    id_field: str,
    desc_field: str,
) -> list[StalenessReason]:
    """Generic helper for ``blockers`` and ``decisions`` arrays.
    Items with a recorded ``created_at`` (or ``since`` for blockers,
    ``made_at`` for decisions) AFTER the message's ``created_at`` count
    as new-since-the-message.
    """
    out: list[StalenessReason] = []
    items = getattr(workplan, list_field, None) or []
    if not items:
        return out
    msg_at = message.created_at
    if msg_at is None:
        return out
    if msg_at.tzinfo is None:
        msg_at = msg_at.replace(tzinfo=timezone.utc)

    # Field name for the "when added" timestamp varies by list.
    timestamp_keys = {
        "blockers": ("since", "created_at"),
        "decisions": ("made_at", "created_at"),
    }
    keys = timestamp_keys.get(list_field, ("created_at",))

    for item in items:
        if not isinstance(item, dict):
            continue
        ts_raw = None
        for k in keys:
            if item.get(k):
                ts_raw = item.get(k)
                break
        if not ts_raw:
            continue
        try:
            ts = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except (ValueError, AttributeError):
            continue
        if ts > msg_at:
            out.append(StalenessReason(
                code=code,
                description=label_template.format(
                    desc=str(item.get(desc_field) or "(unspecified)")[:140],
                ),
            ))
    return out


def _check_open_item_closed(
    workplan: MatterWorkplanRow, message: MessageRow,
) -> list[StalenessReason]:
    """Soft signal — if the workplan currently has any item with
    ``status='done'`` whose ``closed_at`` is after the message, flag.
    The message may have been advising work that's now redundant."""
    out: list[StalenessReason] = []
    items = workplan.open_items or []
    if not items or message.created_at is None:
        return out
    msg_at = message.created_at
    if msg_at.tzinfo is None:
        msg_at = msg_at.replace(tzinfo=timezone.utc)
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("status") != "done":
            continue
        closed_raw = item.get("closed_at") or item.get("updated_at")
        if not closed_raw:
            continue
        try:
            closed = datetime.fromisoformat(
                str(closed_raw).replace("Z", "+00:00")
            )
            if closed.tzinfo is None:
                closed = closed.replace(tzinfo=timezone.utc)
        except (ValueError, AttributeError):
            continue
        if closed > msg_at:
            out.append(StalenessReason(
                code="open_item_closed",
                description=(
                    f"An item that was open at the time of this response "
                    f"has since been closed: "
                    f"{str(item.get('description') or '')[:140]}"
                ),
            ))
    return out


async def _check_memory_corrections(
    *,
    message: MessageRow,
    matter_id: str,
    db: AsyncSession,
) -> list[StalenessReason]:
    """Memory tie-in. Any ``MemoryRow(memory_type='correction')`` for
    this matter created AFTER the message implies the prior output may
    have violated the corrected pattern. Returns one reason per recent
    correction (capped at 3 to keep the badge readable)."""
    out: list[StalenessReason] = []
    if message.created_at is None:
        return out
    msg_at = message.created_at
    if msg_at.tzinfo is None:
        msg_at = msg_at.replace(tzinfo=timezone.utc)

    matter_stmt = select(MatterRow).where(MatterRow.id == matter_id)
    matter = (await db.execute(matter_stmt)).scalar_one_or_none()
    if matter is None:
        return out

    stmt = (
        select(MemoryRow)
        .where(MemoryRow.tenant_id == matter.tenant_id)
        .where(MemoryRow.entity_type == matter.entity_type)
        .where(MemoryRow.entity_id == matter.entity_id)
        .where(MemoryRow.memory_type == "user_correction")
        .where(MemoryRow.created_at > msg_at)
        .order_by(MemoryRow.created_at.desc())
        .limit(3)
    )
    rows = (await db.execute(stmt)).scalars().all()
    for r in rows:
        out.append(StalenessReason(
            code="memory_correction_after_write",
            description=(
                f"You corrected the agent on this matter after this "
                f"response: {(r.content or '')[:140]}"
            ),
        ))
    return out


__all__ = [
    "StalenessReason",
    "StalenessReport",
    "check_message_staleness",
]
