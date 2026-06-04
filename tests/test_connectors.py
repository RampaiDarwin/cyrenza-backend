"""
Tests for the connector framework: base classes, registry, crypto, sync engine,
OAuth state management, and store_and_ingest helper.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.connectors.base import (
    BaseConnector,
    ConnectionStatus,
    ConnectorContext,
    ConnectorResource,
    SyncOptions,
    SyncResult,
)
from cyrenza.connectors.crypto import decrypt_credentials, encrypt_credentials, generate_encryption_key
from cyrenza.exceptions import ConnectorError

# ---------------------------------------------------------------------------
# Stub connector for testing
# ---------------------------------------------------------------------------


class _StubConnector(BaseConnector):
    @property
    def connector_type(self) -> str:
        return "stub"

    @property
    def display_name(self) -> str:
        return "Stub Connector"

    @property
    def auth_method(self) -> str:
        return "api_key"

    @property
    def industries(self) -> list[str]:
        return ["finance"]

    async def authenticate(self, credentials: dict, ctx: ConnectorContext) -> bool:
        return credentials.get("api_key") == "valid-key"

    async def test_connection(self, ctx: ConnectorContext) -> ConnectionStatus:
        return ConnectionStatus(connected=True, message="OK")

    async def list_resources(self, ctx: ConnectorContext) -> list[ConnectorResource]:
        return [
            ConnectorResource(resource_id="report-1", name="Trial Balance", resource_type="report"),
        ]

    async def sync(self, ctx: ConnectorContext, options: SyncOptions) -> SyncResult:
        return SyncResult(files_synced=3, files_failed=0, total_bytes=15000)


def _make_ctx(**overrides) -> ConnectorContext:
    defaults = {
        "tenant_id": "t-1",
        "workspace_id": "ws-1",
        "user_id": "u-1",
        "db": AsyncMock(),
        "redis": AsyncMock(),
        "encryption_key": generate_encryption_key(),
    }
    defaults.update(overrides)
    return ConnectorContext(**defaults)


# ---------------------------------------------------------------------------
# Crypto tests
# ---------------------------------------------------------------------------


class TestCredentialEncryption:
    """PR-F1 widened the encrypt_credentials return to a 3-tuple
    (ciphertext, dek_wrapped, key_version). The keyword-only
    dek_wrapped + key_version on decrypt route to envelope vs
    legacy. These tests pin the round-trip on both paths."""

    def test_encrypt_decrypt_roundtrip_envelope(self, monkeypatch):
        key = generate_encryption_key()
        data = {"access_token": "abc123", "refresh_token": "xyz789"}

        # Stub settings so the envelope registry sees the test key as v1.
        class _S:
            connector_encryption_key = key
            connector_encryption_keks_extra = []
            connector_encryption_active_version = 1
        monkeypatch.setattr("cyrenza.config.get_settings", lambda: _S)

        encrypted, dek_wrapped, version = encrypt_credentials(data, key)
        assert version == 1
        assert dek_wrapped is not None
        decrypted = decrypt_credentials(
            encrypted, key,
            dek_wrapped=dek_wrapped, key_version=version,
        )
        assert decrypted == data

    def test_encrypt_decrypt_roundtrip_legacy(self, monkeypatch):
        key = generate_encryption_key()
        data = {"access_token": "abc123", "refresh_token": "xyz789"}

        # Disable envelope so the write returns legacy shape.
        class _S:
            connector_encryption_key = key
            connector_encryption_keks_extra = []
            connector_encryption_active_version = 0
        monkeypatch.setattr("cyrenza.config.get_settings", lambda: _S)

        encrypted, dek_wrapped, version = encrypt_credentials(data, key)
        assert dek_wrapped is None
        assert version is None
        decrypted = decrypt_credentials(encrypted, key)
        assert decrypted == data

    def test_encrypted_is_not_plaintext(self, monkeypatch):
        key = generate_encryption_key()
        data = {"api_key": "secret-key-value"}

        class _S:
            connector_encryption_key = key
            connector_encryption_keks_extra = []
            connector_encryption_active_version = 1
        monkeypatch.setattr("cyrenza.config.get_settings", lambda: _S)

        encrypted, _, _ = encrypt_credentials(data, key)
        assert "secret-key-value" not in encrypted

    def test_wrong_key_raises(self, monkeypatch):
        """In legacy mode (active_version=0), decrypting with a
        different KEK raises the existing 'key may have been rotated'
        ConnectorError."""
        key1 = generate_encryption_key()
        key2 = generate_encryption_key()
        data = {"token": "abc"}

        class _S:
            connector_encryption_key = key1
            connector_encryption_keks_extra = []
            connector_encryption_active_version = 0
        monkeypatch.setattr("cyrenza.config.get_settings", lambda: _S)

        encrypted, _, _ = encrypt_credentials(data, key1)
        with pytest.raises(ConnectorError, match="decrypt"):
            decrypt_credentials(encrypted, key2)

    def test_empty_key_raises(self):
        with pytest.raises(ConnectorError):
            encrypt_credentials({"a": "b"}, "")

    def test_generate_key_format(self):
        key = generate_encryption_key()
        assert isinstance(key, str)
        assert len(key) == 44  # Fernet keys are 44 chars base64


# ---------------------------------------------------------------------------
# BaseConnector tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestBaseConnector:

    async def test_stub_connector_properties(self):
        c = _StubConnector()
        assert c.connector_type == "stub"
        assert c.display_name == "Stub Connector"
        assert c.auth_method == "api_key"
        assert c.industries == ["finance"]

    async def test_authenticate_valid(self):
        c = _StubConnector()
        ctx = _make_ctx()
        assert await c.authenticate({"api_key": "valid-key"}, ctx) is True

    async def test_authenticate_invalid(self):
        c = _StubConnector()
        ctx = _make_ctx()
        assert await c.authenticate({"api_key": "wrong"}, ctx) is False

    async def test_sync_returns_result(self):
        c = _StubConnector()
        ctx = _make_ctx()
        result = await c.sync(ctx, SyncOptions())
        assert result.files_synced == 3
        assert result.status == "success"

    async def test_list_resources(self):
        c = _StubConnector()
        ctx = _make_ctx()
        resources = await c.list_resources(ctx)
        assert len(resources) == 1
        assert resources[0].name == "Trial Balance"

    async def test_sync_result_status_logic(self):
        assert SyncResult(files_synced=5, files_failed=0).status == "success"
        assert SyncResult(files_synced=0, files_failed=3).status == "failed"
        assert SyncResult(files_synced=3, files_failed=2).status == "partial"

    async def test_oauth_config_default_none(self):
        c = _StubConnector()
        assert c.get_oauth_config() is None


# ---------------------------------------------------------------------------
# Registry tests
# ---------------------------------------------------------------------------


class TestConnectorRegistry:

    def test_register_and_lookup(self):
        from cyrenza.connectors.registry import ConnectorRegistry
        reg = ConnectorRegistry()
        reg.register(_StubConnector)
        assert reg.get("stub") is _StubConnector
        assert reg.get("nonexistent") is None

    def test_instantiate(self):
        from cyrenza.connectors.registry import ConnectorRegistry
        reg = ConnectorRegistry()
        reg.register(_StubConnector)
        instance = reg.instantiate("stub")
        assert isinstance(instance, _StubConnector)

    def test_list_available(self):
        from cyrenza.connectors.registry import ConnectorRegistry
        reg = ConnectorRegistry()
        reg.register(_StubConnector)
        available = reg.list_available()
        assert len(available) == 1
        assert available[0]["connector_type"] == "stub"

    def test_list_for_industry(self):
        from cyrenza.connectors.registry import ConnectorRegistry
        reg = ConnectorRegistry()
        reg.register(_StubConnector)
        assert len(reg.list_for_industry("finance")) == 1
        assert len(reg.list_for_industry("legal")) == 0

    def test_global_registry_loads(self):
        from cyrenza.connectors.registry import get_connector_registry
        reg = get_connector_registry()
        assert reg.count >= 1  # At least the built-in connectors


# ---------------------------------------------------------------------------
# OAuth state tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestOAuthState:

    async def test_generate_and_validate(self):
        from cyrenza.connectors.oauth import generate_oauth_state, validate_oauth_state

        mock_redis = AsyncMock()
        stored = {}

        async def mock_set(key, value, ex=None):
            stored[key] = value
            return True

        async def mock_get(key):
            return stored.get(key)

        async def mock_delete(key):
            stored.pop(key, None)

        mock_redis.set = mock_set
        mock_redis.get = mock_get
        mock_redis.delete = mock_delete

        state = await generate_oauth_state("t-1", "u-1", "quickbooks", "ws-1", mock_redis)
        assert isinstance(state, str)
        assert len(state) > 20

        context = await validate_oauth_state(state, mock_redis)
        assert context["tenant_id"] == "t-1"
        assert context["connector_type"] == "quickbooks"

    async def test_state_is_one_time_use(self):
        from cyrenza.connectors.oauth import generate_oauth_state, validate_oauth_state

        mock_redis = AsyncMock()
        stored = {}

        async def mock_set(key, value, ex=None):
            stored[key] = value

        async def mock_get(key):
            return stored.get(key)

        async def mock_delete(key):
            stored.pop(key, None)

        mock_redis.set = mock_set
        mock_redis.get = mock_get
        mock_redis.delete = mock_delete

        state = await generate_oauth_state("t-1", "u-1", "clio", "ws-1", mock_redis)
        await validate_oauth_state(state, mock_redis)

        # Second use should fail
        with pytest.raises(ConnectorError, match="expired"):
            await validate_oauth_state(state, mock_redis)


# ---------------------------------------------------------------------------
# Adapter registry tests
# ---------------------------------------------------------------------------


class TestAdapterRegistry:

    def test_global_adapter_registry_loads(self):
        from cyrenza.adapters.registry import get_adapter_registry
        reg = get_adapter_registry()
        assert reg.count >= 1
