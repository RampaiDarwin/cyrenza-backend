"""Phase H.5 — cross-archetype delegation drift signal.

A matter has one primary owning agent (``assigned_agent_id``). When the
owner consistently delegates to the same secondary specialist, that's a
signal the matter's center of gravity has shifted — a litigation matter
that's now mostly settlement work belongs with corporate; a CRE deal
that's now mostly debt sizing belongs with finance-credit.

This module computes that signal cheaply: walk recent
``AgentConsultationRow`` rows for the matter (joined via
``MatterConversationLinkRow``) and flag when one ``to_agent`` is the
target of a dominant share of consultations over a window.

Soft signal only. The function returns a suggestion; nothing reassigns
automatically. Admins / users review the suggestion via the matter
detail endpoint and confirm via ``PATCH /v1/matters/{id}``.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    AgentConsultationRow,
    MatterConversationLinkRow,
    MatterRow,
)


@dataclass
class ReassignmentSuggestion:
    """One drift-suggested reassignment for a matter.

    The shape the matter detail endpoint serializes when the signal
    fires. ``ratio`` lets the FE show "78% of consultations on this
    matter went to legal_corporate" so the user can see the basis.
    """

    matter_id: str
    current_agent_id: str | None
    suggested_agent_id: str
    consultations_to_suggested: int
    consultations_total: int
    window_days: int
    reason: str

    @property
    def ratio(self) -> float:
        if self.consultations_total == 0:
            return 0.0
        return round(
            self.consultations_to_suggested / self.consultations_total, 4,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "matter_id": self.matter_id,
            "current_agent_id": self.current_agent_id,
            "suggested_agent_id": self.suggested_agent_id,
            "consultations_to_suggested": self.consultations_to_suggested,
            "consultations_total": self.consultations_total,
            "ratio": self.ratio,
            "window_days": self.window_days,
            "reason": self.reason,
        }


async def suggest_matter_reassignment(
    *,
    matter: MatterRow,
    db: AsyncSession,
    window_days: int = 7,
    min_consultations: int = 5,
    dominance_threshold: float = 0.60,
    now: datetime | None = None,
) -> ReassignmentSuggestion | None:
    """Compute a reassignment suggestion for ``matter``, or return None
    when no clean signal applies.

    Algorithm:
      1. Find every conversation linked to this matter.
      2. Sum consultations made FROM the matter's currently-assigned
         agent over the last ``window_days``, grouped by ``to_agent``.
      3. If total < ``min_consultations``, return None — too little data
         for a confident signal (avoid noise on quiet matters).
      4. If the top ``to_agent`` ≥ ``dominance_threshold`` of that total,
         return a suggestion to reassign to that ``to_agent``. Otherwise
         return None — work is genuinely cross-domain, no single
         specialist dominates, and the matter belongs where it is.

    The function is read-only — no writes, no side effects. The matter
    detail endpoint calls it; the admin / user makes the final call via
    ``PATCH /v1/matters/{id}``.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=window_days)

    # No assignment yet — nothing to drift away from.
    if not matter.assigned_agent_id:
        return None

    # Conversations linked to this matter.
    conv_stmt = (
        select(MatterConversationLinkRow.conversation_id)
        .where(MatterConversationLinkRow.matter_id == matter.id)
        .where(MatterConversationLinkRow.tenant_id == matter.tenant_id)
    )
    conv_ids = [
        c[0] for c in (await db.execute(conv_stmt)).all() if c[0]
    ]
    if not conv_ids:
        return None

    # Consultations FROM the assigned agent on those conversations,
    # grouped by to_agent.
    by_target_stmt = (
        select(
            AgentConsultationRow.to_agent,
            func.count().label("n"),
        )
        .where(AgentConsultationRow.tenant_id == matter.tenant_id)
        .where(AgentConsultationRow.from_agent == matter.assigned_agent_id)
        .where(AgentConsultationRow.conversation_id.in_(conv_ids))
        .where(AgentConsultationRow.created_at >= cutoff)
        .group_by(AgentConsultationRow.to_agent)
    )
    rows = (await db.execute(by_target_stmt)).all()
    if not rows:
        return None

    total = sum(int(n) for _t, n in rows)
    if total < min_consultations:
        return None

    rows_sorted = sorted(rows, key=lambda r: int(r[1]), reverse=True)
    top_target, top_n = rows_sorted[0]
    top_n = int(top_n)
    if top_target == matter.assigned_agent_id:
        # Self-consultations don't suggest a reassignment.
        return None
    if top_n / total < dominance_threshold:
        return None

    return ReassignmentSuggestion(
        matter_id=matter.id,
        current_agent_id=matter.assigned_agent_id,
        suggested_agent_id=top_target,
        consultations_to_suggested=top_n,
        consultations_total=total,
        window_days=window_days,
        reason=(
            f"{top_n} of {total} consultations from "
            f"{matter.assigned_agent_id} on this matter in the last "
            f"{window_days} days routed to {top_target} "
            f"(>= {int(dominance_threshold * 100)}% threshold). The "
            f"matter's center of gravity has shifted; consider "
            f"reassigning ownership to {top_target}."
        ),
    )


__all__ = ["ReassignmentSuggestion", "suggest_matter_reassignment"]
