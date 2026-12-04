"""Tenant administration and Cyrenza platform operations are separate."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from fastapi import HTTPException

from cyrenza.auth.middleware import AuthContext
from cyrenza.auth.platform import (
    PLATFORM_WORKFORCE_BOUNDARY,
    is_platform_workforce,
    require_platform_operator,
)


@dataclass
class _Settings:
    platform_operator_emails: str = "operator@cyrenza.com"


@pytest.mark.parametrize("role", ["owner", "admin", "super_admin"])
def test_tenant_roles_never_grant_platform_access(role):
    auth = AuthContext(
        user_id="tenant-user",
        tenant_id="tenant-a",
        email="operator@cyrenza.com",
        role=role,
        principal_type="human",
    )

    with pytest.raises(HTTPException) as exc:
        require_platform_operator(auth, _Settings())  # type: ignore[arg-type]

    assert exc.value.status_code == 403


def test_platform_principal_must_be_explicitly_allowlisted():
    auth = AuthContext(
        user_id="workforce-user",
        tenant_id="cyrenza-workforce",
        email="unknown@cyrenza.com",
        role="operator",
        principal_type="platform_operator",
    )

    with pytest.raises(HTTPException):
        require_platform_operator(auth, _Settings())  # type: ignore[arg-type]


def test_allowlisted_platform_principal_passes():
    auth = AuthContext(
        user_id="workforce-user",
        tenant_id="cyrenza-workforce",
        email="Operator@Cyrenza.com",
        role="operator",
        principal_type="platform_operator",
    )

    require_platform_operator(auth, _Settings())  # type: ignore[arg-type]


def test_empty_allowlist_fails_closed():
    auth = AuthContext(
        user_id="workforce-user",
        tenant_id="cyrenza-workforce",
        email="operator@cyrenza.com",
        role="operator",
        principal_type="platform_operator",
    )

    with pytest.raises(HTTPException):
        require_platform_operator(
            auth,
            _Settings(platform_operator_emails=""),  # type: ignore[arg-type]
        )


def test_platform_workforce_boundary_is_explicit_and_fail_closed():
    class _Tenant:
        settings = {"identity_boundary": PLATFORM_WORKFORCE_BOUNDARY}

    assert is_platform_workforce(_Tenant()) is True
    assert is_platform_workforce(object()) is False


@pytest.mark.asyncio
async def test_customer_tenant_lookup_rejects_platform_workforce(db_session):
    from cyrenza.models import TenantRow
    from cyrenza.routers.platform.tenants import _customer_tenant

    workforce = TenantRow(
        name="Cyrenza Workforce",
        slug="cyrenza-workforce-boundary",
        settings={"identity_boundary": PLATFORM_WORKFORCE_BOUNDARY},
    )
    customer = TenantRow(
        name="Customer Firm",
        slug="customer-firm-boundary",
    )
    db_session.add_all((workforce, customer))
    await db_session.flush()

    assert await _customer_tenant(db_session, customer.id) is customer
    with pytest.raises(HTTPException) as exc:
        await _customer_tenant(db_session, workforce.id)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_platform_tenant_list_hides_workforce_boundary(db_session):
    from cyrenza.models import TenantRow
    from cyrenza.routers.platform.tenants import list_tenants

    workforce = TenantRow(
        name="Cyrenza Workforce",
        slug="cyrenza-workforce-list",
        settings={"identity_boundary": PLATFORM_WORKFORCE_BOUNDARY},
    )
    customer = TenantRow(
        name="Visible Customer Firm",
        slug="visible-customer-firm",
    )
    db_session.add_all((workforce, customer))
    await db_session.flush()
    operator = AuthContext(
        user_id="workforce-user",
        tenant_id=workforce.id,
        email="operator@cyrenza.com",
        role="operator",
        principal_type="platform_operator",
    )

    result = await list_tenants(operator=operator, session=db_session)

    assert [item["tenant_id"] for item in result] == [customer.id]


EXPECTED_PLATFORM_ROUTES = {
    ("GET", "/platform/tenants"),
    ("POST", "/platform/tenants"),
    ("GET", "/platform/tenants/{tenant_id}/usage"),
    ("POST", "/platform/tenants/{tenant_id}/quota"),
    ("GET", "/platform/connectors/kek-status"),
    ("POST", "/platform/connectors/backfill-envelope"),
    ("POST", "/platform/connectors/rotate-kek"),
}


def test_platform_routes_are_not_mounted_under_tenant_admin():
    from cyrenza.app import create_app

    schema = create_app().openapi()
    routes = {
        (method.upper(), path)
        for path, operations in schema["paths"].items()
        for method in operations
    }

    expected = {(method, f"/v1{path}") for method, path in EXPECTED_PLATFORM_ROUTES}
    assert expected <= routes
    assert not any(
        path.startswith("/v1/admin/tenants") and path.endswith(("/usage", "/quota"))
        for _method, path in routes
    )
    assert not any(
        path.startswith("/v1/admin/connectors/")
        for _method, path in routes
    )
