"""Streaming message snapshots — incremental persistence of in-flight turns.

Backend support for the FE's "tab closed mid-stream, reload, see what was
there" recovery path. Without this table, an assistant turn is only
persisted to ``MessageRow`` at end-of-turn — closing the tab during a
60-second turn loses everything sent so far (Redis SSE accumulator
holds it for 1 hour, but a hard tab close + later reload after Redis
TTL would lose state entirely).

Lifecycle
---------
1. First content emission → INSERT a row with ``status='streaming'`` and
   the (small) accumulated text.
2. Every ~5 seconds OR every ~500 new chars → UPDATE ``content`` +
   ``updated_at``.
3. End of turn (in ``turn_finalizer.py`` / ``stream.py`` finalize path)
   → UPDATE ``status='completed'``, ``final_committed_at=NOW()``, and
   the final content.
4. Task cancellation / pipeline crash mid-turn (best-effort)
   → UPDATE ``status='interrupted'``.

A separate table (rather than columns on ``MessageRow``) keeps the hot
``messages`` table's read semantics unchanged — every existing query
that reads ``MessageRow`` continues to see only completed turns. The
snapshot is checkpoint state, not a substitute for the canonical row.

Retention
---------
Completed snapshots can be pruned once their ``MessageRow`` is in place
(scheduled job, follow-on). For now the table grows; with ~1MB per
streaming turn this is fine for months.

Revision ID: 073
Revises: 072
Create Date: 2026-05-08
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "073"
down_revision: Union[str, None] = "072"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "streaming_message_snapshots",
        sa.Column("stream_id", sa.String(64), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False, index=True,
        ),
        sa.Column("conversation_id", sa.String(36), nullable=False),
        sa.Column("message_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("agent_id", sa.String(100), nullable=True),
        sa.Column("model", sa.String(100), nullable=True),
        sa.Column(
            "content", sa.Text(),
            nullable=False, server_default="",
        ),
        sa.Column("tool_calls", sa.JSON(), nullable=True),
        sa.Column("thinking_content", sa.Text(), nullable=True),
        sa.Column(
            "status", sa.String(20),
            nullable=False, server_default="streaming",
        ),
        sa.Column(
            "started_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "final_committed_at", sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_streaming_msg_snap_tenant",
        "streaming_message_snapshots", ["tenant_id"],
    )
    op.create_index(
        "ix_streaming_msg_snap_conv",
        "streaming_message_snapshots", ["conversation_id"],
    )
    op.create_index(
        "ix_streaming_msg_snap_status_updated",
        "streaming_message_snapshots", ["status", "updated_at"],
    )

    # RLS policy — tenant_id-keyed isolation, identical to other
    # tenant-scoped tables. Only applied on Postgres; SQLite test
    # fixture skips RLS entirely.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "ALTER TABLE streaming_message_snapshots ENABLE ROW LEVEL SECURITY"
        )
        op.execute(
            "ALTER TABLE streaming_message_snapshots FORCE ROW LEVEL SECURITY"
        )
        op.execute(
            "CREATE POLICY streaming_message_snapshots_tenant_isolation "
            "ON streaming_message_snapshots "
            "USING (tenant_id = current_setting('app.current_tenant_id', true))"
        )
        op.execute(
            "CREATE POLICY streaming_message_snapshots_admin_bypass "
            "ON streaming_message_snapshots "
            "USING (current_setting('app.is_admin', true) = 'true')"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "DROP POLICY IF EXISTS streaming_message_snapshots_admin_bypass "
            "ON streaming_message_snapshots"
        )
        op.execute(
            "DROP POLICY IF EXISTS streaming_message_snapshots_tenant_isolation "
            "ON streaming_message_snapshots"
        )
    op.drop_index(
        "ix_streaming_msg_snap_status_updated",
        table_name="streaming_message_snapshots",
    )
    op.drop_index(
        "ix_streaming_msg_snap_conv",
        table_name="streaming_message_snapshots",
    )
    op.drop_index(
        "ix_streaming_msg_snap_tenant",
        table_name="streaming_message_snapshots",
    )
    op.drop_table("streaming_message_snapshots")
