"""
Connector and adapter endpoints — connect external data sources,
trigger syncs, push artifacts to external systems.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from urllib.parse import urlencode

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from cyrenza.app_deps import get_current_user, get_session, AuthContext
from cyrenza.app_utils import log_activity, require_workspace_member
from cyrenza.config import get_settings
from cyrenza.models import ConnectorConfigRow, ConnectorSyncLogRow

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["connectors"])
settings = get_settings()


def _require_admin_or_owner(auth: AuthContext) -> None:
    if auth.role not in ("admin", "owner"):
        raise HTTPException(403, "Only admins and owners can manage connectors")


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


class AdapterPushRequest(BaseModel):
    artifact_id: str = Field(..., min_length=1)
    destination_config: dict = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Connector endpoints
# ---------------------------------------------------------------------------


@router.get("/connectors/available")
async def list_available_connectors(
    industry: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
):
    """List available connector types (static catalog)."""
    from cyrenza.connectors.registry import get_connector_registry
    registry = get_connector_registry()
    if industry:
        return {"connectors": registry.list_for_industry(industry)}
    return {"connectors": registry.list_available()}


@router.get("/connectors")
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
                "connector_type": r.connector_type,
                "display_name": r.display_name,
                "workspace_id": r.workspace_id,
                "is_active": r.is_active,
                "sync_schedule": r.sync_schedule,
                "last_sync_at": r.last_sync_at,
                "last_sync_status": r.last_sync_status,
                "sync_count": r.sync_count,
                "created_at": r.created_at,
            }
            for r in rows
        ],
    }


@router.post("/connectors/{connector_type}/connect", status_code=201)
async def connect_api_key(
    connector_type: str,
    body: ConnectApiKeyRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Connect an external system via API key."""
    _require_admin_or_owner(auth)

    # Workspace membership enforcement — connecting an external data
    # source affects everyone in the workspace; require ADMIN role.
    await require_workspace_member(
        body.workspace_id, auth, session, min_role="admin",
    )

    from cyrenza.connectors.registry import get_connector_registry
    from cyrenza.connectors.crypto import encrypt_credentials
    from cyrenza.connectors.base import ConnectorContext

    registry = get_connector_registry()
    connector = registry.instantiate(connector_type)
    if not connector:
        raise HTTPException(404, f"Unknown connector type: {connector_type}")
    if connector.auth_method != "api_key":
        raise HTTPException(400, f"Connector {connector_type} uses OAuth2, not API key")

    # Encrypt credentials. PR-F1 — encrypt_credentials returns a
    # 3-tuple now: (ciphertext, dek_wrapped, key_version). New rows
    # land in envelope shape; legacy single-KEK fallback returns
    # (ct, None, None) when active_version=0.
    credentials = {"api_key": body.api_key, **body.config}
    encrypted, dek_wrapped, key_version = encrypt_credentials(
        credentials, settings.connector_encryption_key,
    )

    # Test connection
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
    config_row = ConnectorConfigRow(
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        connector_type=connector_type,
        display_name=body.display_name or connector.display_name,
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
        "connector_type": connector_type,
        "display_name": config_row.display_name,
        "workspace_id": config_row.workspace_id,
        "is_active": True,
        "sync_schedule": config_row.sync_schedule,
        "created_at": config_row.created_at,
    }


@router.get("/connectors/{connector_type}/oauth/authorize")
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
    _require_admin_or_owner(auth)

    # Workspace membership enforcement — connecting via OAuth affects
    # everyone in the workspace; require ADMIN role.
    await require_workspace_member(workspace_id, auth, session, min_role="admin")

    from cyrenza.connectors.registry import get_connector_registry
    from cyrenza.connectors.oauth import generate_oauth_state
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
    from cyrenza.connectors.oauth import validate_oauth_state, exchange_code_for_tokens
    from cyrenza.connectors.registry import get_connector_registry
    from cyrenza.connectors.crypto import encrypt_credentials
    from cyrenza.connectors.sync_engine import _compute_next_sync
    from cyrenza.db import get_redis

    # Validate state (CSRF protection)
    context = await validate_oauth_state(state, get_redis())
    tenant_id = context["tenant_id"]
    user_id = context["user_id"]
    connector_type = context["connector_type"]
    workspace_id = context["workspace_id"]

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


