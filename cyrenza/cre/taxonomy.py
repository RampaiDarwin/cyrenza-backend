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

# A Deal's stage is its commercial position, not the status of document
# processing or Professional Work.  Each transaction type therefore owns its
# own lifecycle.  The frontend consumes this registry through the Deal contract
# endpoint instead of maintaining an acquisition-shaped list of stages.
DEAL_STAGES_BY_TYPE = {
    "acquisition": (
        "screening", "underwriting", "offer", "under_contract",
        "due_diligence", "closing", "closed", "passed",
    ),
    "refinance": (
        "identified", "sizing", "lender_market", "underwriting", "credit",
        "commitment", "closing", "funded", "passed",
    ),
    "debt_placement": (
        "mandate", "lender_outreach", "term_sheets", "lender_selection",
        "credit", "commitment", "closing", "funded", "passed",
    ),
    "development": (
        "opportunity", "site_control", "feasibility", "predevelopment",
        "entitlements", "design", "financing", "construction", "lease_up",
        "stabilized", "completed", "passed",
    ),
    "lease_transaction": (
        "requirement", "market_search", "touring", "proposals", "loi",
        "lease_negotiation", "executed", "commenced", "passed",
    ),
    "disposition": (
        "hold_sell", "preparation", "marketed", "bids", "bafo",
        "buyer_selected", "under_contract", "due_diligence", "closing",
        "closed", "withdrawn",
    ),
    "workout": (
        "watchlist", "triggered", "assessment", "strategy", "negotiation",
        "execution", "monitoring", "resolved",
    ),
    "asset_review": (
        "opened", "analysis", "recommendation", "authorized_action",
        "monitoring", "completed",
    ),
}

DEAL_INITIAL_STAGES = {
    deal_type: stages[0] for deal_type, stages in DEAL_STAGES_BY_TYPE.items()
}

# A terminal commercial stage closes the live transaction matter.  This is
# deliberately separate from Professional Work completion and Decision
# authority: work can finish before the Deal, and a Decision can exist without
# the transaction ultimately closing.  Deal record status follows these
# terminal commercial outcomes unless a caller explicitly places the record on
# hold or archives it.
DEAL_TERMINAL_STAGES = {
    "acquisition": frozenset({"closed", "passed"}),
    "refinance": frozenset({"funded", "passed"}),
    "debt_placement": frozenset({"funded", "passed"}),
    "development": frozenset({"stabilized", "completed", "passed"}),
    "lease_transaction": frozenset({"commenced", "passed"}),
    "disposition": frozenset({"closed", "withdrawn"}),
    "workout": frozenset({"resolved"}),
    "asset_review": frozenset({"completed"}),
}

# Economic anchors are typed because a purchase price, requested loan amount,
# development cost and workout exposure are not the same professional fact.
DEAL_HEADLINE_AMOUNT_TYPES = {
    "acquisition": ("guide_price", "proposed_purchase_price", "purchase_price"),
    "refinance": ("payoff_amount", "requested_proceeds"),
    "debt_placement": ("requested_loan_amount",),
    "development": ("total_development_cost", "capital_requirement"),
    "lease_transaction": ("annual_base_rent", "occupancy_cost"),
    "disposition": ("target_sale_price", "expected_sale_price"),
    "workout": ("outstanding_exposure",),
    "asset_review": (),
}

DEAL_DEFAULT_HEADLINE_AMOUNT_TYPES = {
    deal_type: (amount_types[0] if amount_types else None)
    for deal_type, amount_types in DEAL_HEADLINE_AMOUNT_TYPES.items()
}

DEAL_INITIAL_ASSIGNMENT_TYPES = {
    "acquisition": "deal_screening",
    "refinance": "refinance_analysis",
    "debt_placement": "credit_analysis",
    "development": "development_analysis",
    "lease_transaction": "lease_economics",
    "disposition": "disposition_analysis",
    "workout": "workout_analysis",
    "asset_review": "asset_strategy_review",
}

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

# These are bounded CRE instructions, not workflow templates. The Assistant is
# the continuous interaction. Tabular, analysis, diligence and document
# production are result forms or backend capabilities, never separate
# applications the professional must operate.
PROFESSIONAL_ASSIGNMENT_SURFACES = {
    "deal_screening": "assistant",
    "rent_roll_review": "tabular",
    "lease_review": "tabular",
    "operating_statement_review": "tabular",
    "reconciliation": "tabular",
    "diligence_review": "assistant",
    "acquisition_analysis": "assistant",
    "refinance_analysis": "assistant",
    "credit_analysis": "assistant",
    "development_analysis": "assistant",
    "lease_economics": "assistant",
    "disposition_analysis": "assistant",
    "workout_analysis": "assistant",
    "asset_strategy_review": "assistant",
    "valuation_analysis": "assistant",
    "lender_comparison": "tabular",
    "bid_comparison": "tabular",
    "draw_review": "tabular",
    "structured_evidence_review": "tabular",
    "decision_materials": "assistant",
    "other_cre_work": "assistant",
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


def initial_deal_stage(deal_type: str) -> str:
    return DEAL_INITIAL_STAGES[assert_known_deal_type(deal_type)]


def assert_known_deal_stage(deal_type: str, stage: str) -> str:
    known_type = assert_known_deal_type(deal_type)
    if stage not in DEAL_STAGES_BY_TYPE[known_type]:
        raise ValueError(f"Unsupported {known_type} Deal stage: {stage}")
    return stage


def assert_known_headline_amount_type(
    deal_type: str,
    amount_type: str | None,
) -> str | None:
    known_type = assert_known_deal_type(deal_type)
    if amount_type is None:
        return None
    if amount_type not in DEAL_HEADLINE_AMOUNT_TYPES[known_type]:
        raise ValueError(
            f"Unsupported {known_type} headline amount type: {amount_type}",
        )
    return amount_type


def assert_known_document_kind(document_kind: str) -> str:
    if document_kind not in DOCUMENT_KINDS:
        raise ValueError(f"Unsupported CRE document kind: {document_kind}")
    return document_kind


__all__ = [
    "ASSET_CLASSES",
    "DEAL_DEFAULT_HEADLINE_AMOUNT_TYPES",
    "DEAL_HEADLINE_AMOUNT_TYPES",
    "DEAL_INITIAL_ASSIGNMENT_TYPES",
    "DEAL_INITIAL_STAGES",
    "DEAL_PROPERTY_ROLES",
    "DEAL_ANALYSIS_TITLES",
    "DEAL_ANALYSIS_ASSIGNMENT_TYPES",
    "DEAL_DECISION_LABELS",
    "DEAL_REQUIRED_EVIDENCE",
    "DEAL_TYPES",
    "DEAL_STAGES_BY_TYPE",
    "DEAL_TERMINAL_STAGES",
    "DOCUMENT_KINDS",
    "PROFESSIONAL_ASSIGNMENT_SURFACES",
    "PROFESSIONAL_WORK_STATUSES",
    "PROFESSIONAL_WORK_SUBJECT_TYPES",
    "assert_known_deal_stage",
    "assert_known_deal_type",
    "assert_known_headline_amount_type",
    "assert_known_document_kind",
    "initial_deal_stage",
]
