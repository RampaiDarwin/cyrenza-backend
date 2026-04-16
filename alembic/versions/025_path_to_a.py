"""Path to A-grade — Tranche 7 tactical remediation.

Adds the schema changes needed by Tranche 7:

* ``tenant_quotas`` gains per-tenant flags / overrides:
    - ``orchestration_enabled`` — gates the multi-phase orchestration
      engine (default OFF globally; tenants opt in).
    - ``routing_thresholds`` — JSON-serialised per-tenant overrides
      for the four Tranche 6 guardrail numbers (FANOUT_SOFT_LIMIT,
      FANOUT_HARD_LIMIT, LOOP_SOFT_WARN, LOOP_HARD_CEILING) so we can
      tune enterprise customers without code deploys.
    - ``delegation_max_depth_override`` — per-tenant ceiling for the
      agent-to-agent delegation depth.
* New ``pii_redaction_test_fixtures`` table — seed data for the
  end-to-end PII redaction suite. Seeded here (not in Python) so the
  test fixture catalogue is part of the schema audit trail.

Everything additive. Downgrade drops the columns + table.

Revision ID: 025
Revises: 024
Create Date: 2026-04-15
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "025"
down_revision: Union[str, None] = "024"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


# The fixture catalogue for the PII redaction test suite. Seeded as
# data inside the migration so the test set evolves with the schema —
# adding a new PII shape is a migration, not a test-file edit. Uses
# the ``[KIND_REDACTED]`` format that the existing redact_pii
# implementation emits (cyrenza/pipeline/context.py).
_PII_FIXTURES: list[dict] = [
    # --- SSN shapes ---
    {"id": "pii-ssn-dash", "pii_kind": "ssn", "raw": "My SSN is 123-45-6789.",
     "expected_redacted": "My SSN is [SSN_REDACTED]."},
    {"id": "pii-ssn-nodash", "pii_kind": "ssn", "raw": "SSN 123456789 on file.",
     "expected_redacted": "SSN [SSN_REDACTED] on file."},
    {"id": "pii-ssn-dot", "pii_kind": "ssn", "raw": "Social 123.45.6789 please.",
     "expected_redacted": "Social [SSN_REDACTED] please."},
    # --- Credit cards (Luhn-valid) ---
    {"id": "pii-cc-visa", "pii_kind": "credit_card", "raw": "Card: 4532015112830366",
     "expected_redacted": "Card: [CARD_REDACTED]"},
    {"id": "pii-cc-mc", "pii_kind": "credit_card", "raw": "MC 5425233430109903",
     "expected_redacted": "MC [CARD_REDACTED]"},
    {"id": "pii-cc-amex", "pii_kind": "credit_card", "raw": "AMEX 374245455400126",
     "expected_redacted": "AMEX [CARD_REDACTED]"},
    # --- Phones (international formats) ---
    {"id": "pii-phone-us", "pii_kind": "phone", "raw": "Call me at (415) 555-0123.",
     "expected_redacted": "Call me at [PHONE_REDACTED]."},
    {"id": "pii-phone-nosep", "pii_kind": "phone", "raw": "Direct 4155550123 line.",
     "expected_redacted": "Direct [PHONE_REDACTED] line."},
    {"id": "pii-phone-dashes", "pii_kind": "phone", "raw": "Call 415-555-0123 now.",
     "expected_redacted": "Call [PHONE_REDACTED] now."},
    # --- Emails ---
    {"id": "pii-email-standard", "pii_kind": "email",
     "raw": "Reach me at alice@example.com thanks.",
     "expected_redacted": "Reach me at [EMAIL_REDACTED] thanks."},
    {"id": "pii-email-subdomain", "pii_kind": "email",
     "raw": "Try bob@mail.company.com",
     "expected_redacted": "Try [EMAIL_REDACTED]"},
    # --- API keys ---
    {"id": "pii-api-openai", "pii_kind": "api_key",
     "raw": "Token: sk-ABCDEFGHIJ1234567890abcdefghij1234567890",
     "expected_redacted": "Token: [KEY_REDACTED]"},
    {"id": "pii-api-google", "pii_kind": "api_key",
     "raw": "GCP AIzaSyABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
     "expected_redacted": "GCP [KEY_REDACTED]"},
    # --- IPs ---
    {"id": "pii-ip-v4", "pii_kind": "ip",
     "raw": "Server at 192.168.1.42 is responding.",
     "expected_redacted": "Server at [IP_REDACTED] is responding."},
    {"id": "pii-ip-public", "pii_kind": "ip",
     "raw": "External IP 8.8.8.8 resolves.",
     "expected_redacted": "External IP [IP_REDACTED] resolves."},
    # --- Non-PII (must NOT be redacted) — negative fixtures ---
    {"id": "neg-currency", "pii_kind": "non_pii",
     "raw": "Revenue was $123,456,789 last quarter.",
     "expected_redacted": "Revenue was $123,456,789 last quarter."},
    {"id": "neg-invoice", "pii_kind": "non_pii",
     "raw": "Invoice #INV-2026-0042 is overdue.",
     "expected_redacted": "Invoice #INV-2026-0042 is overdue."},
    {"id": "neg-date", "pii_kind": "non_pii",
     "raw": "Meeting scheduled for 2026-04-15 at 10:00.",
     "expected_redacted": "Meeting scheduled for 2026-04-15 at 10:00."},
    # --- Multi-PII per string ---
    {"id": "pii-multi-email-phone", "pii_kind": "multi",
     "raw": "Alice (alice@example.com, 415-555-0123) is the contact.",
     "expected_redacted": "Alice ([EMAIL_REDACTED], [PHONE_REDACTED]) is the contact."},
    {"id": "pii-multi-ssn-ip", "pii_kind": "multi",
     "raw": "User 123-45-6789 from 10.0.0.42",
     "expected_redacted": "User [SSN_REDACTED] from [IP_REDACTED]"},
]


def upgrade() -> None:
    # --- tenant_quotas: orchestration flag ---
    op.add_column(
        "tenant_quotas",
        sa.Column("orchestration_enabled", sa.Boolean(),
                  nullable=False, server_default=sa.false()),
    )
    # --- tenant_quotas: routing threshold overrides ---
    op.add_column(
        "tenant_quotas",
        sa.Column("routing_thresholds", sa.JSON(), nullable=True),
    )
    # --- tenant_quotas: delegation max depth override ---
    op.add_column(
        "tenant_quotas",
        sa.Column("delegation_max_depth_override", sa.Integer(),
                  nullable=True),
    )

    # --- PII redaction test fixtures table ---
    op.create_table(
        "pii_redaction_test_fixtures",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("pii_kind", sa.String(32), nullable=False, index=True),
        sa.Column("raw", sa.String(1000), nullable=False),
        sa.Column("expected_redacted", sa.String(1000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )

    # Seed the fixtures atomically with the migration.
    bind = op.get_bind()
    for f in _PII_FIXTURES:
        bind.execute(
            sa.text(
                "INSERT INTO pii_redaction_test_fixtures "
                "(id, pii_kind, raw, expected_redacted) "
                "VALUES (:id, :pii_kind, :raw, :expected_redacted)"
            ),
            f,
        )


def downgrade() -> None:
    op.drop_table("pii_redaction_test_fixtures")
    op.drop_column("tenant_quotas", "delegation_max_depth_override")
    op.drop_column("tenant_quotas", "routing_thresholds")
    op.drop_column("tenant_quotas", "orchestration_enabled")
