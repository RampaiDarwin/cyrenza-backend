"""Static CI gate: every protected ``/v1/`` route depends on get_current_user.

Walks the FastAPI dependency tree for every registered route. Any route
under ``/v1/`` that isn't on the public allowlist must reach
``get_current_user`` somewhere in its dependency chain — that's the call
site that extracts tenant_id, validates it, and propagates it for RLS
enforcement.

A new endpoint that forgets the dep would skip RLS context entirely and
read every tenant's rows. This test fails the CI build before such a
regression can land.
"""

from __future__ import annotations

# Routes that legitimately don't require authentication.
PUBLIC_ROUTES: set[str] = {
    "/health",
    "/metrics",
    "/openapi.json",
    "/docs",
    "/docs/oauth2-redirect",
    "/redoc",
    "/v1/auth/login",
    "/v1/auth/signup",
    "/v1/auth/refresh",
    # Deliberately tokenless (remediation Phase 0.1): possession of the
    # refresh token authorizes its own revocation, and logout must work
    # even after the access token expires. Same trust class as /refresh.
    # (The endpoint shipped in 183dce7 without this allowlist entry.)
    "/v1/auth/logout",
    "/v1/auth/accept-invite",
    # Capability-bearing invitation inspection is rate-limited and returns
    # only the onboarding context represented by the invitation token.
    "/v1/auth/invitations/{token}",
    # Dev-only auto-login for admin + workspace dev preview routes.
    # Returns 404 outside environment=development.
    "/v1/auth/dev-token",
    # OAuth callback uses CSRF state token, not a session JWT.
    "/v1/connectors/oauth/callback",
}

# Not public/user-authenticated: exact POST callbacks use provider credentials,
# checked by the live route matrix in test_mail_notifications.py. Management
# and instruction endpoints MUST remain in the ordinary user-auth matrix.
PROVIDER_AUTH_ROUTES = {
    ("POST", "/v1/email/notifications/gmail"),
    ("POST", "/v1/email/notifications/outlook"),
}


def _route_uses_auth(route, get_current_user) -> bool:
    """True if ``get_current_user`` appears anywhere in the route's dependency tree."""
    if not hasattr(route, "dependant"):
        return False

    seen: set[int] = set()

    def _walk(dependant) -> bool:
        if id(dependant) in seen:
            return False
        seen.add(id(dependant))
        if dependant.call is get_current_user:
            return True
        for sub in dependant.dependencies:
            if _walk(sub):
                return True
        return False

    return _walk(route.dependant)


def test_every_protected_v1_route_depends_on_get_current_user():
    from cyrenza.app import create_app
    from cyrenza.auth.middleware import get_current_user

    app = create_app()

    unprotected: list[str] = []
    for route in app.routes:
        path = getattr(route, "path", None)
        if path is None or not path.startswith("/v1/"):
            continue
        if path in PUBLIC_ROUTES:
            continue
        methods = getattr(route, "methods", set())
        if methods and all((method, path) in PROVIDER_AUTH_ROUTES for method in methods):
            continue
        if not _route_uses_auth(route, get_current_user):
            methods = ",".join(sorted(getattr(route, "methods", []) or ["?"]))
            unprotected.append(f"{methods} {path}")

    assert not unprotected, (
        "These /v1/ routes don't reach get_current_user in their dependency "
        "chain — RLS context will not be set, and queries will see no rows "
        "(or worse, leak across tenants if they bypass RLS). Add "
        "Depends(get_current_user) or extend PUBLIC_ROUTES if intentional:\n  "
        + "\n  ".join(unprotected)
    )


def test_public_allowlist_routes_actually_exist():
    """Guard against rotting the allowlist when routes are renamed."""
    from cyrenza.app import create_app

    app = create_app()
    actual_paths = {getattr(r, "path", "") for r in app.routes}

    # Every entry in PUBLIC_ROUTES should resolve to a real route. Skip a
    # few framework defaults that may or may not be mounted depending on
    # FastAPI version.
    optional = {
        "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc", "/metrics",
    }
    stale = [
        p for p in PUBLIC_ROUTES
        if p not in actual_paths and p not in optional
    ]
    assert not stale, (
        f"PUBLIC_ROUTES contains entries that no longer exist: {stale}. "
        "Either remove them or fix the path."
    )


def test_provider_auth_exceptions_are_exact_post_routes_not_a_prefix():
    from cyrenza.app import create_app

    actual = {(method, route.path) for route in create_app().routes if hasattr(route, "methods") for method in route.methods}
    assert PROVIDER_AUTH_ROUTES <= actual
    assert all(method == "POST" for method, _ in PROVIDER_AUTH_ROUTES)
    assert ("POST", "/v1/email/notifications/manage") not in PROVIDER_AUTH_ROUTES
