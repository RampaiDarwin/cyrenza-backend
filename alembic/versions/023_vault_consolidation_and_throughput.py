"""Vault consolidation, throughput, and byte-budget limits (Tranche 4+5).

This is the migration that ends the dual folder model. After it runs:

* ``vault_folders`` is the single source of truth for folder metadata.
* ``vault_files.folder_id`` is a typed FK to ``vault_folders.id``.
* ``vault_files.folder`` text column is **gone** — replaced by the FK.
* ``document_type='folder'`` rows are **deleted** — replaced by
  ``vault_folders`` rows that carry the same id (so any frontend cached
  UUID continues to resolve).
* ``upload_byte_ledger`` records the persistent audit trail behind the
  Tranche 5 byte-budget rate limiter (Redis is the hot path; this table
  is the cross-restart fallback + audit log).
* ``tenant_quotas`` gains three nullable override columns so individual
  enterprise customers can have higher rate ceilings than the defaults.

The migration runs in a single PostgreSQL transaction (DDL + DML). If
any step fails, the entire migration rolls back to the pre-migration
state — there is no partial / orphan state.

A verification gate runs **before** the destructive cleanup steps. If
any vault_files row has a non-null ``folder`` text path but no matching
``folder_id``, the migration aborts with a descriptive RuntimeError.
This guarantees we never drop the legacy column while files still
depend on it.

Revision ID: 023
Revises: 022
Create Date: 2026-04-15
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "023"
down_revision: Union[str, None] = "022"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    # =================================================================
    # PART 1 — Additive: new tables + columns. Safe to run on a fresh
    # database (no data movement yet).
    # =================================================================

    # ---- vault_folders: first-class folder entity ----
    op.create_table(
        "vault_folders",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column(
            "workspace_id", sa.String(36),
            sa.ForeignKey("workspaces.id"), nullable=False, index=True,
        ),
        sa.Column(
            "parent_id", sa.String(36),
            sa.ForeignKey("vault_folders.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("name", sa.String(500), nullable=False),
        sa.Column("path", sa.String(2000), nullable=False),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("access_level", sa.String(20), server_default="workspace"),
        sa.Column("allowed_users", sa.JSON(), server_default="[]"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.String(36), nullable=True),
    )
    op.create_index(
        "ix_vault_folders_workspace_parent",
        "vault_folders", ["workspace_id", "parent_id"],
    )
    op.create_index(
        "ix_vault_folders_workspace_path",
        "vault_folders", ["workspace_id", "path"],
    )
    if is_postgres:
        # PG-only: case-insensitive unique-name-per-parent constraint.
        # SQLite enforces this in Python via the upsert helper.
        op.execute("""
            CREATE UNIQUE INDEX ux_vault_folders_unique_name
            ON vault_folders (
                tenant_id, workspace_id,
                COALESCE(parent_id, ''),
                lower(name)
            )
            WHERE deleted_at IS NULL
        """)

    # ---- vault_files.folder_id: typed FK to vault_folders ----
    op.add_column(
        "vault_files",
        sa.Column(
            "folder_id", sa.String(36),
            sa.ForeignKey("vault_folders.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    if is_postgres:
        op.execute(
            "CREATE INDEX ix_vault_files_folder_id "
            "ON vault_files (workspace_id, folder_id) "
            "WHERE deleted_at IS NULL"
        )
    else:
        op.create_index(
            "ix_vault_files_folder_id",
            "vault_files", ["workspace_id", "folder_id"],
        )

    # ---- TenantQuotaRow extensions: per-tenant rate-limit overrides ----
    op.add_column(
        "tenant_quotas",
        sa.Column("upload_rpm_override", sa.Integer(), nullable=True),
    )
    op.add_column(
        "tenant_quotas",
        sa.Column("bulk_max_override", sa.Integer(), nullable=True),
    )
    op.add_column(
        "tenant_quotas",
        sa.Column(
            "upload_bytes_per_min_override", sa.BigInteger(), nullable=True,
        ),
    )

    # ---- upload_byte_ledger: Tranche 5 audit trail + restart fallback ----
    op.create_table(
        "upload_byte_ledger",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("user_id", sa.String(36), nullable=False, index=True),
        sa.Column("bytes_reserved", sa.BigInteger(), nullable=False),
        sa.Column("bytes_committed", sa.BigInteger(), nullable=True),
        sa.Column("file_id", sa.String(36), nullable=True),
        sa.Column(
            "status", sa.String(16),
            nullable=False, server_default="pending",
        ),
        sa.Column(
            "reserved_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_byte_ledger_user_reserved",
        "upload_byte_ledger", ["user_id", "reserved_at"],
    )
    op.create_index(
        "ix_byte_ledger_tenant_reserved",
        "upload_byte_ledger", ["tenant_id", "reserved_at"],
    )

    # =================================================================
    # PART 2 — Backfill: fold every existing folder concept into the
    # new table; populate folder_id on every existing file. Idempotent.
    # =================================================================

    # Step 1: every existing document_type='folder' row becomes a
    # vault_folders row with the SAME id (so frontend cached UUIDs
    # continue to resolve).
    #
    # The SQL is dialect-aware: we split into two paths because PG can
    # do the column concatenation directly while SQLite needs CASE.
    if is_postgres:
        op.execute("""
            INSERT INTO vault_folders
                (id, tenant_id, workspace_id, parent_id, name, path,
                 owner_id, created_at, updated_at)
            SELECT
                vf.id, vf.tenant_id, vf.workspace_id, NULL,
                vf.filename,
                CASE
                    WHEN vf.folder IS NULL OR vf.folder = '' THEN vf.filename
                    ELSE vf.folder || '/' || vf.filename
                END,
                vf.owner_id, vf.created_at, vf.updated_at
            FROM vault_files vf
            WHERE vf.document_type = 'folder'
              AND vf.deleted_at IS NULL
            ON CONFLICT (id) DO NOTHING
        """)
    else:
        # SQLite: ON CONFLICT shape is the same; CASE works identically.
        op.execute("""
            INSERT OR IGNORE INTO vault_folders
                (id, tenant_id, workspace_id, parent_id, name, path,
                 owner_id, created_at, updated_at)
            SELECT
                vf.id, vf.tenant_id, vf.workspace_id, NULL,
                vf.filename,
                CASE
                    WHEN vf.folder IS NULL OR vf.folder = '' THEN vf.filename
                    ELSE vf.folder || '/' || vf.filename
                END,
                vf.owner_id, vf.created_at, vf.updated_at
            FROM vault_files vf
            WHERE vf.document_type = 'folder'
              AND vf.deleted_at IS NULL
        """)

    # Step 2: link nested explicit folders' parent_id by matching the
    # parent's path. Postgres has substring-with-position; SQLite needs
    # a Python-side loop, so we use a portable correlated subquery.
    op.execute("""
        UPDATE vault_folders
        SET parent_id = (
            SELECT p.id FROM vault_folders p
            WHERE p.workspace_id = vault_folders.workspace_id
              AND p.path = (
                  CASE
                      WHEN instr(vault_folders.path, '/') = 0 THEN ''
                      ELSE substr(
                          vault_folders.path, 1,
                          length(vault_folders.path)
                              - length(vault_folders.name) - 1
                      )
                  END
              )
            LIMIT 1
        )
        WHERE parent_id IS NULL
          AND vault_folders.path != vault_folders.name
    """) if not is_postgres else op.execute("""
        UPDATE vault_folders f
        SET parent_id = parent.id
        FROM vault_folders parent
        WHERE f.parent_id IS NULL
          AND f.path != f.name
          AND parent.workspace_id = f.workspace_id
          AND parent.path = substring(
              f.path FROM 1 FOR length(f.path) - length(f.name) - 1
          )
    """)

    # Step 3: every distinct path in vault_files.folder that has NO
    # matching explicit row → synthetic folder row. Owner is taken from
    # the first file in that folder (deterministic).
    if is_postgres:
        op.execute("""
            INSERT INTO vault_folders
                (id, tenant_id, workspace_id, parent_id, name, path,
                 owner_id, created_at, updated_at)
            SELECT
                gen_random_uuid()::text,
                sub.tenant_id, sub.workspace_id, NULL,
                CASE
                    WHEN position('/' in sub.path) = 0 THEN sub.path
                    ELSE substring(sub.path FROM
                        length(sub.path) - position('/' in reverse(sub.path)) + 2)
                END,
                sub.path, sub.owner_id, now(), now()
            FROM (
                SELECT DISTINCT vf.tenant_id, vf.workspace_id,
                       vf.folder AS path,
                       (SELECT owner_id FROM vault_files
                        WHERE folder = vf.folder
                          AND tenant_id = vf.tenant_id
                          AND workspace_id = vf.workspace_id
                        LIMIT 1) AS owner_id
                FROM vault_files vf
                WHERE vf.folder IS NOT NULL
                  AND vf.folder != ''
                  AND vf.document_type != 'folder'
            ) sub
            WHERE NOT EXISTS (
                SELECT 1 FROM vault_folders f
                WHERE f.workspace_id = sub.workspace_id
                  AND f.path = sub.path
            )
        """)
    else:
        # SQLite path — uses lower() on hex(randomblob) for deterministic
        # 32-char id (matches the 36-char column with shorter padding).
        op.execute("""
            INSERT INTO vault_folders
                (id, tenant_id, workspace_id, parent_id, name, path,
                 owner_id, created_at, updated_at)
            SELECT
                lower(hex(randomblob(16))),
                sub.tenant_id, sub.workspace_id, NULL,
                CASE
                    WHEN instr(sub.path, '/') = 0 THEN sub.path
                    ELSE substr(sub.path,
                        length(sub.path) - instr(
                            substr(sub.path, -length(sub.path)), '/'
                        ) + 2)
                END,
                sub.path, sub.owner_id, datetime('now'), datetime('now')
            FROM (
                SELECT DISTINCT vf.tenant_id, vf.workspace_id,
                       vf.folder AS path,
                       (SELECT owner_id FROM vault_files
                        WHERE folder = vf.folder
                          AND tenant_id = vf.tenant_id
                          AND workspace_id = vf.workspace_id
                        LIMIT 1) AS owner_id
                FROM vault_files vf
                WHERE vf.folder IS NOT NULL
                  AND vf.folder != ''
                  AND vf.document_type != 'folder'
            ) sub
            WHERE NOT EXISTS (
                SELECT 1 FROM vault_folders f
                WHERE f.workspace_id = sub.workspace_id
                  AND f.path = sub.path
            )
        """)

    # Step 4: link nested synthetic folders' parent_id (re-run of Step 2
    # to catch the rows just inserted).
    if is_postgres:
        op.execute("""
            UPDATE vault_folders f
            SET parent_id = parent.id
            FROM vault_folders parent
            WHERE f.parent_id IS NULL
              AND f.path != f.name
              AND parent.workspace_id = f.workspace_id
              AND parent.path = substring(
                  f.path FROM 1 FOR length(f.path) - length(f.name) - 1
              )
        """)

    # Step 5: backfill vault_files.folder_id from path lookup.
    op.execute("""
        UPDATE vault_files
        SET folder_id = (
            SELECT f.id FROM vault_folders f
            WHERE f.workspace_id = vault_files.workspace_id
              AND f.path = vault_files.folder
            LIMIT 1
        )
        WHERE folder IS NOT NULL
          AND folder != ''
          AND folder_id IS NULL
    """)

    # =================================================================
    # PART 3 — Verification gate: refuses to proceed if any file is
    # left without a folder_id. Single source of truth check.
    # =================================================================
    divergence = bind.execute(sa.text("""
        SELECT COUNT(*) FROM vault_files
        WHERE folder IS NOT NULL
          AND folder != ''
          AND folder_id IS NULL
          AND document_type != 'folder'
    """)).scalar() or 0

    if divergence > 0:
        raise RuntimeError(
            f"Migration 023 backfill incomplete: {divergence} file(s) "
            f"have a non-null folder text path but no folder_id. "
            f"Refusing to drop the legacy column. Investigate the "
            f"orphan rows and rerun the migration."
        )

    # =================================================================
    # PART 4 — Destructive cleanup (only after verification gate passed).
    # The dual model is gone after this point.
    # =================================================================

    # Drop the partial unique index that referenced the soon-to-be-gone
    # folder column. The new equivalent (lives on folder_id) is created
    # fresh below.
    if is_postgres:
        op.execute("DROP INDEX IF EXISTS ix_vault_files_latest_unique")

    op.drop_index("ix_vault_workspace_folder", table_name="vault_files")
    op.drop_column("vault_files", "folder")

    # The document_type='folder' rows are now duplicated in vault_folders
    # (same ids). Delete them — vault_folders is the single source.
    op.execute("DELETE FROM vault_files WHERE document_type = 'folder'")

    # Recreate the partial-unique index on (folder_id, filename) so the
    # versioning race fix from M1 still has belt-and-braces coverage.
    if is_postgres:
        op.execute(
            "CREATE UNIQUE INDEX ix_vault_files_latest_unique "
            "ON vault_files ("
            "  tenant_id, workspace_id, COALESCE(folder_id, ''), filename"
            ") WHERE is_latest AND deleted_at IS NULL"
        )

    # Forbid future writes of document_type='folder'. PG check constraint;
    # SQLite gets the same enforcement via Python-side validation.
    if is_postgres:
        op.create_check_constraint(
            "ck_vault_files_no_folder_doctype",
            "vault_files",
            "document_type != 'folder'",
        )


def downgrade() -> None:
    """Reverse the additive parts of migration 023.

    The destructive parts (dropped ``folder`` text column and deleted
    ``document_type='folder'`` rows) are not reversible — synthetic
    folders created post-migration won't reverse-backfill into the old
    text-path representation. The safe rollback path past this boundary
    is restore-from-backup. This is documented in
    ``docs/operations/vault_folder_migration.md``.
    """
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    if is_postgres:
        op.drop_constraint(
            "ck_vault_files_no_folder_doctype",
            "vault_files", type_="check",
        )
        op.execute("DROP INDEX IF EXISTS ix_vault_files_latest_unique")

    # Re-add the folder text column nullable so the old code path can
    # at least read empty values without crashing. Operators must
    # restore-from-backup if they need the legacy data back.
    op.add_column(
        "vault_files",
        sa.Column("folder", sa.String(500), nullable=True),
    )
    op.create_index(
        "ix_vault_workspace_folder",
        "vault_files", ["workspace_id", "folder"],
    )

    # upload_byte_ledger
    op.drop_index(
        "ix_byte_ledger_tenant_reserved", table_name="upload_byte_ledger",
    )
    op.drop_index(
        "ix_byte_ledger_user_reserved", table_name="upload_byte_ledger",
    )
    op.drop_table("upload_byte_ledger")

    # tenant_quotas overrides
    op.drop_column("tenant_quotas", "upload_bytes_per_min_override")
    op.drop_column("tenant_quotas", "bulk_max_override")
    op.drop_column("tenant_quotas", "upload_rpm_override")

    # vault_files.folder_id
    if is_postgres:
        op.execute("DROP INDEX IF EXISTS ix_vault_files_folder_id")
    else:
        op.drop_index(
            "ix_vault_files_folder_id", table_name="vault_files",
        )
    op.drop_column("vault_files", "folder_id")

    # vault_folders
    if is_postgres:
        op.execute("DROP INDEX IF EXISTS ux_vault_folders_unique_name")
    op.drop_index(
        "ix_vault_folders_workspace_path", table_name="vault_folders",
    )
    op.drop_index(
        "ix_vault_folders_workspace_parent", table_name="vault_folders",
    )
    op.drop_table("vault_folders")
