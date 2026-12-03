"""Firm-aware Auth0 discovery and invitation onboarding."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException

from cyrenza.auth.onboarding import (
    get_firm_invitation,
    normalize_work_email,
)


def test_work_email_normalization_is_strict():
    assert normalize_work_email(" Analyst@Example.com ") == "analyst@example.com"
    assert normalize_work_email("not-an-email") == ""
    assert normalize_work_email("a @example.com") == ""


@pytest.mark.asyncio
async def test_invitation_summary_preserves_firm_context(db_session):
    from cyrenza.models import InvitationRow, TenantRow, UserRow

    tenant = TenantRow(
        name="Example Capital",
        slug="example-capital",
        auth0_org_id="org_example_capital",
    )
    db_session.add(tenant)
    await db_session.flush()
    inviter = UserRow(
        tenant_id=tenant.id,
        email="owner@example.com",
        username="owner",
        status="active",
        role="admin",
        profile={"display_name": "Avery Owner"},
    )
    db_session.add(inviter)
    await db_session.flush()
    invitation = InvitationRow(
        tenant_id=tenant.id,
        email="analyst@example.com",
        role="member",
        invited_by=inviter.id,
        token="summary-token",
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    db_session.add(invitation)
    await db_session.commit()

    summary = await get_firm_invitation(db_session, "summary-token")

    assert summary is not None
    assert summary["organization_id"] == "org_example_capital"
    assert summary["firm_name"] == "Example Capital"
    assert summary["invited_email"] == "analyst@example.com"
    assert summary["inviter_name"] == "Avery Owner"
    assert summary["status"] == "pending"
    assert "workspace_assignments" not in summary


def test_local_auth_is_hidden_when_auth0_is_configured(monkeypatch):
    from cyrenza.routers import auth

    monkeypatch.setattr(auth.settings, "auth_provider", "auth0")
    with pytest.raises(HTTPException) as exc:
        auth._require_local_auth()
    assert exc.value.status_code == 404


def test_local_auth_is_hidden_outside_local_environments(monkeypatch):
    from cyrenza.routers import auth

    monkeypatch.setattr(auth.settings, "auth_provider", "local")
    monkeypatch.setattr(auth.settings, "environment", "staging")
    with pytest.raises(HTTPException) as exc:
        auth._require_local_auth()
    assert exc.value.status_code == 404


def test_local_auth_remains_available_to_unit_tests(monkeypatch):
    from cyrenza.routers import auth

    monkeypatch.setattr(auth.settings, "auth_provider", "local")
    monkeypatch.setattr(auth.settings, "environment", "test")
    auth._require_local_auth()


@pytest.mark.asyncio
async def test_dev_token_requires_explicit_local_dev_auth(monkeypatch):
    from cyrenza.routers import auth

    monkeypatch.setattr(auth.settings, "environment", "development")
    monkeypatch.setattr(auth.settings, "auth_provider", "local")
    monkeypatch.setattr(auth.settings, "allow_dev_auth", False)
    with pytest.raises(HTTPException) as exc:
        await auth.dev_token(session=None)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_dev_token_is_hidden_in_auth0_mode(monkeypatch):
    from cyrenza.routers import auth

    monkeypatch.setattr(auth.settings, "environment", "development")
    monkeypatch.setattr(auth.settings, "auth_provider", "auth0")
    monkeypatch.setattr(auth.settings, "allow_dev_auth", True)
    with pytest.raises(HTTPException) as exc:
        await auth.dev_token(session=None)
    assert exc.value.status_code == 404
