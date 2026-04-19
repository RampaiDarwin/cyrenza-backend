"""
PostgreSQL Row-Level Security (RLS) policies for multi-tenant isolation.
Applied at startup. No-op for SQLite (test environment).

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
# policy and an admin-bypass policy at startup. The list is mechanically
# derived from `grep tenant_id cyrenza/models.py`; the CI integrity test
# (tests/test_rls_audit.py) re-derives it and fails if these drift.
_TENANT_SCOPED_TABLES = [
    "activity_log",
    "agent_behavior_drift_alerts",
    "agent_eval_runs",
    "agent_smoke_runs",
    "agent_watchers",
    "api_keys",
    "artifact_provenance",
    "artifact_review_rollups",
    "artifact_templates",
    "artifacts",
    "connector_configs",
    "connector_sync_logs",
    "conversations",
    "execution_phase_logs",
    "execution_plans",
    "failure_rate_daily",
    "firm_house_style",
    "firm_knowledge_ingest_queue",
    "invitations",
    "memories",
    "messages",
    "pending_ingestions",
    "routing_decisions",
    "scheduled_runs",
    "tenant_embedding_budgets",
    "tenant_feature_flags",
    "tenant_prompt_overrides",
    "tenant_quotas",
    "tenant_template_overrides",
    "tenant_trust_overrides",
    "tool_invocation_audit",
    "upload_byte_ledger",
    "usage_events",
    "users",
    "vault_files",
    "vault_folders",
    "watcher_firings",
    "webhooks",
    "workflow_output_edits",
    "workflow_runs",
    "workflows",
    "workspaces",
]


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
        for table in _TENANT_SCOPED_TABLES:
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

                # Enable RLS on the table
                await conn.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))

                # Force RLS even for table owner (defense-in-depth)
                await conn.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))

                # Drop existing policy if any (idempotent)
                await conn.execute(text(
                    f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}"
                ))

                # Create tenant isolation policy
                # current_setting('app.current_tenant_id', true) returns NULL if not set
                # This means: if no tenant_id is set, NO rows are visible (safe default)
                await conn.execute(text(
                    f"CREATE POLICY {table}_tenant_isolation ON {table} "
                    f"USING (tenant_id = current_setting('app.current_tenant_id', true))"
                ))

                # Admin bypass policy: when app.is_admin = 'true', all rows visible
                await conn.execute(text(
                    f"DROP POLICY IF EXISTS {table}_admin_bypass ON {table}"
                ))
                await conn.execute(text(
                    f"CREATE POLICY {table}_admin_bypass ON {table} "
                    f"USING (current_setting('app.is_admin', true) = 'true')"
                ))

                applied += 1
                logger.debug("rls_policy_applied", table=table)

            # rationale: RLS apply guard; logged + reported via verify_rls_policies integrity check
            except Exception as e:
                logger.warning("rls_policy_failed", table=table, error=str(e)[:200])

    logger.info("rls_policies_applied", count=applied, total_tables=len(_TENANT_SCOPED_TABLES))
    return applied


async def set_admin_context(session) -> None:
    """
    Enable admin bypass for cross-tenant queries.
    Must be called within an active transaction.
    Use sparingly — only for admin endpoints and migrations.
    """
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))


async def clear_admin_context(session) -> None:
    """Revoke admin bypass. SET LOCAL auto-reverts at transaction end anyway."""
    await session.execute(text("SET LOCAL app.is_admin = 'false'"))
