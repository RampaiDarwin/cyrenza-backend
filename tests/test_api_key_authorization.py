"""Service keys have closed scopes and cannot enter control planes."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from cyrenza.auth.middleware import AuthContext
from cyrenza.routers.api_keys import (
    CreateApiKeyRequest,
    RotateApiKeyRequest,
    create_api_key,
    rotate_api_key,
)
from cyrenza.security.api_key_authorization import (
    API_KEY_SCOPES,
    authorize_api_key_request,
    required_api_key_scope,
    validate_api_key_scopes,
)


def test_scope_registry_is_closed_and_cre_product_specific():
    assert API_KEY_SCOPES == {
        "home:read",
        "home:write",
        "deals:read",
        "deals:write",
        "vault:read",
        "vault:write",
        "artifacts:read",
        "artifacts:write",
        "firm_intelligence:read",
        "firm_intelligence:write",
    }


def test_scope_input_is_normalized_and_deduplicated():
    assert validate_api_key_scopes(
        ["Deals:Read", "deals:read", "vault:write"],
    ) == ["deals:read", "vault:write"]


@pytest.mark.parametrize("scopes", [[], ["*"], ["admin"], ["deals:delete"]])
def test_empty_wildcard_and_unknown_scopes_are_rejected(scopes):
    with pytest.raises(HTTPException) as exc:
        validate_api_key_scopes(scopes)
    assert exc.value.status_code == 400


@pytest.mark.parametrize(
    "method,path,required",
    [
        ("GET", "/v1/deals", "deals:read"),
        ("POST", "/v1/deals", "deals:write"),
        ("GET", "/v1/vault/files", "vault:read"),
        ("POST", "/v1/vault/upload", "vault:write"),
        ("GET", "/v1/artifacts/a", "artifacts:read"),
        ("POST", "/v1/chat/completions", "home:write"),
        (
            "GET",
            "/v1/firm-intelligence/standards",
            "firm_intelligence:read",
        ),
    ],
)
def test_product_routes_map_to_explicit_scopes(method, path, required):
    assert required_api_key_scope(method, path) == required


@pytest.mark.parametrize(
    "path",
    [
        "/v1/admin/walls",
        "/v1/platform/tenants",
        "/v1/org/users",
        "/v1/users/me",
        "/v1/api-keys",
        "/v1/auth/login",
        "/v1/connectors",
        "/v1/gdpr/export",
        "/v1/batches/123",
        "/v1/unknown",
    ],
)
def test_control_plane_and_unknown_routes_are_never_available(path):
    with pytest.raises(HTTPException) as exc:
        required_api_key_scope("GET", path)
    assert exc.value.status_code == 403


def test_write_scope_includes_read_for_same_resource():
    required = authorize_api_key_request(
        scopes=["deals:write"],
        method="GET",
        path="/v1/deals",
    )
    assert required == "deals:read"


@pytest.mark.parametrize("method,path",[("POST","/v1/workspaces"),("POST","/v1/workspaces/w/members"),
    ("PATCH","/v1/workspaces/w/settings"),("DELETE","/v1/workspaces/w/members/u")])
def test_deal_write_service_key_does_not_grant_workspace_administration(method,path):
    with pytest.raises(HTTPException) as exc:
        authorize_api_key_request(scopes=["deals:write"],method=method,path=path)
    assert exc.value.status_code==403


def test_read_scope_cannot_mutate():
    with pytest.raises(HTTPException) as exc:
        authorize_api_key_request(
            scopes=["deals:read"],
            method="POST",
            path="/v1/deals",
        )
    assert "deals:write" in str(exc.value.detail)


@pytest.mark.parametrize("path", [
    "/v1/deals/d/analysis/runs/r/review",
    "/v1/deals/d/valuation/runs/r/review",
    "/v1/deals/d/decision-packages/p/checkpoints/c",
    "/v1/deals/d/decision-packages/p/finalize",
    "/v1/deals/d/production-deliverables/o/versions/v/review-sessions",
    "/v1/deals/d/production-deliverables/o/versions/v/acceptance",
    "/v1/deals/d/policy-evaluations/e/exceptions/x/decision",
    "/v1/firm-intelligence/precedent/d/publish",
    "/v1/firm-intelligence/standard-candidates/c/decision",
    "/v1/firm-intelligence/standard-candidates/c/promote",
])
@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
def test_machine_write_scope_cannot_exercise_reserved_professional_authority(path, method):
    with pytest.raises(HTTPException) as denied:
        authorize_api_key_request(scopes=sorted(API_KEY_SCOPES), method=method, path=path)
    assert denied.value.status_code == 403
    assert "human principal" in denied.value.detail


def test_machine_can_still_request_analysis_without_approving_it():
    assert authorize_api_key_request(scopes=["deals:write"], method="POST",
        path="/v1/deals/d/analysis/runs") == "deals:write"


def test_scope_for_one_product_cannot_access_another():
    with pytest.raises(HTTPException):
        authorize_api_key_request(
            scopes=["vault:read"],
            method="GET",
            path="/v1/deals",
        )


@pytest.mark.asyncio
async def test_service_keys_use_normal_request_rate_limits(monkeypatch):
    from unittest.mock import AsyncMock

    from cyrenza.auth import middleware

    auth = AuthContext(
        user_id="service-owner",
        tenant_id="service-tenant",
        scopes=["vault:write"],
        principal_type="service",
    )
    authenticate = AsyncMock(return_value=auth)
    apply_limits = AsyncMock()
    monkeypatch.setattr(middleware, "_auth_via_api_key", authenticate)
    monkeypatch.setattr(middleware, "_apply_request_rate_limits", apply_limits)
    request = SimpleNamespace(
        method="POST",
        url=SimpleNamespace(path="/v1/vault/upload"),
        state=SimpleNamespace(request_id="request-1"),
    )

    resolved = await middleware.get_current_user(
        request,
        HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials="cyrenza_sk_rate-limit-test",
        ),
    )

    assert resolved is auth
    apply_limits.assert_awaited_once_with(auth, request)


@pytest.mark.asyncio
async def test_new_key_is_expiring_scoped_service_principal(db_session):
    from datetime import UTC, datetime

    from sqlalchemy import select

    from cyrenza.models import ApiKeyRow, TenantRow, UserRow

    tenant = TenantRow(
        id="service-tenant",
        name="Service Tenant",
        slug="service-tenant",
        plan="enterprise",
    )
    user = UserRow(
        id="service-admin",
        tenant_id=tenant.id,
        email="admin@example.com",
        username="admin",
        password_hash="x",
        role="admin",
        status="active",
        email_verified=True,
    )
    db_session.add_all([tenant, user])
    await db_session.flush()

    response = await create_api_key(
        CreateApiKeyRequest(
            name="Deal ingestion",
            scopes=["vault:write", "deals:write"],
            expires_in_days=30,
        ),
        AuthContext(
            user_id=user.id,
            tenant_id=tenant.id,
            email=user.email,
            role="admin",
        ),
        db_session,
    )

    row = (await db_session.execute(
        select(ApiKeyRow).where(ApiKeyRow.id == response["key_id"])
    )).scalar_one()
    expiry = row.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)

    assert response["principal_type"] == "service"
    assert row.scopes == ["deals:write", "vault:write"]
    assert expiry > datetime.now(UTC)
    assert row.revoked_at is None


@pytest.mark.asyncio
async def test_rotation_revokes_old_key_and_links_successor(db_session):
    from sqlalchemy import select

    from cyrenza.models import (
        ApiKeyRow,
        SecurityAuditEventRow,
        TenantRow,
        UserRow,
    )

    tenant = TenantRow(id="rotate-tenant", name="Rotate", slug="rotate")
    user = UserRow(
        id="rotate-admin", tenant_id=tenant.id, email="rotate@example.com",
        username="rotate", password_hash="x", role="admin", status="active",
    )
    db_session.add_all([tenant, user])
    await db_session.flush()
    auth = AuthContext(
        user_id=user.id, tenant_id=tenant.id, email=user.email, role="admin",
    )
    created = await create_api_key(
        CreateApiKeyRequest(name="Acquisition loader", scopes=["deals:write"]),
        auth,
        db_session,
    )
    rotated = await rotate_api_key(
        created["key_id"], RotateApiKeyRequest(expires_in_days=45), auth, db_session,
    )

    old = await db_session.get(ApiKeyRow, created["key_id"])
    new = await db_session.get(ApiKeyRow, rotated["key_id"])
    assert old is not None and old.revoked_at is not None
    assert old.replaced_by_key_id == new.id
    assert new.rotated_from_key_id == old.id
    assert new.scopes == ["deals:write"]
    assert rotated["key"].startswith("cyrenza_sk_")

    events = (await db_session.execute(
        select(SecurityAuditEventRow)
        .where(SecurityAuditEventRow.tenant_id == tenant.id)
    )).scalars().all()
    assert {event.event_type for event in events} == {
        "service_key.created", "service_key.rotated",
    }
    created_event = next(e for e in events if e.event_type == "service_key.created")
    rotated_event = next(e for e in events if e.event_type == "service_key.rotated")
    assert rotated_event.previous_hash == created_event.event_hash
