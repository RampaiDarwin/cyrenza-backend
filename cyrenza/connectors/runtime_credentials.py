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


async def get_decrypted_credentials(
    ctx: Any,
    connector_type: str,
) -> Mapping[str, Any]:
    """Load one active workspace connector's decrypted credentials.

    Sync providers call this at request time so credential rotation and
    connector disconnection take effect immediately. Both legacy and
    envelope-encrypted rows pass through the same dual-format decryptor.
    """
    stmt = (
        select(ConnectorConfigRow)
        .where(
            ConnectorConfigRow.tenant_id == ctx.tenant_id,
            ConnectorConfigRow.workspace_id == ctx.workspace_id,
            ConnectorConfigRow.connector_type == connector_type,
            ConnectorConfigRow.is_active.is_(True),
        )
        .limit(1)
        .execution_options(populate_existing=True)
    )
    if getattr(ctx, "connector_id", None):
        stmt = stmt.where(ConnectorConfigRow.id == ctx.connector_id)
    row = (await ctx.db.execute(stmt)).scalar_one_or_none()
    if row is None or not row.credentials_encrypted:
        raise ConnectorError(
            f"No active {connector_type} connection is configured for this workspace"
        )

    from cyrenza.connectors.crypto import decrypt_credentials

    return decrypt_credentials(
        row.credentials_encrypted,
        ctx.encryption_key,
        dek_wrapped=row.dek_wrapped,
        key_version=row.key_version,
    )


async def load_credentials_for_tenant(
    *,
    tenant_id: str,
    connector_id: str,
    db: AsyncSession,
    workspace_id: str,
) -> Mapping[str, Any] | None:
    """Return one tenant-and-workspace runtime connector's credentials.

    ``None`` is returned when no active row is configured. Absence is the
    common case — most workspaces will not have
    CoStar subscriptions on day one. The tool
    wrapper treats ``None`` as "fall back to the free path". Real
    infra errors (malformed ciphertext, missing KEK) still raise so
    ops sees the signal.
    """
    if not workspace_id:
        raise ConnectorError("Licensed source credentials require an authorized workspace")
    ctype = runtime_connector_type(connector_id)
    stmt = (
        select(ConnectorConfigRow)
        .where(
            ConnectorConfigRow.tenant_id == tenant_id,
            ConnectorConfigRow.workspace_id == workspace_id,
            ConnectorConfigRow.connector_type == ctype,
            ConnectorConfigRow.is_active.is_(True),
        )
        .limit(1)
        .execution_options(populate_existing=True)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return None
    if not row.credentials_encrypted:
        # Config row exists but credentials were wiped (e.g. during
        # rotation). Treat as absent so the tool falls back.
        return None

    from cyrenza.config import get_settings
    from cyrenza.connectors.crypto import decrypt_credentials

    return decrypt_credentials(
        row.credentials_encrypted,
        get_settings().connector_encryption_key,
        dek_wrapped=row.dek_wrapped,
        key_version=row.key_version,
    )


def connector_request_authorization(ctx: Any, connector_type: str):
    """Re-read this connection before every page/download, not once per sync."""
    async def authorize(request):
        credentials = await get_decrypted_credentials(ctx, connector_type)
        # An unsigned/signed download must remain free of OAuth credentials.
        # Authenticated first-party calls use the current rotated credential.
        if "Authorization" in request.headers:
            token = credentials.get("access_token") or credentials.get("token")
            if not token:
                raise ConnectorError("The connected source needs to be re-authorized")
            request.headers["Authorization"] = f"Bearer {token}"
    return authorize


__all__ = [
    "RUNTIME_CONNECTOR_PREFIX",
    "get_decrypted_credentials",
    "load_credentials_for_tenant",
    "runtime_connector_type",
]
