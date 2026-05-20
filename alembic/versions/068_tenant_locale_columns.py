"""Add locale + region + currency columns to tenants and users.

Phase 8 Extension Wave 6.2 — international foundations.

Adds:

  * ``tenants.default_currency`` — ISO 4217 currency code (USD, GBP,
    EUR, JPY, etc.). Drives the ``{currency_symbol}`` token in
    synthesis prompts (W6.3) and the FX-rate connector (W6.7).
    Default 'USD' to preserve existing behaviour.
  * ``tenants.default_region`` — Cloud Run / GCS region the tenant is
    pinned to (us-east-1, eu-west-1, ap-southeast-1, etc.). Used by
    Wave 10 multi-region deployment routing. Default 'us-east-1'.
  * ``tenants.data_residency_zone`` — separate from default_region
    because a tenant may compute in one region and store data in
    another (rare but supported). Drives the BYO-VPC inference +
    embedding-endpoint override decisions. Default 'us-east-1'.
  * ``tenants.preferred_jurisdictions`` — JSONB list of jurisdiction
    tags the tenant operates in (["US:NY", "UK:England", "EU:DE"]).
    Drives reviewer-archetype selection — a UK-anchored tenant routes
    to the UK reviewer YAML when present (Wave 7). Default [].
  * ``users.timezone`` — IANA tz string (Europe/London, Asia/Tokyo).
    Drives scheduled-run cron resolution (W6.6) + daily-brief send
    time. Default 'UTC' to preserve existing scheduling behaviour.
  * ``users.preferred_language`` — BCP 47 language tag (en-US, en-GB,
    de-DE, fr-FR, ja-JP). Drives the synthesis prompt's language
    instruction + reviewer YAML selection. Default 'en-US'.

All columns nullable=False with safe defaults. Backfill is implicit
via ``server_default``.

Revision ID: 068
Revises: 067
Create Date: 2026-05-03
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "068"
down_revision: Union[str, None] = "067"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # --- tenants ---
    op.add_column(
        "tenants",
        sa.Column(
            "default_currency", sa.String(3),
            nullable=False, server_default="USD",
        ),
    )
    op.add_column(
        "tenants",
        sa.Column(
            "default_region", sa.String(16),
            nullable=False, server_default="us-east-1",
        ),
    )
    op.add_column(
        "tenants",
        sa.Column(
            "data_residency_zone", sa.String(16),
            nullable=False, server_default="us-east-1",
        ),
    )
    op.add_column(
        "tenants",
        sa.Column(
            "preferred_jurisdictions", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),
    )
    # --- users ---
    op.add_column(
        "users",
        sa.Column(
            "timezone", sa.String(64),
            nullable=False, server_default="UTC",
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "preferred_language", sa.String(8),
            nullable=False, server_default="en-US",
        ),
    )
    # --- Indexes for region / residency lookups (multi-region routing
    # in Wave 10 needs to enumerate tenants per region quickly) ---
    op.create_index(
        "ix_tenants_default_region", "tenants", ["default_region"],
    )
    op.create_index(
        "ix_tenants_data_residency_zone", "tenants", ["data_residency_zone"],
    )


def downgrade() -> None:
    op.drop_index("ix_tenants_data_residency_zone", table_name="tenants")
    op.drop_index("ix_tenants_default_region", table_name="tenants")
    op.drop_column("users", "preferred_language")
    op.drop_column("users", "timezone")
    op.drop_column("tenants", "preferred_jurisdictions")
    op.drop_column("tenants", "data_residency_zone")
    op.drop_column("tenants", "default_region")
    op.drop_column("tenants", "default_currency")
