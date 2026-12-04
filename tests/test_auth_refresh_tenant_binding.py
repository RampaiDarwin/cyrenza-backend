"""PR1.A1 — refresh-token tenant binding.

Three regressions for the audit finding that ``/v1/auth/refresh`` was
minting tokens without binding the JWT's ``tenant_id`` to the user
lookup:

  1. A refresh token forged with a foreign ``tenant_id`` (right user_id,
     wrong tenant) is rejected with 401.
  2. A refresh token whose ``tenant_id`` fails the ingress format
     validator is rejected with 401 before any DB read.
  3. A genuine, well-formed refresh token mints a new access token bound
     to the user's real tenant.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import jwt as pyjwt
import pytest
import pytest_asyncio

from tests.conftest import TEST_JWT_SECRET


def _forge_refresh_token(user_id: str, tenant_id: str, jti: str) -> str:
    """Sign a refresh JWT with the test secret. The corresponding JTI
    must be present in Redis for ``validate_refresh_token`` to accept it."""
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "tenant_id": tenant_id,
        "type": "refresh",
        "jti": jti,
        "iat": now,
        "exp": now + timedelta(days=30),
    }
    return pyjwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")


@pytest_asyncio.fixture
async def refresh_test_redis():
    """Redis mock that always reports the JTI as live (i.e. not revoked).
    Patches both the ``cyrenza.db`` source and the ``cyrenza.app_deps``
    re-export so direct calls in routers reach the mock."""
    fake = AsyncMock()
    fake.exists = AsyncMock(return_value=1)
    fake.getdel = AsyncMock(return_value="test-user-123")
    fake.delete = AsyncMock(return_value=1)
    fake.setex = AsyncMock(return_value=True)
    fake.get = AsyncMock(return_value=None)
    fake.set = AsyncMock(return_value=True)
    fake.incr = AsyncMock(return_value=1)
    fake.expire = AsyncMock(return_value=True)
    fake.ping = AsyncMock(return_value=True)

    with patch("cyrenza.db.get_redis", lambda: fake), \
         patch("cyrenza.app_deps.get_redis", lambda: fake), \
         patch("cyrenza.routers.auth.get_redis", lambda: fake, create=False):
        yield fake


@pytest.mark.asyncio
async def test_refresh_with_foreign_tenant_id_rejected(test_client, refresh_test_redis):
    """A refresh token whose tenant_id doesn't match the user's actual
    tenant_id must be rejected with 401."""
    forged = _forge_refresh_token(
        user_id="test-user-123",
        tenant_id="other-tenant-999",  # doesn't match the seeded user's tenant
        jti=str(uuid.uuid4()),
    )

    resp = await test_client.post(
        "/v1/auth/refresh",
        json={"refresh_token": forged},
    )
    assert resp.status_code == 401, resp.text
    assert "tenant" in resp.text.lower(), \
        f"401 must mention tenant mismatch, got: {resp.text}"


@pytest.mark.asyncio
async def test_refresh_with_malformed_tenant_id_rejected(test_client, refresh_test_redis):
    """A refresh token with a tenant_id that fails format validation
    (contains a quote, semicolon, etc.) must be rejected with 401
    before any DB lookup."""
    forged = _forge_refresh_token(
        user_id="test-user-123",
        tenant_id="bad';DROP TABLE users;--",
        jti=str(uuid.uuid4()),
    )

    resp = await test_client.post(
        "/v1/auth/refresh",
        json={"refresh_token": forged},
    )
    assert resp.status_code == 401, resp.text
    assert "format" in resp.text.lower(), \
        f"401 must mention format failure, got: {resp.text}"


@pytest.mark.asyncio
async def test_refresh_with_matching_tenant_id_succeeds(test_client, refresh_test_redis):
    """A refresh token whose tenant_id matches the user's actual
    tenant_id mints a new access token."""
    valid = _forge_refresh_token(
        user_id="test-user-123",
        tenant_id="test-tenant-456",  # matches seeded user
        jti=str(uuid.uuid4()),
    )

    resp = await test_client.post(
        "/v1/auth/refresh",
        json={"refresh_token": valid},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["user_id"] == "test-user-123"
    assert body["tenant_id"] == "test-tenant-456"
    assert body["access_token"]
    assert body["refresh_token"]
