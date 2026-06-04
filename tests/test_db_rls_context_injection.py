"""Format validation for tenant_id at every ingress.

Confirms:
  * The ``validate_tenant_id`` helper accepts UUIDs and slug-style IDs and
    rejects every byte that could break the parameterised ``set_config``
    call in cyrenza.db or smuggle SQL.
  * The auth middleware paths (JWT, API key, dev header) reject malformed
    tenant_ids with 401 instead of letting them propagate to the DB.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi import HTTPException

from cyrenza.exceptions import InvalidTenantIDError
from cyrenza.security.tenant_id_format import (
    is_valid_tenant_id,
    validate_tenant_id,
)
from datetime import UTC


class TestValidateTenantIDAccepts:
    def test_accepts_uuid_v4(self):
        u = str(uuid.uuid4())
        assert validate_tenant_id(u) == u

    def test_accepts_slug_with_hyphen(self):
        assert validate_tenant_id("dev-tenant") == "dev-tenant"

    def test_accepts_slug_with_underscore(self):
        assert validate_tenant_id("test_tenant_456") == "test_tenant_456"

    def test_accepts_alphanumeric(self):
        assert validate_tenant_id("Tenant123") == "Tenant123"

    def test_accepts_max_length(self):
        s = "a" * 64
        assert validate_tenant_id(s) == s


class TestValidateTenantIDRejects:
    @pytest.mark.parametrize("bad", [
        "",                                # empty
        "a" * 65,                          # too long
        "tenant'; DROP TABLE users; --",   # classic injection
        "tenant\\x00",                     # null byte
        "tenant\nname",                    # newline
        "tenant name",                     # space
        "tenant/name",                     # slash
        "tenant.name",                     # dot
        "tenant<script>",                  # angle bracket
        "tenant'or'1'='1",                 # SQL boolean
        "tenant\\",                        # backslash
        "tenant;DELETE",                   # semicolon
        "tenant%20name",                   # percent-encoded
        "tenant\x00",                      # actual NUL byte
        "tenant\t",                        # tab
        "tenant\u202etest",                # bidi override
        "tenant\u200btest",                # zero-width space
    ])
    def test_rejects_malformed_string(self, bad):
        with pytest.raises(InvalidTenantIDError):
            validate_tenant_id(bad)

    @pytest.mark.parametrize("bad", [None, 123, 1.5, [], {}, b"bytes"])
    def test_rejects_non_string(self, bad):
        with pytest.raises(InvalidTenantIDError):
            validate_tenant_id(bad)

    def test_is_valid_returns_false_for_bad(self):
        assert is_valid_tenant_id("tenant'; DROP") is False

    def test_is_valid_returns_true_for_good(self):
        assert is_valid_tenant_id("dev-tenant") is True


class TestMiddlewareRejectsBadTenantID:
    @pytest.mark.asyncio
    async def test_jwt_with_bad_tenant_id_returns_401(self):
        """A token whose tenant_id claim is malformed must be rejected."""
        from datetime import datetime, timedelta, timezone
        from unittest.mock import MagicMock

        import jwt as pyjwt
        from fastapi.security import HTTPAuthorizationCredentials

        from cyrenza.auth.middleware import get_current_user
        from cyrenza.config import get_settings

        settings = get_settings()
        bad_token = pyjwt.encode(
            {
                "sub": "user-1",
                "tenant_id": "tenant'; DROP TABLE users; --",
                "exp": datetime.now(UTC) + timedelta(minutes=5),
            },
            settings.jwt_secret,
            algorithm=settings.jwt_algorithm,
        )

        request = MagicMock()
        request.url.path = "/v1/conversations"
        request.state = MagicMock()
        request.state.request_id = "test-req"

        creds = HTTPAuthorizationCredentials(
            scheme="Bearer", credentials=bad_token,
        )

        with pytest.raises(HTTPException) as exc:
            await get_current_user(request, creds)
        assert exc.value.status_code == 401
        assert "tenant_id" in exc.value.detail.lower()

    def test_dev_header_with_bad_tenant_id_returns_401(self):
        """Dev-mode X-Tenant-ID header must also pass format validation."""
        from unittest.mock import MagicMock

        from cyrenza.auth.middleware import _dev_user

        request = MagicMock()
        request.headers = {"X-Tenant-ID": "tenant'; --"}

        with pytest.raises(HTTPException) as exc:
            _dev_user(request)
        assert exc.value.status_code == 401
