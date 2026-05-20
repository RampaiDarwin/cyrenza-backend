"""Unit tests for the Wave 10.4 region-routing middleware."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.security.region_routing import (
    RegionRoutingMiddleware,
    _redirect_url_for,
    _region_short,
)


# ---------------------------------------------------------------------------
# _region_short — region name → friendly subdomain
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("region,expected", [
    ("us-east-1", "us"),
    ("us-west-2", "us"),
    ("eu-west-1", "eu"),
    ("eu-central-1", "eu"),
    ("ch-zurich-1", "eu"),     # Switzerland → eu
    ("uk-london-1", "uk"),
    ("ap-southeast-1", "apac"),  # Singapore
    ("ap-southeast-2", "apac"),  # Sydney
    ("ap-northeast-1", "apac"),  # Tokyo
    ("ap-east-1", "apac"),       # Hong Kong
    ("sa-east-1", "sa"),         # São Paulo
    ("af-south-1", "af"),        # Cape Town
    ("ca-central-1", "ca"),
    ("", "us"),                   # empty → us default
    ("unknown-region", "unknown-region"),  # unknown → passthrough
])
def test_region_short(region, expected):
    assert _region_short(region) == expected


# ---------------------------------------------------------------------------
# _redirect_url_for
# ---------------------------------------------------------------------------


def test_redirect_url_for_eu():
    url = _redirect_url_for("eu-west-1", "https://{region_short}.api.cyrenza.com")
    assert url == "https://eu.api.cyrenza.com"


def test_redirect_url_for_apac():
    url = _redirect_url_for("ap-southeast-1", "https://{region_short}.api.cyrenza.com")
    assert url == "https://apac.api.cyrenza.com"


def test_redirect_url_for_full_region_substitution():
    url = _redirect_url_for(
        "eu-west-1",
        "https://api-{region}.cyrenza.com",
    )
    assert url == "https://api-eu-west-1.cyrenza.com"


# ---------------------------------------------------------------------------
# Middleware — per-tenant routing decisions
# ---------------------------------------------------------------------------


class _FakeAuth:
    """Stand-in for an auth context object that exposes
    data_residency_zone — matches the duck-type the middleware reads."""

    def __init__(self, data_residency_zone: str):
        self.data_residency_zone = data_residency_zone


async def _run_middleware(
    middleware,
    *,
    auth=None,
    path="/v1/chat/completions",
    tenant_id_header: str | None = None,
):
    """Helper — invokes the middleware against a synthetic ASGI scope
    and captures the (status, headers, body) it produced."""
    scope: dict = {
        "type": "http",
        "method": "POST",
        "path": path,
        "query_string": b"",
        "headers": [],
        "state": {},
    }
    if auth is not None:
        scope["state"]["auth"] = auth
    if tenant_id_header:
        scope["headers"] = [(b"x-tenant-id", tenant_id_header.encode())]

    captured: dict = {"messages": []}

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        captured["messages"].append(message)

    inner_called = {"called": False}

    async def inner_app(scope, receive, send):
        inner_called["called"] = True
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"text/plain")],
        })
        await send({
            "type": "http.response.body",
            "body": b"OK",
        })

    middleware.app = inner_app
    await middleware(scope, receive, send)
    return captured["messages"], inner_called["called"]


@pytest.mark.asyncio
async def test_matching_region_passes_through():
    """Tenant zone matches deployment region → middleware is no-op."""
    middleware = RegionRoutingMiddleware(
        app=AsyncMock(),
        deployment_region="us-east-1",
    )
    messages, inner_called = await _run_middleware(
        middleware,
        auth=_FakeAuth(data_residency_zone="us-east-1"),
    )
    assert inner_called is True
    assert messages[0]["status"] == 200


@pytest.mark.asyncio
async def test_mismatching_region_redirects_to_correct_region():
    """EU tenant hitting US deployment → 307 → eu.api.cyrenza.com."""
    middleware = RegionRoutingMiddleware(
        app=AsyncMock(),
        deployment_region="us-east-1",
        mode="redirect",
    )
    messages, inner_called = await _run_middleware(
        middleware,
        auth=_FakeAuth(data_residency_zone="eu-west-1"),
    )
    assert inner_called is False
    assert messages[0]["status"] == 307
    headers = dict(messages[0]["headers"])
    assert headers[b"location"].startswith(b"https://eu.api.cyrenza.com")
    assert headers[b"x-cyrenza-region-routing"] == b"redirect"


@pytest.mark.asyncio
async def test_mismatching_region_rejects_with_421_in_reject_mode():
    """EU tenant hitting US deployment in reject mode → 421 + JSON body."""
    middleware = RegionRoutingMiddleware(
        app=AsyncMock(),
        deployment_region="us-east-1",
        mode="reject",
    )
    messages, inner_called = await _run_middleware(
        middleware,
        auth=_FakeAuth(data_residency_zone="eu-west-1"),
    )
    assert inner_called is False
    assert messages[0]["status"] == 421
    headers = dict(messages[0]["headers"])
    assert headers[b"content-type"] == b"application/json"
    assert headers[b"x-cyrenza-region-routing"] == b"reject"
    import json
    body = json.loads(messages[1]["body"])
    assert body["error"] == "region_mismatch"
    assert body["tenant_data_residency_zone"] == "eu-west-1"
    assert body["deployment_region"] == "us-east-1"
    assert "eu.api.cyrenza.com" in body["target_url"]


@pytest.mark.asyncio
async def test_redirect_preserves_path_and_query_string():
    """The redirect Location header must include the original path +
    query string so the client retries against the right resource."""
    middleware = RegionRoutingMiddleware(
        app=AsyncMock(),
        deployment_region="us-east-1",
        mode="redirect",
    )
    scope: dict = {
        "type": "http", "method": "GET",
        "path": "/v1/conversations/abc/messages",
        "query_string": b"limit=10&before=xyz",
        "headers": [],
        "state": {"auth": _FakeAuth(data_residency_zone="eu-west-1")},
    }
    captured = {"messages": []}

    async def receive():
        return {}

    async def send(message):
        captured["messages"].append(message)

    middleware.app = AsyncMock()
    await middleware(scope, receive, send)
    headers = dict(captured["messages"][0]["headers"])
    location = headers[b"location"].decode()
    assert location == (
        "https://eu.api.cyrenza.com/v1/conversations/abc/messages"
        "?limit=10&before=xyz"
    )


@pytest.mark.asyncio
async def test_exempt_paths_skip_routing():
    """Health checks, /metrics, /v1/auth, /docs etc. must serve from
    any region without tenant context."""
    middleware = RegionRoutingMiddleware(
        app=AsyncMock(),
        deployment_region="us-east-1",
    )
    for path in [
        "/health", "/metrics", "/v1/auth/login", "/docs",
        "/openapi.json", "/favicon.ico",
    ]:
        messages, inner_called = await _run_middleware(
            middleware,
            auth=_FakeAuth(data_residency_zone="eu-west-1"),
            path=path,
        )
        assert inner_called is True, f"path {path} should be exempt"
        assert messages[0]["status"] == 200


@pytest.mark.asyncio
async def test_no_auth_context_passes_through():
    """When no tenant context is resolvable, middleware is a no-op
    so downstream auth handlers can decide (typically 401)."""
    middleware = RegionRoutingMiddleware(
        app=AsyncMock(),
        deployment_region="us-east-1",
    )
    messages, inner_called = await _run_middleware(middleware, auth=None)
    assert inner_called is True
    assert messages[0]["status"] == 200


@pytest.mark.asyncio
async def test_x_tenant_id_header_triggers_db_lookup():
    """X-Tenant-ID header (dev mode) triggers a DB lookup for the
    tenant's zone; mismatch produces 307."""
    middleware = RegionRoutingMiddleware(
        app=AsyncMock(),
        deployment_region="us-east-1",
        mode="redirect",
    )
    with patch(
        "cyrenza.security.region_routing._lookup_tenant_zone",
        new_callable=AsyncMock,
        return_value="eu-west-1",
    ):
        messages, inner_called = await _run_middleware(
            middleware, tenant_id_header="tenant-eu-001",
        )
    assert inner_called is False
    assert messages[0]["status"] == 307


@pytest.mark.asyncio
async def test_lookup_failure_falls_through_to_inner_app():
    """If the tenant zone lookup raises, middleware falls through
    rather than 500ing — matches the fail-open contract."""
    middleware = RegionRoutingMiddleware(
        app=AsyncMock(),
        deployment_region="us-east-1",
    )
    with patch(
        "cyrenza.security.region_routing._lookup_tenant_zone",
        new_callable=AsyncMock,
        side_effect=Exception("db down"),
    ):
        messages, inner_called = await _run_middleware(
            middleware, tenant_id_header="tenant-001",
        )
    # Lookup failed → returns None → middleware falls through.
    assert inner_called is True
    assert messages[0]["status"] == 200


@pytest.mark.asyncio
async def test_websocket_scope_passes_through():
    """Non-HTTP scopes (websocket / lifespan) bypass the middleware."""
    middleware = RegionRoutingMiddleware(
        app=AsyncMock(),
        deployment_region="us-east-1",
    )
    scope = {"type": "websocket"}
    inner_called = {"called": False}

    async def inner(scope, receive, send):
        inner_called["called"] = True

    middleware.app = inner
    await middleware(scope, AsyncMock(), AsyncMock())
    assert inner_called["called"] is True
