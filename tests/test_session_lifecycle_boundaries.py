"""Local token rotation, revocation and password change fail safely."""
from __future__ import annotations

import asyncio
import os
import uuid
from unittest.mock import AsyncMock

import jwt
import pytest
from fastapi import HTTPException

from cyrenza.auth.middleware import (
    REFRESH_TOKEN_TTL_DAYS,
    _session_revoked,
    create_refresh_token,
    create_token,
    revoke_all_sessions,
    validate_refresh_token,
)
from cyrenza.config import get_settings


@pytest.mark.asyncio
async def test_password_does_not_change_when_revocation_is_unavailable(test_client, monkeypatch):
    from cyrenza.models import UserRow
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        original = (await db.get(UserRow, "test-user-123")).password_hash
    monkeypatch.setattr("cyrenza.auth.middleware.revoke_all_sessions",
        AsyncMock(side_effect=ConnectionError("controlled revocation outage")))
    response = await test_client.post("/v1/users/me/change-password", headers=auth_headers(),
        json={"current_password": "TestPass123!", "new_password": "NewPassword123!"})
    assert response.status_code == 503, response.text
    async with factory() as db:
        assert (await db.get(UserRow, "test-user-123")).password_hash == original


@pytest.mark.asyncio
async def test_revocation_covers_equal_timestamp_and_rejects_unknown_state():
    cache = AsyncMock()
    cache.get.return_value = "100.25"
    assert await _session_revoked("user", 100.25, redis=cache)
    assert not await _session_revoked("user", 100.26, redis=cache)
    assert await _session_revoked("user", None, redis=cache)
    cache.get.side_effect = ConnectionError("controlled outage")
    with pytest.raises(HTTPException) as error:
        await _session_revoked("user", 100, redis=cache)
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_refresh_token_cannot_use_another_users_stored_ticket():
    cache = AsyncMock()
    cache.get.return_value = None
    cache.getdel.return_value = "another-user"
    token = await create_refresh_token("first-user", "firm", cache)
    with pytest.raises(HTTPException) as error:
        await validate_refresh_token(token, cache)
    assert error.value.status_code == 401


@pytest.mark.real_redis
@pytest.mark.asyncio
async def test_real_redis_refresh_single_use_and_all_session_revocation():
    from redis.asyncio import Redis

    url = os.getenv("CYRENZA_TEST_REDIS_URL")
    if not url:
        pytest.skip("Explicit test Redis URL is required")
    cache = Redis.from_url(url, decode_responses=True)
    user = "session-proof-" + uuid.uuid4().hex
    marker = f"sess_revoked_after:{user}"
    tokens = []
    settings = get_settings()
    try:
        first = await create_refresh_token(user, "controlled-firm", cache)
        tokens.append(first)
        async def rotate():
            try:
                await validate_refresh_token(first, cache)
                return True
            except HTTPException as error:
                assert error.status_code == 401
                return False
        assert sum(await asyncio.gather(*(rotate() for _ in range(12)))) == 1
        pending = await create_refresh_token(user, "controlled-firm", cache)
        tokens.append(pending)
        access = create_token(user, "controlled-firm")
        await revoke_all_sessions(user, cache)
        assert await cache.ttl(marker) > REFRESH_TOKEN_TTL_DAYS * 86400 - 10
        with pytest.raises(HTTPException):
            await validate_refresh_token(pending, cache)
        claims = jwt.decode(access, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        assert await _session_revoked(user, claims["iat"], redis=cache)
        fresh = await create_refresh_token(user, "controlled-firm", cache)
        tokens.append(fresh)
        assert (await validate_refresh_token(fresh, cache))["sub"] == user
    finally:
        keys = [marker]
        for token in tokens:
            claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
            keys.append(f"refresh:{claims['jti']}")
        await cache.delete(*keys)  # Only this test's unique keys, never FLUSHDB.
        await cache.aclose()
