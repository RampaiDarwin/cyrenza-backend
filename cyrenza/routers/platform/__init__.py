"""Platform-admin endpoints — package layout.

The Cyrenza admin app (apps/admin/) consumes a ``/v1/platform/*`` namespace
distinct from the tenant-facing ``/v1/admin/*`` namespace. ``/v1/admin/*``
endpoints are CALLED BY a tenant admin to manage their own tenant;
``/v1/platform/*`` endpoints are CALLED BY a Cyrenza platform operator to
manage the platform (every tenant, every operator, system health, etc).

Sub-routers:
  * :mod:`.dashboard`     — platform-wide stats rollup
  * :mod:`.customers`     — tenant CRUD with god-view detail
  * :mod:`.system`        — service health rollup
  * :mod:`.agents`        — agent catalog read
  * :mod:`.models`        — LLM model catalog read
  * :mod:`.features`      — feature-flag global CRUD
  * :mod:`.billing`       — revenue + usage overview
  * :mod:`.compliance`    — SOC2 / ISO / HIPAA status
  * :mod:`.onboarding`    — signup-funnel pipeline
  * :mod:`.audit`         — system-wide activity log
  * :mod:`.maintenance`   — global maintenance-mode toggle
  * :mod:`.operators`     — platform-operator user CRUD
  * :mod:`.impersonate`   — admin impersonation with audit trail
"""

from __future__ import annotations

from fastapi import APIRouter

from cyrenza.routers.platform.agents import router as agents_router
from cyrenza.routers.platform.audit import router as audit_router
from cyrenza.routers.platform.billing import router as billing_router
from cyrenza.routers.platform.compliance import router as compliance_router
from cyrenza.routers.platform.customers import router as customers_router
from cyrenza.routers.platform.dashboard import router as dashboard_router
from cyrenza.routers.platform.features import router as features_router
from cyrenza.routers.platform.impersonate import router as impersonate_router
from cyrenza.routers.platform.maintenance import router as maintenance_router
from cyrenza.routers.platform.models import router as models_router
from cyrenza.routers.platform.onboarding import router as onboarding_router
from cyrenza.routers.platform.operators import router as operators_router
from cyrenza.routers.platform.system import router as system_router

router = APIRouter()
router.include_router(dashboard_router)
router.include_router(customers_router)
router.include_router(system_router)
router.include_router(agents_router)
router.include_router(models_router)
router.include_router(features_router)
router.include_router(billing_router)
router.include_router(compliance_router)
router.include_router(onboarding_router)
router.include_router(audit_router)
router.include_router(maintenance_router)
router.include_router(operators_router)
router.include_router(impersonate_router)

__all__ = ["router"]
