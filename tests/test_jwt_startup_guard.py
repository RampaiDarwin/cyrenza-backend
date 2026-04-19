"""Production startup guard for security-sensitive secrets.

assert_production_secrets_configured() refuses to start the service in
production if the JWT secret is a known placeholder, too short, or the
connector encryption key is empty.

In dev/test, the function is a no-op so existing workflows keep running
against the default secrets.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from cyrenza.security.secret_guard import (
    _KNOWN_INSECURE_JWT_SECRETS,
    _MIN_JWT_SECRET_LENGTH,
    assert_production_secrets_configured,
)


@dataclass
class _FakeSettings:
    environment: str = "production"
    jwt_secret: str = "x" * 64
    connector_encryption_key: str = "valid-fernet-key-base64"


class TestNoOpOutsideProduction:
    @pytest.mark.parametrize("env", ["development", "test", "staging", ""])
    def test_returns_silently(self, env):
        s = _FakeSettings(environment=env, jwt_secret="", connector_encryption_key="")
        assert_production_secrets_configured(s)


class TestProductionRejectsInsecureJWT:
    @pytest.mark.parametrize("bad", sorted(_KNOWN_INSECURE_JWT_SECRETS))
    def test_rejects_known_placeholder(self, bad):
        s = _FakeSettings(jwt_secret=bad)
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "JWT_SECRET" in str(exc.value)

    def test_rejects_short_secret(self):
        # 31 chars — one short of the threshold but not in the known-bad list
        s = _FakeSettings(jwt_secret="a" * (_MIN_JWT_SECRET_LENGTH - 1))
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "shorter than" in str(exc.value)

    def test_accepts_strong_random_secret(self):
        s = _FakeSettings(jwt_secret="z" * _MIN_JWT_SECRET_LENGTH)
        assert_production_secrets_configured(s)


class TestProductionRequiresFernetKey:
    def test_rejects_empty_connector_key(self):
        s = _FakeSettings(connector_encryption_key="")
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "CONNECTOR_ENCRYPTION_KEY" in str(exc.value)

    def test_accepts_any_non_empty_connector_key(self):
        # The guard checks presence, not Fernet validity — Fernet itself
        # raises on a malformed key when encryption is first attempted.
        s = _FakeSettings(connector_encryption_key="not-a-real-fernet-key")
        assert_production_secrets_configured(s)


class TestAggregatedFailureMessage:
    def test_lists_all_failures(self):
        """Both JWT and connector failures should appear in one error message."""
        s = _FakeSettings(jwt_secret="", connector_encryption_key="")
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        msg = str(exc.value)
        assert "JWT_SECRET" in msg
        assert "CONNECTOR_ENCRYPTION_KEY" in msg


class TestRealSettingsObjectIntegration:
    """Smoke test: the guard accepts a real Settings object."""

    def test_dev_settings_pass_silently(self):
        from cyrenza.config import get_settings
        s = get_settings()
        # Test environment is not "production", so the guard is a no-op.
        assert_production_secrets_configured(s)
