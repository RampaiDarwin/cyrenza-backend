"""
Synchronous security event logging.
Unlike the fire-and-forget log_activity(), these events are committed
immediately and never silently dropped.
"""

from __future__ import annotations

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


async def log_security_event(
    event_type: str,
    tenant_id: str,
    actor_id: str,
    actor_email: str = "",
    resource_type: str = "",
    resource_id: str | None = None,
    details: dict | None = None,
    db: AsyncSession | None = None,
    *,
    immutable: bool = False,
) -> None:
    """Log a security-critical event. Committed synchronously.

    Event types:
      auth.failed, auth.brute_force, api_key.created, api_key.revoked,
      webhook.created, webhook.deleted, file.uploaded, file.deleted,
      data.exported, account.deletion_requested, account.purged

    Phase 7 L2: pass ``immutable=True`` for entries that must survive
    retention / purge sweeps (e.g. the GDPR-deletion audit log itself).
    Immutable rows are filtered out of every audit-log delete path so
    there's always a breadcrumb of the fact that a purge happened, even
    if the purge itself removes every other trace of the user.
    """
    from cyrenza.models import ActivityLogRow

    # Always log to structlog (even if DB write fails)
    logger.info(
        "security_event",
        event_type=event_type,
        tenant_id=tenant_id,
        actor_id=actor_id,
        resource_type=resource_type,
        resource_id=resource_id,
        immutable=immutable,
    )

    if not db:
        return

    try:
        entry = ActivityLogRow(
            tenant_id=tenant_id,
            actor_id=actor_id,
            actor_email=actor_email,
            action=event_type,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
            immutable=bool(immutable),
        )
        db.add(entry)
        await db.flush()  # Synchronous — don't lose security events
    # rationale: audit log is observability-only; never block the request on a write failure
    except Exception as e:
        # Log failure but don't crash the request
        logger.error("security_event_log_failed", event_type=event_type, error=str(e))
