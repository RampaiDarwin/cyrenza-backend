"""Native Office consent on the existing authenticated Microsoft connection.

This is not Office SSO. A verified Cyrenza principal and a separately consented,
provider-pinned delegated connection are both required. Uploaded host snapshots
remain authenticated client reports, not Microsoft-attested document content.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import replace

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.assistant.instructions import instruction_for_actor
from cyrenza.auth.middleware import AuthContext
from cyrenza.config import get_settings
from cyrenza.connectors.base import ConnectorContext
from cyrenza.connectors.email.channel import MailboxIdentity, mailbox_address, mailbox_identity_for_consent
from cyrenza.exceptions import ConnectorError
from cyrenza.models import ConnectorConfigRow, TenantRow, UserRow

NATIVE_OFFICE_SCOPES = ("User.Read", "offline_access")
OFFICE_PROFILE_SCOPES = {"User.Read", "https://graph.microsoft.com/User.Read"}


async def office_authorization(*, auth: AuthContext, session: AsyncSession):
    """Re-read existing member, firm and private storage; never require mail."""
    if auth.principal_type != "human":
        raise HTTPException(403, "Office access requires an authenticated professional")
    request = await instruction_for_actor(message="", auth=auth, session=session)
    user = await session.get(UserRow, auth.user_id, populate_existing=True)
    firm = await session.get(TenantRow, auth.tenant_id, populate_existing=True)
    if (user is None or not user.email_verified or firm is None or not firm.is_active
            or user.tenant_id != auth.tenant_id or user.status != "active"):
        raise HTTPException(403, "A verified active firm identity is required")
    return request, replace(auth, role=user.role, email=user.email)


def validate_office_tokens(tokens, *, allow_expired=False) -> None:
    """Require confirmed delegated profile and renewable access, not mail grants."""
    if not isinstance(tokens, dict):
        raise HTTPException(403, "Microsoft profile authorization is unavailable")
    scopes, expiry = tokens.get("scope"), tokens.get("expires_at")
    if (not isinstance(scopes, str) or set(scopes.split()).isdisjoint(OFFICE_PROFILE_SCOPES)
            or not isinstance(tokens.get("access_token"), str) or not tokens["access_token"]
            or not isinstance(tokens.get("refresh_token"), str) or not tokens["refresh_token"]
            or not isinstance(expiry, (float, int)) or isinstance(expiry, bool) or not math.isfinite(expiry)
            or (not allow_expired and expiry <= time.time())):
        raise HTTPException(403, "Microsoft profile and offline access must be explicitly authorized")


def connection_consent_fingerprint(row: ConnectorConfigRow) -> str:
    """Fence OAuth against purpose, credential, owner or connection replacement."""
    values = [row.id, row.tenant_id, row.workspace_id, row.created_by, row.is_active,
        row.config, str(row.credentials_encrypted), str(row.dek_wrapped), row.key_version]
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()


async def _personal_outlook_connection(
    *, auth: AuthContext, session: AsyncSession, connector_id: str, lock=False,
) -> ConnectorConfigRow:
    statement = select(ConnectorConfigRow).where(
        ConnectorConfigRow.id == connector_id,
        ConnectorConfigRow.tenant_id == auth.tenant_id,
        ConnectorConfigRow.created_by == auth.user_id,
        ConnectorConfigRow.connector_type == "outlook",
        ConnectorConfigRow.is_active.is_(True),
    ).execution_options(populate_existing=True)
    row = await session.scalar(statement.with_for_update() if lock else statement)
    if row is None:
        raise HTTPException(404, "Personal Microsoft connection not found")
    config = row.config if isinstance(row.config, dict) else {}
    if (config.get("assistant_service_mailbox") is True
            or row.id == get_settings().assistant_mailbox_connector_id):
        raise HTTPException(403, "The company mailbox cannot identify a professional")
    return row


def _require_native_consent(row, *, workspace_id):
    config = row.config if isinstance(row.config, dict) else {}
    if row.workspace_id != workspace_id or config.get("native_office_enabled") is not True:
        raise HTTPException(403, "Native Office access has not been authorized on this connection")
    identifier, address = config.get("native_office_account_id"), config.get("native_office_address")
    if not isinstance(identifier, str) or not identifier or not isinstance(address, str) or not address:
        raise HTTPException(403, "Native Office access requires a verified Microsoft identity")
    return MailboxIdentity(identifier, mailbox_address(address))


async def resolve_office_actor(
    *, auth: AuthContext, session: AsyncSession, connector_id: str,
) -> tuple[AuthContext, MailboxIdentity]:
    """Revalidate native purpose and provider ID on every native operation.

    Mail settings and mail-send grants are unrelated. A mailbox-only or legacy
    evidence connection is not implicitly consent for native Office access.
    """
    if not isinstance(connector_id, str) or not connector_id or len(connector_id) > 36:
        raise HTTPException(403, "Office access requires an authenticated professional")
    request, actor = await office_authorization(auth=auth, session=session)
    row = await _personal_outlook_connection(auth=actor, session=session, connector_id=connector_id)
    expected = _require_native_consent(row, workspace_id=request.workspace_id)
    fingerprint = connection_consent_fingerprint(row)
    ctx = ConnectorContext(tenant_id=actor.tenant_id, workspace_id=request.workspace_id,
        user_id=actor.user_id, db=session, redis=None, connector_id=row.id,
        encryption_key=get_settings().connector_encryption_key)
    from cyrenza.connectors.runtime_credentials import get_decrypted_credentials

    try:
        tokens = dict(await get_decrypted_credentials(ctx, "outlook"))
    except ConnectorError as exc:
        raise HTTPException(403, "Microsoft authorization needs to be renewed") from exc
    validate_office_tokens(tokens, allow_expired=True)
    if tokens["expires_at"] <= time.time() + 30:
        from cyrenza.connectors.crypto import encrypt_credentials
        from cyrenza.connectors.oauth import refresh_access_token
        from cyrenza.connectors.registry import get_connector_registry

        # One credential owner and existing refresh/envelope primitives. Fence
        # rotation against a concurrent disconnect or purpose revocation.
        settings = get_settings()
        connector = get_connector_registry().instantiate("outlook")
        oauth = connector.get_oauth_config() if connector else None
        if not oauth or not settings.microsoft_oauth_client_id or not settings.microsoft_oauth_client_secret:
            raise HTTPException(503, "The Microsoft OAuth application has not been configured")
        try:
            updated = await refresh_access_token(tokens["refresh_token"], oauth["token_url"],
                settings.microsoft_oauth_client_id, settings.microsoft_oauth_client_secret)
        except ConnectorError as exc:
            raise HTTPException(403 if exc.code == "oauth_reauthorize" else 503,
                "Microsoft authorization needs to be renewed" if exc.code == "oauth_reauthorize"
                else "Microsoft authorization could not be refreshed") from exc
        tokens = {**tokens, **updated}
        validate_office_tokens(tokens)
        if tokens["expires_at"] <= time.time() + 30:
            raise HTTPException(503, "Microsoft did not confirm a usable token lifetime")
        identity = await mailbox_identity_for_consent("outlook", tokens["access_token"])
        request, actor = await office_authorization(auth=actor, session=session)
        row = await _personal_outlook_connection(auth=actor, session=session, connector_id=connector_id, lock=True)
        if (connection_consent_fingerprint(row) != fingerprint
                or _require_native_consent(row, workspace_id=request.workspace_id) != expected
                or identity != expected or identity.address != mailbox_address(actor.email)):
            raise HTTPException(403, "The Microsoft connection changed during authorization")
        # Never preserve a purpose after its necessary provider scope is lost.
        config, scopes = row.config or {}, set(tokens["scope"].split())
        if (config.get("assistant_instructions_enabled") is True
                and scopes.isdisjoint({"Mail.Read", "https://graph.microsoft.com/Mail.Read"})):
            raise HTTPException(403, "The renewed grant no longer authorizes the existing mail purpose")
        if (config.get("assistant_requester_delivery_enabled") is True
                and scopes.isdisjoint({"Mail.Send", "https://graph.microsoft.com/Mail.Send"})):
            raise HTTPException(403, "The renewed grant no longer authorizes the existing mail-send purpose")
        row.credentials_encrypted, row.dek_wrapped, row.key_version = encrypt_credentials(
            tokens, settings.connector_encryption_key)
        await session.commit()
        return await resolve_office_actor(auth=actor, session=session, connector_id=connector_id)

    identity = await mailbox_identity_for_consent("outlook", tokens["access_token"])
    request, actor = await office_authorization(auth=actor, session=session)
    row = await _personal_outlook_connection(auth=actor, session=session, connector_id=connector_id)
    if (connection_consent_fingerprint(row) != fingerprint
            or _require_native_consent(row, workspace_id=request.workspace_id) != expected
            or identity != expected or identity.address != mailbox_address(actor.email)):
        raise HTTPException(403, "The connected Microsoft identity changed")
    return actor, identity
