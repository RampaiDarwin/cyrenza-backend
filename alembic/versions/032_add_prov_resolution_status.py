"""Add resolution_status column to artifact_provenance (Phase A4).

Phase A4 adds post-synthesis PROV resolution validation: every
``[PROV:chunk_id:source_file_id:page]`` marker is looked up in
Weaviate; the chunk must exist and its ``source_id`` must match the
marker's ``source_file_id``. Fabricated citations (chunk not found /
source mismatch) are the worst trust failure in an enterprise tool
— they get flagged as ``major`` review issues AND the per-marker
outcome is persisted here for post-hoc audit.

Column values:
  * ``resolved``           — chunk found, source_id matches.
  * ``chunk_not_found``    — chunk_id does not exist in Weaviate.
  * ``source_mismatch``    — chunk exists but source_id diverges.
  * ``validation_skipped`` — validation could not run (Weaviate down,
                             vector store disabled). NOT a fabrication.

Default on existing rows is ``validation_skipped`` so historical
artifacts don't get misclassified. New rows are stamped by the
create_artifact tool at write time.

Revision ID: 032
Revises: 031
Create Date: 2026-04-16
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "032"
down_revision: Union[str, None] = "031"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "artifact_provenance",
        sa.Column(
            "resolution_status", sa.String(32),
            nullable=False, server_default="validation_skipped",
        ),
    )
    op.create_index(
        "ix_artifact_provenance_resolution",
        "artifact_provenance",
        ["tenant_id", "resolution_status"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_artifact_provenance_resolution",
        table_name="artifact_provenance",
    )
    op.drop_column("artifact_provenance", "resolution_status")
