"""Administration for CRE operations, security, and Firm Intelligence."""

from __future__ import annotations

from fastapi import APIRouter

from cyrenza.routers.admin.quotas import (
    admin_daily_spend,
    admin_upload_byte_budget,
    admin_upload_byte_budget_reset,
    get_embedding_budget,
)
from cyrenza.routers.admin.quotas import router as _quotas_router
from cyrenza.routers.admin.templates import (
    delete_template_override,
    get_tenant_house_style,
    list_template_overrides,
    put_tenant_house_style,
    upsert_template_override,
)
from cyrenza.routers.admin.templates import router as _templates_router
from cyrenza.routers.admin.tenants import (
    admin_set_tenant_spend_limit,
)
from cyrenza.routers.admin.tenants import router as _tenants_router

# Ethical-wall administration.
from cyrenza.routers.admin.walls import (
    create_wall,
    delete_wall,
    get_wall,
    list_walls,
    toggle_wall,
    update_wall,
)
from cyrenza.routers.admin.walls import router as _walls_router

router = APIRouter(tags=["admin"])
router.include_router(_tenants_router)
router.include_router(_quotas_router)
router.include_router(_templates_router)
router.include_router(_walls_router)


__all__ = [
    "router",
    # tenants
    "admin_set_tenant_spend_limit",
    # quotas
    "admin_daily_spend",
    "admin_upload_byte_budget",
    "admin_upload_byte_budget_reset",
    "get_embedding_budget",
    # templates
    "delete_template_override",
    "get_tenant_house_style",
    "list_template_overrides",
    "put_tenant_house_style",
    "upsert_template_override",
    # walls (T-AE P1.2)
    "create_wall",
    "delete_wall",
    "get_wall",
    "list_walls",
    "toggle_wall",
    "update_wall",
]
