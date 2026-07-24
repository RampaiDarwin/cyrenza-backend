"""Administration for CRE operations, security, and Firm Intelligence."""

from __future__ import annotations

from fastapi import APIRouter

# PR-F2 — connector KEK rotation workflow.
from cyrenza.routers.admin.connectors import (
    backfill_envelope,
    kek_status,
    rotate_kek,
)
from cyrenza.routers.admin.connectors import router as _connectors_admin_router

# Tier E5 — corpus-budget approval workflow.
from cyrenza.routers.admin.corpus_budgets import (
    create_corpus_budget_approval,
    list_corpus_budget_approvals,
    revoke_corpus_budget_approval,
)
from cyrenza.routers.admin.corpus_budgets import router as _corpus_budgets_router

# Firm Intelligence historical corpus seeding and approval.
from cyrenza.routers.admin.firm_knowledge_seed import (
    approve_seed_job_endpoint,
    create_and_stage_seed_job,
    get_seed_job,
    list_seed_jobs,
    reject_seed_job_endpoint,
)
from cyrenza.routers.admin.firm_knowledge_seed import (
    router as _firm_knowledge_seed_router,
)

# Capability 3 — firm-POV review workflow.
from cyrenza.routers.admin.firm_pov import (
    approve_firm_pov,
    edit_firm_pov,
    get_firm_pov,
    list_firm_povs,
    reject_firm_pov,
)
from cyrenza.routers.admin.firm_pov import router as _firm_pov_router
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
    admin_list_tenants,
    admin_set_quota,
    admin_set_tenant_spend_limit,
    admin_tenant_usage,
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
router.include_router(_corpus_budgets_router)
router.include_router(_connectors_admin_router)
router.include_router(_firm_pov_router)
router.include_router(_walls_router)
router.include_router(_firm_knowledge_seed_router)


__all__ = [
    "router",
    # tenants
    "admin_list_tenants",
    "admin_set_quota",
    "admin_set_tenant_spend_limit",
    "admin_tenant_usage",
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
    # corpus budgets (Tier E5)
    "create_corpus_budget_approval",
    "list_corpus_budget_approvals",
    "revoke_corpus_budget_approval",
    # connector KEK rotation (PR-F2)
    "backfill_envelope",
    "kek_status",
    "rotate_kek",
    # walls (T-AE P1.2)
    "create_wall",
    "delete_wall",
    "get_wall",
    "list_walls",
    "toggle_wall",
    "update_wall",
]
