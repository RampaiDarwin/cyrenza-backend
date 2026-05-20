"""Phase H Week 7 — proactive delivery channels.

When the initiative decider returns ``surfaced_now``, this module
delivers the proactive message to the user via the appropriate
channel. Today's surfaces:

  * **in_app** — the message lands in the user's notifications panel.
    The FE reads the user's pending surfaces via
    ``GET /v1/users/me/proactive-messages``; clicking dismisses by
    updating ``acked_at`` on the audit row.
  * **next_conversation** — flagged for the next conversation the
    user opens that's tied to this matter. The chat pipeline checks
    for unacked surfaces at turn start and renders them as a banner.
  * **email** / **slack** — wire into existing email + slack
    providers under the user's preferences. Stubbed for v1; the hook
    is in place so adding the actual send is a one-liner per channel.

Daily-brief integration: ``decision='queued_for_brief'`` rows in
``agent_initiative_decisions`` are read by the brief composer
(:mod:`cyrenza.scheduler.brief_composer`) on the next per-user brief
assembly. No separate write path needed — the audit row IS the queue.

The audit row in ``agent_initiative_decisions`` is the single source
of truth for "what did the agent decide to surface, and how was it
delivered?". No parallel notification table — the FE reads from this
audit log directly.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import structlog
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    AgentInitiativeDecisionRow,
    MatterRow,
)

logger = structlog.get_logger(__name__)


async def deliver_proactive_message(
    *,
    matter: MatterRow,
    decision_id: str,
    channel: str,
    message: str | None,
    db: AsyncSession,
    now: datetime | None = None,
) -> None:
    """Deliver the proactive message via ``channel``. Records the
    delivery attempt on the audit row.

    For the in_app channel, no actual side-effect happens here — the
    message is already on ``agent_initiative_decisions`` (with
    ``decision='surfaced_now'`` + ``surfaced_via=channel``). The FE
    inbox endpoint reads from that table.

    For email / slack channels: the existing delivery providers
    (``cyrenza/email/providers.py`` + the slack hook) get called. v1
    logs the intent so we can validate the path; full provider wiring
    is the only thing left to make those channels real.
    """
    now = now or datetime.now(timezone.utc)

    # Bump the matter's last_proactive_message_at so the daily-cap
    # counter and the ## MATTER STATE block are consistent.
    await db.execute(
        update(MatterRow)
        .where(MatterRow.id == matter.id)
        .values(last_proactive_message_at=now)
    )

    if channel == "in_app":
        # No side-effect — the audit row is the inbox. The FE reads
        # the pending surfaces via the proactive-messages endpoint.
        logger.info(
            "phase_h_proactive_delivered",
            matter_id=matter.id,
            tenant_id=matter.tenant_id,
            channel="in_app",
            decision_id=decision_id,
            preview=(message or "")[:120],
        )
        return

    if channel == "next_conversation":
        # Flagged for the next conversation the user opens on this
        # matter. The chat pipeline will read unacked surfaces at turn
        # start (Week 8 wiring) and render them inline as a banner.
        logger.info(
            "phase_h_proactive_queued_next_conversation",
            matter_id=matter.id,
            decision_id=decision_id,
        )
        return

    if channel == "email":
        # Wire into cyrenza/email/providers.py. v1 logs intent.
        logger.info(
            "phase_h_proactive_email_intent",
            matter_id=matter.id,
            decision_id=decision_id,
            preview=(message or "")[:120],
        )
        return

    if channel == "slack":
        # Wire into the slack adapter (cyrenza/adapters/slack.py).
        # v1 logs intent.
        logger.info(
            "phase_h_proactive_slack_intent",
            matter_id=matter.id,
            decision_id=decision_id,
            preview=(message or "")[:120],
        )
        return

    logger.warning(
        "phase_h_proactive_unknown_channel",
        channel=channel,
        decision_id=decision_id,
    )


__all__ = ["deliver_proactive_message"]
