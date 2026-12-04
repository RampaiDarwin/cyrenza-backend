"""Security events are append-only and tamper-evident."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from cyrenza.security.audit import (
    append_only_audit_statements,
    log_security_event,
)


@pytest.mark.asyncio
async def test_events_form_a_hash_chain(db_session):
    from cyrenza.models import SecurityAuditEventRow, TenantRow

    db_session.add(TenantRow(id="audit-tenant", name="Audit", slug="audit"))
    await db_session.flush()
    await log_security_event(
        "identity.provisioned", "audit-tenant", "operator-1",
        principal_type="platform_operator", db=db_session,
    )
    await log_security_event(
        "service_key.authenticated", "audit-tenant", "service-1",
        principal_type="service", credential_id="key-1", db=db_session,
    )
    rows = (await db_session.execute(select(SecurityAuditEventRow))).scalars().all()
    assert len(rows) == 2
    genesis = next(row for row in rows if row.previous_hash == "0" * 64)
    successor = next(row for row in rows if row.previous_hash != "0" * 64)
    assert successor.previous_hash == genesis.event_hash
    assert genesis.event_hash != successor.event_hash


def test_postgresql_trigger_rejects_update_and_delete():
    statements = "\n".join(append_only_audit_statements())
    assert "BEFORE UPDATE OR DELETE" in statements
    assert "security_audit_events is append-only" in statements
