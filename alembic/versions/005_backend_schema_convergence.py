"""Apply the backend's schema and worker isolation after the frozen baseline.

The data changes tolerate databases used with the earlier local variant of
001. Historical routing, ingestion and invitation records are preserved.
"""

from __future__ import annotations

from alembic import op

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None

_TABULAR_CHANGE_TABLES = (
    "tabular_tables",
    "tabular_columns",
    "tabular_subjects",
    "tabular_cells",
    "tabular_cell_sources",
    "tabular_subject_sources",
    "tabular_runs",
    "tabular_comments",
)


def upgrade() -> None:
    op.execute("""
        ALTER TABLE pending_ingestions
            ADD COLUMN IF NOT EXISTS lease_owner_id VARCHAR(160),
            ADD COLUMN IF NOT EXISTS lease_generation INTEGER NOT NULL DEFAULT 0,
            ADD COLUMN IF NOT EXISTS lease_expires_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS heartbeat_at TIMESTAMPTZ
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_pending_ingestion_recovery
            ON pending_ingestions (status, lease_expires_at, created_at)
    """)
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS deletion_started_at TIMESTAMPTZ")
    op.execute("""
        ALTER TABLE gdpr_purge_locks
            ADD COLUMN IF NOT EXISTS owner_token VARCHAR(36) NOT NULL DEFAULT ''
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS deal_shares (
            id VARCHAR(36) PRIMARY KEY,
            tenant_id VARCHAR(36) NOT NULL REFERENCES tenants (id),
            deal_id VARCHAR(36) NOT NULL REFERENCES deals (id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES users (id),
            granted_by_user_id VARCHAR(36) NOT NULL REFERENCES users (id),
            is_active BOOLEAN NOT NULL DEFAULT true,
            version INTEGER NOT NULL DEFAULT 1,
            evidence JSON NOT NULL DEFAULT '[]',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_deal_share_recipient UNIQUE (tenant_id, deal_id, user_id)
        )
    """)
    op.execute("ALTER TABLE deal_shares ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE deal_shares FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS deal_shares_tenant_isolation ON deal_shares")
    op.execute("""
        CREATE POLICY deal_shares_tenant_isolation ON deal_shares FOR ALL
            USING (tenant_id = current_setting('app.current_tenant_id', true))
            WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true))
    """)

    # Workers now use a bound tenant. The old blanket policies were permissive
    # alternatives to tenant isolation and must not survive an upgrade.
    op.execute("""
        DO $$
        DECLARE
            old_policy record;
            retired_table text;
            target_schema text := current_schema();
        BEGIN
            FOR old_policy IN
                SELECT tablename, policyname
                FROM pg_catalog.pg_policies
                WHERE schemaname = target_schema
                  AND policyname = tablename || '_worker_access'
            LOOP
                EXECUTE format('DROP POLICY %I ON %I.%I',
                               old_policy.policyname, target_schema, old_policy.tablename);
            END LOOP;

            -- Preserve retired records under forced RLS with no app access,
            -- even if the role receives the standard schema-wide grants.
            FOR retired_table IN
                SELECT tablename
                FROM pg_catalog.pg_tables
                WHERE schemaname = target_schema
                  AND tablename IN ('firm_knowledge_ingest_queue', 'routing_decisions')
            LOOP
                EXECUTE format('ALTER TABLE %I.%I ENABLE ROW LEVEL SECURITY',
                               target_schema, retired_table);
                EXECUTE format('ALTER TABLE %I.%I FORCE ROW LEVEL SECURITY',
                               target_schema, retired_table);
                EXECUTE format('DROP POLICY IF EXISTS %I ON %I.%I',
                               retired_table || '_retired', target_schema, retired_table);
                EXECUTE format(
                    'CREATE POLICY %I ON %I.%I AS RESTRICTIVE FOR ALL '
                    'USING (false) WITH CHECK (false)',
                    retired_table || '_retired', target_schema, retired_table
                );
            END LOOP;
        END;
        $$
    """)

    # Deliver routing digests only after commit. Retain existing no-op and
    # heartbeat suppression so high-frequency writes do not wake viewers.
    op.execute("""
        CREATE OR REPLACE FUNCTION notify_tabular_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE item jsonb; identifier text;
        BEGIN
            IF TG_OP = 'UPDATE' AND to_jsonb(NEW) IS NOT DISTINCT FROM to_jsonb(OLD)
            THEN RETURN NEW; END IF;
            IF TG_TABLE_NAME = 'tabular_runs' AND TG_OP = 'UPDATE' THEN
                IF NEW.status IS NOT DISTINCT FROM OLD.status THEN RETURN NEW; END IF;
            END IF;
            item := CASE WHEN TG_OP = 'DELETE' THEN to_jsonb(OLD) ELSE to_jsonb(NEW) END;
            identifier := CASE WHEN TG_TABLE_NAME = 'tabular_tables' THEN item->>'id'
                               ELSE item->>'tabular_id' END;
            PERFORM pg_notify('cyrenza_tabular_changed', md5((item->>'tenant_id') || ':' || identifier));
            IF TG_OP = 'DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
        END;
        $$
    """)
    for table in _TABULAR_CHANGE_TABLES:
        op.execute(
            f"CREATE OR REPLACE TRIGGER {table}_live "
            f"AFTER INSERT OR UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION notify_tabular_change()"
        )


def downgrade() -> None:
    raise RuntimeError(
        "Revision 005 cannot be downgraded: restore a verified database backup "
        "to roll back without guessing the original schema or exposing tenant records."
    )
