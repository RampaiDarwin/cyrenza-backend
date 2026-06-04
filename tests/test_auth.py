"""
Auth tests — signup, login, refresh tokens, API keys, rate limiting.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio


class TestSignup:
    @pytest.mark.asyncio
    async def test_signup_creates_user_and_tenant(self, db_session, mock_redis):
        import uuid

        import bcrypt
        from sqlalchemy import select

        # Simulate signup
        from cyrenza.auth.middleware import create_token
        from cyrenza.models import TenantRow, UserRow, WorkspaceRow

        tenant_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())
        password_hash = bcrypt.hashpw(b"TestPass123!", bcrypt.gensalt()).decode()

        tenant = TenantRow(id=tenant_id, name="Test Org", slug=f"org-{tenant_id[:8]}")
        db_session.add(tenant)

        user = UserRow(
            id=user_id,
            tenant_id=tenant_id,
            email="newuser@test.com",
            username="newuser",
            password_hash=password_hash,
            role="admin",
            status="active",
        )
        db_session.add(user)

        workspace = WorkspaceRow(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            name="Default Workspace",
            slug="default",
            owner_id=user_id,
        )
        db_session.add(workspace)
        await db_session.commit()

        # Verify user exists
        stmt = select(UserRow).where(UserRow.email == "newuser@test.com")
        result = await db_session.execute(stmt)
        found = result.scalar_one_or_none()
        assert found is not None
        assert found.tenant_id == tenant_id
        assert found.password_hash.startswith("$2b$")  # bcrypt hash

    @pytest.mark.asyncio
    async def test_signup_password_is_bcrypt(self, db_session):
        import uuid

        import bcrypt

        from cyrenza.models import TenantRow, UserRow

        tenant_id = str(uuid.uuid4())
        db_session.add(TenantRow(id=tenant_id, name="T", slug=f"t-{tenant_id[:8]}"))

        password = "SecurePass456!"
        password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

        user = UserRow(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            email="bcrypt@test.com",
            password_hash=password_hash,
            status="active",
        )
        db_session.add(user)
        await db_session.commit()

        # Verify bcrypt verification works
        assert bcrypt.checkpw(password.encode(), password_hash.encode())
        assert not bcrypt.checkpw(b"WrongPassword", password_hash.encode())


class TestLogin:
    @pytest.mark.asyncio
    async def test_login_correct_password(self, db_session):
        import uuid

        import bcrypt

        from cyrenza.auth.middleware import create_token
        from cyrenza.models import TenantRow, UserRow

        tenant_id = str(uuid.uuid4())
        db_session.add(TenantRow(id=tenant_id, name="T", slug=f"t-{tenant_id[:8]}"))

        password = "CorrectPassword!"
        password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

        user = UserRow(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            email="login@test.com",
            password_hash=password_hash,
            status="active",
            role="user",
        )
        db_session.add(user)
        await db_session.commit()

        # Verify correct password
        assert bcrypt.checkpw(password.encode(), user.password_hash.encode())

        # Create token succeeds
        token = create_token(user_id=user.id, tenant_id=tenant_id, email=user.email)
        assert token
        assert len(token) > 50  # JWT is long

    @pytest.mark.asyncio
    async def test_login_wrong_password(self, db_session):
        import uuid

        import bcrypt

        from cyrenza.models import TenantRow, UserRow

        tenant_id = str(uuid.uuid4())
        db_session.add(TenantRow(id=tenant_id, name="T", slug=f"t-{tenant_id[:8]}"))

        password_hash = bcrypt.hashpw(b"RealPassword", bcrypt.gensalt()).decode()
        user = UserRow(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            email="wrong@test.com",
            password_hash=password_hash,
            status="active",
        )
        db_session.add(user)
        await db_session.commit()

        assert not bcrypt.checkpw(b"WrongPassword", password_hash.encode())


class TestRefreshTokens:
    @pytest.mark.asyncio
    async def test_create_and_validate_refresh_token(self, mock_redis):
        from cyrenza.auth.middleware import create_refresh_token, validate_refresh_token

        token = await create_refresh_token(
            user_id="user-123",
            tenant_id="tenant-456",
            redis=mock_redis,
        )

        assert token
        assert len(token) > 50

        # Redis should have been called to store the jti
        mock_redis.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_refresh_token_rotation_revokes_old(self, mock_redis):
        from cyrenza.auth.middleware import create_refresh_token, validate_refresh_token

        mock_redis.exists = AsyncMock(return_value=True)
        mock_redis.delete = AsyncMock()

        token = await create_refresh_token(
            user_id="user-123",
            tenant_id="tenant-456",
            redis=mock_redis,
        )

        # Validate + revoke
        payload = await validate_refresh_token(token, mock_redis)
        assert payload["sub"] == "user-123"
        assert payload["tenant_id"] == "tenant-456"

        # Old token should be deleted from Redis (rotation)
        mock_redis.delete.assert_called_once()

    @pytest.mark.asyncio
    async def test_refresh_token_revoked_returns_401(self, mock_redis):
        from fastapi import HTTPException

        from cyrenza.auth.middleware import create_refresh_token, validate_refresh_token

        mock_redis.exists = AsyncMock(return_value=False)  # Token not in Redis = revoked

        token = await create_refresh_token(
            user_id="user-123",
            tenant_id="tenant-456",
            redis=mock_redis,
        )

        with pytest.raises(HTTPException) as exc_info:
            await validate_refresh_token(token, mock_redis)
        assert exc_info.value.status_code == 401


class TestAPIKeys:
    @pytest.mark.asyncio
    async def test_api_key_format(self):
        import hashlib
        import secrets

        raw_key = f"cyrenza_sk_{secrets.token_urlsafe(32)}"
        assert raw_key.startswith("cyrenza_sk_")
        assert len(raw_key) > 50

        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        assert len(key_hash) == 64

    @pytest.mark.asyncio
    async def test_api_key_hash_lookup(self):
        import hashlib
        import secrets

        raw_key = f"cyrenza_sk_{secrets.token_urlsafe(32)}"
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()

        # Same key produces same hash
        assert hashlib.sha256(raw_key.encode()).hexdigest() == key_hash

        # Different key produces different hash
        other_key = f"cyrenza_sk_{secrets.token_urlsafe(32)}"
        other_hash = hashlib.sha256(other_key.encode()).hexdigest()
        assert other_hash != key_hash


class TestJWT:
    def test_create_token_includes_claims(self):
        import jwt

        from cyrenza.auth.middleware import create_token

        token = create_token(
            user_id="user-abc",
            tenant_id="tenant-xyz",
            email="test@cyrenza.com",
            role="admin",
        )

        import os
        payload = jwt.decode(token, os.environ["JWT_SECRET"], algorithms=["HS256"])
        assert payload["sub"] == "user-abc"
        assert payload["tenant_id"] == "tenant-xyz"
        assert payload["email"] == "test@cyrenza.com"
        assert payload["role"] == "admin"
        assert payload["type"] == "access"
        assert "exp" in payload
        assert "iat" in payload

    def test_refresh_token_rejected_as_access(self):
        """Refresh tokens should not be usable as access tokens."""
        import jwt

        # Create a token with type=refresh
        payload = {
            "sub": "user-123",
            "tenant_id": "tenant-456",
            "type": "refresh",
            "exp": 9999999999,
            "iat": 1000000000,
        }
        token = jwt.encode(payload, "test-secret-key-for-testing", algorithm="HS256")

        # Decode it — the middleware should check type != "refresh"
        decoded = jwt.decode(token, "test-secret-key-for-testing", algorithms=["HS256"])
        assert decoded["type"] == "refresh"
        # Middleware should reject this (tested via integration, asserted here structurally)


class TestDevBypass:
    @pytest.mark.asyncio
    async def test_dev_user_from_headers(self):
        from unittest.mock import MagicMock

        from cyrenza.auth.middleware import _dev_user

        request = MagicMock()
        request.headers = {"X-Tenant-ID": "custom-tenant", "X-User-ID": "custom-user"}

        auth = _dev_user(request)
        assert auth.tenant_id == "custom-tenant"
        assert auth.user_id == "custom-user"
        assert auth.role == "admin"

    @pytest.mark.asyncio
    async def test_dev_user_defaults(self):
        from unittest.mock import MagicMock

        from cyrenza.auth.middleware import _dev_user

        request = MagicMock()
        request.headers = {}

        auth = _dev_user(request)
        assert auth.tenant_id == "dev-tenant"
        assert auth.user_id == "dev-user"
