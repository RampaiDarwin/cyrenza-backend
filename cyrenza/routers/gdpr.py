"""GDPR compliance endpoints — data deletion, data export."""

import structlog
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from cyrenza.app_deps import AuthContext, get_current_user, get_session

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["gdpr"])


@router.post("/users/me/request-deletion")
async def request_account_deletion(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """
    GDPR Article 17: Request account deletion.
    Starts a 30-day retention period. After 30 days, all data is permanently purged.
    User can cancel within the retention period by calling cancel-deletion.
    """
    from cyrenza.models import UserRow
    user = await session.get(UserRow, auth.user_id)
    if not user:
        raise HTTPException(404, "User not found")

    if user.role == "owner":
        raise HTTPException(
            400, "Organization owner cannot request deletion. Transfer ownership first."
        )

    if user.status == "deletion_pending":
        # Recompute purge_date from the original request timestamp so the
        # response shape stays consistent (frontend reads `purge_date` for
        # banner display).
        from datetime import timedelta

        from cyrenza.security.data_purge import DELETION_RETENTION_DAYS
        purge_date_dt = (
            user.deletion_requested_at + timedelta(days=DELETION_RETENTION_DAYS)
            if user.deletion_requested_at else None
        )
        return {
            "status": "already_pending",
            "purge_date": purge_date_dt.isoformat() if purge_date_dt else None,
            "message": "Deletion already requested",
            "deletion_requested_at": user.deletion_requested_at,
        }

    from cyrenza.security.data_purge import schedule_data_purge
    purge_date = await schedule_data_purge(auth.user_id, auth.tenant_id, session)
    await session.commit()

    return {
        "status": "deletion_scheduled",
        "purge_date": purge_date.isoformat(),
        "message": (
            "Your account and all associated data will be permanently deleted "
            f"on {purge_date.strftime('%Y-%m-%d')}. You can cancel this request "
            "within the retention period."
        ),
    }


@router.post("/users/me/cancel-deletion")
async def cancel_account_deletion(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Cancel a pending deletion request within the retention period."""
    from cyrenza.models import UserRow
    user = await session.get(UserRow, auth.user_id)
    if not user:
        raise HTTPException(404, "User not found")

    if user.status != "deletion_pending":
        raise HTTPException(400, "No pending deletion request")

    from cyrenza.security.data_purge import cancel_data_purge
    await cancel_data_purge(auth.user_id, auth.tenant_id, session)
    await session.commit()

    return {"status": "deletion_cancelled", "message": "Your deletion request has been cancelled."}


@router.get("/users/me/deletion-status")
async def get_deletion_status(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Check the status of a deletion request."""
    from cyrenza.models import UserRow
    user = await session.get(UserRow, auth.user_id)
    if not user:
        raise HTTPException(404, "User not found")

    if user.status == "deletion_pending" and user.deletion_requested_at:
        from datetime import timedelta

        from cyrenza.security.data_purge import DELETION_RETENTION_DAYS
        purge_date = user.deletion_requested_at + timedelta(days=DELETION_RETENTION_DAYS)
        return {
            "status": "deletion_pending",
            "deletion_requested_at": user.deletion_requested_at,
            "purge_date": purge_date.isoformat(),
        }

    return {"status": user.status, "deletion_requested_at": None}


@router.post("/users/me/export-data")
async def export_user_data(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """
    GDPR Article 20: Export all user data in portable format.
    Returns a ZIP file containing JSON files per data category.
    """
    from cyrenza.security.data_export import generate_user_export

    try:
        zip_bytes = await generate_user_export(auth.user_id, auth.tenant_id, session)
    # rationale: router-level guard; log the cause server-side, return a generic
    # message. 2026-07-02: stopped leaking the raw exception (storage paths / IO
    # detail / potential PII) to the client — info-disclosure regression.
    except Exception as e:
        logger.error("gdpr_export_failed", user_id=auth.user_id,
                     tenant_id=auth.tenant_id, error=str(e)[:200])
        raise HTTPException(500, "Export failed. Please try again or contact support.") from e

    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename=cyrenza_export_{auth.user_id[:8]}.zip",
        },
    )
