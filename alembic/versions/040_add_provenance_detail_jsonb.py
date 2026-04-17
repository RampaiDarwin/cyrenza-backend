"""Add provenance_detail JSONB column to artifact_provenance (Remediation Phase 3).

The original Tranche 10 ``artifact_provenance`` schema has columns
for vault citations: ``chunk_id``, ``source_file_id``, ``page``,
``line_range``, ``quoted_text``. Web-source citations have a
different identity (``url_hash`` + ``domain`` + ``accessed_date``)
and different display metadata (title, snippet, published_at). Rather
than add six web-specific columns to the table, Remediation Phase 3
adds a single flexible ``provenance_detail`` JSONB column that
carries the source-type-specific payload. Vault rows leave it
``NULL``; web rows populate it with::

    {
      "url": "https://www.reuters.com/...",
      "title": "Fed holds rates steady",
      "domain": "reuters.com",
      "url_hash": "3f1c3b95dec2",
      "accessed_at": "2026-04-17",
      "published_at": null,
      "snippet": "The Federal Reserve ..."
    }

``source_type`` already exists on the table (nullable). Phase 3
starts populating it for both vault (``"vault"``) and web
(``"web"``) rows so downstream queries can partition by source.

Revision ID: 040
Revises: 039
Create Date: 2026-04-17
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "040"
down_revision: Union[str, None] = "039"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # JSONB is the right choice over JSON — GIN indexes work, and
    # operators like @> and ? are available for future analytics
    # queries ("how many artifacts cited reuters.com this week").
    op.add_column(
        "artifact_provenance",
        sa.Column(
            "provenance_detail",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    # Partial index on source_type = 'web' — most rows will stay vault
    # and we don't want the index paying for them. Used by the
    # renderer layer (Phase 3.5) when it splits the Sources appendix
    # into vault + web sections.
    op.create_index(
        "ix_artifact_provenance_web_only",
        "artifact_provenance",
        ["tenant_id", "artifact_id"],
        postgresql_where=sa.text("source_type = 'web'"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_artifact_provenance_web_only",
        table_name="artifact_provenance",
    )
    op.drop_column("artifact_provenance", "provenance_detail")
