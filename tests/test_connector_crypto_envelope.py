"""PR-F1 — connector credential envelope encryption.

The legacy single-KEK path wrapped credentials directly with the
global ``settings.connector_encryption_key`` — rotating that key
required decrypting + re-encrypting every row, and a leaked KEK
exposed every tenant's credentials at once.

The envelope path generates a per-row DEK, wraps the credentials with
the DEK, and wraps the DEK with the active KEK. Rotation re-wraps
DEKs only — credentials never move. A leaked KEK exposes only the
DEKs (which are themselves single-use random keys), bounding blast
radius.

Tests:
  * Envelope round-trip: encrypt then decrypt returns the original.
  * Legacy round-trip: with active_version=0, encrypt returns
    (ct, None, None); decrypt with key_version=None resolves via
    the legacy single-KEK path.
  * Cross-version: rows wrapped at v1 still decrypt after v2 KEK is
    added to the registry.
  * Unknown version: decrypt raises ConnectorError with a clear
    message when the KEK version isn't in the registry.
  * Tampered ciphertext: decrypt raises ConnectorError.
  * Tampered dek_wrapped: decrypt raises ConnectorError.
  * Inconsistent state: key_version set without dek_wrapped raises.
  * rewrap_dek: re-wrap from v1 to v2 leaves credentials_encrypted
    untouched and returns a new dek_wrapped that decrypts via v2.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from cryptography.fernet import Fernet

from cyrenza.connectors.crypto import decrypt_credentials, encrypt_credentials
from cyrenza.connectors.crypto_envelope import (
    KEKRegistry,
    decrypt_credentials_envelope,
    encrypt_credentials_envelope,
    load_kek_registry,
    rewrap_dek,
)
from cyrenza.exceptions import ConnectorError


def _kek() -> str:
    return Fernet.generate_key().decode()


# ---------------------------------------------------------------------------
# Envelope round-trip
# ---------------------------------------------------------------------------


def test_envelope_round_trip_returns_original_dict():
    registry = KEKRegistry(keys={1: _kek()}, active_version=1)
    creds = {"access_token": "atk_xyz", "refresh_token": "rtk_abc", "scope": "read"}

    ct, dek_wrapped, version = encrypt_credentials_envelope(creds, registry)
    assert version == 1
    assert ct and dek_wrapped

    decrypted = decrypt_credentials_envelope(
        credentials_encrypted=ct,
        dek_wrapped=dek_wrapped,
        key_version=version,
        registry=registry,
    )
    assert decrypted == creds


def test_envelope_disabled_raises_when_called_directly():
    registry = KEKRegistry(keys={1: _kek()}, active_version=0)
    with pytest.raises(ConnectorError, match="disabled"):
        encrypt_credentials_envelope({"k": "v"}, registry)


# ---------------------------------------------------------------------------
# Cross-version reads + rotation
# ---------------------------------------------------------------------------


def test_v1_row_decrypts_after_v2_added_to_registry():
    """Operator added v2 to the registry but hasn't rotated yet —
    every existing v1 row must continue to decrypt."""
    v1 = _kek()
    v2 = _kek()
    registry_pre = KEKRegistry(keys={1: v1}, active_version=1)
    creds = {"k": "v"}
    ct, dek_wrapped, version = encrypt_credentials_envelope(creds, registry_pre)

    # Operator deploys with v2 in the registry, active still v1.
    registry_post = KEKRegistry(keys={1: v1, 2: v2}, active_version=1)
    decrypted = decrypt_credentials_envelope(
        credentials_encrypted=ct,
        dek_wrapped=dek_wrapped,
        key_version=version,
        registry=registry_post,
    )
    assert decrypted == creds


def test_rewrap_dek_leaves_ciphertext_untouched():
    v1 = _kek()
    v2 = _kek()
    registry = KEKRegistry(keys={1: v1, 2: v2}, active_version=1)
    creds = {"token": "abc"}
    ct, dek_wrapped, _ = encrypt_credentials_envelope(creds, registry)

    new_dek_wrapped, new_version = rewrap_dek(
        dek_wrapped=dek_wrapped, from_version=1, to_version=2,
        registry=registry,
    )
    assert new_version == 2
    assert new_dek_wrapped != dek_wrapped

    # Credentials still decrypt via the new wrapper at v2.
    decrypted = decrypt_credentials_envelope(
        credentials_encrypted=ct,  # unchanged
        dek_wrapped=new_dek_wrapped,
        key_version=2,
        registry=registry,
    )
    assert decrypted == creds


def test_rewrap_dek_same_version_is_a_noop():
    registry = KEKRegistry(keys={1: _kek()}, active_version=1)
    _, dek_wrapped, _ = encrypt_credentials_envelope({"k": "v"}, registry)
    out, version = rewrap_dek(
        dek_wrapped=dek_wrapped, from_version=1, to_version=1,
        registry=registry,
    )
    assert out == dek_wrapped
    assert version == 1


# ---------------------------------------------------------------------------
# Failure modes
# ---------------------------------------------------------------------------


def test_unknown_key_version_raises_clear_error():
    registry = KEKRegistry(keys={1: _kek()}, active_version=1)
    ct, dek_wrapped, _ = encrypt_credentials_envelope({"k": "v"}, registry)
    with pytest.raises(ConnectorError, match="Unknown KEK version 7"):
        decrypt_credentials_envelope(
            credentials_encrypted=ct,
            dek_wrapped=dek_wrapped,
            key_version=7,
            registry=registry,
        )


def test_tampered_dek_wrapped_raises():
    registry = KEKRegistry(keys={1: _kek()}, active_version=1)
    ct, dek_wrapped, version = encrypt_credentials_envelope({"k": "v"}, registry)
    bad = dek_wrapped[:-3] + ("AAA" if dek_wrapped[-3:] != "AAA" else "BBB")
    with pytest.raises(ConnectorError, match="DEK unwrap failed"):
        decrypt_credentials_envelope(
            credentials_encrypted=ct,
            dek_wrapped=bad,
            key_version=version,
            registry=registry,
        )


def test_tampered_credentials_raises():
    registry = KEKRegistry(keys={1: _kek()}, active_version=1)
    ct, dek_wrapped, version = encrypt_credentials_envelope({"k": "v"}, registry)
    bad_ct = ct[:-3] + ("AAA" if ct[-3:] != "AAA" else "BBB")
    with pytest.raises(ConnectorError, match="Credentials decrypt failed"):
        decrypt_credentials_envelope(
            credentials_encrypted=bad_ct,
            dek_wrapped=dek_wrapped,
            key_version=version,
            registry=registry,
        )


def test_decrypt_credentials_inconsistent_envelope_state_raises():
    """If a row has key_version set but dek_wrapped is missing,
    that's a corrupt write — fail loud, not silently."""
    with pytest.raises(ConnectorError, match="inconsistent envelope state"):
        decrypt_credentials(
            "ciphertext", "key",
            dek_wrapped=None, key_version=1,
        )


