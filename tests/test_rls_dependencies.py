"""Coverage for the ``require_tenant_context`` router-level dep."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from cyrenza.auth.middleware import AuthContext
from cyrenza.security.rls_dependencies import require_tenant_context


@pytest.mark.asyncio
async def test_valid_tenant_passes():
    auth = AuthContext(user_id="u1", tenant_id="valid-tenant-1")
    result = await require_tenant_context(auth=auth)
    assert result is auth


@pytest.mark.asyncio
async def test_valid_uuid_tenant_passes():
    auth = AuthContext(user_id="u1", tenant_id="123e4567-e89b-12d3-a456-426614174000")
    result = await require_tenant_context(auth=auth)
    assert result is auth


@pytest.mark.asyncio
async def test_empty_tenant_rejected():
    auth = AuthContext(user_id="u1", tenant_id="")
    with pytest.raises(HTTPException) as exc:
        await require_tenant_context(auth=auth)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_malformed_tenant_rejected():
    # Contains SQL-injection style chars — rejected before reaching the DB.
    auth = AuthContext(user_id="u1", tenant_id="tenant'; DROP TABLE users; --")
    with pytest.raises(HTTPException) as exc:
        await require_tenant_context(auth=auth)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_overlong_tenant_rejected():
    auth = AuthContext(user_id="u1", tenant_id="a" * 200)
    with pytest.raises(HTTPException) as exc:
        await require_tenant_context(auth=auth)
    assert exc.value.status_code == 401
