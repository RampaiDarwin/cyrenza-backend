"""Add request_id column to routing_decisions (Phase A2).

The ASGI middleware generates a per-request ``request_id`` (from
``X-Request-ID`` header or a fresh UUID) and returns it to the client
in the ``x-request-id`` response header. Until now that id lived only
in structlog context and response headers — nothing in the database
bridged it back to a stream_id or conversation.

Adding ``request_id`` to ``routing_decisions`` means the admin debug
trace endpoint (``GET /v1/admin/debug/trace/by-request/{request_id}``)
can resolve an operator-supplied request_id to the same unified
timeline the ``stream_id`` path returns. One row per turn already,
indexed for point lookup.

Nullable — pre-migration rows won't have it. Every row written after
this migration is populated by the stream pipeline.

Also adds the ``by-request`` trace route on the application side (see
``cyrenza/routers/admin.py``).

Revision ID: 031
Revises: 030
Create Date: 2026-04-16
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "031"
down_revision: Union[str, None] = "030"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "routing_decisions",
        sa.Column("request_id", sa.String(36), nullable=True),
    )
    op.create_index(
        "ix_routing_request",
        "routing_decisions",
        ["request_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_routing_request", table_name="routing_decisions")
    op.drop_column("routing_decisions", "request_id")
