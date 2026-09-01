"""Versioned CRE evidence contracts for document interpretation.

Contracts describe evidence, not UI forms.  They constrain both deterministic
and model-assisted extraction and keep internal CRE expertise in an auditable
product artifact.  A model may only propose keys present in the selected
contract; unknown observations remain candidates or production exceptions.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from cyrenza.cre.taxonomy import DOCUMENT_KINDS

SYSTEM_EVIDENCE_CONTRACT_VERSION = "2026-08-31.1"


@dataclass(frozen=True)
class EvidenceFieldSpec:
    key: str
    label: str
    data_type: str
    aliases: tuple[str, ...]
    required: bool = False
    unit: str | None = None
    repeated: bool = False
    requires_professional_review: bool = False
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "data_type": self.data_type,
            "aliases": list(self.aliases),
            "required": self.required,
            "unit": self.unit,
            "repeated": self.repeated,
            "requires_professional_review": self.requires_professional_review,
            "description": self.description,
        }


@dataclass(frozen=True)
class EvidenceContract:
    document_kind: str
    version: str
    fields: tuple[EvidenceFieldSpec, ...]
    extraction_mode: str
    authority_rules: tuple[str, ...] = ()
    reconciliation_rules: tuple[str, ...] = ()
    relationship_types: tuple[str, ...] = ()

    @property
    def required_keys(self) -> frozenset[str]:
        return frozenset(field.key for field in self.fields if field.required)

    def field(self, key: str) -> EvidenceFieldSpec | None:
        return next((field for field in self.fields if field.key == key), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_kind": self.document_kind,
            "version": self.version,
            "extraction_mode": self.extraction_mode,
            "fields": [field.to_dict() for field in self.fields],
            "required_keys": sorted(self.required_keys),
            "authority_rules": list(self.authority_rules),
            "reconciliation_rules": list(self.reconciliation_rules),
            "relationship_types": list(self.relationship_types),
        }


def _f(
    key: str,
    label: str,
    data_type: str = "text",
    *aliases: str,
    required: bool = False,
    unit: str | None = None,
    repeated: bool = False,
    review: bool = False,
    description: str = "",
) -> EvidenceFieldSpec:
    return EvidenceFieldSpec(
        key=key,
        label=label,
        data_type=data_type,
        aliases=tuple(dict.fromkeys((label, key.replace(".", " "), *aliases))),
        required=required,
        unit=unit,
        repeated=repeated,
        requires_professional_review=review,
        description=description,
    )


PROPERTY_NAME = _f(
    "property.name", "Property name", "text", "asset name", "project name",
    required=True,
)
AS_OF_DATE = _f(
    "document.as_of_date", "As-of date", "date", "report date", "effective date",
)


def _contract(
    document_kind: str,
    fields: tuple[EvidenceFieldSpec, ...],
    *,
    mode: str,
    authority: tuple[str, ...] = (),
    reconcile: tuple[str, ...] = (),
    relationships: tuple[str, ...] = (),
) -> EvidenceContract:
    return EvidenceContract(
        document_kind=document_kind,
        version=SYSTEM_EVIDENCE_CONTRACT_VERSION,
        fields=fields,
        extraction_mode=mode,
        authority_rules=authority,
        reconciliation_rules=reconcile,
        relationship_types=relationships,
    )


SYSTEM_EVIDENCE_CONTRACTS: dict[str, EvidenceContract] = {
    "offering_memorandum": _contract(
        "offering_memorandum",
        (
            PROPERTY_NAME,
            _f("property.address", "Property address", "text", "location"),
            _f("transaction.asking_price", "Asking price", "money", "purchase price", "guidance price"),
            _f("property.in_place_noi", "In-place NOI", "money", "net operating income", "actual noi"),
            _f("property.pro_forma_noi", "Pro-forma NOI", "money", "stabilized noi", "stabilised noi"),
            _f("property.occupancy", "Occupancy", "percentage", "leased occupancy"),
            _f("property.rentable_area", "Rentable area", "decimal", "gla", "nla", "rsf", "sqm"),
            _f("transaction.stated_cap_rate", "Stated cap rate", "percentage", "going-in cap rate"),
            _f("property.year_built", "Year built", "integer", "constructed"),
            _f("transaction.broker", "Broker", "text", "listing broker", repeated=True),
            AS_OF_DATE,
        ),
        mode="mixed",
        reconcile=("property.in_place_noi", "property.occupancy", "property.rentable_area"),
    ),
    "rent_roll": _contract(
        "rent_roll",
        (
            _f("lease.tenant_name", "Tenant", "text", "lessee", "occupant", required=True, repeated=True),
            _f("lease.suite", "Suite", "text", "unit", "premises", repeated=True),
            _f("lease.rentable_area", "Rentable area", "decimal", "gla", "rsf", "sqm", repeated=True),
            _f("lease.base_rent_monthly", "Monthly base rent", "money", "passing rent", "monthly rental", repeated=True),
            _f("lease.base_rent_annual", "Annual base rent", "money", "annual rental", repeated=True),
            _f("lease.market_rent_monthly", "Monthly market rent", "money", "market rental", repeated=True),
            _f("lease.commencement_date", "Lease commencement", "date", "start date", repeated=True),
            _f("lease.expiration_date", "Lease expiry", "date", "expiration date", "termination date", repeated=True),
            _f("lease.occupancy_status", "Occupancy status", "text", "status", repeated=True),
            _f("lease.recovery_structure", "Recovery structure", "text", "lease type", "expense basis", repeated=True),
        ),
        mode="tabular",
        reconcile=("lease", "property.rentable_area", "property.in_place_noi"),
    ),
    "operating_statement": _contract(
        "operating_statement",
        (
            _f("statement.line_item", "Line item", "text", "account", "description", required=True, repeated=True),
            _f("statement.period", "Period", "date", "month", "year", repeated=True),
            _f("statement.amount", "Amount", "money", "actual", "total", required=True, repeated=True),
            _f("property.in_place_noi", "Net operating income", "money", "noi", "net income"),
            _f("property.total_revenue", "Total revenue", "money", "effective gross income"),
            _f("property.operating_expenses", "Operating expenses", "money", "total expenses"),
            AS_OF_DATE,
        ),
        mode="tabular",
        reconcile=("property.in_place_noi", "property.total_revenue", "property.operating_expenses"),
    ),
    "operating_metrics": _contract(
        "operating_metrics",
        (
            _f("metric.name", "Metric", "text", "kpi", required=True, repeated=True),
            _f("metric.period", "Period", "date", "month", required=True, repeated=True),
            _f("metric.actual", "Actual", "decimal", "result", repeated=True),
            _f("metric.budget", "Budget", "decimal", "plan", repeated=True),
            _f("metric.forecast", "Forecast", "decimal", repeated=True),
        ),
        mode="tabular",
    ),
    "unit_mix": _contract(
        "unit_mix",
        (
            _f("unit.type", "Unit type", "text", "floorplan", required=True, repeated=True),
            _f("unit.count", "Units", "integer", "unit count", required=True, repeated=True),
            _f("unit.occupied", "Occupied units", "integer", "occupied", repeated=True),
            _f("unit.in_place_rent", "Average in-place rent", "money", "average rent", repeated=True),
            _f("unit.market_rent", "Average market rent", "money", "market rent", repeated=True),
        ),
        mode="tabular",
    ),
    "lease": _contract(
        "lease",
        (
            _f("lease.tenant_name", "Tenant", "text", "lessee", required=True),
            _f("lease.landlord", "Landlord", "text", "lessor"),
            _f("lease.premises", "Premises", "text", "suite", "demised premises"),
            _f("lease.rentable_area", "Rentable area", "decimal", "gla", "rsf", "sqm"),
            _f("lease.execution_date", "Execution date", "date", "date of agreement"),
            _f("lease.commencement_date", "Commencement date", "date", "lease commencement"),
            _f("lease.expiration_date", "Expiration date", "date", "expiry date", "termination date"),
            _f("lease.base_rent", "Base rent", "money", "minimum rent", "fixed rent"),
            _f("lease.escalation", "Rent escalation", "text", "annual increase", review=True),
            _f("lease.recovery_structure", "Recovery structure", "text", "operating expenses", "additional rent", review=True),
            _f("lease.options", "Options", "list", "renewal option", "extension option", repeated=True, review=True),
            _f("lease.critical_rights", "Critical rights", "list", "termination right", "rofo", "rofr", "exclusive", repeated=True, review=True),
            _f("lease.notice_requirements", "Notice requirements", "list", "notice period", repeated=True, review=True),
            _f("lease.assignment_rights", "Assignment and subletting", "text", "assignment", "subletting", review=True),
        ),
        mode="long_form",
        authority=("Executed lease controls over proposals and correspondence.",),
        reconcile=("lease.tenant_name", "lease.expiration_date", "lease.base_rent"),
        relationships=("amended_by", "superseded_by"),
    ),
    "lease_amendment": _contract(
        "lease_amendment",
        (
            _f("lease.tenant_name", "Tenant", "text", "lessee", required=True),
            _f("amendment.execution_date", "Amendment date", "date", "effective date", required=True),
            _f("amendment.number", "Amendment number", "integer", "first amendment", "second amendment"),
            _f("amendment.changed_terms", "Changed terms", "list", "hereby amended", repeated=True, review=True),
            _f("lease.expiration_date", "Revised expiration date", "date", "extended term"),
            _f("lease.base_rent", "Revised base rent", "money", "amended rent"),
            _f("lease.options", "Revised options", "list", "renewal option", repeated=True, review=True),
            _f("amendment.continuing_terms", "Continuing terms", "text", "full force and effect", review=True),
        ),
        mode="long_form",
        authority=("An amendment changes only identified terms; unmodified base-lease terms continue.",),
        relationships=("amends", "supersedes"),
    ),
    "lease_proposal": _contract(
        "lease_proposal",
        (
            _f("lease.tenant_name", "Tenant", "text", required=True, repeated=True),
            _f("lease.premises", "Space", "text", "premises", repeated=True),
            _f("lease.rentable_area", "Rentable area", "decimal", repeated=True),
            _f("lease.term_months", "Term", "integer", "term months", repeated=True),
            _f("lease.base_rent_monthly", "Starting rent", "money", "base rent", repeated=True),
            _f("lease.free_rent_months", "Free rent", "integer", repeated=True),
            _f("lease.ti_allowance", "TI allowance", "money", "tenant improvement allowance", repeated=True),
            _f("proposal.status", "Proposal status", "text", "round", repeated=True),
        ),
        mode="mixed",
        relationships=("supersedes",),
    ),
    "heads_of_terms": _contract(
        "heads_of_terms",
        (
            _f("lease.tenant_name", "Tenant", "text", required=True),
            _f("lease.premises", "Premises", "text"),
            _f("lease.term_months", "Term", "integer", "lease term"),
            _f("lease.base_rent", "Base rent", "money"),
            _f("lease.conditions", "Conditions", "list", "subject to", repeated=True, review=True),
            _f("proposal.binding_status", "Binding status", "text", "non-binding", review=True),
        ),
        mode="long_form",
        authority=("Heads of terms do not override an executed lease unless expressly binding.",),
        relationships=("superseded_by",),
    ),
    "tax_statement": _contract(
        "tax_statement",
        (
            _f("property.parcel_id", "Parcel ID", "text", "tax parcel", "assessment number", required=True),
            _f("tax.year", "Tax year", "integer", "assessment year", required=True),
            _f("tax.assessed_value", "Assessed value", "money", "taxable value"),
            _f("tax.amount", "Tax amount", "money", "total tax", "property tax"),
            _f("tax.due_date", "Due date", "date", repeated=True),
        ),
        mode="mixed",
        reconcile=("property.parcel_id", "tax.amount"),
    ),
    "insurance": _contract(
        "insurance",
        (
            _f("insurance.insurer", "Insurer", "text", "carrier", required=True),
            _f("insurance.policy_number", "Policy number", "text", required=True),
            _f("insurance.effective_date", "Effective date", "date"),
            _f("insurance.expiration_date", "Expiration date", "date", "policy expiry"),
            _f("insurance.coverage", "Coverage", "list", repeated=True, review=True),
            _f("insurance.limit", "Coverage limit", "money", "limit of liability", repeated=True),
            _f("insurance.deductible", "Deductible", "money", repeated=True),
        ),
        mode="long_form",
    ),
    "appraisal": _contract(
        "appraisal",
        (
            PROPERTY_NAME,
            _f("valuation.effective_date", "Valuation date", "date", "date of value", required=True),
            _f("valuation.market_value", "Market value", "money", "as is value", required=True),
            _f("valuation.stabilized_value", "Stabilized value", "money", "prospective value"),
            _f("valuation.cap_rate", "Capitalization rate", "percentage", "cap rate"),
            _f("property.in_place_noi", "Net operating income", "money", "noi"),
            _f("valuation.appraiser", "Appraiser", "text"),
            _f("valuation.assumptions", "Extraordinary assumptions", "list", repeated=True, review=True),
        ),
        mode="long_form",
        reconcile=("property.in_place_noi", "valuation.market_value", "valuation.cap_rate"),
        relationships=("supersedes",),
    ),
    "environmental": _contract(
        "environmental",
        (
            PROPERTY_NAME,
            _f("environmental.report_date", "Report date", "date", required=True),
            _f("environmental.assessment_type", "Assessment type", "text", "phase i", "phase ii"),
            _f("environmental.recognized_conditions", "Recognized environmental conditions", "list", "REC", repeated=True, review=True),
            _f("environmental.recommendations", "Recommendations", "list", repeated=True, review=True),
            _f("environmental.reliance_party", "Reliance party", "text", review=True),
        ),
        mode="long_form",
        relationships=("supersedes",),
    ),
    "property_condition": _contract(
        "property_condition",
        (
            PROPERTY_NAME,
            _f("condition.report_date", "Report date", "date", required=True),
            _f("condition.immediate_repairs", "Immediate repairs", "list", repeated=True, review=True),
            _f("condition.immediate_repair_cost", "Immediate repair cost", "money"),
            _f("condition.reserve_cost", "Replacement reserve", "money", "term capital needs"),
            _f("condition.critical_findings", "Critical findings", "list", repeated=True, review=True),
        ),
        mode="long_form",
        relationships=("supersedes",),
    ),
    "title": _contract(
        "title",
        (
            _f("title.owner", "Vested owner", "text", "registered owner", required=True),
            _f("property.parcel_id", "Parcel ID", "text", "legal parcel", required=True),
            _f("title.effective_date", "Effective date", "date"),
            _f("title.encumbrances", "Encumbrances", "list", repeated=True, review=True),
            _f("title.exceptions", "Title exceptions", "list", "schedule b", repeated=True, review=True),
            _f("title.requirements", "Requirements", "list", repeated=True, review=True),
        ),
        mode="long_form",
        authority=("Final issued title evidence controls over preliminary title material.",),
        relationships=("supersedes",),
    ),
    "survey": _contract(
        "survey",
        (
            PROPERTY_NAME,
            _f("property.parcel_id", "Parcel ID", "text"),
            _f("survey.date", "Survey date", "date", required=True),
            _f("survey.site_area", "Site area", "decimal", "acreage", "land area"),
            _f("survey.encroachments", "Encroachments", "list", repeated=True, review=True),
            _f("survey.easements", "Easements", "list", repeated=True, review=True),
        ),
        mode="layout",
        relationships=("supersedes",),
    ),
    "zoning_report": _contract(
        "zoning_report",
        (
            PROPERTY_NAME,
            _f("zoning.designation", "Zoning designation", "text", "district", required=True),
            _f("zoning.permitted_use", "Permitted use", "list", repeated=True, review=True),
            _f("zoning.nonconformities", "Nonconformities", "list", repeated=True, review=True),
            _f("zoning.parking_required", "Required parking", "integer"),
            _f("zoning.parking_provided", "Provided parking", "integer"),
            _f("zoning.report_date", "Report date", "date"),
        ),
        mode="long_form",
        relationships=("supersedes",),
    ),
    "purchase_sale_agreement": _contract(
        "purchase_sale_agreement",
        (
            _f("transaction.buyer", "Buyer", "text", "purchaser", required=True),
            _f("transaction.seller", "Seller", "text", required=True),
            _f("transaction.purchase_price", "Purchase price", "money", required=True),
            _f("transaction.deposit", "Deposit", "money", "earnest money"),
            _f("transaction.execution_date", "Execution date", "date"),
            _f("transaction.diligence_deadline", "Diligence deadline", "date", "inspection period"),
            _f("transaction.closing_date", "Closing date", "date"),
            _f("transaction.conditions", "Conditions precedent", "list", repeated=True, review=True),
            _f("transaction.termination_rights", "Termination rights", "list", repeated=True, review=True),
        ),
        mode="long_form",
        authority=("Executed agreement and confirmed amendments control transaction terms.",),
        relationships=("amended_by", "superseded_by"),
    ),
    "loan_agreement": _contract(
        "loan_agreement",
        (
            _f("loan.borrower", "Borrower", "text", required=True),
            _f("loan.lender", "Lender", "text", required=True),
            _f("loan.original_amount", "Original loan amount", "money", "commitment amount", required=True),
            _f("loan.interest_rate", "Interest rate", "percentage", "applicable rate"),
            _f("loan.maturity_date", "Maturity date", "date"),
            _f("loan.amortization_years", "Amortization", "integer", "amortisation"),
            _f("loan.payment_terms", "Payment terms", "text", "debt service", review=True),
            _f("loan.covenants", "Financial covenants", "list", "dscr", "ltv", "debt yield", repeated=True, review=True),
            _f("loan.events_of_default", "Events of default", "list", repeated=True, review=True),
            _f("loan.remedies", "Remedies", "list", repeated=True, review=True),
        ),
        mode="long_form",
        authority=("Executed agreement as modified by confirmed amendments controls current obligations.",),
        relationships=("modified_by", "superseded_by"),
    ),
    "loan_statement": _contract(
        "loan_statement",
        (
            _f("loan.lender", "Lender", "text"),
            _f("loan.account_number", "Loan number", "text", "account number", required=True),
            _f("loan.statement_date", "Statement date", "date", required=True),
            _f("loan.current_balance", "Current balance", "money", "principal balance", "payoff amount", required=True),
            _f("loan.interest_rate", "Interest rate", "percentage"),
            _f("loan.next_payment", "Next payment", "money"),
            _f("loan.maturity_date", "Maturity date", "date"),
        ),
        mode="mixed",
        reconcile=("loan.current_balance", "loan.interest_rate", "loan.maturity_date"),
        relationships=("supersedes",),
    ),
    "lender_term_sheet": _contract(
        "lender_term_sheet",
        (
            _f("loan.lender", "Lender", "text", required=True, repeated=True),
            _f("loan.amount", "Loan amount", "money", "proceeds", required=True, repeated=True),
            _f("loan.interest_rate", "Interest rate", "percentage", "spread", repeated=True),
            _f("loan.term_months", "Term", "integer", "loan term", repeated=True),
            _f("loan.amortization_years", "Amortization", "integer", repeated=True),
            _f("loan.max_ltv", "Maximum LTV", "percentage", repeated=True),
            _f("loan.min_dscr", "Minimum DSCR", "decimal", repeated=True),
            _f("loan.min_debt_yield", "Minimum debt yield", "percentage", repeated=True),
            _f("loan.fees", "Fees", "list", repeated=True, review=True),
            _f("loan.conditions", "Conditions", "list", repeated=True, review=True),
        ),
        mode="mixed",
        relationships=("supersedes",),
    ),
    "borrower_financials": _contract(
        "borrower_financials",
        (
            _f("borrower.name", "Borrower", "text", required=True),
            _f("financials.as_of_date", "As-of date", "date", required=True),
            _f("financials.total_assets", "Total assets", "money"),
            _f("financials.total_liabilities", "Total liabilities", "money"),
            _f("financials.net_worth", "Net worth", "money"),
            _f("financials.liquidity", "Liquidity", "money", "cash and equivalents"),
            _f("financials.contingent_liabilities", "Contingent liabilities", "list", repeated=True, review=True),
        ),
        mode="mixed",
        reconcile=("financials.total_assets", "financials.total_liabilities", "financials.net_worth"),
    ),
    "default_notice": _contract(
        "default_notice",
        (
            _f("loan.borrower", "Borrower", "text", required=True),
            _f("default.notice_date", "Notice date", "date", required=True),
            _f("default.events", "Defaults", "list", "event of default", required=True, repeated=True, review=True),
            _f("default.amount", "Default amount", "money", "amount due"),
            _f("default.cure_deadline", "Cure deadline", "date"),
            _f("default.reserved_rights", "Reserved rights", "list", repeated=True, review=True),
        ),
        mode="long_form",
        relationships=("relates_to",),
    ),
    "covenant_compliance": _contract(
        "covenant_compliance",
        (
            _f("loan.account_number", "Loan number", "text"),
            _f("covenant.measurement_date", "Measurement date", "date", required=True),
            _f("covenant.name", "Covenant", "text", required=True, repeated=True),
            _f("covenant.threshold", "Threshold", "decimal", required=True, repeated=True),
            _f("covenant.actual", "Actual", "decimal", required=True, repeated=True),
            _f("covenant.status", "Status", "text", "compliance", repeated=True),
        ),
        mode="mixed",
        reconcile=("covenant",),
        relationships=("relates_to",),
    ),
    "modification_proposal": _contract(
        "modification_proposal",
        (
            _f("loan.borrower", "Borrower", "text", required=True),
            _f("modification.proposal_date", "Proposal date", "date", required=True),
            _f("modification.changed_terms", "Proposed changes", "list", required=True, repeated=True, review=True),
            _f("loan.revised_amount", "Revised loan amount", "money"),
            _f("loan.revised_rate", "Revised interest rate", "percentage"),
            _f("loan.revised_maturity", "Revised maturity", "date"),
            _f("modification.conditions", "Conditions", "list", repeated=True, review=True),
        ),
        mode="long_form",
        authority=("A proposal does not modify an executed loan until documented and confirmed.",),
        relationships=("proposes_modification_to", "supersedes"),
    ),
    "construction_budget": _contract(
        "construction_budget",
        (
            _f("budget.category", "Category", "text", required=True, repeated=True),
            _f("budget.line_item", "Line item", "text", required=True, repeated=True),
            _f("budget.original", "Original budget", "money", repeated=True),
            _f("budget.approved_changes", "Approved changes", "money", repeated=True),
            _f("budget.revised", "Revised budget", "money", required=True, repeated=True),
            _f("budget.committed", "Committed", "money", repeated=True),
            _f("budget.paid_to_date", "Paid to date", "money", repeated=True),
            _f("budget.cost_to_complete", "Cost to complete", "money", repeated=True),
        ),
        mode="tabular",
        reconcile=("budget.original", "budget.approved_changes", "budget.revised"),
        relationships=("restates", "supersedes"),
    ),
    "development_programme": _contract(
        "development_programme",
        (
            _f("programme.milestone", "Milestone", "text", required=True, repeated=True),
            _f("programme.planned_date", "Planned date", "date", repeated=True),
            _f("programme.forecast_date", "Forecast date", "date", repeated=True),
            _f("programme.actual_date", "Actual date", "date", repeated=True),
            _f("programme.status", "Status", "text", required=True, repeated=True),
        ),
        mode="tabular",
        relationships=("restates", "supersedes"),
    ),
    "draw_report": _contract(
        "draw_report",
        (
            _f("draw.number", "Draw number", "integer", required=True, repeated=True),
            _f("draw.period_end", "Period end", "date", repeated=True),
            _f("draw.requested", "Requested", "money", repeated=True),
            _f("draw.approved", "Approved", "money", repeated=True),
            _f("draw.funded", "Funded", "money", repeated=True),
            _f("draw.remaining_commitment", "Remaining commitment", "money", repeated=True),
        ),
        mode="tabular",
        reconcile=("draw.requested", "draw.approved", "draw.funded"),
        relationships=("supersedes",),
    ),
    "leasing_report": _contract(
        "leasing_report",
        (
            _f("leasing.product", "Product", "text", "unit type", required=True, repeated=True),
            _f("leasing.inventory", "Inventory", "integer", repeated=True),
            _f("leasing.committed", "Committed", "integer", repeated=True),
            _f("leasing.available", "Available", "integer", repeated=True),
            _f("leasing.monthly_absorption", "Monthly absorption", "decimal", repeated=True),
            _f("leasing.stabilization_date", "Stabilization date", "date", repeated=True),
        ),
        mode="tabular",
        relationships=("supersedes",),
    ),
    "capital_plan": _contract(
        "capital_plan",
        (
            _f("capital.project", "Project", "text", required=True, repeated=True),
            _f("capital.category", "Category", "text", repeated=True),
            _f("capital.approved_budget", "Approved budget", "money", repeated=True),
            _f("capital.committed", "Committed", "money", repeated=True),
            _f("capital.spent", "Spent", "money", repeated=True),
            _f("capital.forecast_final_cost", "Forecast final cost", "money", repeated=True),
            _f("capital.completion_date", "Completion date", "date", repeated=True),
        ),
        mode="tabular",
        relationships=("restates", "supersedes"),
    ),
    "sale_bids": _contract(
        "sale_bids",
        (
            _f("bid.bidder", "Bidder", "text", required=True, repeated=True),
            _f("bid.round", "Round", "integer", repeated=True),
            _f("bid.gross_price", "Gross price", "money", required=True, repeated=True),
            _f("bid.deposit", "Deposit", "money", repeated=True),
            _f("bid.financing_condition", "Financing condition", "boolean", repeated=True),
            _f("bid.diligence_days", "Diligence days", "integer", repeated=True),
            _f("bid.close_date", "Closing date", "date", repeated=True),
            _f("bid.net_price", "Net price", "money", repeated=True),
        ),
        mode="mixed",
        relationships=("supersedes",),
    ),
    "broker_correspondence": _contract(
        "broker_correspondence",
        (
            _f("correspondence.sender", "Sender", "text", "from", required=True),
            _f("correspondence.date", "Date", "date", required=True),
            _f("correspondence.subject", "Subject", "text"),
            _f("correspondence.proposed_terms", "Proposed terms", "list", repeated=True, review=True),
            _f("correspondence.actions", "Actions", "list", repeated=True, review=True),
        ),
        mode="long_form",
        authority=("Correspondence is evidence of negotiation, not an executed controlling document.",),
        relationships=("relates_to",),
    ),
    "other": _contract(
        "other",
        (
            _f("document.title", "Document title", "text"),
            _f("document.date", "Document date", "date"),
            _f("document.parties", "Parties", "list", repeated=True),
            _f("document.material_observations", "Material observations", "list", repeated=True, review=True),
        ),
        mode="classification_only",
    ),
}


_missing = set(DOCUMENT_KINDS) - set(SYSTEM_EVIDENCE_CONTRACTS)
_extra = set(SYSTEM_EVIDENCE_CONTRACTS) - set(DOCUMENT_KINDS)
if _missing or _extra:  # fail at import instead of silently losing domain breadth
    raise RuntimeError(
        "Evidence-contract taxonomy drift: "
        f"missing={sorted(_missing)}, extra={sorted(_extra)}"
    )


def evidence_contract(document_kind: str) -> EvidenceContract:
    try:
        return SYSTEM_EVIDENCE_CONTRACTS[document_kind]
    except KeyError as exc:
        raise ValueError(f"Unsupported CRE document kind: {document_kind}") from exc


def serialize_evidence_contracts() -> list[dict[str, Any]]:
    return [
        SYSTEM_EVIDENCE_CONTRACTS[kind].to_dict()
        for kind in DOCUMENT_KINDS
    ]


__all__ = [
    "EvidenceContract",
    "EvidenceFieldSpec",
    "SYSTEM_EVIDENCE_CONTRACTS",
    "SYSTEM_EVIDENCE_CONTRACT_VERSION",
    "evidence_contract",
    "serialize_evidence_contracts",
]
