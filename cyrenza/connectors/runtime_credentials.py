"""Capability 4 — load tenant-provided credentials for runtime connectors.

Thin wrapper around the existing envelope-decryption path. Runtime
connectors are addressed by ``connector_type`` strings prefixed with
``runtime:`` (e.g. ``runtime:costar``) so the row lookup doesn't
collide with the sync-connector namespace (``gmail``, ``google_drive``,
etc.). Multiple tenants can each configure their own CoStar credentials
without the platform holding any global key.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.exceptions import ConnectorError
from cyrenza.models import ConnectorConfigRow

logger = structlog.get_logger(__name__)


RUNTIME_CONNECTOR_PREFIX = "runtime:"


def runtime_connector_type(connector_id: str) -> str:
    """Canonical connector_type string for a runtime connector.

    ``runtime_connector_type("costar") == "runtime:costar"``.
    """
    return f"{RUNTIME_CONNECTOR_PREFIX}{connector_id}"


async def load_credentials_for_tenant(
    *,
    tenant_id: str,
    connector_id: str,
    db: AsyncSession,
) -> Mapping[str, Any] | None:
    """Return the decrypted credentials dict for this tenant's
    runtime connector, or ``None`` when no row is configured.

    Absence of a row is the common case — most tenants will not have
    CoStar subscriptions on day one. The tool
    wrapper treats ``None`` as "fall back to the free path". Real
    infra errors (malformed ciphertext, missing KEK) still raise so
    ops sees the signal.
    """
    ctype = runtime_connector_type(connector_id)
    stmt = (
        select(ConnectorConfigRow)
        .where(
            ConnectorConfigRow.tenant_id == tenant_id,
            ConnectorConfigRow.connector_type == ctype,
        )
        .limit(1)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return None
    if not row.credentials_encrypted:
        # Config row exists but credentials were wiped (e.g. during
        # rotation). Treat as absent so the tool falls back.
        return None

    # Legacy single-KEK Fernet rows (key_version IS NULL) use the
    # pre-PR-F1 decrypt path; envelope rows use the new path. Keep
    # both here so old rows continue to work after a migration.
    if row.key_version is None:
        from cyrenza.connectors.crypto import decrypt_credentials

        try:
            return decrypt_credentials(row.credentials_encrypted)
        # rationale: cryptography lib raises a heterogeneous exception family (InvalidToken, ValueError, TypeError); we re-raise as a typed ConnectorError to preserve the surface contract
        except Exception as e:
            raise ConnectorError(
                f"Failed to decrypt legacy credentials for {ctype}: {e}"
            ) from e
    # Envelope-encrypted row.
    from cyrenza.connectors.crypto_envelope import (
        decrypt_credentials_envelope,
    )
    from cyrenza.connectors.kek_registry import get_kek_registry

    return decrypt_credentials_envelope(
        credentials_encrypted=row.credentials_encrypted,
        dek_wrapped=row.dek_wrapped or "",
        key_version=int(row.key_version),
        registry=get_kek_registry(),
    )


__all__ = [
    "RUNTIME_CONNECTOR_PREFIX",
    "load_credentials_for_tenant",
    "runtime_connector_type",
]
