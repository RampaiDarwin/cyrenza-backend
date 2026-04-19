"""Admin endpoints for connector credential rotation (PR-F2).

Three endpoints back the operator workflow described in
``docs/operations/connector_kek_rotation.md``:

* ``GET  /v1/admin/connectors/kek-status`` — current
  ``active_version`` + per-version row counts, so the operator can
  confirm a rotation is complete before retiring an old KEK.
* ``POST /v1/admin/connectors/backfill-envelope`` — convert every
  ``key_version IS NULL`` row to envelope form at the active
  version. Idempotent; safe to re-run.
* ``POST /v1/admin/connectors/rotate-kek`` — re-wrap every row
  at ``from_version`` to ``to_version``. Credentials ciphertext is
  not touched.

All three are admin-only and global (rotation is a tenant-agnostic
operation — the KEK protects every tenant's DEKs equally). Tenant
isolation isn't relevant here.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.connectors.crypto_envelope import (
    backfill_legacy_rows,
    load_kek_registry,
    rotate_kek_version,
)
from cyrenza.exceptions import ConnectorError
from cyrenza.models import ConnectorConfigRow
from cyrenza.routers.admin._common import require_admin_role

router = APIRouter(prefix="/admin/connectors", tags=["admin"])


@router.get("/kek-status")
async def kek_status(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Show the active KEK version + per-version row counts.

    Operator confirms rotation completion by checking that the
    "from" version's count is 0 before retiring its KEK.
    """
    require_admin_role(auth)
    registry = load_kek_registry()

    # Per-version counts including a NULL bucket for legacy rows.
    stmt = (
        select(ConnectorConfigRow.key_version, func.count())
        .group_by(ConnectorConfigRow.key_version)
    )
    rows = list((await session.execute(stmt)).all())
    counts: dict[str, int] = {}
    for version, count in rows:
        key = "legacy" if version is None else str(int(version))
        counts[key] = int(count)

    return {
        "active_version": registry.active_version,
        "registered_versions": sorted(registry.keys.keys()),
        "row_counts": counts,
        "envelope_enabled": registry.is_envelope_active,
    }


@router.post("/backfill-envelope")
async def backfill_envelope(
    payload: dict[str, Any] | None = None,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Convert legacy single-KEK rows to envelope form at the active
    version. Body: ``{"dry_run": bool, "batch_size": int = 100}``.

    Idempotent — re-running on a fully-converted store returns
    counts of zero. Per-batch transactional; safe to interrupt.
    """
    require_admin_role(auth)
    body = payload or {}
    dry_run = bool(body.get("dry_run", False))
    batch_size = int(body.get("batch_size", 100))
    if batch_size < 1 or batch_size > 1000:
        raise HTTPException(400, "batch_size must be between 1 and 1000")
    registry = load_kek_registry()
    try:
        result = await backfill_legacy_rows(
            dry_run=dry_run, batch_size=batch_size,
            registry=registry, db=session,
        )
    except ConnectorError as e:
        raise HTTPException(400, str(e))
    return {**result, "dry_run": dry_run, "batch_size": batch_size}


@router.post("/rotate-kek")
async def rotate_kek(
    payload: dict[str, Any] | None = None,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Re-wrap every row at ``from_version`` to ``to_version``.

    Body:
      * ``from_version``: int (required) — current key version.
      * ``to_version``:   int (required) — target key version.
      * ``dry_run``:      bool (default False).
      * ``batch_size``:   int (default 100).

    Both versions must be in the registry. Credentials ciphertext
    is never touched — only ``dek_wrapped`` and ``key_version``
    move. After this completes for every row, the operator can
    remove ``from_version`` from
    ``connector_encryption_keks_extra``.
    """
    require_admin_role(auth)
    body = payload or {}
    try:
        from_version = int(body["from_version"])
        to_version = int(body["to_version"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(
            400,
            "from_version and to_version are required integer fields",
        )
    dry_run = bool(body.get("dry_run", False))
    batch_size = int(body.get("batch_size", 100))
    if batch_size < 1 or batch_size > 1000:
        raise HTTPException(400, "batch_size must be between 1 and 1000")
    registry = load_kek_registry()
    try:
        result = await rotate_kek_version(
            from_version=from_version, to_version=to_version,
            dry_run=dry_run, batch_size=batch_size,
            registry=registry, db=session,
        )
    except ConnectorError as e:
        raise HTTPException(400, str(e))
    return {
        **result, "dry_run": dry_run, "batch_size": batch_size,
        "from_version": from_version, "to_version": to_version,
    }
