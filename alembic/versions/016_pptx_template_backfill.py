"""PPTX template backfill.

Phase 3 opens PPTX as a valid artifact template format. To give every tenant
an immediate working PPTX template with their existing branding, this
migration clones every DOCX template row into a matching PPTX row carrying
the same name + `template_config`.

The cloned rows are tagged with a discriminator key
`_phase3_backfill: true` inside `template_config` so the downgrade knows
which rows it created and can remove them without touching hand-authored
PPTX templates.

Revision ID: 016
Revises: 015
Create Date: 2026-04-14
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "016"
down_revision: Union[str, None] = "015"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


_BACKFILL_DISCRIMINATOR = "_phase3_backfill"


def upgrade() -> None:
    """Clone every DOCX template into a sibling PPTX row."""
    conn = op.get_bind()
    # Pull existing DOCX templates. `template_config` is stored as JSONB.
    rows = conn.execute(
        sa.text(
            "SELECT id, tenant_id, name, template_config, created_by "
            "FROM artifact_templates WHERE format = 'docx'"
        )
    ).mappings().all()

    now = datetime.now(timezone.utc)
    for row in rows:
        # Skip tenants that already have a PPTX template with the same name —
        # avoids duplicating rows if someone runs the migration twice or if
        # an admin already authored a PPTX equivalent.
        existing = conn.execute(
            sa.text(
                "SELECT 1 FROM artifact_templates "
                "WHERE tenant_id = :tid AND format = 'pptx' AND name = :name "
                "LIMIT 1"
            ),
            {"tid": row["tenant_id"], "name": row["name"]},
        ).first()
        if existing:
            continue

        cfg = dict(row["template_config"] or {})
        cfg[_BACKFILL_DISCRIMINATOR] = True

        conn.execute(
            sa.text(
                "INSERT INTO artifact_templates "
                "(id, tenant_id, name, format, template_config, created_by, created_at) "
                "VALUES (:id, :tid, :name, 'pptx', CAST(:cfg AS JSONB), :cb, :ts)"
            ),
            {
                "id": str(uuid.uuid4()),
                "tid": row["tenant_id"],
                "name": row["name"],
                "cfg": sa.dialects.postgresql.JSONB().bind_processor(
                    conn.dialect
                )(cfg) if False else __import__("json").dumps(cfg),
                "cb": row["created_by"],
                "ts": now,
            },
        )


def downgrade() -> None:
    """Delete only the rows this migration created.

    Identified by the discriminator key in template_config. Uses JSONB
    containment so the query is index-friendly.
    """
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "DELETE FROM artifact_templates "
            "WHERE format = 'pptx' "
            "AND template_config @> CAST(:marker AS JSONB)"
        ),
        {"marker": __import__("json").dumps({_BACKFILL_DISCRIMINATOR: True})},
    )