@router.post("/connectors/{connector_id}/sync")
async def trigger_sync(
    connector_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Manually trigger a connector sync."""
    _require_admin_or_owner(auth)

    config_row = await session.get(ConnectorConfigRow, connector_id)
    if not config_row or config_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Connector not found")

    # Workspace membership enforcement — sync is mutating; require EDITOR.
    await require_workspace_member(
        config_row.workspace_id, auth, session, min_role="editor",
    )

    if not config_row.is_active:
        raise HTTPException(409, "Connector is disabled")

    from cyrenza.connectors.sync_engine import _execute_connector_sync
    from cyrenza.observability.task_manager import spawn as _spawn_task
    _spawn_task("connector_sync", _execute_connector_sync(connector_id))

    await log_activity(auth, "connector.sync.triggered", "connector", connector_id, db=session)

    return {"sync_started": True, "connector_id": connector_id}


@router.patch("/connectors/{connector_id}")
async def patch_connector(
    connector_id: str,
    body: ConnectorPatchRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Update connector config, schedule, or status."""
    _require_admin_or_owner(auth)

    config_row = await session.get(ConnectorConfigRow, connector_id)
    if not config_row or config_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Connector not found")

    # Workspace membership enforcement — connector config affects everyone
    # in the workspace; require ADMIN role.
    await require_workspace_member(
        config_row.workspace_id, auth, session, min_role="admin",
    )

    if body.sync_schedule is not None:
        config_row.sync_schedule = body.sync_schedule
        from cyrenza.connectors.sync_engine import _compute_next_sync
        config_row.next_sync_at = _compute_next_sync(body.sync_schedule)
    if body.config is not None:
        config_row.config = body.config
    if body.is_active is not None:
        config_row.is_active = body.is_active
    if body.display_name is not None:
        config_row.display_name = body.display_name

    await session.commit()
    return {
        "id": config_row.id,
        "connector_type": config_row.connector_type,
        "display_name": config_row.display_name,
        "is_active": config_row.is_active,
        "sync_schedule": config_row.sync_schedule,
        "next_sync_at": config_row.next_sync_at,
    }


@router.delete("/connectors/{connector_id}", status_code=204)
async def disconnect(
    connector_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Disconnect a connector (soft delete)."""
    _require_admin_or_owner(auth)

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


@router.get("/connectors/{connector_id}/logs")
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


@router.get("/connectors/{connector_id}/resources")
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

    from cyrenza.connectors.registry import get_connector_registry
    from cyrenza.connectors.base import ConnectorContext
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


# ---------------------------------------------------------------------------
# Adapter endpoints
# ---------------------------------------------------------------------------


@router.get("/adapters/available")
async def list_available_adapters(
    auth: AuthContext = Depends(get_current_user),
):
    """List available output adapter types."""
    from cyrenza.adapters.registry import get_adapter_registry
    return {"adapters": get_adapter_registry().list_available()}


@router.post("/adapters/{adapter_type}/push")
async def push_artifact(
    adapter_type: str,
    body: AdapterPushRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Push an artifact to an external system via an output adapter."""
    from cyrenza.adapters.registry import get_adapter_registry
    from cyrenza.models import ArtifactRow
    from cyrenza.vault.storage import read_file_bytes

    adapter = get_adapter_registry().instantiate(adapter_type)
    if not adapter:
        raise HTTPException(404, f"Unknown adapter type: {adapter_type}")

    # Load artifact
    artifact = await session.get(ArtifactRow, body.artifact_id)
    if not artifact or artifact.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Artifact not found")

    # Read artifact bytes
    artifact_bytes = await read_file_bytes(artifact.storage_path)

    # Push
    result = await adapter.push(
        artifact_bytes=artifact_bytes,
        artifact_metadata={
            "title": artifact.title,
            "format": artifact.format,
            "size_bytes": artifact.size_bytes,
            "download_url": artifact.download_url,
        },
        destination_config=body.destination_config,
    )

    if not result.success:
        raise HTTPException(502, f"Push failed: {result.message}")

    return {
        "success": True,
        "adapter_type": adapter_type,
        "external_id": result.external_id,
        "external_url": result.external_url,
        "message": result.message,
    }
