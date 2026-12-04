"""Cyrenza workforce control plane.

This router is separate from tenant administration. Every endpoint requires a
platform-workforce principal and may never be authorized by a tenant role.
"""

from fastapi import APIRouter, Depends

from cyrenza.auth.platform import get_platform_operator
from cyrenza.routers.platform.connectors import router as connectors_router
from cyrenza.routers.platform.tenants import router as tenants_router

router = APIRouter(
    prefix="/platform",
    tags=["platform"],
    dependencies=[Depends(get_platform_operator)],
)
router.include_router(tenants_router)
router.include_router(connectors_router)

__all__ = ["router"]
