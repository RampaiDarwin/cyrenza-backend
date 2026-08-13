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
    "DEAL_ANALYSIS_TITLES",
    "DEAL_DECISION_LABELS",
    "DEAL_REQUIRED_EVIDENCE",
    "DEAL_TYPES",
    "DOCUMENT_KINDS",
    "assert_known_deal_type",
    "assert_known_document_kind",
]
