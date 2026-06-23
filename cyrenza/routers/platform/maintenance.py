"""``/v1/platform/maintenance`` — global maintenance-mode toggle.

In-memory toggle for dev. Production should back this with a singleton
``platform_settings`` row (or a Redis key) so the state survives restarts
and so a multi-worker deployment sees a consistent value. Until then,
each worker process holds its own copy — fine for the single-process
dev uvicorn the admin app talks to.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from cyrenza.app_deps import AuthContext, get_current_user
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])


class MaintenanceResponse(BaseModel):
    is_active: bool
    message: str
    started_at: str | None
    expected_end: str | None


class MaintenanceRequest(BaseModel):
    message: str
    expected_duration_minutes: int


# Module-level state — see docstring caveat about multi-worker.
_state: dict[str, str | bool | None] = {
    "is_active": False,
    "message": "",
    "started_at": None,
    "expected_end": None,
}


def _snapshot() -> MaintenanceResponse:
    return MaintenanceResponse(
        is_active=bool(_state["is_active"]),
        message=str(_state["message"] or ""),
        started_at=_state.get("started_at") or None,  # type: ignore[arg-type]
        expected_end=_state.get("expected_end") or None,  # type: ignore[arg-type]
    )


@router.get("/platform/maintenance", response_model=MaintenanceResponse)
async def get_maintenance(
    auth: AuthContext = Depends(get_current_user),
) -> MaintenanceResponse:
    require_platform_admin(auth)
    return _snapshot()


@router.post(
    "/platform/maintenance/enable", response_model=MaintenanceResponse,
)
async def enable_maintenance(
    body: MaintenanceRequest,
    auth: AuthContext = Depends(get_current_user),
) -> MaintenanceResponse:
    require_platform_admin(auth)
    now = datetime.now(UTC)
    _state["is_active"] = True
    _state["message"] = body.message
    _state["started_at"] = now.isoformat()
    _state["expected_end"] = (
        now + timedelta(minutes=max(1, body.expected_duration_minutes))
    ).isoformat()
    return _snapshot()


@router.post(
    "/platform/maintenance/disable", response_model=MaintenanceResponse,
)
async def disable_maintenance(
    auth: AuthContext = Depends(get_current_user),
) -> MaintenanceResponse:
    require_platform_admin(auth)
    _state["is_active"] = False
    _state["message"] = ""
    _state["started_at"] = None
    _state["expected_end"] = None
    return _snapshot()


__all__ = ["router"]
