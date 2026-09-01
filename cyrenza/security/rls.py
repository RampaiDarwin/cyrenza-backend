"""
PostgreSQL Row-Level Security policy definitions and migration helper.

Policies are created by Alembic, never by the application runtime.

Each tenant-scoped table gets a policy:
    USING (tenant_id = current_setting('app.current_tenant_id', true))

This makes it physically impossible for one tenant to read another's data,
even if application code forgets the WHERE clause.
"""

from __future__ import annotations

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

logger = structlog.get_logger(__name__)

# All tables with a tenant_id column. Every entry gets a tenant-isolation
# policy and fixed database-role policies. The list is mechanically
# derived from `grep tenant_id cyrenza/models.py`; the CI integrity test
# (tests/test_rls_audit.py) re-derives it and fails if these drift.
_TENANT_SCOPED_TABLES = [
    "activity_log",
    "agent_consultations",
    "api_keys",
    "artifact_provenance",
    "artifact_templates",
    "artifacts",
    "connector_configs",
    "connector_sync_logs",
    "conversations",
    "deal_documents",
    "deal_critical_dates",
    "deal_document_extraction_runs",
    "deal_document_interpretation_runs",
    "deal_document_relationships",
    "deal_intake_events",
    "deal_intake_files",
    "deal_intakes",
    "deal_origins",
    "deal_participants",
    "deal_policy_evaluations",
    "deal_policy_exceptions",
    "deal_production_exceptions",
    "deal_production_deliverables",
    "deal_property_links",
    "deal_diligence_issues",
    "deal_approval_checkpoints",
    "deal_decision_packages",
    "deal_investment_decisions",
    "deal_review_table_rows",
    "tabular_cell_revisions",
    "tabular_cell_sources",
    "tabular_cells",
    "tabular_columns",
    "tabular_comments",
    "tabular_activity",
    "tabular_tables",
    "tabular_subject_sources",
    "tabular_run_events",
    "tabular_runs",
    "tabular_subjects",
    "deal_underwriting_runs",
    "deal_underwriting_precedents",
    "deal_underwriting_scenarios",
    "deal_valuation_runs",
    "deal_variances",
    "deals",
    "deliverable_acceptances",
    "deliverable_evaluations",
    "document_entity_mentions",
    "document_candidate_facts",
    "document_candidate_fact_sources",
    "extracted_field_sources",
    "extracted_fields",
    "evaluation_findings",
    "firm_intelligence_records",
    "firm_policy_rules",
    "firm_policy_sets",
    "firm_policy_versions",
    "firm_standard_candidates",
    "firm_tabular_templates",
    "firm_house_style",
    "firm_document_mappings",
    "firm_knowledge_ingest_queue",
    "folder_classifications",
    "gdpr_purge_locks",
    "invitations",
    "human_review_sessions",
    "lease_records",
    "leases",
    "memories",
    "messages",
    "operating_statement_lines",
    "pending_ingestions",
    "properties",
    "property_asset_events",
    "property_business_plan_milestones",
    "property_covenant_definitions",
    "property_covenant_results",
    "property_lifecycle_deal_links",
    "property_performance_periods",
    "property_surveillance_reviews",
    "production_corrections",
    "production_deliverable_versions",
    "production_learning_events",
    "production_role_cost_rates",
    "professional_work",
    "professional_work_acceptances",
    "professional_work_components",
    "professional_work_candidate_fact_sources",
    "professional_work_candidate_facts",
    "professional_work_document_interpretation_runs",
    "professional_work_document_relationships",
    "professional_work_economics_events",
    "professional_work_evidence",
    "professional_work_exceptions",
    "professional_work_external_references",
    "professional_work_fact_sources",
    "professional_work_facts",
    "professional_work_output_acceptances",
    "professional_work_outputs",
    "professional_work_revisions",
    "professional_work_subjects",
    "rent_roll_entries",
    "routing_decisions",
    "security_audit_events",
    "streaming_message_snapshots",
    "tenant_embedding_budgets",
    "tenant_quotas",
    "tenant_template_overrides",
    "tenant_trust_overrides",
    "tool_invocation_audit",
    "upload_byte_ledger",
    "usage_events",
    "user_action_requests",
    "users",
    "vault_files",
    "vault_document_pages",
    "vault_document_structures",
    "vault_folder_import_items",
    "vault_folder_imports",
    "vault_folders",
    "walls",
    "workspace_members",
    "workspaces",
]

_SYSTEM_DATABASE_ROLES = {
    "identity": "cyrenza_identity",
    "worker": "cyrenza_worker",
    "platform": "cyrenza_platform",
}

