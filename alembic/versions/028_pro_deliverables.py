"""Professional-Grade Deliverables — Tranche 10 schema.

10A (Reviewer Agent)
  * ``artifacts`` gains review fields:
      - ``review_status`` (passed | failed | not_reviewed)
      - ``reviewed_at`` (DateTime)
      - ``reviewed_by`` (model id of the reviewer)
      - ``review_issues`` (JSONB list of issue dicts)
      - ``review_retry_count`` (int)

10B (Citation Traceability)
  * New table ``artifact_provenance`` — one row per ``[PROV:...]``
    marker resolved during synthesis. Powers the
    ``GET /v1/artifacts/{id}/provenance`` endpoint and the renderers'
    clickable citations.

Everything additive. Downgrade drops the new column + table.

Revision ID: 028
Revises: 027
Create Date: 2026-04-16
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "028"
down_revision: Union[str, None] = "027"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # --- 10A — artifacts.review_* columns ---
    op.add_column(
        "artifacts",
        sa.Column(
            "review_status", sa.String(20),
            nullable=False, server_default="not_reviewed",
        ),
    )
    op.add_column(
        "artifacts",
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "artifacts",
        sa.Column("reviewed_by", sa.String(64), nullable=True),
    )
    op.add_column(
        "artifacts",
        sa.Column(
            "review_issues", sa.JSON(), nullable=True,
        ),
    )
    op.add_column(
        "artifacts",
        sa.Column(
            "review_retry_count", sa.Integer(),
            nullable=False, server_default="0",
        ),
    )

    # --- 10B — artifact_provenance ---
    op.create_table(
        "artifact_provenance",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "artifact_id", sa.String(36),
            sa.ForeignKey("artifacts.id", ondelete="CASCADE"),
            nullable=False, index=True,
        ),
        sa.Column(
            "tenant_id", sa.String(36), nullable=False, index=True,
        ),
        # The marker emitted in the synthesised text — eg "abc123:f-9:7".
        sa.Column("marker_id", sa.String(64), nullable=False),
        sa.Column("chunk_id", sa.String(64), nullable=True),
        sa.Column("source_file_id", sa.String(36), nullable=True),
        sa.Column("source_type", sa.String(32), nullable=True),
        # Optional: actual quoted text + page + line range for "open
        # at this passage" deep-link in the FE.
        sa.Column("quoted_text", sa.Text(), nullable=True),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("line_range", sa.String(32), nullable=True),
        sa.Column(
            "ordinal", sa.Integer(),
            nullable=False, server_default="0",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_artifact_provenance_artifact_marker",
        "artifact_provenance", ["artifact_id", "marker_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_artifact_provenance_artifact_marker",
        table_name="artifact_provenance",
    )
    op.drop_table("artifact_provenance")
    op.drop_column("artifacts", "review_retry_count")
    op.drop_column("artifacts", "review_issues")
    op.drop_column("artifacts", "reviewed_by")
    op.drop_column("artifacts", "reviewed_at")
    op.drop_column("artifacts", "review_status")
