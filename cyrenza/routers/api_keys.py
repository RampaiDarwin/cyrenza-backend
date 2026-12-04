"""Tenant-scoped service-key lifecycle."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.routers.admin._common import require_admin_role
from cyrenza.security.api_key_authorization import validate_api_key_scopes
from cyrenza.security.api_key_crypto import hash_new_api_key
from cyrenza.security.audit import log_security_event

router = APIRouter(tags=["api_keys"])

_DEFAULT_EXPIRY_DAYS = 90
_MAX_EXPIRY_DAYS = 365


class CreateApiKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str]
    expires_in_days: int = Field(
        default=_DEFAULT_EXPIRY_DAYS,
        ge=1,
        le=_MAX_EXPIRY_DAYS,
    )


class RotateApiKeyRequest(BaseModel):
    expires_in_days: int = Field(
        default=_DEFAULT_EXPIRY_DAYS,
        ge=1,
        le=_MAX_EXPIRY_DAYS,
    )


@router.get("/api-keys")
async def list_api_keys(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin_role(auth)
    from cyrenza.models import ApiKeyRow

    rows = (await session.execute(
        select(ApiKeyRow)
        .where(ApiKeyRow.tenant_id == auth.tenant_id)
        .order_by(ApiKeyRow.created_at.desc())
    )).scalars().all()
    return [
        {
            "key_id": row.id,
            "principal_type": "service",
            "name": row.name,
            "key_prefix": row.key_prefix,
            "scopes": row.scopes,
            "created_by_user_id": row.user_id,
            "created_at": row.created_at,
            "expires_at": row.expires_at,
            "last_used_at": row.last_used_at,
            "revoked_at": row.revoked_at,
            "rotated_from_key_id": row.rotated_from_key_id,
            "replaced_by_key_id": row.replaced_by_key_id,
        }
        for row in rows
    ]


@router.post("/api-keys", status_code=201)
async def create_api_key(
    body: CreateApiKeyRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin_role(auth)
    from cyrenza.models import ApiKeyRow

    scopes = validate_api_key_scopes(body.scopes)
    raw_key = f"cyrenza_sk_{secrets.token_urlsafe(32)}"
    key_hash, key_hash_algo = hash_new_api_key(raw_key)
    expires_at = datetime.now(UTC) + timedelta(days=body.expires_in_days)

    api_key = ApiKeyRow(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        key_prefix=raw_key[:20],
        key_hash=key_hash,
        key_hash_algo=key_hash_algo,
        name=body.name.strip(),
        scopes=scopes,
        expires_at=expires_at,
    )
    session.add(api_key)
    await session.flush()
    await log_security_event(
        "service_key.created",
        auth.tenant_id,
        auth.user_id,
        actor_email=auth.email,
        principal_type=auth.principal_type,
        resource_type="api_key",
        resource_id=api_key.id,
        request_id=auth.request_id or None,
        details={
            "name": api_key.name,
            "scopes": scopes,
            "expires_at": expires_at.isoformat(),
        },
        db=session,
    )
    await session.commit()

    return {
        "key_id": api_key.id,
        "principal_type": "service",
        "key": raw_key,
        "key_prefix": api_key.key_prefix,
        "name": api_key.name,
        "scopes": scopes,
        "expires_at": expires_at,
        "created_at": api_key.created_at,
    }


@router.delete("/api-keys/{key_id}", status_code=204)
async def delete_api_key(
    key_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin_role(auth)
    from cyrenza.models import ApiKeyRow

    key = (await session.execute(
        select(ApiKeyRow).where(
            ApiKeyRow.id == key_id,
            ApiKeyRow.tenant_id == auth.tenant_id,
        )
    )).scalar_one_or_none()
    if key is None:
        raise HTTPException(404, "API key not found")
    if key.revoked_at is None:
        key.revoked_at = datetime.now(UTC)
        key.revoked_by_user_id = auth.user_id
        await log_security_event(
            "service_key.revoked",
            auth.tenant_id,
            auth.user_id,
            actor_email=auth.email,
            principal_type=auth.principal_type,
            resource_type="api_key",
            resource_id=key.id,
            request_id=auth.request_id or None,
            details={"name": key.name, "scopes": key.scopes},
            db=session,
        )
        await session.commit()


@router.post("/api-keys/{key_id}/rotate", status_code=201)
async def rotate_api_key(
    key_id: str,
    body: RotateApiKeyRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Atomically revoke a service key and issue its one-time successor."""
    require_admin_role(auth)
    from cyrenza.models import ApiKeyRow

    old_key = (await session.execute(
        select(ApiKeyRow).where(
            ApiKeyRow.id == key_id,
            ApiKeyRow.tenant_id == auth.tenant_id,
        )
    )).scalar_one_or_none()
    if old_key is None:
        raise HTTPException(404, "API key not found")
    if old_key.revoked_at is not None or old_key.replaced_by_key_id is not None:
        raise HTTPException(409, "API key has already been revoked or rotated")

    raw_key = f"cyrenza_sk_{secrets.token_urlsafe(32)}"
    key_hash, key_hash_algo = hash_new_api_key(raw_key)
    expires_at = datetime.now(UTC) + timedelta(days=body.expires_in_days)
    successor = ApiKeyRow(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        key_prefix=raw_key[:20],
        key_hash=key_hash,
        key_hash_algo=key_hash_algo,
        name=old_key.name,
        scopes=list(old_key.scopes or []),
        expires_at=expires_at,
        rotated_from_key_id=old_key.id,
    )
    session.add(successor)
    await session.flush()
    old_key.revoked_at = datetime.now(UTC)
    old_key.revoked_by_user_id = auth.user_id
    old_key.replaced_by_key_id = successor.id
    await log_security_event(
        "service_key.rotated",
        auth.tenant_id,
        auth.user_id,
        actor_email=auth.email,
        principal_type=auth.principal_type,
        resource_type="api_key",
        resource_id=old_key.id,
        request_id=auth.request_id or None,
        details={
            "successor_key_id": successor.id,
            "name": successor.name,
            "scopes": successor.scopes,
            "expires_at": expires_at.isoformat(),
        },
        db=session,
    )
    await session.commit()
    return {
        "key_id": successor.id,
        "rotated_from_key_id": old_key.id,
        "principal_type": "service",
        "key": raw_key,
        "key_prefix": successor.key_prefix,
        "name": successor.name,
        "scopes": successor.scopes,
        "expires_at": expires_at,
        "created_at": successor.created_at,
    }
