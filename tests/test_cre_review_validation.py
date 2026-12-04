"""Deterministic system-validation boundary for CRE Review rows."""
from __future__ import annotations

import pytest

from cyrenza.cre.review_validation import apply_core_row_validation
from cyrenza.cre.tables import mark_row_reviewed
from cyrenza.models import RentRollEntryRow


def test_rent_roll_mismatch_remains_blocked_from_production() -> None:
    row = RentRollEntryRow(
        tenant_id="test-tenant-456",
        deal_id="deal-validation",
        deal_document_id="document-validation",
        record_key="suite-100",
        suite="100",
        tenant_name="MegaBank Corp",
        occupancy_status="occupied",
        base_rent_monthly=100,
        base_rent_annual=1_000,
        source_locator={"sheet": "Rent Roll", "row": 2},
        confidence=0.94,
    )

    status = apply_core_row_validation(row, "rent_roll")

    assert status == "requires_review"
    assert row.validation_status == "requires_review"
    assert {finding["code"] for finding in row.validation_findings} == {
        "monthly_annual_rent_mismatch",
    }

    with pytest.raises(ValueError, match="cannot override failed system validation"):
        mark_row_reviewed(
            row,
            user_id="customer-reviewer",
            review_status="approved",
            table_name="rent_roll",
        )

    assert row.review_status != "approved"
