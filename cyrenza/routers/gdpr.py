"""GDPR compliance endpoints — data deletion, data export."""

from datetime import UTC, datetime
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import AfterValidator, BaseModel

from cyrenza.app_deps import AuthContext, get_current_user, get_session

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["gdpr"])

# Database timestamps are UTC. SQLite drops their timezone on read; the public
# boundary must still return the same instant after reload as after creation.
DeletionDate = Annotated[
    datetime,
    AfterValidator(lambda value: value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)),
]


class AccountDeletionRequestResponse(BaseModel):
    status: Literal["deletion_scheduled", "already_pending"]
    purge_date: DeletionDate | None = None
    message: str
    deletion_requested_at: DeletionDate | None = None


class AccountDeletionCancelResponse(BaseModel):
    status: Literal["deletion_cancelled"]
    message: str


class AccountDeletionStatusResponse(BaseModel):
    status: Literal["pending", "active", "suspended", "deactivated", "deletion_pending"]
    deletion_requested_at: DeletionDate | None = None
    purge_date: DeletionDate | None = None


@router.post("/users/me/request-deletion", response_model=AccountDeletionRequestResponse)
async def request_account_deletion(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """
    GDPR Article 17: Request account deletion.
    Starts the configured waiting period. Retained firm records can defer purge.
    User can cancel before cleanup begins by calling cancel-deletion.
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
            f"Your deletion request is scheduled for {purge_date.strftime('%Y-%m-%d')}, "
            "subject to applicable retention requirements. Shared firm work and "
            "retained evidence are not automatically deleted. You can cancel "
            "the request before cleanup begins."
        ),
    }


@router.post("/users/me/cancel-deletion", response_model=AccountDeletionCancelResponse)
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

    from cyrenza.security.data_purge import PurgeDeferredError, cancel_data_purge
    try:
        await cancel_data_purge(auth.user_id, auth.tenant_id, session)
    except PurgeDeferredError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()

    return {"status": "deletion_cancelled", "message": "Your deletion request has been cancelled."}


@router.get("/users/me/deletion-status", response_model=AccountDeletionStatusResponse)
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
