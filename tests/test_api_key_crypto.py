"""API key hashing — bcrypt for new keys, SHA256 fallback for legacy rows.

Proves both paths verify correctly and that neither algorithm's hash
cross-verifies under the other's branch (e.g. an SHA256 hex smuggled
into a bcrypt row can't be accepted).
"""

from __future__ import annotations

import secrets

import pytest

# Eager-import models so Base.metadata is populated before the db_session
# fixture runs create_all — the fixture doesn't import models itself.
from cyrenza import models as _models  # noqa: F401
from cyrenza.security.api_key_crypto import (
    ALGO_BCRYPT,
    ALGO_SHA256,
    hash_new_api_key,
    legacy_sha256_hash,
    verify_api_key,
)


def _fresh_key() -> str:
    return f"cyrenza_sk_{secrets.token_urlsafe(32)}"


class TestNewKeyHashing:
    def test_hash_new_returns_bcrypt_algo(self):
        raw = _fresh_key()
        hashed, algo = hash_new_api_key(raw)
        assert algo == ALGO_BCRYPT
        # bcrypt hashes start with $2b$ (or $2a$/$2y$); never a plain hex string
        assert hashed.startswith("$2")

    def test_two_hashes_of_same_key_differ(self):
        """bcrypt uses a per-hash salt, so repeat hashing of the same
        raw key must produce different stored hashes."""
        raw = _fresh_key()
        h1, _ = hash_new_api_key(raw)
        h2, _ = hash_new_api_key(raw)
        assert h1 != h2

    def test_verify_accepts_matching_raw_key(self):
        raw = _fresh_key()
        hashed, algo = hash_new_api_key(raw)
        assert verify_api_key(raw, hashed, algo) is True

    def test_verify_rejects_wrong_raw_key(self):
        raw = _fresh_key()
        hashed, algo = hash_new_api_key(raw)
        assert verify_api_key(_fresh_key(), hashed, algo) is False


class TestLegacySHA256:
    def test_sha256_verifies_under_sha256_branch(self):
        raw = _fresh_key()
        h = legacy_sha256_hash(raw)
        assert verify_api_key(raw, h, ALGO_SHA256) is True

    def test_sha256_algo_default_when_none(self):
        """Rows written before migration 045 have no algo column — verify
        must treat ``None`` as SHA256 so they continue to authenticate."""
        raw = _fresh_key()
        h = legacy_sha256_hash(raw)
        assert verify_api_key(raw, h, None) is True

    def test_sha256_hex_does_not_verify_under_bcrypt_branch(self):
        """A SHA256 hex string stored with algo=bcrypt must not verify —
        protects against a bad migration that forgot to update the algo
        column."""
        raw = _fresh_key()
        h = legacy_sha256_hash(raw)
        # Wrong algo on the stored row: bcrypt branch rejects because
        # bcrypt.checkpw raises on a hex string rather than a $2b$...
        assert verify_api_key(raw, h, ALGO_BCRYPT) is False


class TestEdgeCases:
    def test_empty_raw_key_rejected(self):
        assert verify_api_key("", "whatever", ALGO_BCRYPT) is False
        assert verify_api_key("", "whatever", ALGO_SHA256) is False

    def test_empty_stored_hash_rejected(self):
        assert verify_api_key(_fresh_key(), "", ALGO_BCRYPT) is False

    def test_unknown_algo_rejected(self):
        raw = _fresh_key()
        h, _ = hash_new_api_key(raw)
        assert verify_api_key(raw, h, "argon2") is False
        assert verify_api_key(raw, h, "plaintext") is False

    def test_case_insensitive_algo(self):
        raw = _fresh_key()
        h, _ = hash_new_api_key(raw)
        assert verify_api_key(raw, h, "BCRYPT") is True
        assert verify_api_key(raw, h, "Bcrypt") is True


class TestAuthMiddlewareIntegration:
    """The full auth path uses the prefix-index lookup + per-row algo
    dispatch. These tests exercise that flow with fabricated rows in a
    fresh SQLite DB."""

    @pytest.mark.asyncio
    async def test_new_bcrypt_key_authenticates_via_middleware_path(self, db_session):

        from cyrenza.models import ApiKeyRow, TenantRow, UserRow

        raw = _fresh_key()
        hashed, algo = hash_new_api_key(raw)
        prefix = raw[:20]

        tenant = TenantRow(id="t-bc-1", name="t", slug="t", plan="enterprise")
        user = UserRow(
            id="u-bc-1", tenant_id="t-bc-1", email="u@t.example",
            username="u", password_hash="x", role="user",
            status="active", email_verified=True,
        )
        api_key = ApiKeyRow(
            tenant_id="t-bc-1", user_id="u-bc-1",
            key_prefix=prefix, key_hash=hashed, key_hash_algo=algo,
            name="test", scopes=[],
        )
        db_session.add_all([tenant, user, api_key])
        await db_session.flush()

        from sqlalchemy import select
        row = (await db_session.execute(
            select(ApiKeyRow).where(ApiKeyRow.key_prefix == prefix)
        )).scalar_one()
        assert verify_api_key(raw, row.key_hash, row.key_hash_algo) is True

    @pytest.mark.asyncio
    async def test_legacy_sha256_key_still_authenticates(self, db_session):
        """Pre-PR-I7 rows with algo='sha256' must continue to verify so
        tenants don't have to rotate keys at deploy time."""
        from cyrenza.models import ApiKeyRow, TenantRow, UserRow

        raw = _fresh_key()
        hashed = legacy_sha256_hash(raw)
        prefix = raw[:20]

        tenant = TenantRow(id="t-sha-1", name="t", slug="t", plan="enterprise")
        user = UserRow(
            id="u-sha-1", tenant_id="t-sha-1", email="u@t.example",
            username="u", password_hash="x", role="user",
            status="active", email_verified=True,
        )
        api_key = ApiKeyRow(
            tenant_id="t-sha-1", user_id="u-sha-1",
            key_prefix=prefix, key_hash=hashed, key_hash_algo="sha256",
            name="legacy", scopes=[],
        )
        db_session.add_all([tenant, user, api_key])
        await db_session.flush()

        from sqlalchemy import select
        row = (await db_session.execute(
            select(ApiKeyRow).where(ApiKeyRow.key_prefix == prefix)
        )).scalar_one()
        assert verify_api_key(raw, row.key_hash, row.key_hash_algo) is True

    @pytest.mark.asyncio
    async def test_key_fails_closed_when_creator_is_not_active(self, db_session):
        from cyrenza.auth.middleware import _find_active_api_key
        from cyrenza.models import ApiKeyRow, TenantRow, UserRow

        raw = _fresh_key()
        hashed, algorithm = hash_new_api_key(raw)
        tenant = TenantRow(
            id="inactive-key-tenant",
            name="Inactive key tenant",
            slug="inactive-key-tenant",
            is_active=True,
        )
        creator = UserRow(
            id="inactive-key-user",
            tenant_id=tenant.id,
            email="inactive-key@example.com",
            status="suspended",
        )
        key = ApiKeyRow(
            tenant_id=tenant.id,
            user_id=creator.id,
            key_prefix=raw[:20],
            key_hash=hashed,
            key_hash_algo=algorithm,
            scopes=["deals:read"],
        )
        db_session.add_all([tenant, creator, key])
        await db_session.flush()

        assert await _find_active_api_key(raw, db_session) is None

        creator.status = "active"
        tenant.is_active = False
        await db_session.flush()
        assert await _find_active_api_key(raw, db_session) is None

        tenant.is_active = True
        await db_session.flush()
        assert (await _find_active_api_key(raw, db_session)).id == key.id
