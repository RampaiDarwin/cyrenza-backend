"""Closed CRE source-connector management and Deal-intake browsing."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from urllib.parse import urlencode

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import log_activity, require_workspace_member
from cyrenza.config import get_settings
from cyrenza.models import ConnectorConfigRow, ConnectorSyncLogRow

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["connectors"])
settings = get_settings()


def _public_connector_type(connector_type: str) -> str:
    """Hide the internal runtime-storage namespace from the product API."""
    return connector_type.removeprefix("runtime:")


# ---------------------------------------------------------------------------
# Request/Response models
# ---------------------------------------------------------------------------


class ConnectApiKeyRequest(BaseModel):
    api_key: str = Field(..., min_length=1)
    workspace_id: str = Field(..., min_length=1)
    config: dict = Field(default_factory=dict)
    sync_schedule: str | None = None
    display_name: str = ""


class ConnectorPatchRequest(BaseModel):
    sync_schedule: str | None = None
    config: dict | None = None
    is_active: bool | None = None
    display_name: str | None = None


class ConnectorBrowseItemResponse(BaseModel):
    resource_id: str
    name: str
    item_type: str
    is_container: bool
    mime_type: str | None = None
    size_bytes: int | None = None
    modified_at: str | None = None
    parent_id: str | None = None
    source_path: str | None = None
    metadata: dict = Field(default_factory=dict)


class ConnectorBrowseResponse(BaseModel):
    connector_id: str
    connector_type: str
    items: list[ConnectorBrowseItemResponse]
    next_cursor: str | None = None
    parent_id: str | None = None
    query: str | None = None


class ConnectorCatalogItemResponse(BaseModel):
    connector_type: str
    display_name: str
    auth_method: str
    required_scopes: list[str] = Field(default_factory=list)
    capability: str


class ConnectorCatalogResponse(BaseModel):
    connectors: list[ConnectorCatalogItemResponse]


class ConfiguredConnectorResponse(BaseModel):
    id: str
    connector_type: str
    display_name: str
    workspace_id: str | None = None
    is_active: bool
    sync_schedule: str | None = None
    next_sync_at: datetime | None = None
    last_sync_at: datetime | None = None
    last_sync_status: str | None = None
    sync_count: int | None = None
    verification_status: str = "unverified"
    verification_checked_at: datetime | None = None
    created_at: datetime | None = None


class ConfiguredConnectorListResponse(BaseModel):
    connectors: list[ConfiguredConnectorResponse]


class ConnectorSyncResponse(BaseModel):
    sync_started: bool
    connector_id: str
    sync_id: str


class ConnectorImportRequest(BaseModel):
    resource_ids: list[str] = Field(..., min_length=1, max_length=100)


class ConnectorSyncLogResponse(BaseModel):
    id: str
    status: str
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    files_synced: int
    files_failed: int
    total_bytes: int
    error: str | None = None


class ConnectorSyncLogListResponse(BaseModel):
    logs: list[ConnectorSyncLogResponse]


class ConnectorResourceResponse(BaseModel):
    resource_id: str
    name: str
    resource_type: str
    description: str | None = None


class ConnectorResourceListResponse(BaseModel):
    resources: list[ConnectorResourceResponse]


class ConnectorOAuthAuthorizeResponse(BaseModel):
    authorize_url: str


class ConnectorVerificationCheckResponse(BaseModel):
    check: str
    status: str
    summary: str
    details: dict = Field(default_factory=dict)


class ConnectorVerificationResponse(BaseModel):
    connector_type: str
    status: str
    proof_level: str
    checked_at: datetime
    checks: list[ConnectorVerificationCheckResponse]
    claim_boundary: str


# ---------------------------------------------------------------------------
# Connector endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/connectors/available",
    response_model=ConnectorCatalogResponse,
)
async def list_available_connectors(
    auth: AuthContext = Depends(get_current_user),
):
    """List available connector types (static catalog)."""
    from cyrenza.connectors.registry import available_connector_catalog
    return {"connectors": available_connector_catalog()}


@router.get(
    "/connectors",
    response_model=ConfiguredConnectorListResponse,
)
async def list_configured_connectors(
    workspace_id: str = Query(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List configured connectors for a workspace."""
    # Workspace membership enforcement (read-only).
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")

    stmt = (
        select(ConnectorConfigRow)
        .where(
            ConnectorConfigRow.tenant_id == auth.tenant_id,
            ConnectorConfigRow.workspace_id == workspace_id,
        )
        .order_by(ConnectorConfigRow.created_at.desc())
    )
    result = await session.execute(stmt)
    rows = result.scalars().all()

    return {
        "connectors": [
            {
                "id": r.id,
                "connector_type": _public_connector_type(r.connector_type),
                "display_name": r.display_name,
                "workspace_id": r.workspace_id,
                "is_active": r.is_active,
                "sync_schedule": r.sync_schedule,
                "last_sync_at": r.last_sync_at,
                "last_sync_status": r.last_sync_status,
                "sync_count": r.sync_count,
                "verification_status": r.verification_status,
                "verification_checked_at": r.verification_checked_at,
                "created_at": r.created_at,
            }
            for r in rows
        ],
    }


