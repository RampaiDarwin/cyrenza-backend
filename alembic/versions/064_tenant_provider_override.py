"""Add provider_override_config to tenants for BYO-VPC inference.

T-AE Phase 0 P0.5 — scaffolding for the "Bring Your Own VPC
inference" sales story. Adds a nullable JSONB column on the tenants
table so regulated customers (federal, top-5 legal, central-bank-
adjacent finance) can supply their own Anthropic-on-AWS-GovCloud /
Azure OpenAI / VertexAI / on-prem endpoint rather than routing
through Cyrenza's shared LLM providers.

The column is:
  * NULL by default — existing tenants continue on the shared chain.
  * Validated at the application layer via
    ``cyrenza.llm.tenant_provider_override.TenantProviderOverride``
    (pydantic). The JSONB column itself is schema-free so the
    override format can evolve without a migration each time we add
    a field.

No data is written by this migration — existing tenants' rows have
NULL in the new column. The LLM call path honours the override only
when a tenant has one set and the admin endpoint has validated the
config.

Revision ID: 064
Revises: 063
Create Date: 2026-04-24
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "064"
down_revision: Union[str, None] = "063"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "tenants",
        sa.Column(
            "provider_override_config",
            postgresql.JSONB,
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("tenants", "provider_override_config")
