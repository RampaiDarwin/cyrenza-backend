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

from cyrenza.routers.admin.debug import (
    admin_agent_health,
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
    admin_reindex,
    admin_reload_agents,
    admin_review_rollup,
    list_ingestion_dlq,
    retry_ingestion,
)
from cyrenza.routers.admin.debug import router as _debug_router
from cyrenza.routers.admin.feature_flags import (
    delete_tenant_flag,
    list_tenant_flags,
    upsert_tenant_flag,
)
from cyrenza.routers.admin.feature_flags import router as _flags_router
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
# Tier E5 — corpus-budget approval workflow.
from cyrenza.routers.admin.corpus_budgets import (
    create_corpus_budget_approval,
    list_corpus_budget_approvals,
    revoke_corpus_budget_approval,
)
from cyrenza.routers.admin.corpus_budgets import router as _corpus_budgets_router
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
# PR7 — routing tuner workflow.
from cyrenza.routers.admin.routing import (
    approve_routing_proposal,
    get_routing_thresholds,
    list_routing_proposals,
    reject_routing_proposal,
)
from cyrenza.routers.admin.routing import router as _routing_tuner_router
# PR-F2 — connector KEK rotation workflow.
from cyrenza.routers.admin.connectors import (
    backfill_envelope,
    kek_status,
    rotate_kek,
)
from cyrenza.routers.admin.connectors import router as _connectors_admin_router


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
]
