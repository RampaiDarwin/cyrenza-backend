"""Document entity-mention graph (Tier C1).

Backs ``cyrenza.knowledge.document_graph`` — an adjacency-list store
of ``(document_id, entity_text, entity_type)`` triples populated
during vault ingestion by a Haiku-tier entity extractor.

Used by:

* ``find_documents_mentioning("Acme Corp")`` — legal discovery query.
* ``entities_in_document(doc_id)`` — per-doc entity summary.
* ``related_documents(doc_id, max_hops=2)`` — 2-hop traversal via
  shared entities.

The two composite indexes below cover both lookup directions; the
unique constraint makes re-ingestion idempotent so a replayed
pending-ingestion task doesn't double-count mentions.

Revision ID: 047
Revises: 046
Create Date: 2026-04-18
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "047"
down_revision: Union[str, None] = "046"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "document_entity_mentions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column(
            "document_id", sa.String(36),
            sa.ForeignKey("vault_files.id", ondelete="CASCADE"),
            nullable=False, index=True,
        ),
        sa.Column("entity_text", sa.String(300), nullable=False),
        sa.Column("entity_text_display", sa.String(300), nullable=False),
        sa.Column(
            "entity_type", sa.String(30),
            nullable=False, server_default="other",
        ),
        sa.Column(
            "confidence", sa.Float,
            nullable=False, server_default="0.7",
        ),
        sa.Column(
            "extracted_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_document_entity_mentions_lookup",
        "document_entity_mentions",
        ["tenant_id", "entity_text"],
    )
    op.create_index(
        "ix_document_entity_mentions_inverse",
        "document_entity_mentions",
        ["document_id", "tenant_id"],
    )
    op.create_unique_constraint(
        "uq_document_entity_mentions_triple",
        "document_entity_mentions",
        ["document_id", "entity_text", "entity_type"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_document_entity_mentions_triple",
        "document_entity_mentions",
        type_="unique",
    )
    op.drop_index(
        "ix_document_entity_mentions_inverse",
        table_name="document_entity_mentions",
    )
    op.drop_index(
        "ix_document_entity_mentions_lookup",
        table_name="document_entity_mentions",
    )
    op.drop_table("document_entity_mentions")
