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


# --- Access-token kill switch (revoke_all_sessions / _session_revoked) ---

class _FakeRedisKV:
    def __init__(self, store=None):
        self.store = store or {}

    async def get(self, k):
        return self.store.get(k)

    async def setex(self, k, ttl, v):
        self.store[k] = v


def test_session_revoked_rejects_token_issued_before_revocation(monkeypatch):
    monkeypatch.setattr(
        "cyrenza.db.get_redis", lambda: _FakeRedisKV({"sess_revoked_after:u1": "200"})
    )
    assert asyncio.run(middleware._session_revoked("u1", 100)) is True  # before
    assert asyncio.run(middleware._session_revoked("u1", 250)) is False  # after


def test_session_not_revoked_without_marker(monkeypatch):
    monkeypatch.setattr("cyrenza.db.get_redis", lambda: _FakeRedisKV({}))
    assert asyncio.run(middleware._session_revoked("u1", 100)) is False


def test_session_revoked_fails_open_on_redis_error(monkeypatch):
    class _Boom:
        async def get(self, k):
            raise RuntimeError("redis down")

    monkeypatch.setattr("cyrenza.db.get_redis", lambda: _Boom())
    # Fail-open: a Redis error must never block auth.
    assert asyncio.run(middleware._session_revoked("u1", 100)) is False


def test_revoke_all_sessions_sets_marker():
    fake = _FakeRedisKV({})
    asyncio.run(middleware.revoke_all_sessions("u1", fake))
    assert "sess_revoked_after:u1" in fake.store
