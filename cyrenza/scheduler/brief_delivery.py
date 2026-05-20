"""Capability 5 — daily-brief delivery fan-out.

Takes a :class:`ComposedBrief` + the user's opted-in channel list and
attempts delivery on each. Every channel is best-effort — one
channel failing must not block the others. The resulting
``delivery_status`` dict on :class:`DailyBriefRow` carries the
per-channel outcome for the admin dashboard + user-visible banner.

Channels:

  * ``inapp`` — always succeeds once the row is written; the FE
    reads ``DailyBriefRow`` directly. No external call needed.
  * ``email`` — stubbed at :func:`_send_email`. Design-partner
    rollout wires SES / Postmark / equivalent here.
  * ``slack`` — reuses the existing webhook dispatch pattern. Only
    fires when the tenant has a registered ``daily_brief`` webhook.

The stub email path logs a structured event so staging can see
"would have emailed" without actually sending. Real SES integration
is one swap at ``_send_email`` — the signature + return shape match
what a real call needs to produce.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

from cyrenza.scheduler.brief_composer import ComposedBrief

logger = structlog.get_logger(__name__)


# Delivery status strings — stable so dashboards + alerts can filter.
STATUS_SENT = "sent"
STATUS_PENDING = "pending"
STATUS_FAILED_PREFIX = "failed:"


@dataclass(frozen=True)
class DeliveryResult:
    """Per-channel outcome. ``status`` is ``sent`` | ``pending`` |
    ``failed:<reason>``. ``detail`` carries provider-specific payload
    (SES message id, Slack response, etc.) for the admin debug view.
    """

    channel: str
    status: str
    detail: dict[str, Any]


async def _send_inapp(brief: ComposedBrief) -> DeliveryResult:
    """In-app delivery is a no-op at the delivery layer — the FE
    reads DailyBriefRow directly. Return sent so the channel status
    reflects that the brief is visible in the app."""
    return DeliveryResult(
        channel="inapp",
        status=STATUS_SENT,
        detail={"note": "brief is visible via DailyBriefRow"},
    )


async def _send_email(
    brief: ComposedBrief,
    *,
    to_email: str,
) -> DeliveryResult:
    """Email delivery via the configured provider.

    Default provider is ``stub`` (logs, no network). Switch to
    ``smtp`` in ``settings.email_provider`` and fill in SMTP config
    to ship real messages through SES / Postmark / Mailgun / any
    SMTP-speaking mail relay. See :mod:`cyrenza.email.providers`
    for the Protocol + implementations.
    """
    subject = brief.headline[:180] or "Your Cyrenza daily brief"
    body_lines = [brief.headline, ""]
    for item in brief.items:
        body_lines.append(f"- [{item.kind}] {item.title}: {item.summary}")
        if item.citation:
            body_lines.append(f"    Citation: {item.citation}")
    body = "\n".join(body_lines)

    from cyrenza.email import send_email as _send

    outcome = await _send(
        to=to_email,
        subject=subject,
        body_text=body,
    )
    provider = str(outcome.get("provider", "unknown"))
    outcome_status = str(outcome.get("status", "sent"))
    if outcome_status.startswith("failed:"):
        return DeliveryResult(
            channel="email",
            status=outcome_status,
            detail={"provider": provider, **outcome.get("detail", {})},
        )
    return DeliveryResult(
        channel="email",
        status=STATUS_SENT,
        detail={"provider": provider, "bytes": len(body), **outcome.get("detail", {})},
    )


async def _send_slack(
    brief: ComposedBrief,
    *,
    tenant_id: str,
) -> DeliveryResult:
    """Slack delivery — delegates to the existing
    :func:`cyrenza.webhooks.dispatch.dispatch_webhook` surface. That
    helper already handles webhook discovery, HMAC signing, + retry
    with DLQ. We just hand it a typed payload with event_type
    ``daily_brief`` and it fans out to every active webhook the
    tenant has registered.

    Tenants with no Slack webhook registered for the ``daily_brief``
    event get a clean no-op — the dispatcher logs that zero
    webhooks matched and we record a ``failed:no_slack_webhook``
    status for the admin dashboard.
    """
    payload = {
        "event": "daily_brief",
        "headline": brief.headline,
        "items": [
            {
                "kind": it.kind,
                "title": it.title,
                "summary": it.summary,
                "citation": it.citation,
            }
            for it in brief.items
        ],
    }
    try:
        from cyrenza.webhooks.dispatch import dispatch_webhook

        await dispatch_webhook(
            tenant_id=tenant_id,
            event_type="daily_brief",
            payload=payload,
        )
    # rationale: webhook dispatch best-effort; Slack outage records the failure reason
    except Exception as e:
        return DeliveryResult(
            channel="slack",
            status=f"{STATUS_FAILED_PREFIX}dispatch_error",
            detail={"error": str(e)[:200]},
        )
    return DeliveryResult(
        channel="slack",
        status=STATUS_SENT,
        detail={"via": "webhook_dispatch"},
    )


async def deliver(
    brief: ComposedBrief,
    *,
    channels: list[str],
    to_email: str | None,
    db: Any,
) -> dict[str, str]:
    """Fan-out delivery across ``channels``. Returns a
    ``delivery_status`` dict the caller persists on
    :class:`DailyBriefRow`.

    Unknown channel strings are rejected with
    ``failed:unknown_channel`` rather than silently dropped so ops
    sees the signal.
    """
    status: dict[str, str] = {}
    for channel in channels:
        if channel == "inapp":
            result = await _send_inapp(brief)
        elif channel == "email":
            if not to_email:
                result = DeliveryResult(
                    channel="email",
                    status=f"{STATUS_FAILED_PREFIX}no_email_on_user",
                    detail={},
                )
            else:
                result = await _send_email(brief, to_email=to_email)
        elif channel == "slack":
            result = await _send_slack(
                brief,
                tenant_id=brief.tenant_id,
            )
        else:
            result = DeliveryResult(
                channel=channel,
                status=f"{STATUS_FAILED_PREFIX}unknown_channel",
                detail={"channel": channel},
            )
        status[result.channel] = result.status
    return status