# ---------------------------------------------------------------------------
# crypto.py dual-path dispatch
# ---------------------------------------------------------------------------


def test_crypto_encrypt_envelope_path_returns_three_values():
    kek = _kek()

    class _S:
        connector_encryption_key = kek
        connector_encryption_keks_extra = []
        connector_encryption_active_version = 1

    with patch("cyrenza.config.get_settings", new=lambda: _S):
        ct, dek_wrapped, version = encrypt_credentials({"k": "v"}, kek)

    assert ct
    assert dek_wrapped
    assert version == 1


def test_crypto_encrypt_legacy_when_active_version_zero():
    kek = _kek()

    class _S:
        connector_encryption_key = kek
        connector_encryption_keks_extra = []
        connector_encryption_active_version = 0

    with patch("cyrenza.config.get_settings", new=lambda: _S):
        ct, dek_wrapped, version = encrypt_credentials({"k": "v"}, kek)

    assert ct
    assert dek_wrapped is None
    assert version is None


def test_crypto_decrypt_routes_legacy_when_key_version_none():
    """Legacy single-KEK ciphertext (key_version=None) decrypts via
    the original Fernet path, regardless of envelope settings."""
    kek = _kek()
    legacy_ct = Fernet(kek).encrypt(b'{"hello":"world"}').decode()

    out = decrypt_credentials(legacy_ct, kek)
    assert out == {"hello": "world"}


def test_crypto_decrypt_routes_envelope_when_key_version_set():
    kek = _kek()

    class _S:
        connector_encryption_key = kek
        connector_encryption_keks_extra = []
        connector_encryption_active_version = 1

    with patch("cyrenza.config.get_settings", new=lambda: _S):
        ct, dek_wrapped, version = encrypt_credentials({"k": "v"}, kek)
        out = decrypt_credentials(
            ct, kek, dek_wrapped=dek_wrapped, key_version=version,
        )
    assert out == {"k": "v"}


def test_load_kek_registry_includes_extra_versions():
    v1 = _kek()
    v2 = _kek()

    class _S:
        connector_encryption_key = v1
        connector_encryption_keks_extra = [
            {"version": 2, "key": v2},
        ]
        connector_encryption_active_version = 2

    with patch("cyrenza.config.get_settings", new=lambda: _S):
        registry = load_kek_registry()
    assert registry.keys == {1: v1, 2: v2}
    assert registry.active_version == 2
