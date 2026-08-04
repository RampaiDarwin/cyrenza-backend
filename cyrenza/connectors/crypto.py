"""
Credential encryption for connector OAuth tokens and API keys.

Two paths exist:

  * **Legacy (pre-PR-F1)**: ``credentials_encrypted`` is a Fernet
    ciphertext over the credentials dict, wrapped with the global
    ``settings.connector_encryption_key`` directly. Rows still in
    this shape have ``key_version IS NULL`` on
    :class:`ConnectorConfigRow`.
  * **Envelope (PR-F1+)**: ``credentials_encrypted`` is a Fernet
    ciphertext under a per-row data encryption key (DEK). The DEK
    itself is stored wrapped in ``dek_wrapped`` under the active
    KEK from the registry; ``key_version`` records which KEK
    version wraps it. Rotation re-wraps the DEK without touching
    the credentials.

The dual signatures below dispatch on ``key_version``: ``None``
takes the legacy single-KEK path, an integer takes the envelope
path via :mod:`cyrenza.connectors.crypto_envelope`. Writes (PR-F1+)
default to envelope when the registry's ``active_version >= 1``
and fall back to legacy only when explicitly disabled
(``active_version=0``).
"""

from __future__ import annotations

import json
from typing import Any

import structlog
from cryptography.fernet import Fernet, InvalidToken

from cyrenza.connectors.crypto_envelope import (
    decrypt_credentials_envelope,
    encrypt_credentials_envelope,
    load_kek_registry,
)
from cyrenza.exceptions import ConnectorError

logger = structlog.get_logger(__name__)


def encrypt_credentials(
    data: dict, key: str,
) -> tuple[str, str | None, int | None]:
    """Encrypt credentials, returning ``(credentials_enc, dek_wrapped,
    key_version)``.

    Behaviour:
      * When the KEK registry has an ``active_version >= 1`` (the
        default), uses envelope encryption. ``dek_wrapped`` and
        ``key_version`` are populated.
      * When ``active_version == 0`` (envelope explicitly disabled),
        falls back to legacy single-KEK Fernet over ``key``. Returns
        ``(legacy_ct, None, None)`` so the caller stores the row in
        legacy shape.

    Callers (routers/connectors.py, OAuth callback) destructure the
    tuple and persist all three columns. Existing call sites had
    ``encrypt_credentials(data, key) -> str``; the migration is a
    non-breaking signature widening — callers must update to handle
    the tuple return.
    """
    if not key:
        raise ConnectorError("Connector encryption key not configured")
    registry = load_kek_registry()
    if registry.is_envelope_active:
        credentials_enc, dek_wrapped, version = encrypt_credentials_envelope(
            data, registry,
        )
        return credentials_enc, dek_wrapped, version
    # Legacy path: single-KEK Fernet, no envelope.
    try:
        f = Fernet(key.encode() if isinstance(key, str) else key)
        payload = json.dumps(data, separators=(",", ":")).encode()
        return f.encrypt(payload).decode(), None, None
    except (ValueError, TypeError) as e:
        raise ConnectorError(f"Invalid encryption key format: {e}") from e


def decrypt_credentials(
    encrypted: str,
    key: str,
    *,
    dek_wrapped: str | None = None,
    key_version: int | None = None,
) -> dict[str, Any]:
    """Decrypt credentials.

    Dispatches on ``key_version``:
      * ``None`` → legacy single-KEK Fernet path (backwards
        compatible — every row written before PR-F1 is in this
        shape).
      * Integer → envelope path: unwrap the DEK with the matching
        KEK, then decrypt credentials with the DEK.

    Backwards-compatible signature: keyword-only ``dek_wrapped`` +
    ``key_version`` default to ``None``, so legacy callers
    ``decrypt_credentials(ct, key)`` keep working.
    """
    if not key or not encrypted:
        raise ConnectorError("Missing encryption key or encrypted data")
    if key_version is not None:
        if not dek_wrapped:
            raise ConnectorError(
                "key_version is set but dek_wrapped is missing — "
                "row is in an inconsistent envelope state."
            )
        registry = load_kek_registry()
        return decrypt_credentials_envelope(
            credentials_encrypted=encrypted,
            dek_wrapped=dek_wrapped,
            key_version=key_version,
            registry=registry,
        )
    # Legacy single-KEK path.
    try:
        f = Fernet(key.encode() if isinstance(key, str) else key)
        decrypted = f.decrypt(encrypted.encode())
        return json.loads(decrypted)
    except InvalidToken as exc:
        raise ConnectorError(
            "Failed to decrypt credentials — key may have been rotated. "
            "Reconnect the integration to re-authorize."
        ) from exc
    except (ValueError, json.JSONDecodeError) as e:
        raise ConnectorError(f"Credential decryption failed: {e}") from e


def generate_encryption_key() -> str:
    """Generate a new Fernet encryption key. Use for initial setup."""
    return Fernet.generate_key().decode()