# The firm root row is tenant-owned but uses its primary key, not tenant_id,
# as the RLS boundary.
_TENANT_ROOT_TABLES = {"tenants": "id"}
_RLS_PROTECTED_TABLES = tuple(_TENANT_SCOPED_TABLES) + tuple(_TENANT_ROOT_TABLES)

# Identity can only discover credentials before tenant context is known.
_IDENTITY_TABLES = {"api_keys", "invitations", "tenants", "users"}

# Platform access is deliberately limited to the data used by /v1/platform.
_PLATFORM_TABLES = {
    "connector_configs",
    "connector_sync_logs",
    "tenant_quotas",
    "tenants",
    "upload_byte_ledger",
    "usage_events",
    "users",
    "invitations",
    "security_audit_events",
    "workspaces",
}


def expected_rls_policies() -> set[tuple[str, str]]:
    expected: set[tuple[str, str]] = set()
    for table in _RLS_PROTECTED_TABLES:
        expected.add((table, f"{table}_tenant_isolation"))
        expected.add((table, f"{table}_worker_access"))
        if table in _IDENTITY_TABLES:
            expected.add((table, f"{table}_identity_lookup"))
        if table in _PLATFORM_TABLES:
            expected.add((table, f"{table}_platform_access"))
    return expected


async def apply_rls_policies(engine: AsyncEngine) -> int:
    """
    Enable RLS on all tenant-scoped tables. Returns count of policies applied.
    Idempotent — safe to call multiple times (drops and recreates policies).
    Only runs on PostgreSQL. No-op for SQLite.
    """
    if "postgresql" not in str(engine.url):
        logger.debug("rls_skipped_not_postgresql")
        return 0

    applied = 0

    async with engine.begin() as conn:
        for table in _RLS_PROTECTED_TABLES:
            try:
                # Check if table exists before applying
                result = await conn.execute(text(
                    "SELECT EXISTS (SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name = :table)"
                ), {"table": table})
                exists = result.scalar()

                if not exists:
                    logger.debug("rls_table_not_found", table=table)
                    continue

                for statement in rls_policy_statements(table):
                    await conn.execute(text(statement))

                applied += 1
                logger.debug("rls_policy_applied", table=table)

            # rationale: RLS apply guard; logged + reported via verify_rls_policies integrity check
            except Exception as e:
                logger.warning("rls_policy_failed", table=table, error=str(e)[:200])

    logger.info("rls_policies_applied", count=applied, total_tables=len(_RLS_PROTECTED_TABLES))
    return applied


def rls_policy_statements(table: str) -> tuple[str, ...]:
    """DDL statements applied by the separately privileged migration path."""
    if table not in _RLS_PROTECTED_TABLES:
        raise ValueError(f"Unknown tenant-scoped table: {table}")
    tenant_column = _TENANT_ROOT_TABLES.get(table, "tenant_id")
    tenant_predicate = (
        f"{tenant_column} = current_setting('app.current_tenant_id', true)"
    )
    statements = [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
        f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}",
        (
            f"CREATE POLICY {table}_tenant_isolation ON {table} "
            "FOR ALL "
            f"USING ({tenant_predicate}) "
            f"WITH CHECK ({tenant_predicate})"
        ),
        f"DROP POLICY IF EXISTS {table}_admin_bypass ON {table}",
        f"DROP POLICY IF EXISTS {table}_worker_access ON {table}",
        (
            f"CREATE POLICY {table}_worker_access ON {table} FOR ALL "
            f"USING (current_user = '{_SYSTEM_DATABASE_ROLES['worker']}') "
            f"WITH CHECK (current_user = '{_SYSTEM_DATABASE_ROLES['worker']}')"
        ),
    ]
    if table in _IDENTITY_TABLES:
        statements.extend((
            f"DROP POLICY IF EXISTS {table}_identity_lookup ON {table}",
            (
                f"CREATE POLICY {table}_identity_lookup ON {table} FOR SELECT "
                f"USING (current_user = '{_SYSTEM_DATABASE_ROLES['identity']}')"
            ),
        ))
    if table in _PLATFORM_TABLES:
        statements.extend((
            f"DROP POLICY IF EXISTS {table}_platform_access ON {table}",
            (
                f"CREATE POLICY {table}_platform_access ON {table} FOR ALL "
                f"USING (current_user = '{_SYSTEM_DATABASE_ROLES['platform']}') "
                f"WITH CHECK (current_user = '{_SYSTEM_DATABASE_ROLES['platform']}')"
            ),
        ))
    return tuple(statements)
