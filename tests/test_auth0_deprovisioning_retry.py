"""Durable retry for failed Auth0 Organization deprovisioning."""

from __future__ import annotations

from types import SimpleNamespace

import pytest


@pytest.mark.asyncio
async def test_pending_provider_removal_is_retried_and_audited(
    db_session,
    monkeypatch,
):
    from sqlalchemy import select

    from cyrenza.auth import auth0_management
    from cyrenza.auth.deprovisioning import retry_pending_auth0_deprovisioning
    from cyrenza.models import SecurityAuditEventRow, TenantRow, UserRow

    tenant = TenantRow(
        name="Example Capital",
        slug="example-capital-retry",
        auth0_org_id="org_retry",
    )
    db_session.add(tenant)
    await db_session.flush()
    member = UserRow(
        tenant_id=tenant.id,
        email="former@example.com",
        username="former",
        status="deactivated",
        identity_provider="auth0",
        external_id="google-oauth2|former-1",
        profile={
            "identity_lifecycle": {
                "state": "provider_removal_pending",
                "failure": "provider_unavailable",
            },
        },
    )
    db_session.add(member)
    await db_session.commit()

    calls: list[dict] = []

    async def _remove_member(**kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(
        "cyrenza.config.get_settings",
        lambda: SimpleNamespace(auth_provider="auth0"),
    )
    monkeypatch.setattr(
        auth0_management,
        "remove_organization_member",
        _remove_member,
    )

    processed = await retry_pending_auth0_deprovisioning(db_session)

    await db_session.refresh(member)
    audit = (await db_session.execute(
        select(SecurityAuditEventRow).where(
            SecurityAuditEventRow.event_type == "identity.deprovisioned",
            SecurityAuditEventRow.resource_id == member.id,
        )
    )).scalar_one()
    assert processed == 1
    assert calls == [{
        "organization_id": "org_retry",
        "member_id": "google-oauth2|former-1",
    }]
    assert member.profile["identity_lifecycle"]["state"] == "deprovisioned"
    assert "failure" not in member.profile["identity_lifecycle"]
    assert audit.principal_type == "worker"
