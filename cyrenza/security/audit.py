"""Append-only security audit ledger."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime

import structlog
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)

_GENESIS_HASH = "0" * 64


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
    principal_type: str = "human",
    credential_id: str | None = None,
    request_id: str | None = None,
    immutable: bool = True,
) -> str | None:
    """Append and flush one tamper-evident security event.

    PostgreSQL serializes each tenant's chain with a transaction advisory lock.
    The database trigger rejects UPDATE and DELETE independently of this code.
    """
    del immutable  # Security events are always immutable.
    logger.info(
        "security_event",
        event_type=event_type,
        tenant_id=tenant_id,
        actor_id=actor_id,
        principal_type=principal_type,
        credential_id=credential_id,
        resource_type=resource_type,
        resource_id=resource_id,
    )
    if db is None:
        logger.error("security_event_not_persisted", event_type=event_type)
        return None

    from cyrenza.models import SecurityAuditEventRow

    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:tenant_id))"),
            {"tenant_id": tenant_id},
        )

    previous_hash = (await db.execute(
        select(SecurityAuditEventRow.event_hash)
        .where(SecurityAuditEventRow.tenant_id == tenant_id)
        .order_by(
            SecurityAuditEventRow.created_at.desc(),
            SecurityAuditEventRow.id.desc(),
        )
        .limit(1)
    )).scalar_one_or_none() or _GENESIS_HASH

    event_id = str(uuid.uuid4())
    occurred_at = datetime.now(UTC).isoformat()
    payload = {
        "id": event_id,
        "tenant_id": tenant_id,
        "actor_id": actor_id,
        "actor_email": actor_email,
        "principal_type": principal_type,
        "credential_id": credential_id,
        "event_type": event_type,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "request_id": request_id,
        "details": details or {},
        "occurred_at": occurred_at,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    event_hash = hashlib.sha256(
        f"{previous_hash}:{canonical}".encode()
    ).hexdigest()
    db.add(SecurityAuditEventRow(
        id=event_id,
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_email=actor_email,
        principal_type=principal_type,
        credential_id=credential_id,
        event_type=event_type,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=request_id,
        details={**(details or {}), "occurred_at": occurred_at},
        previous_hash=previous_hash,
        event_hash=event_hash,
    ))
    await db.flush()
    return event_id


def append_only_audit_statements() -> tuple[str, ...]:
    return (
        "CREATE OR REPLACE FUNCTION reject_security_audit_mutation() "
        "RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
        "RAISE EXCEPTION 'security_audit_events is append-only'; END; $$",
        "DROP TRIGGER IF EXISTS security_audit_events_append_only "
        "ON security_audit_events",
        "CREATE TRIGGER security_audit_events_append_only BEFORE UPDATE OR DELETE "
        "ON security_audit_events FOR EACH ROW "
        "EXECUTE FUNCTION reject_security_audit_mutation()",
        "CREATE OR REPLACE FUNCTION reject_professional_work_history_mutation() "
        "RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
        "RAISE EXCEPTION '% is append-only', TG_TABLE_NAME; END; $$",
        "DROP TRIGGER IF EXISTS professional_work_revisions_append_only "
        "ON professional_work_revisions",
        "CREATE TRIGGER professional_work_revisions_append_only "
        "BEFORE UPDATE OR DELETE ON professional_work_revisions FOR EACH ROW "
        "EXECUTE FUNCTION reject_professional_work_history_mutation()",
        "DROP TRIGGER IF EXISTS professional_work_acceptances_append_only "
        "ON professional_work_acceptances",
        "CREATE TRIGGER professional_work_acceptances_append_only "
        "BEFORE UPDATE OR DELETE ON professional_work_acceptances FOR EACH ROW "
        "EXECUTE FUNCTION reject_professional_work_history_mutation()",
        "DROP TRIGGER IF EXISTS professional_work_output_acceptances_append_only "
        "ON professional_work_output_acceptances",
        "CREATE TRIGGER professional_work_output_acceptances_append_only "
        "BEFORE UPDATE OR DELETE ON professional_work_output_acceptances FOR EACH ROW "
        "EXECUTE FUNCTION reject_professional_work_history_mutation()",
        "DROP TRIGGER IF EXISTS professional_work_economics_events_append_only "
        "ON professional_work_economics_events",
        "CREATE TRIGGER professional_work_economics_events_append_only "
        "BEFORE UPDATE OR DELETE ON professional_work_economics_events FOR EACH ROW "
        "EXECUTE FUNCTION reject_professional_work_history_mutation()",
    )


__all__ = ["append_only_audit_statements", "log_security_event"]
