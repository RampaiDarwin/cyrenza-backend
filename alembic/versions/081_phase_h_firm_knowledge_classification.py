"""Phase H firm-knowledge re-architecture — H.1 + H.2 batch 2.

Adds the two new ORM tables that support the Phase H two-column
classification scheme and the historical-seeding admin flow:

  * ``folder_classifications`` — admin-tagged folder defaults; new
    uploads into the folder inherit ``firm_knowledge_class`` +
    ``provenance_source`` without an LLM call. Unique on
    ``(tenant_id, folder_id)``.
  * ``firm_knowledge_seed_jobs`` — staging table for the historical-
    seeding endpoint (``POST /v1/admin/firm-knowledge/seed``). An
    admin uploads a zip / S3 prefix / folder of legacy firm work;
    the job stages the files + counts progress + waits on admin
    approval before chunks become discoverable.

Note: the Weaviate ``provenance_source`` + ``firm_knowledge_class``
properties on chunks live in the vector schema (managed by
``cyrenza.rag.vector_store`` at runtime), not Postgres — no Alembic
columns added there. Pre-Phase-H chunks land with empty strings on
both properties and are treated as ``unclassified`` by the search
+ denial-check pipelines.

Revision ID: 081
Revises: 080
Create Date: 2026-05-16
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "081"
down_revision: Union[str, None] = "080"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "folder_classifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column("folder_id", sa.String(36), nullable=False),
        sa.Column("firm_knowledge_class", sa.String(32), nullable=False),
        sa.Column("provenance_source", sa.String(32), nullable=True),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_folder_classifications_tenant_id",
        "folder_classifications", ["tenant_id"],
    )
    op.create_index(
        "ux_folder_classifications_tenant_folder",
        "folder_classifications", ["tenant_id", "folder_id"], unique=True,
    )

    op.create_table(
        "firm_knowledge_seed_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column(
            "status", sa.String(24), nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "firm_knowledge_class", sa.String(32), nullable=False,
            server_default="firm_authored_legacy",
        ),
        sa.Column("source_kind", sa.String(32), nullable=False),
        sa.Column("source_descriptor", sa.String(1000), nullable=False),
        sa.Column(
            "files_total", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "files_processed", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "files_failed", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column("reviewed_by", sa.String(36), nullable=True),
        sa.Column(
            "reviewed_at", sa.DateTime(timezone=True), nullable=True,
        ),
        sa.Column("error_summary", sa.Text, nullable=True),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_firm_knowledge_seed_jobs_tenant_id",
        "firm_knowledge_seed_jobs", ["tenant_id"],
    )
    op.create_index(
        "ix_firm_knowledge_seed_jobs_status",
        "firm_knowledge_seed_jobs", ["tenant_id", "status"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_firm_knowledge_seed_jobs_status",
        table_name="firm_knowledge_seed_jobs",
    )
    op.drop_index(
        "ix_firm_knowledge_seed_jobs_tenant_id",
        table_name="firm_knowledge_seed_jobs",
    )
    op.drop_table("firm_knowledge_seed_jobs")
    op.drop_index(
        "ux_folder_classifications_tenant_folder",
        table_name="folder_classifications",
    )
    op.drop_index(
        "ix_folder_classifications_tenant_id",
        table_name="folder_classifications",
    )
    op.drop_table("folder_classifications")
