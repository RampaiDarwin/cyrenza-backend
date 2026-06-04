"""Admin endpoints — package layout.

The original single-file ``cyrenza/routers/admin.py`` grew to 1,570
lines with 33 endpoints covering five unrelated concerns. PR-I5b split
it into focused sub-routers:

  * :mod:`.tenants`       — tenant CRUD, quotas, spend limits
  * :mod:`.quotas`        — upload-byte + embedding + daily-spend budgets
  * :mod:`.feature_flags` — per-tenant flag overrides
  * :mod:`.templates`     — artifact-template overrides + firm house style
  * :mod:`.debug`         — traces, metrics rollups, ingestion DLQ, ops

Every URL path from the monolith is preserved; the external contract
is unchanged. The public Python import surface is preserved too —
every handler function remains importable as
``from cyrenza.routers.admin import <name>`` so tests and any other
callers that reached in to invoke handlers directly keep working.
"""

from __future__ import annotations

from fastapi import APIRouter

# Phase H Week 5 — admin endpoints for the matter async-work queue.
from cyrenza.routers.admin.async_work import router as _async_work_router

# Capability 2 — benchmark triage endpoints.
from cyrenza.routers.admin.benchmarks import (
    get_benchmark_run,
    list_benchmark_runs,
)
from cyrenza.routers.admin.benchmarks import router as _benchmarks_admin_router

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
from cyrenza.routers.admin.debug import (
    admin_agent_health,
    admin_chat_reviewer_flagged_messages,
    admin_chat_reviewer_stats,
    admin_debug_trace_by_message,
    admin_debug_trace_by_request,
    admin_debug_trace_by_stream,
    admin_force_circuit_breaker,
    admin_list_circuit_breakers,
    admin_metrics_cost,
    admin_metrics_drift,
    admin_metrics_drift_ack,
    admin_metrics_drift_baselines,
    admin_metrics_failure_rates,
    admin_metrics_overview,
    admin_metrics_watchers,
    admin_quality_overview,
    admin_reindex,
    admin_reload_agents,
    admin_review_rollup,
    list_ingestion_dlq,
    retry_ingestion,
)
from cyrenza.routers.admin.debug import router as _debug_router

# Capability 1 follow-up — embedding-budget flag-flip observation surface.
from cyrenza.routers.admin.embedding_budget import (
    flag_flip_readiness,
    list_embedding_budget_status,
    set_enforcement_for_tenant,
)
from cyrenza.routers.admin.embedding_budget import router as _embedding_budget_router
from cyrenza.routers.admin.feature_flags import (
    delete_tenant_flag,
    list_tenant_flags,
    upsert_tenant_flag,
)
from cyrenza.routers.admin.feature_flags import router as _flags_router

# Phase H.3 — historical-seeding admin endpoints (firm-knowledge bulk
# legacy upload + admin approval flow).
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

# Capability 2 — learning-effectiveness dashboard.
from cyrenza.routers.admin.learning import (
    get_learning_effectiveness,
)
from cyrenza.routers.admin.learning import router as _learning_router
from cyrenza.routers.admin.quotas import (
    admin_daily_spend,
    admin_upload_byte_budget,
    admin_upload_byte_budget_reset,
    get_embedding_budget,
)
from cyrenza.routers.admin.quotas import router as _quotas_router

# PR7 — routing tuner workflow.
from cyrenza.routers.admin.routing import (
    approve_routing_proposal,
    get_routing_thresholds,
    list_routing_proposals,
    reject_routing_proposal,
)
from cyrenza.routers.admin.routing import router as _routing_tuner_router

# PR6 — shadow-test workflow.
from cyrenza.routers.admin.shadow_tests import (
    abandon_shadow_test,
    create_shadow_test,
    get_shadow_test,
    list_shadow_diffs,
    list_shadow_tests,
    promote_shadow_test,
)
from cyrenza.routers.admin.shadow_tests import router as _shadow_tests_router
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

# T-AE Phase 1 P1.2 — ethical-wall / Chinese-wall CRUD.
from cyrenza.routers.admin.walls import (
    create_wall,
    delete_wall,
    get_wall,
    list_walls,
    toggle_wall,
    update_wall,
)
from cyrenza.routers.admin.walls import router as _walls_router

# Phase G6 — per-workflow learning dashboard.
from cyrenza.routers.admin.workflow_learning import (
    get_workflow_learning_report,
)
from cyrenza.routers.admin.workflow_learning import (
    router as _workflow_learning_router,
)

# Phase G8 — conversation→catalog-workflow promotion.
from cyrenza.routers.admin.workflow_promotion import (
    promote_from_message,
)
from cyrenza.routers.admin.workflow_promotion import (
    router as _workflow_promotion_router,
)

router = APIRouter(tags=["admin"])
router.include_router(_tenants_router)
router.include_router(_quotas_router)
router.include_router(_flags_router)
router.include_router(_templates_router)
router.include_router(_debug_router)
router.include_router(_corpus_budgets_router)
router.include_router(_shadow_tests_router)
router.include_router(_routing_tuner_router)
router.include_router(_connectors_admin_router)
router.include_router(_learning_router)
router.include_router(_benchmarks_admin_router)
router.include_router(_firm_pov_router)
router.include_router(_embedding_budget_router)
router.include_router(_walls_router)
router.include_router(_workflow_promotion_router)
router.include_router(_workflow_learning_router)
router.include_router(_async_work_router)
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
    # feature_flags
    "delete_tenant_flag",
    "list_tenant_flags",
    "upsert_tenant_flag",
    # templates
    "delete_template_override",
    "get_tenant_house_style",
    "list_template_overrides",
    "put_tenant_house_style",
    "upsert_template_override",
    # debug / metrics / ops
    "admin_agent_health",
    "admin_debug_trace_by_message",
    "admin_debug_trace_by_request",
    "admin_debug_trace_by_stream",
    "admin_force_circuit_breaker",
    "admin_list_circuit_breakers",
    "admin_metrics_cost",
    "admin_metrics_drift",
    "admin_metrics_drift_ack",
    "admin_metrics_drift_baselines",
    "admin_metrics_failure_rates",
    "admin_metrics_overview",
    "admin_metrics_watchers",
    "admin_reindex",
    "admin_reload_agents",
    "admin_review_rollup",
    "admin_chat_reviewer_flagged_messages",
    "admin_chat_reviewer_stats",
    "admin_quality_overview",
    "list_ingestion_dlq",
    "retry_ingestion",
    # corpus budgets (Tier E5)
    "create_corpus_budget_approval",
    "list_corpus_budget_approvals",
    "revoke_corpus_budget_approval",
    # shadow tests (PR6)
    "abandon_shadow_test",
    "create_shadow_test",
    "get_shadow_test",
    "list_shadow_diffs",
    "list_shadow_tests",
    "promote_shadow_test",
    # routing tuner (PR7)
    "approve_routing_proposal",
    "get_routing_thresholds",
    "list_routing_proposals",
    "reject_routing_proposal",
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
    # workflow promotion (Phase G8)
    "promote_from_message",
    # workflow learning (Phase G6)
    "get_workflow_learning_report",
]
