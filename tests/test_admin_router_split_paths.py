"""Path-preservation contract for the admin router split (PR-I5b).

When ``cyrenza/routers/admin.py`` was split into a package of focused
sub-routers, the external contract had to stay identical — every URL,
every HTTP method, every route path parameter. This file locks that
contract in: the list of routes below is the authoritative inventory
the monolith exposed before the split, and the test asserts the new
package still exposes the same set.

Adding a new admin endpoint means updating ``EXPECTED_ROUTES``. Removing
one means removing its entry — that's intentional; the test forces the
author to consciously declare the change rather than let it slip.
"""

from __future__ import annotations

EXPECTED_ROUTES: set[tuple[str, str]] = {
    # tenants.py
    ("PATCH", "/admin/tenants/{tenant_id}/spend-limit"),
    # quotas.py
    ("GET", "/admin/upload-budget"),
    ("POST", "/admin/upload-budget/reset"),
    ("GET", "/admin/spend/daily"),
    ("GET", "/admin/vault/embedding-budget"),
    # templates.py
    ("GET", "/admin/templates/overrides"),
    ("POST", "/admin/templates/overrides/{artifact_type}"),
    ("DELETE", "/admin/templates/overrides/{artifact_type}"),
    ("GET", "/admin/templates/house-style"),
    ("PUT", "/admin/templates/house-style"),
    # tenants.py — provider-override (region/compliance pinning, migration 064)
    ("GET", "/admin/tenants/{tenant_id}/provider-override"),
    ("PUT", "/admin/tenants/{tenant_id}/provider-override"),
    ("DELETE", "/admin/tenants/{tenant_id}/provider-override"),
    # walls.py — ethical-wall (Chinese-wall) CRUD + membership
    ("GET", "/admin/walls"),
    ("POST", "/admin/walls"),
    ("GET", "/admin/walls/{wall_id}"),
    ("PATCH", "/admin/walls/{wall_id}"),
    ("DELETE", "/admin/walls/{wall_id}"),
    ("POST", "/admin/walls/{wall_id}/toggle"),
    # firm_knowledge.py — Firm Intelligence administration
    ("GET", "/admin/firm-knowledge/settings"),
    ("PATCH", "/admin/firm-knowledge/settings"),
    ("GET", "/admin/firm-knowledge/corpus"),
    ("GET", "/admin/firm-knowledge/memories"),
    ("POST", "/admin/firm-knowledge/artifact-templates"),
    ("GET", "/admin/firm-knowledge/artifact-templates"),
    ("PATCH", "/admin/firm-knowledge/artifact-templates/{template_id}/approve"),
    ("DELETE", "/admin/firm-knowledge/artifact-templates/{template_id}"),
}


def _collect_admin_routes() -> set[tuple[str, str]]:
    from cyrenza.app import create_app

    schema = create_app().openapi()
    actual: set[tuple[str, str]] = set()
    for path, operations in schema["paths"].items():
        if not path.startswith("/v1/admin/"):
            continue
        for method in operations:
            actual.add((method.upper(), path.removeprefix("/v1")))
    return actual


def test_every_expected_route_is_registered():
    actual = _collect_admin_routes()
    missing = EXPECTED_ROUTES - actual
    assert not missing, (
        "These routes existed before the admin split but are no longer "
        "registered on the admin router:\n  "
        + "\n  ".join(f"{m} {p}" for m, p in sorted(missing))
    )


def test_no_unexpected_routes_snuck_in():
    actual = _collect_admin_routes()
    extras = actual - EXPECTED_ROUTES
    assert not extras, (
        "New admin routes not declared in EXPECTED_ROUTES — add them "
        "here to lock the contract:\n  "
        + "\n  ".join(f"{m} {p}" for m, p in sorted(extras))
    )


def test_public_import_path_preserved():
    """``from cyrenza.routers.admin import router`` must still work so
    callers that imported the monolith don't need to change."""
    from fastapi import APIRouter

    from cyrenza.routers.admin import router
    assert isinstance(router, APIRouter)


def test_app_mounts_admin_router_once():
    """Sanity check that app.py still wires the admin package in."""
    from cyrenza.app import create_app

    admin_paths = {
        path
        for path in create_app().openapi()["paths"]
        if path.startswith("/v1/admin/")
    }
    # Every expected route appears once under the /v1 prefix.
    expected_under_v1 = {f"/v1{p}" for _, p in EXPECTED_ROUTES}
    assert expected_under_v1.issubset(admin_paths), (
        "admin routes missing from the mounted app: "
        f"{sorted(expected_under_v1 - admin_paths)}"
    )
