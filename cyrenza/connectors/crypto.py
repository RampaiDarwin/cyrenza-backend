"""
Credential encryption for connector OAuth tokens and API keys.
Uses Fernet symmetric encryption — credentials encrypted at rest,
decrypted only during sync execution.
"""

from __future__ import annotations

import json

import structlog
from cryptography.fernet import Fernet, InvalidToken

from cyrenza.exceptions import ConnectorError

logger = structlog.get_logger(__name__)


def encrypt_credentials(data: dict, key: str) -> str:
    """Encrypt a credentials dict to a Fernet-encrypted base64 string.

    Args:
        data: Credentials dict (OAuth tokens, API keys, etc.)
        key: Fernet-compatible base64-encoded 32-byte key.

    Returns:
        Encrypted base64 string safe for database storage.
    """
    if not key:
        raise ConnectorError("Connector encryption key not configured")
    try:
        f = Fernet(key.encode() if isinstance(key, str) else key)
        payload = json.dumps(data, separators=(",", ":")).encode()
        return f.encrypt(payload).decode()
    except (ValueError, TypeError) as e:
        raise ConnectorError(f"Invalid encryption key format: {e}")


def decrypt_credentials(encrypted: str, key: str) -> dict:
    """Decrypt a Fernet-encrypted string back to a credentials dict.

    Args:
        encrypted: Base64 Fernet token from database.
        key: Same key used for encryption.

    Returns:
        Original credentials dict.

    Raises:
        ConnectorError: If decryption fails (wrong key, corrupted data, expired token).
    """
    if not key or not encrypted:
        raise ConnectorError("Missing encryption key or encrypted data")
    try:
        f = Fernet(key.encode() if isinstance(key, str) else key)
        decrypted = f.decrypt(encrypted.encode())
        return json.loads(decrypted)
    except InvalidToken:
        raise ConnectorError(
            "Failed to decrypt credentials — key may have been rotated. "
            "Reconnect the integration to re-authorize."
        )
    except (ValueError, json.JSONDecodeError) as e:
        raise ConnectorError(f"Credential decryption failed: {e}")


def generate_encryption_key() -> str:
    """Generate a new Fernet encryption key. Use for initial setup."""
    return Fernet.generate_key().decode()
