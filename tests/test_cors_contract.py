"""Browser preflight supports every HTTP verb exposed by public routes."""

from __future__ import annotations


def test_cors_methods_cover_public_route_graph(test_app) -> None:
    from cyrenza.app import PUBLIC_CORS_METHODS

    exposed = {
        method
        for route in test_app.routes
        if str(getattr(route, "path", "")).startswith("/v1/")
        for method in (getattr(route, "methods", None) or set())
        if method not in {"HEAD"}
    }
    assert exposed <= set(PUBLIC_CORS_METHODS)
    assert "PATCH" in exposed
    assert "PATCH" in PUBLIC_CORS_METHODS