@router.post(
    "/connectors/{connector_type}/connect",
    status_code=201,
    response_model=ConfiguredConnectorResponse,
)
async def connect_api_key(
    connector_type: str,
    body: ConnectApiKeyRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Connect an external system via API key."""
    # Workspace membership enforcement — connecting an external data
    # source affects everyone in the workspace; require ADMIN role.
    await require_workspace_member(
        body.workspace_id, auth, session, min_role="admin",
    )

    from cyrenza.connectors.crypto import encrypt_credentials
    from cyrenza.connectors.registry import get_connector_registry

    registry = get_connector_registry()
    connector = registry.instantiate(connector_type)
    is_costar = connector_type == "costar"
    if connector is None and not is_costar:
        raise HTTPException(404, f"Unknown connector type: {connector_type}")
    if connector is not None and connector.auth_method != "api_key":
        raise HTTPException(400, f"Connector {connector_type} uses OAuth2, not API key")
    if is_costar and body.sync_schedule:
        raise HTTPException(422, "CoStar is queried on demand and cannot be scheduled")

    # Encrypt credentials. PR-F1 — encrypt_credentials returns a
    # 3-tuple now: (ciphertext, dek_wrapped, key_version). New rows
    # land in envelope shape; legacy single-KEK fallback returns
    # (ct, None, None) when active_version=0.
    credentials = {"api_key": body.api_key, **body.config}
    encrypted, dek_wrapped, key_version = encrypt_credentials(
        credentials, settings.connector_encryption_key,
    )

    if connector is not None:
        # Sync providers own a lightweight connection test. CoStar is a
        # query-only CRE source; validating a credential must not consume a
        # paid data-feed query, so its first real tool call verifies the key.
        from cyrenza.connectors.base import ConnectorContext
        from cyrenza.db import get_redis

        ctx = ConnectorContext(
            tenant_id=auth.tenant_id,
            workspace_id=body.workspace_id,
            user_id=auth.user_id,
            db=session,
            redis=get_redis(),
            encryption_key=settings.connector_encryption_key,
        )
        status = await connector.test_connection(ctx)
        if not status.connected:
            raise HTTPException(400, f"Connection failed: {status.message}")

    # Compute next sync time
    next_sync_at = None
    if body.sync_schedule:
        from cyrenza.connectors.sync_engine import _compute_next_sync
        next_sync_at = _compute_next_sync(body.sync_schedule)

    # Create config row
    display_name = body.display_name or (
        "CoStar" if is_costar else connector.display_name if connector else ""
    )
    config_row = ConnectorConfigRow(
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        connector_type=("runtime:costar" if is_costar else connector_type),
        display_name=display_name,
        credentials_encrypted=encrypted,
        dek_wrapped=dek_wrapped,
        key_version=key_version,
        sync_schedule=body.sync_schedule,
        next_sync_at=next_sync_at,
        config=body.config,
        created_by=auth.user_id,
    )
    session.add(config_row)
    await session.commit()

    from cyrenza.security.audit import log_security_event
    await log_security_event(
        "connector.connected", auth.tenant_id, auth.user_id,
        resource_type="connector", resource_id=config_row.id,
        details={"connector_type": connector_type},
        db=session,
    )

    return {
        "id": config_row.id,
        "connector_type": ("costar" if is_costar else connector_type),
        "display_name": config_row.display_name,
        "workspace_id": config_row.workspace_id,
        "is_active": True,
        "sync_schedule": config_row.sync_schedule,
        "verification_status": config_row.verification_status,
        "verification_checked_at": config_row.verification_checked_at,
        "created_at": config_row.created_at,
    }


@router.get(
    "/connectors/{connector_type}/oauth/authorize",
    response_model=ConnectorOAuthAuthorizeResponse,
    responses={302: {"description": "Redirect to the provider authorization page"}},
)
async def oauth_authorize(
    connector_type: str,
    workspace_id: str = Query(...),
    response: str | None = Query(
        None,
        description="Set to 'json' to receive the authorize URL as JSON "
        "instead of a 302. The web client uses this because the endpoint "
        "sits behind bearer auth — a raw browser navigation could not carry "
        "the token, so the SPA fetches the URL (authenticated) and opens it.",
    ),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Start OAuth2 flow.

    Default: 302-redirects to the provider authorization page.
    ``response=json``: returns ``{"authorize_url": ...}`` for the SPA to open
    (popup), since the SPA can't attach its bearer token to a raw redirect.
    """
    # Workspace membership enforcement — connecting via OAuth affects
    # everyone in the workspace; require ADMIN role.
    await require_workspace_member(workspace_id, auth, session, min_role="admin")

    from cyrenza.connectors.oauth import generate_oauth_state
    from cyrenza.connectors.registry import get_connector_registry
    from cyrenza.db import get_redis

    registry = get_connector_registry()
    connector = registry.instantiate(connector_type)
    if not connector:
        raise HTTPException(404, f"Unknown connector type: {connector_type}")

    oauth_config = connector.get_oauth_config()
    if not oauth_config:
        raise HTTPException(400, f"Connector {connector_type} does not support OAuth2")

    # Generate CSRF state
    state = await generate_oauth_state(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        connector_type=connector_type,
        workspace_id=workspace_id,
        redis=get_redis(),
    )

    # Build authorization URL
    client_id = getattr(settings, oauth_config["client_id_setting"], "")
    redirect_uri = f"{settings.oauth_callback_base_url}/v1/connectors/oauth/callback"

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(oauth_config.get("scopes", [])),
        "state": state,
    }

    authorize_url = f"{oauth_config['authorize_url']}?{urlencode(params)}"
    if response == "json":
        return {"authorize_url": authorize_url}
    return RedirectResponse(url=authorize_url)


