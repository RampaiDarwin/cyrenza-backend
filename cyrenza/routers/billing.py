"""Billing / usage endpoint."""

from fastapi import APIRouter, Depends, Query

from cyrenza.app_deps import get_current_user, get_session, AuthContext
from cyrenza.app_utils import require_workspace_member
from cyrenza.models import UsageSummaryResponse

router = APIRouter(tags=["billing"])


@router.get("/billing/usage", response_model=UsageSummaryResponse)
async def get_usage(
    auth: AuthContext = Depends(get_current_user),
    workspace_id: str | None = Query(None),
    session=Depends(get_session),
):
    # Workspace membership enforcement (read-only). Only checked when
    # ``workspace_id`` is provided; tenant-scoped queries fall through.
    if workspace_id:
        await require_workspace_member(
            workspace_id, auth, session, min_role="viewer",
        )

    from cyrenza.billing.usage import get_usage_summary
    return await get_usage_summary(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        db=session,
    )
