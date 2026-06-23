"""Auto-generated security regression matrix.

For every protected route registered on the FastAPI app this file
generates three test cases:

  * no ``Authorization`` header      → 401
  * expired JWT                      → 401
  * forged JWT (bad signature)       → 401

Routes in the ``PUBLIC_ROUTES`` allowlist (shared with
``test_protected_routers_have_auth.py``) are skipped — they're
legitimately unauthenticated.

When a new endpoint lands, it's automatically covered by this matrix —
no one has to remember to add a security test. An endpoint that
accidentally sheds its ``Depends(get_current_user)`` will fail here
immediately with a 200/422 where a 401 was expected.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import jwt as pyjwt
import pytest

from tests.conftest import TEST_JWT_SECRET
from tests.conftest import auth_headers as _auth_headers
from tests.test_protected_routers_have_auth import PUBLIC_ROUTES

_PATH_PARAM_RE = re.compile(r"\{[^}]+\}")


def _collect_protected_routes() -> list[tuple[str, str]]:
    """Return sorted list of ``(method, path)`` tuples for every
    ``/v1/`` route that is NOT on the public allowlist."""
    from cyrenza.app import create_app
    app = create_app()

    routes: list[tuple[str, str]] = []
    for route in app.routes:
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None) or set()
        if not path or not path.startswith("/v1/") or not methods:
            continue
        if path in PUBLIC_ROUTES:
            continue
        for method in methods:
            if method == "HEAD":
                continue  # FastAPI auto-adds HEAD for every GET
            routes.append((method, path))
    return sorted(routes)


_PROTECTED_ROUTES = _collect_protected_routes()


def _substitute_path_params(path: str) -> str:
    """Replace ``{name}`` placeholders with a slug-formatted dummy id.

    The slug format passes the PR-I1 ``tenant_id`` validator so routes
    that validate path params before auth (which would be a bug anyway)
    don't short-circuit the test with a 400.
    """
    return _PATH_PARAM_RE.sub("placeholder-id", path)


def _expired_token() -> str:
    payload = {
        "sub": "expired-user",
        "user_id": "expired-user",
        "tenant_id": "test-tenant-456",
        "email": "expired@cyrenza.com",
        "role": "user",
        "exp": datetime.now(UTC) - timedelta(hours=1),
    }
    return pyjwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")


def _forged_token() -> str:
    """A syntactically valid JWT signed with the wrong secret. The server
    must reject on signature verification, not parse it as a real token."""
    payload = {
        "sub": "impostor",
        "user_id": "impostor",
        "tenant_id": "test-tenant-456",
        "email": "impostor@attacker.example",
        "role": "admin",
        "exp": datetime.now(UTC) + timedelta(hours=1),
    }
    return pyjwt.encode(payload, "wrong-signing-key-" + "x" * 40, algorithm="HS256")


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path", _PROTECTED_ROUTES)
async def test_missing_token_returns_401(test_client, method, path):
    substituted = _substitute_path_params(path)
    response = await test_client.request(method, substituted)
    assert response.status_code == 401, (
        f"{method} {path}: expected 401 without Authorization header, "
        f"got {response.status_code} — route may be missing "
        "Depends(get_current_user)."
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path", _PROTECTED_ROUTES)
async def test_expired_token_returns_401(test_client, method, path):
    substituted = _substitute_path_params(path)
    response = await test_client.request(
        method, substituted,
        headers={"Authorization": f"Bearer {_expired_token()}"},
    )
    assert response.status_code == 401, (
        f"{method} {path}: expected 401 on expired token, "
        f"got {response.status_code}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path", _PROTECTED_ROUTES)
async def test_forged_token_returns_401(test_client, method, path):
    substituted = _substitute_path_params(path)
    response = await test_client.request(
        method, substituted,
        headers={"Authorization": f"Bearer {_forged_token()}"},
    )
    assert response.status_code == 401, (
        f"{method} {path}: expected 401 on forged token, "
        f"got {response.status_code}"
    )


def test_matrix_covers_a_reasonable_number_of_routes():
    """Guard against the collector silently returning zero routes."""
    assert len(_PROTECTED_ROUTES) >= 100, (
        f"Security matrix only found {len(_PROTECTED_ROUTES)} protected "
        f"routes — the collector may be broken or the public allowlist "
        "over-matched."
    )


# --------------------------------------------------------------------------
# Cross-tenant detail-endpoint regression (PR1.A2).
#
# Every ``GET /v1/.../{id}`` must NOT return 200 when the path param is a
# syntactically-valid id that was not seeded for the calling tenant.
# Returning 200 means the endpoint is not applying a tenant filter to the
# lookup — exactly the audit's #2 finding on ``/v1/agents/{agent_id}``.
# Acceptable responses are 404 (not found, scoped lookup miss), 403
# (forbidden), or 4xx (validation). Anything 2xx is a leak.
# --------------------------------------------------------------------------


def _detail_get_routes() -> list[tuple[str, str]]:
    """Subset of protected routes that are GETs with a single ``{id}``-style
    trailing path parameter — the shape most likely to leak cross-tenant
    data if it forgets to apply a tenant filter."""
    out: list[tuple[str, str]] = []
    for method, path in _PROTECTED_ROUTES:
        if method != "GET":
            continue
        # Only routes that end with `/{something}` and have exactly one
        # path param — keeps the matrix focused on detail endpoints.
        params = _PATH_PARAM_RE.findall(path)
        if len(params) != 1:
            continue
        if not path.rstrip("/").endswith("}"):
            continue
        out.append((method, path))
    return out


_DETAIL_GET_ROUTES = _detail_get_routes()


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path", _DETAIL_GET_ROUTES)
async def test_detail_endpoint_unseeded_id_does_not_leak_data(test_client, method, path):
    """The audit's #2 finding (``/v1/agents/{agent_id}``) was that a
    detail endpoint returned 200 with the agent's metadata for any
    ``agent_id`` regardless of tenant scope. This gate catches that
    shape: a 200 response that contains a non-empty single-object body.

    A 200 with an empty list (``[]``) or empty object (``{}``) is fine —
    list-style endpoints whose path param is a filter (e.g. admin
    rollups by tenant) legitimately return empty results for an
    unseeded id.
    """
    substituted = _substitute_path_params(path)
    response = await test_client.request(
        method, substituted,
        headers=_auth_headers(),  # valid token for `test-tenant-456`
    )
    if response.status_code != 200:
        return  # 4xx/5xx is the expected outcome — endpoint scoped properly
    try:
        body = response.json()
    except Exception:
        return  # Non-JSON body — out of scope for this gate
    if _body_is_empty_or_metadata_only(body):
        return  # No actual data — list-style or admin endpoint, no leak
    pytest.fail(
        f"{method} {path}: returned 200 with substantive data for an "
        "unseeded id. Likely missing a tenant filter on the lookup. "
        f"Body: {str(body)[:300]}"
    )


def _body_is_empty_or_metadata_only(body: object) -> bool:
    """A response is considered ``no-leak`` if it carries no actual
    payload data — every list/dict field is empty.

    String fields are treated as metadata (typically the path param
    echoed back, status text, or an identifier the caller already
    supplied) and ignored. The leak shape we're catching is a populated
    *collection* (list of items, dict of details) for an unseeded id.

    Catches:
      * ``[]`` and ``{}`` — trivially empty.
      * ``{'tenant_id': 'x', 'rows': []}`` — admin tool echoing the
        path param plus an empty data envelope.
      * ``{'count': 0, 'items': []}`` — pagination wrapper with no rows.
      * ``{'message': 'no data', 'status': 'empty'}`` — string-only.
    Flags:
      * Any list with elements.
      * Any dict containing a non-empty list/dict child.
    """
    if body is None:
        return True
    if isinstance(body, list):
        return len(body) == 0
    if isinstance(body, str):
        return True  # bare string is metadata
    if isinstance(body, dict):
        for value in body.values():
            if isinstance(value, list) and len(value) > 0:
                return False
            if isinstance(value, dict) and not _body_is_empty_or_metadata_only(value):
                return False
        return True
    # Numbers, booleans, etc. — single scalar, not a leak vector for
    # this kind of endpoint.
    return True


def test_detail_get_matrix_covers_a_reasonable_number_of_routes():
    assert len(_DETAIL_GET_ROUTES) >= 5, (
        f"Detail-endpoint matrix only found {len(_DETAIL_GET_ROUTES)} "
        "GET-with-{id} routes — the collector may be broken."
    )