@router.get("/connectors/oauth/callback")
async def oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    session=Depends(get_session),
):
    """OAuth2 callback — exchanges code for tokens and stores encrypted credentials."""
    from cyrenza.connectors.crypto import encrypt_credentials
    from cyrenza.connectors.oauth import exchange_code_for_tokens, validate_oauth_state
    from cyrenza.connectors.registry import get_connector_registry
    from cyrenza.db import get_redis

    # Validate state (CSRF protection)
    context = await validate_oauth_state(state, get_redis())
    tenant_id = context["tenant_id"]
    user_id = context["user_id"]
    connector_type = context["connector_type"]
    workspace_id = context["workspace_id"]

    # The callback has no bearer token, so the request dependency could not
    # establish PostgreSQL RLS context before opening the session. Bind the
    # tenant recovered from the one-time state to the already-open transaction,
    # then re-authorize the initiating principal. Ten minutes can elapse during
    # provider consent; suspension, deprovisioning, workspace removal, or loss
    # of admin authority during that interval must invalidate the callback.
    from cyrenza.db import bind_tenant_to_session
    from cyrenza.models import TenantRow, UserRow

    await bind_tenant_to_session(session, tenant_id)
    tenant = await session.get(TenantRow, tenant_id)
    user = await session.get(UserRow, user_id)
    if tenant is None or not tenant.is_active:
        raise HTTPException(403, "Firm access is no longer active")
    if user is None or user.tenant_id != tenant_id or user.status != "active":
        raise HTTPException(403, "Connector authorization is no longer active")
    await require_workspace_member(
        workspace_id,
        AuthContext(
            user_id=user.id,
            tenant_id=tenant_id,
            email=user.email,
            role=user.role,
        ),
        session,
        min_role="admin",
    )

    # Get connector OAuth config
    registry = get_connector_registry()
    connector = registry.instantiate(connector_type)
    if not connector:
        raise HTTPException(400, f"Unknown connector type: {connector_type}")

    oauth_config = connector.get_oauth_config()
    if not oauth_config:
        raise HTTPException(400, "Connector does not support OAuth2")

    # Exchange code for tokens
    client_id = getattr(settings, oauth_config["client_id_setting"], "")
    client_secret = getattr(settings, oauth_config["client_secret_setting"], "")
    redirect_uri = f"{settings.oauth_callback_base_url}/v1/connectors/oauth/callback"

    tokens = await exchange_code_for_tokens(
        code=code,
        token_url=oauth_config["token_url"],
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
    )

    # Encrypt and store. PR-F1 envelope returns (ct, dek_wrapped, version).
    encrypted, dek_wrapped, key_version = encrypt_credentials(
        tokens, settings.connector_encryption_key,
    )

    config_row = ConnectorConfigRow(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        connector_type=connector_type,
        display_name=connector.display_name,
        credentials_encrypted=encrypted,
        dek_wrapped=dek_wrapped,
        key_version=key_version,
        created_by=user_id,
    )
    session.add(config_row)
    await session.commit()

    logger.info(
        "connector_oauth_connected",
        connector_type=connector_type,
        tenant_id=tenant_id,
        connector_id=config_row.id,
    )

    # Redirect to frontend success page
    return RedirectResponse(
        url=f"{settings.cors_origins[0]}/settings/connectors?connected={connector_type}",
        status_code=302,
    )


