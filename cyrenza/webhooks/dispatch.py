"""
Webhook dispatch — deliver events to registered webhook URLs.
HMAC-signed payloads, retry with exponential backoff.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime

import structlog

logger = structlog.get_logger(__name__)

MAX_RETRIES = 3
RETRY_DELAYS = [1, 5, 25]  # Exponential backoff in seconds
DELIVERY_TIMEOUT = 10  # Seconds per attempt
AUTO_DISABLE_THRESHOLD = 10  # Disable webhook after N consecutive failures

# Receivers must reject signatures whose ``X-Webhook-Timestamp`` falls
# outside this window (in seconds). Bounds replay attacks where an
# attacker who captured a signed request later re-sends it.
SIGNATURE_MAX_AGE_SECONDS = 300


def _compute_signature(secret: str, timestamp: str, body: str) -> str:
    """HMAC-SHA256 over ``f"{timestamp}.{body}"``.

    The timestamp prefix means a captured signature only authenticates
    that exact ``(timestamp, body)`` pair — a replay against a different
    window or a body tweak both invalidate it.
    """
    msg = f"{timestamp}.{body}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def verify_webhook_signature(
    body: str,
    timestamp: str,
    signature: str,
    secret: str,
    *,
    max_age_seconds: int = SIGNATURE_MAX_AGE_SECONDS,
    now: float | None = None,
) -> bool:
    """Constant-time signature verification for webhook receivers.

    Returns False if:
      * timestamp is non-numeric / not parseable as int seconds since
        the unix epoch
      * timestamp is outside ``±max_age_seconds`` of the current time
      * the recomputed signature does not match (compared with
        :func:`hmac.compare_digest`, never ``==``)
    """
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    current = now if now is not None else time.time()
    if abs(current - ts) > max_age_seconds:
        return False
    expected = _compute_signature(secret, timestamp, body)
    return hmac.compare_digest(expected, signature)


async def dispatch_webhook(
    tenant_id: str,
    event_type: str,
    payload: dict,
) -> None:
    """
    Fire-and-forget webhook delivery. Finds all active webhooks for the
    tenant + event type and delivers asynchronously.
    """
    try:
        from sqlalchemy import select

        from cyrenza.db import _session_factory
        from cyrenza.models import WebhookRow

        if not _session_factory:
            return

        async with _session_factory() as session:
            stmt = select(WebhookRow).where(
                WebhookRow.tenant_id == tenant_id,
                WebhookRow.is_active == True,
            )
            result = await session.execute(stmt)
            webhooks = result.scalars().all()

            from cyrenza.observability.task_manager import spawn as _spawn_task

            for webhook in webhooks:
                # Check if this webhook subscribes to this event type
                if event_type not in (webhook.events or []):
                    continue

                # Deliver asynchronously under supervision so a crashed
                # delivery ticks cyrenza_background_task_failed_total
                # instead of disappearing silently.
                _spawn_task(
                    f"webhook_deliver:{webhook.id}",
                    _deliver_webhook(
                        webhook.id, webhook.url, webhook.secret,
                        event_type, payload,
                    ),
                )

    # rationale: webhook delivery is fire-and-forget; all errors recorded + swallowed
    except Exception as e:
        logger.warning("webhook_dispatch_failed", tenant_id=tenant_id, event_type=event_type, error=str(e))


async def _deliver_webhook(
    webhook_id: str,
    url: str,
    secret: str,
    event_type: str,
    payload: dict,
) -> None:
    """Deliver a single webhook with retry, HMAC signing, and delivery logging."""
    import httpx

    body = json.dumps({
        "event": event_type,
        "timestamp": datetime.now(UTC).isoformat(),
        "data": payload,
    }, default=str)

    # Idempotency: check if this exact payload was already delivered
    payload_hash = hashlib.sha256(body.encode()).hexdigest()[:32]
    if await _check_already_delivered(webhook_id, payload_hash):
        logger.debug("webhook_idempotent_skip", webhook_id=webhook_id,
                      event_type=event_type)
        return

    # HMAC-SHA256 signature, prefixed by a unix-second timestamp so the
    # receiver can window-check the signing time and reject replays.
    timestamp = str(int(time.time()))
    signature = _compute_signature(secret, timestamp, body)

    headers = {
        "Content-Type": "application/json",
        "X-Webhook-Signature": signature,
        "X-Webhook-Timestamp": timestamp,
        "X-Webhook-Event": event_type,
        "User-Agent": "Cyrenza-Webhooks/4.0",
    }

    last_status = None
    last_error = None

    for attempt in range(MAX_RETRIES):
        try:
            async with httpx.AsyncClient(timeout=DELIVERY_TIMEOUT) as client:
                response = await client.post(url, content=body, headers=headers)
                last_status = response.status_code

                if response.status_code < 300:
                    await _record_delivery(webhook_id, success=True)
                    await _log_delivery(
                        webhook_id, event_type, payload_hash,
                        "delivered", attempt + 1, response.status_code,
                    )
                    logger.info("webhook_delivered",
                                webhook_id=webhook_id, event_type=event_type,
                                status=response.status_code, attempt=attempt + 1)
                    return
                else:
                    last_error = response.text[:200]
                    logger.warning("webhook_rejected",
                                   webhook_id=webhook_id, status=response.status_code,
                                   body=response.text[:500],
                                   attempt=attempt + 1)

        except httpx.TimeoutException:
            last_error = "Timeout"
            logger.warning("webhook_timeout", webhook_id=webhook_id, attempt=attempt + 1)
        # rationale: webhook delivery is fire-and-forget; all errors recorded + swallowed
        except Exception as e:
            last_error = str(e)[:200]
            logger.warning("webhook_delivery_error",
                           webhook_id=webhook_id, error=str(e), attempt=attempt + 1)

        if attempt < MAX_RETRIES - 1:
            await asyncio.sleep(RETRY_DELAYS[attempt])

    # All retries exhausted
    await _record_delivery(webhook_id, success=False)
    await _log_delivery(
        webhook_id, event_type, payload_hash,
        "failed", MAX_RETRIES, last_status, last_error,
    )
    logger.error("webhook_delivery_exhausted", webhook_id=webhook_id,
                  event_type=event_type, retries=MAX_RETRIES)


async def _record_delivery(webhook_id: str, success: bool) -> None:
    """Update webhook delivery status. Auto-disable after repeated failures."""
    try:
        from cyrenza.db import _session_factory
        from cyrenza.models import WebhookRow

        if not _session_factory:
            return

        async with _session_factory() as session:
            webhook = await session.get(WebhookRow, webhook_id)
            if not webhook:
                return

            if success:
                webhook.last_delivered_at = datetime.now(UTC)
                webhook.failure_count = 0
            else:
                webhook.failure_count = (webhook.failure_count or 0) + 1
                if webhook.failure_count >= AUTO_DISABLE_THRESHOLD:
                    webhook.is_active = False
                    logger.warning("webhook_auto_disabled",
                                   webhook_id=webhook_id,
                                   failure_count=webhook.failure_count)

            await session.commit()

    # rationale: webhook delivery is fire-and-forget; all errors recorded + swallowed
    except Exception as e:
        logger.debug("webhook_record_failed", webhook_id=webhook_id, error=str(e))


async def _check_already_delivered(webhook_id: str, payload_hash: str) -> bool:
    """Check if this exact payload was already successfully delivered."""
    try:
        from sqlalchemy import and_, select

        from cyrenza.db import _session_factory
        from cyrenza.models import WebhookDeliveryRow

        if not _session_factory:
            return False

        async with _session_factory() as session:
            stmt = select(WebhookDeliveryRow.id).where(and_(
                WebhookDeliveryRow.webhook_id == webhook_id,
                WebhookDeliveryRow.payload_hash == payload_hash,
                WebhookDeliveryRow.status == "delivered",
            )).limit(1)
            result = await session.execute(stmt)
            return result.scalar_one_or_none() is not None

    # rationale: webhook delivery is fire-and-forget; all errors recorded + swallowed
    except Exception:
        return False  # Can't check — proceed with delivery


async def _log_delivery(
    webhook_id: str,
    event_type: str,
    payload_hash: str,
    status: str,
    attempts: int,
    response_status: int | None = None,
    error_message: str | None = None,
) -> None:
    """Persist a delivery record for audit trail and idempotency."""
    try:
        from cyrenza.db import _session_factory
        from cyrenza.models import WebhookDeliveryRow

        if not _session_factory:
            return

        async with _session_factory() as session:
            row = WebhookDeliveryRow(
                webhook_id=webhook_id,
                event_type=event_type,
                payload_hash=payload_hash,
                status=status,
                attempts=attempts,
                last_attempt_at=datetime.now(UTC),
                response_status=response_status,
                error_message=error_message[:500] if error_message else None,
            )
            session.add(row)
            await session.commit()

    # rationale: webhook delivery is fire-and-forget; all errors recorded + swallowed
    except Exception as e:
        logger.debug("delivery_log_failed", webhook_id=webhook_id, error=str(e))
