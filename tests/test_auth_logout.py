"""Logout / refresh-token revocation (remediation Phase 0.1)."""
from __future__ import annotations

import asyncio

import jwt as _jwt

from cyrenza.auth import middleware
from cyrenza.config import get_settings


def _refresh_token(jti: str) -> str:
    s = get_settings()
    return _jwt.encode(
        {"sub": "u1", "tenant_id": "t1", "type": "refresh", "jti": jti},
        s.jwt_secret,
        algorithm=s.jwt_algorithm,
    )


class _FakeRedis:
    def __init__(self, deletes_return: int = 1):
        self.deleted: list[str] = []
        self._ret = deletes_return

    async def delete(self, key: str) -> int:
        self.deleted.append(key)
        return self._ret


def test_logout_revokes_the_refresh_jti():
    r = _FakeRedis(deletes_return=1)
    ok = asyncio.run(middleware.revoke_refresh_token(_refresh_token("J1"), r))
    assert ok is True
    assert r.deleted == ["refresh:J1"]


def test_logout_of_already_revoked_token_is_idempotent():
    r = _FakeRedis(deletes_return=0)  # key already gone
    ok = asyncio.run(middleware.revoke_refresh_token(_refresh_token("J2"), r))
    assert ok is False  # nothing deleted, but no raise
    assert r.deleted == ["refresh:J2"]


def test_logout_tolerates_malformed_token():
    r = _FakeRedis()
    assert asyncio.run(middleware.revoke_refresh_token("not.a.jwt", r)) is False
    assert r.deleted == []  # never touched Redis


def test_logout_rejects_an_access_token():
    # An access token (type != refresh) must not be accepted by logout.
    s = get_settings()
    access = _jwt.encode(
        {"sub": "u1", "tenant_id": "t1", "type": "access", "jti": "A1"},
        s.jwt_secret,
        algorithm=s.jwt_algorithm,
    )
    r = _FakeRedis()
    assert asyncio.run(middleware.revoke_refresh_token(access, r)) is False
    assert r.deleted == []