@router.post(
    "/connectors/{connector_id}/sync",
    response_model=ConnectorSyncResponse,
)
async def trigger_sync(
    connector_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Manually trigger a connector sync."""
    config_row = await session.get(ConnectorConfigRow, connector_id)
    if not config_row or config_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Connector not found")

    # Workspace membership enforcement — sync is mutating; require EDITOR.
    await require_workspace_member(
        config_row.workspace_id, auth, session, min_role="editor",
    )

    if not config_row.is_active:
        raise HTTPException(409, "Connector is disabled")
    if config_row.connector_type.startswith("runtime:"):
        raise HTTPException(
            409,
            "This source is queried on demand and does not run document syncs",
        )

    from cyrenza.connectors.sync_engine import (
        _acquire_sync_lock,
        _execute_connector_sync,
        _release_sync_lock,
        enqueue_connector_sync,
    )
    from cyrenza.observability.task_manager import spawn as _spawn_task
    if not await _acquire_sync_lock(connector_id):
        raise HTTPException(409, "This connected source is already syncing")
    try:
        sync_id = await enqueue_connector_sync(
            session, config_row=config_row, trigger="manual",
        )
        _spawn_task(
            "connector_sync",
            _execute_connector_sync(connector_id, sync_log_id=sync_id),
        )
    # rationale: any failure after taking the distributed connector lock must
    # release it; enqueue and task scheduling can raise backend-specific errors.
    except Exception:
        await _release_sync_lock(connector_id)
        raise

    await log_activity(auth, "connector.sync.triggered", "connector", connector_id, db=session)

    return {
        "sync_started": True,
        "connector_id": connector_id,
        "sync_id": sync_id,
    }


@router.post(
    "/connectors/{connector_id}/imports",
    response_model=ConnectorSyncResponse,
)
async def import_connector_items(
    connector_id: str,
    body: ConnectorImportRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Durably import selected provider files, folders, or mail threads."""
    config_row = await session.get(ConnectorConfigRow, connector_id)
    if (
        config_row is None
        or config_row.tenant_id != auth.tenant_id
        or not config_row.is_active
    ):
        raise HTTPException(404, "Connected source not found")
    await require_workspace_member(
        config_row.workspace_id, auth, session, min_role="editor",
    )
    if config_row.connector_type not in {
        "gmail", "outlook", "google_drive", "onedrive",
    }:
        raise HTTPException(409, "This source does not import Vault evidence")
    resource_ids = list(dict.fromkeys(
        resource_id.strip() for resource_id in body.resource_ids
        if resource_id.strip()
    ))
    if not resource_ids:
        raise HTTPException(400, "Select at least one source item to import")

    from cyrenza.connectors.sync_engine import (
        _acquire_sync_lock,
        _execute_connector_sync,
        _release_sync_lock,
        enqueue_connector_sync,
    )
    from cyrenza.observability.task_manager import spawn

    if not await _acquire_sync_lock(connector_id):
        raise HTTPException(409, "This connected source is already syncing")
    try:
        sync_id = await enqueue_connector_sync(
            session,
            config_row=config_row,
            trigger="vault_import",
            resource_ids=resource_ids,
        )
        spawn(
            "connector_vault_import",
            _execute_connector_sync(connector_id, sync_log_id=sync_id),
        )
    # rationale: any failure after taking the distributed connector lock must
    # release it; enqueue and task scheduling can raise backend-specific errors.
    except Exception:
        await _release_sync_lock(connector_id)
        raise
    await log_activity(
        auth, "connector.import.triggered", "connector_sync", sync_id,
        db=session,
    )
    return {
        "sync_started": True,
        "connector_id": connector_id,
        "sync_id": sync_id,
    }


@router.patch(
    "/connectors/{connector_id}",
    response_model=ConfiguredConnectorResponse,
)
async def patch_connector(
    connector_id: str,
    body: ConnectorPatchRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Update connector config, schedule, or status."""
    config_row = await session.get(ConnectorConfigRow, connector_id)
    if not config_row or config_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Connector not found")

    # Workspace membership enforcement — connector config affects everyone
    # in the workspace; require ADMIN role.
    await require_workspace_member(
        config_row.workspace_id, auth, session, min_role="admin",
    )

    if body.sync_schedule is not None:
        if config_row.connector_type.startswith("runtime:"):
            raise HTTPException(
                422, "This source is queried on demand and cannot be scheduled",
            )
        config_row.sync_schedule = body.sync_schedule
        from cyrenza.connectors.sync_engine import _compute_next_sync
        config_row.next_sync_at = _compute_next_sync(body.sync_schedule)
    if body.config is not None:
        config_row.config = body.config
        config_row.verification_status = "unverified"
        config_row.verification_checked_at = None
        config_row.verification_report = {}
    if body.is_active is not None:
        config_row.is_active = body.is_active
        if not body.is_active:
            config_row.verification_status = "unverified"
            config_row.verification_checked_at = None
            config_row.verification_report = {}
    if body.display_name is not None:
        config_row.display_name = body.display_name

    await session.commit()
    return {
        "id": config_row.id,
        "connector_type": _public_connector_type(config_row.connector_type),
        "display_name": config_row.display_name,
        "is_active": config_row.is_active,
        "sync_schedule": config_row.sync_schedule,
        "next_sync_at": config_row.next_sync_at,
        "verification_status": config_row.verification_status,
        "verification_checked_at": config_row.verification_checked_at,
    }


@router.delete("/connectors/{connector_id}", status_code=204)
async def disconnect(
    connector_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Disconnect a connector (soft delete)."""
    config_row = await session.get(ConnectorConfigRow, connector_id)
    if not config_row or config_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Connector not found")

    # Workspace membership enforcement — disconnect is destructive
    # config; require ADMIN role.
    await require_workspace_member(
        config_row.workspace_id, auth, session, min_role="admin",
    )

    config_row.is_active = False
    config_row.credentials_encrypted = None  # Clear credentials on disconnect
    await session.commit()

    from cyrenza.security.audit import log_security_event
    await log_security_event(
        "connector.disconnected", auth.tenant_id, auth.user_id,
        resource_type="connector", resource_id=connector_id,
        details={"connector_type": config_row.connector_type},
        db=session,
    )


@router.get(
    "/connectors/{connector_id}/logs",
    response_model=ConnectorSyncLogListResponse,
)
async def list_sync_logs(
    connector_id: str,
    limit: int = Query(20, ge=1, le=100),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Get sync history for a connector."""
    config_row = await session.get(ConnectorConfigRow, connector_id)
    if not config_row or config_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Connector not found")

    # Workspace membership enforcement (read-only).
    await require_workspace_member(
        config_row.workspace_id, auth, session, min_role="viewer",
    )
    if config_row.connector_type.startswith("runtime:"):
        raise HTTPException(
            409,
            "This source is queried from Deal work and does not expose synced resources",
        )

    stmt = (
        select(ConnectorSyncLogRow)
        .where(ConnectorSyncLogRow.connector_id == connector_id)
        .order_by(ConnectorSyncLogRow.created_at.desc())
        .limit(limit)
    )
    result = await session.execute(stmt)
    rows = result.scalars().all()

    return {
        "logs": [
            {
                "id": r.id,
                "status": r.status,
                "started_at": r.started_at,
                "completed_at": r.completed_at,
                "duration_ms": r.duration_ms,
                "files_synced": r.files_synced,
                "files_failed": r.files_failed,
                "total_bytes": r.total_bytes,
                "error": r.error,
            }
            for r in rows
        ],
    }


@router.get(
    "/connectors/{connector_id}/resources",
    response_model=ConnectorResourceListResponse,
)
async def list_connector_resources(
    connector_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List resources available from the external system."""
    config_row = await session.get(ConnectorConfigRow, connector_id)
    if not config_row or config_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Connector not found")

    # Workspace membership enforcement — derive workspace_id from the
    # connector and gate at VIEWER (resource listing is read-only).
    await require_workspace_member(
        config_row.workspace_id, auth, session, min_role="viewer",
    )

    from cyrenza.connectors.base import ConnectorContext
    from cyrenza.connectors.registry import get_connector_registry
    from cyrenza.db import get_redis

    connector = get_connector_registry().instantiate(config_row.connector_type)
    if not connector:
        raise HTTPException(500, "Connector type unavailable")

    ctx = ConnectorContext(
        tenant_id=auth.tenant_id,
        workspace_id=config_row.workspace_id,
        user_id=auth.user_id,
        db=session,
        redis=get_redis(),
        encryption_key=settings.connector_encryption_key,
        connector_id=config_row.id,
    )

    resources = await connector.list_resources(ctx)
    return {
        "resources": [
            {
                "resource_id": r.resource_id,
                "name": r.name,
                "resource_type": r.resource_type,
                "description": r.description,
            }
            for r in resources
        ],
    }


@router.get(
    "/connectors/{connector_id}/browse",
    response_model=ConnectorBrowseResponse,
)
async def browse_connector_items(
    connector_id: str,
    parent_id: str | None = Query(None, max_length=500),
    query: str | None = Query(None, min_length=2, max_length=200),
    cursor: str | None = Query(None, max_length=4000),
    limit: int = Query(50, ge=1, le=100),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Browse real provider files, folders, or mail threads for Deal Intake."""
    config_row = await session.get(ConnectorConfigRow, connector_id)
    if (
        config_row is None
        or config_row.tenant_id != auth.tenant_id
        or not config_row.is_active
    ):
        raise HTTPException(404, "Connected source not found")
    await require_workspace_member(
        config_row.workspace_id, auth, session, min_role="viewer",
    )
    if config_row.connector_type not in {
        "gmail", "outlook", "google_drive", "onedrive",
    }:
        raise HTTPException(
            409,
            "This source cannot be browsed for Deal evidence",
        )

    from cyrenza.connectors.base import ConnectorContext
    from cyrenza.connectors.selection import browse_connected_source
    from cyrenza.db import get_redis
    from cyrenza.exceptions import ConnectorError

    ctx = ConnectorContext(
        tenant_id=auth.tenant_id,
        workspace_id=config_row.workspace_id,
        user_id=auth.user_id,
        db=session,
        redis=get_redis(),
        encryption_key=settings.connector_encryption_key,
        connector_id=config_row.id,
    )
    try:
        page = await browse_connected_source(
            config_row.connector_type,
            ctx,
            parent_id=parent_id,
            query=query,
            cursor=cursor,
            limit=limit,
        )
    except ConnectorError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {
        "connector_id": config_row.id,
        "connector_type": _public_connector_type(config_row.connector_type),
        "items": [asdict(item) for item in page.items],
        "next_cursor": page.next_cursor,
        "parent_id": page.parent_id,
        "query": page.query,
    }


@router.post(
    "/connectors/{connector_id}/verify",
    response_model=ConnectorVerificationResponse,
)
async def verify_connector_configuration(
    connector_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Verify this exact account through provider read and ingestion evidence."""
    config_row = await session.get(ConnectorConfigRow, connector_id)
    if (
        config_row is None
        or config_row.tenant_id != auth.tenant_id
        or not config_row.is_active
    ):
        raise HTTPException(404, "Connected source not found")
    await require_workspace_member(
        config_row.workspace_id, auth, session, min_role="admin",
    )
    from cyrenza.connectors.verification import verify_configured_connector
    from cyrenza.db import get_redis

    report = await verify_configured_connector(
        session,
        config=config_row,
        user_id=auth.user_id,
        redis=get_redis(),
        encryption_key=settings.connector_encryption_key,
    )
    await log_activity(
        auth,
        "connector.verification.checked",
        "connector",
        connector_id,
        details={
            "status": report["status"],
            "proof_level": report["proof_level"],
        },
        db=session,
    )
    await session.commit()
    return report
