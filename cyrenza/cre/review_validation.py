"""Deterministic admission checks for extracted CRE Review rows.

Customer review and system validation are deliberately separate. A customer
professional may correct a row or review a row that already passed validation;
approval never overrides a failed system control. Clean extracted rows can
enter deterministic Analysis without requiring a person to click every line.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import and_, or_

HUMAN_ACCEPTED_REVIEW_STATUSES = frozenset({"approved", "corrected"})
SYSTEM_VALIDATION_PASSED = "passed"
SYSTEM_VALIDATION_REQUIRES_REVIEW = "requires_review"


def admissible_row_clause(model):
    """SQL predicate for evidence admitted into deterministic production."""
    return and_(
        model.review_status != "rejected",
        model.validation_status == SYSTEM_VALIDATION_PASSED,
    )


def inadmissible_row_clause(model):
    """SQL predicate for rows blocked from deterministic production."""
    return or_(
        model.review_status == "rejected",
        model.validation_status != SYSTEM_VALIDATION_PASSED,
    )


def apply_core_row_validation(row: Any, table_name: str) -> str:
    """Validate one normalized core Review row and persist the verdict on it."""
    validators = {
        "rent_roll": _rent_roll_findings,
        "operating_statement": _operating_statement_findings,
        "lease": _lease_findings,
    }
    try:
        findings = validators[table_name](row)
    except KeyError as exc:
        raise ValueError(f"Unsupported core Review table: {table_name}") from exc
    return _apply(row, findings)


def apply_native_row_validation(row: Any, *, required_fields: set[str]) -> str:
    """Validate one schema-checked transaction- or asset-native Review row."""
    values = dict(row.values or {})
    findings = _common_findings(row, minimum_confidence=0.78)
    missing = sorted(
        field for field in required_fields if values.get(field) in {None, ""}
    )
    if missing:
        findings.append(_finding(
            "required_values_missing",
            "Required value(s) are missing: " + ", ".join(missing),
        ))
    return _apply(row, findings)


def _apply(row: Any, findings: list[dict[str, str]]) -> str:
    status = (
        SYSTEM_VALIDATION_REQUIRES_REVIEW
        if findings else SYSTEM_VALIDATION_PASSED
    )
    row.validation_status = status
    row.validation_findings = findings
    return status


def _common_findings(row: Any, *, minimum_confidence: float) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    confidence = getattr(row, "confidence", None)
    if confidence is None or float(confidence) < minimum_confidence:
        findings.append(_finding(
            "extraction_confidence_below_threshold",
            f"Extraction confidence must be at least {minimum_confidence:.2f}.",
        ))
    if not dict(getattr(row, "source_locator", None) or {}):
        findings.append(_finding(
            "source_location_missing",
            "The normalized row is not connected to a source location.",
        ))
    return findings


def _rent_roll_findings(row: Any) -> list[dict[str, str]]:
    findings = _common_findings(row, minimum_confidence=0.85)
    if not (str(row.suite or "").strip() or str(row.tenant_name or "").strip()):
        findings.append(_finding(
            "rent_roll_identity_missing",
            "A rent-roll row requires a suite or tenant identity.",
        ))
    allowed_occupancy = {
        "occupied", "vacant", "signed_not_commenced", "holdover", "model", "down",
    }
    if row.occupancy_status not in allowed_occupancy:
        findings.append(_finding(
            "occupancy_status_unrecognized",
            "Occupancy status is outside the governed CRE vocabulary.",
        ))
    for field_name in (
        "rentable_area", "base_rent_monthly", "base_rent_annual",
        "market_rent_monthly", "security_deposit", "concessions", "arrears",
    ):
        value = getattr(row, field_name, None)
        if value is not None and Decimal(str(value)) < 0:
            findings.append(_finding(
                f"{field_name}_negative",
                f"{field_name.replace('_', ' ').title()} cannot be negative.",
            ))
    monthly = getattr(row, "base_rent_monthly", None)
    annual = getattr(row, "base_rent_annual", None)
    if monthly is not None and annual is not None:
        expected = Decimal(str(monthly)) * Decimal("12")
        actual = Decimal(str(annual))
        tolerance = max(Decimal("1"), abs(actual) * Decimal("0.005"))
        if abs(expected - actual) > tolerance:
            findings.append(_finding(
                "monthly_annual_rent_mismatch",
                "Monthly and annual base rent do not reconcile within 0.5%.",
            ))
    commencement = getattr(row, "lease_commencement_date", None)
    expiration = getattr(row, "lease_expiration_date", None)
    if commencement and expiration and expiration < commencement:
        findings.append(_finding(
            "lease_date_sequence_invalid",
            "Lease expiration precedes lease commencement.",
        ))
    return findings


def _operating_statement_findings(row: Any) -> list[dict[str, str]]:
    findings = _common_findings(row, minimum_confidence=0.85)
    if not str(row.line_item or "").strip():
        findings.append(_finding(
            "line_item_missing", "An operating-statement line item is required.",
        ))
    if not str(row.normalized_category or "").strip():
        findings.append(_finding(
            "normalized_category_missing",
            "An operating-statement category is required.",
        ))
    if not str(row.currency or "").strip() or len(str(row.currency)) != 3:
        findings.append(_finding(
            "currency_invalid", "A three-letter currency code is required.",
        ))
    start = getattr(row, "period_start", None)
    end = getattr(row, "period_end", None)
    if start and end and end < start:
        findings.append(_finding(
            "statement_period_invalid", "Statement period end precedes its start.",
        ))
    return findings


def _lease_findings(row: Any) -> list[dict[str, str]]:
    findings = _common_findings(row, minimum_confidence=0.85)
    if not str(row.tenant_name or "").strip():
        findings.append(_finding(
            "tenant_missing", "A lease record requires a tenant.",
        ))
    if row.record_type not in {"base_lease", "amendment", "current_effective"}:
        findings.append(_finding(
            "lease_record_type_invalid",
            "Lease record type is outside the governed CRE vocabulary.",
        ))
    commencement = getattr(row, "commencement_date", None)
    expiration = getattr(row, "expiration_date", None)
    if commencement and expiration and expiration < commencement:
        findings.append(_finding(
            "lease_date_sequence_invalid",
            "Lease expiration precedes lease commencement.",
        ))
    return findings


def _finding(code: str, detail: str) -> dict[str, str]:
    return {"code": code, "severity": "blocking", "detail": detail}


__all__ = [
    "HUMAN_ACCEPTED_REVIEW_STATUSES",
    "SYSTEM_VALIDATION_PASSED",
    "SYSTEM_VALIDATION_REQUIRES_REVIEW",
    "admissible_row_clause",
    "inadmissible_row_clause",
    "apply_core_row_validation",
    "apply_native_row_validation",
]
