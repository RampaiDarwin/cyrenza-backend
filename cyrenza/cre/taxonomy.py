"""Authoritative CRE Deal and evidence vocabulary.

Database rows intentionally store stable string values.  This module is the
single runtime registry used by validation, intake classification, capabilities,
Review schemas and deterministic analysis so those boundaries cannot quietly
drift apart.
"""
from __future__ import annotations

DEAL_TYPES = (
    "acquisition",
    "refinance",
    "debt_placement",
    "development",
    "lease_transaction",
    "disposition",
    "workout",
    "asset_review",
)

ASSET_CLASSES = (
    "office",
    "retail",
    "industrial",
    "logistics",
    "multifamily",
    "hospitality",
    "self_storage",
    "data_center",
    "mixed_use",
    "land",
    "other",
)

DOCUMENT_KINDS = (
    "offering_memorandum",
    "rent_roll",
    "operating_statement",
    "operating_metrics",
    "unit_mix",
    "lease",
    "lease_amendment",
    "lease_proposal",
    "heads_of_terms",
    "tax_statement",
    "insurance",
    "appraisal",
    "environmental",
    "property_condition",
    "title",
    "survey",
    "zoning_report",
    "purchase_sale_agreement",
    "loan_agreement",
    "loan_statement",
    "lender_term_sheet",
    "borrower_financials",
    "default_notice",
    "covenant_compliance",
    "modification_proposal",
    "construction_budget",
    "development_programme",
    "draw_report",
    "leasing_report",
    "capital_plan",
    "sale_bids",
    "broker_correspondence",
    "other",
)

DEAL_PROPERTY_ROLES = (
    "primary",
    "included_asset",
    "collateral",
    "related",
)

PROFESSIONAL_WORK_SUBJECT_TYPES = (
    "deal",
    "property",
    "property_group",
    "lease",
    "document_set",
)

PROFESSIONAL_WORK_STATUSES = (
    "scoped",
    "in_progress",
    "in_review",
    "completed",
    "cancelled",
)

# These are bounded CRE instructions, not workflow templates. The returned
# surface lets the frontend open the native work environment without deriving
# product logic from names.
PROFESSIONAL_ASSIGNMENT_SURFACES = {
    "deal_screening": "deliverable",
    "rent_roll_review": "tabular",
    "lease_review": "tabular",
    "operating_statement_review": "tabular",
    "reconciliation": "tabular",
    "diligence_review": "diligence",
    "acquisition_analysis": "analysis",
    "refinance_analysis": "analysis",
    "credit_analysis": "analysis",
    "development_analysis": "analysis",
    "lease_economics": "analysis",
    "disposition_analysis": "analysis",
    "workout_analysis": "analysis",
    "asset_strategy_review": "analysis",
    "lender_comparison": "tabular",
    "bid_comparison": "tabular",
    "draw_review": "tabular",
    "structured_evidence_review": "tabular",
    "decision_materials": "deliverable",
    "other_cre_work": "deliverable",
}

DEAL_ANALYSIS_ASSIGNMENT_TYPES = {
    "acquisition": "acquisition_analysis",
    "refinance": "refinance_analysis",
    "debt_placement": "credit_analysis",
    "development": "development_analysis",
    "lease_transaction": "lease_economics",
    "disposition": "disposition_analysis",
    "workout": "workout_analysis",
    "asset_review": "asset_strategy_review",
}

DEAL_ANALYSIS_TITLES = {
    "acquisition": "Acquisition underwriting",
    "refinance": "Refinance analysis",
    "debt_placement": "Credit and debt sizing",
    "development": "Development feasibility",
    "lease_transaction": "Lease economics",
    "disposition": "Disposition analysis",
    "workout": "Workout and recovery analysis",
    "asset_review": "Asset strategy review",
}

DEAL_DECISION_LABELS = {
    "acquisition": "Investment decision",
    "refinance": "Refinance decision",
    "debt_placement": "Credit decision",
    "development": "Development decision",
    "lease_transaction": "Lease approval",
    "disposition": "Disposition decision",
    "workout": "Workout decision",
    "asset_review": "Asset strategy decision",
}

DEAL_REQUIRED_EVIDENCE = {
    "acquisition": ("rent_roll", "operating_statement"),
    "refinance": ("rent_roll", "operating_statement"),
    "debt_placement": ("rent_roll", "operating_statement"),
    "development": ("construction_budget",),
    "lease_transaction": ("lease_terms",),
    "disposition": ("rent_roll", "operating_statement"),
    "workout": ("loan_agreement", "operating_statement", "appraisal"),
    "asset_review": ("rent_roll", "operating_statement"),
}


def assert_known_deal_type(deal_type: str) -> str:
    if deal_type not in DEAL_TYPES:
        raise ValueError(f"Unsupported CRE Deal type: {deal_type}")
    return deal_type


def assert_known_document_kind(document_kind: str) -> str:
    if document_kind not in DOCUMENT_KINDS:
        raise ValueError(f"Unsupported CRE document kind: {document_kind}")
    return document_kind


__all__ = [
    "ASSET_CLASSES",
    "DEAL_PROPERTY_ROLES",
    "DEAL_ANALYSIS_TITLES",
    "DEAL_ANALYSIS_ASSIGNMENT_TYPES",
    "DEAL_DECISION_LABELS",
    "DEAL_REQUIRED_EVIDENCE",
    "DEAL_TYPES",
    "DOCUMENT_KINDS",
    "PROFESSIONAL_ASSIGNMENT_SURFACES",
    "PROFESSIONAL_WORK_STATUSES",
    "PROFESSIONAL_WORK_SUBJECT_TYPES",
    "assert_known_deal_type",
    "assert_known_document_kind",
]
