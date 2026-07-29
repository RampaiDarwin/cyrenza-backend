"""Global connector-key operations reserved for Cyrenza workforce."""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select

from cyrenza.app_deps import AuthContext, get_platform_session
from cyrenza.auth.platform import get_platform_operator
from cyrenza.connectors.crypto_envelope import (
    backfill_legacy_rows,
    load_kek_registry,
    rotate_kek_version,
)
from cyrenza.exceptions import ConnectorError
from cyrenza.models import ConnectorConfigRow

router = APIRouter(prefix="/connectors")
logger = structlog.get_logger(__name__)


@router.get("/kek-status")
async def kek_status(
    operator: AuthContext = Depends(get_platform_operator),
    session=Depends(get_platform_session),
) -> dict[str, Any]:
    registry = load_kek_registry()
    rows = list((await session.execute(
        select(ConnectorConfigRow.key_version, func.count())
        .group_by(ConnectorConfigRow.key_version)
    )).all())
    counts = {
        "legacy" if version is None else str(int(version)): int(count)
        for version, count in rows
    }
    logger.info(
        "platform_connector_kek_status_read",
        operator_id=operator.user_id,
    )
    return {
        "active_version": registry.active_version,
        "registered_versions": sorted(registry.keys.keys()),
        "row_counts": counts,
        "envelope_enabled": registry.is_envelope_active,
    }


@router.post("/backfill-envelope")
async def backfill_envelope(
    payload: dict[str, Any] | None = None,
    operator: AuthContext = Depends(get_platform_operator),
    session=Depends(get_platform_session),
) -> dict[str, Any]:
    body = payload or {}
    dry_run = bool(body.get("dry_run", False))
    batch_size = int(body.get("batch_size", 100))
    if batch_size < 1 or batch_size > 1000:
        raise HTTPException(400, "batch_size must be between 1 and 1000")
    try:
        result = await backfill_legacy_rows(
            dry_run=dry_run,
            batch_size=batch_size,
            registry=load_kek_registry(),
            db=session,
        )
    except ConnectorError as exc:
        raise HTTPException(400, str(exc)) from exc
    logger.warning(
        "platform_connector_envelope_backfill",
        operator_id=operator.user_id,
        dry_run=dry_run,
        affected=result,
    )
    return {**result, "dry_run": dry_run, "batch_size": batch_size}


@router.post("/rotate-kek")
async def rotate_kek(
    payload: dict[str, Any] | None = None,
    operator: AuthContext = Depends(get_platform_operator),
    session=Depends(get_platform_session),
) -> dict[str, Any]:
    body = payload or {}
    try:
        from_version = int(body["from_version"])
        to_version = int(body["to_version"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            400,
            "from_version and to_version are required integer fields",
        ) from exc
    dry_run = bool(body.get("dry_run", False))
    batch_size = int(body.get("batch_size", 100))
    if batch_size < 1 or batch_size > 1000:
        raise HTTPException(400, "batch_size must be between 1 and 1000")
    try:
        result = await rotate_kek_version(
            from_version=from_version,
            to_version=to_version,
            dry_run=dry_run,
            batch_size=batch_size,
            registry=load_kek_registry(),
            db=session,
        )
    except ConnectorError as exc:
        raise HTTPException(400, str(exc)) from exc
    logger.warning(
        "platform_connector_kek_rotated",
        operator_id=operator.user_id,
        from_version=from_version,
        to_version=to_version,
        dry_run=dry_run,
        affected=result,
    )
    return {
        **result,
        "dry_run": dry_run,
        "batch_size": batch_size,
        "from_version": from_version,
        "to_version": to_version,
    }
