"""Governed CRE planning for the universal Tabular working surface.

The planner does not execute professional work and does not turn a Deal type
into a rigid workflow.  It converts a professional objective and known CRE
context into a reviewable initial table structure.  The Assistant may add,
remove or change subjects and questions after creation through the same
canonical Tabular mutation service.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from cyrenza.cre.taxonomy import ASSET_CLASSES, DEAL_TYPES

_ASSIGNMENT_OBJECTIVE_KINDS = {
    "rent_roll_review": "rent_roll",
    "lease_review": "lease_review",
    "operating_statement_review": "operating_statement",
    "reconciliation": "lease_rent_roll_reconciliation",
    "lender_comparison": "loan_proposal",
    "draw_review": "development_draw",
}


def _column(
    key: str,
    label: str,
    *,
    data_type: str = "text",
    mode: str = "extraction",
    instruction: str | None = None,
    required: bool = False,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "data_type": data_type,
        "mode": mode,
        "instruction": instruction or f"Establish {label.lower()} from the admitted evidence.",
        "is_required": required,
        "format_config": {},
        "dependency_column_keys": [],
        "calculation": {},
        "conditions": [],
    }


def _calculation(
    key: str,
    label: str,
    *,
    operation: str,
    dependencies: list[str],
    data_type: str = "number",
    instruction: str | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "data_type": data_type,
        "mode": "deterministic_calculation",
        "instruction": instruction,
        "is_required": False,
        "format_config": {},
        "dependency_column_keys": dependencies,
        "calculation": {
            "operation": operation,
            "operands": [{"column_key": dependency} for dependency in dependencies],
        },
        "conditions": [],
    }


_RECIPES: dict[str, dict[str, Any]] = {
    "acquisition": {
        "title": "Acquisition comparison",
        "row_subject_type": "property",
        "columns": [
            _column("property", "Property", required=True),
            _column("purchase_price", "Purchase price", data_type="money", required=True),
            _column("in_place_noi", "In-place NOI", data_type="money", required=True),
            _column("normalized_noi", "Normalized NOI", data_type="money"),
            _calculation(
                "going_in_cap_rate", "Going-in cap rate", data_type="percent",
                operation="cap_rate", dependencies=["normalized_noi", "purchase_price"],
            ),
            _column("occupancy", "Occupancy", data_type="percent"),
            _column("loan_amount", "Loan amount", data_type="money"),
            _calculation(
                "debt_yield", "Debt yield", data_type="percent",
                operation="debt_yield", dependencies=["normalized_noi", "loan_amount"],
            ),
            _column("base_case_irr", "Base-case IRR", data_type="percent", mode="analysis"),
            _column("material_matters", "Material matters", mode="analysis"),
        ],
    },
    "refinance": {
        "title": "Refinancing alternatives",
        "row_subject_type": "lender",
        "columns": [
            _column("lender", "Lender", required=True),
            _column("proceeds", "Proceeds", data_type="money", required=True),
            _column("interest_rate", "Interest rate", data_type="percent", required=True),
            _column("term_months", "Term", data_type="integer"),
            _column("amortization_months", "Amortization", data_type="integer"),
            _column("normalized_noi", "Normalized NOI", data_type="money"),
            _column("annual_debt_service", "Annual debt service", data_type="money"),
            _calculation(
                "dscr", "DSCR", operation="dscr",
                dependencies=["normalized_noi", "annual_debt_service"],
            ),
            _calculation(
                "debt_yield", "Debt yield", data_type="percent",
                operation="debt_yield", dependencies=["normalized_noi", "proceeds"],
            ),
            _column("fees", "Fees", data_type="money"),
            _column("covenants", "Covenants"),
        ],
    },
    "debt_placement": {
        "title": "Lender proposal comparison",
        "row_subject_type": "lender",
        "columns": [
            _column("lender", "Lender", required=True),
            _column("loan_amount", "Loan amount", data_type="money", required=True),
            _column("interest_rate", "Interest rate", data_type="percent", required=True),
            _column("term_months", "Term", data_type="integer"),
            _column("amortization_months", "Amortization", data_type="integer"),
            _column("all_in_cost", "All-in cost", data_type="percent", mode="analysis"),
            _column("recourse", "Recourse"),
            _column("covenants", "Covenants"),
            _column("conditions", "Conditions"),
        ],
    },
    "development": {
        "title": "Development cost and programme review",
        "row_subject_type": "financial_line",
        "columns": [
            _column("cost_code", "Cost code", required=True),
            _column("description", "Description", required=True),
            _column("original_budget", "Original budget", data_type="money"),
            _column("approved_changes", "Approved changes", data_type="money"),
            _column("revised_budget", "Revised budget", data_type="money", required=True),
            _column("spent_to_date", "Spent to date", data_type="money"),
            _column("committed_cost", "Committed cost", data_type="money"),
            _calculation(
                "cost_to_complete", "Cost to complete", data_type="money",
                operation="cost_to_complete", dependencies=["revised_budget", "spent_to_date"],
            ),
            _calculation(
                "variance", "Budget variance", data_type="money",
                operation="subtract", dependencies=["revised_budget", "original_budget"],
            ),
        ],
    },
    "lease_transaction": {
        "title": "Lease proposal comparison",
        "row_subject_type": "lease",
        "columns": [
            _column("premises", "Premises", required=True),
            _column("counterparty", "Counterparty", required=True),
            _column("area", "Area", data_type="number"),
            _column("term_months", "Term", data_type="integer"),
            _column("base_rent", "Base rent", data_type="money", required=True),
            _column("escalation", "Escalation", data_type="percent"),
            _column("concessions", "Concessions", data_type="money"),
            _column("tenant_improvements", "Tenant improvements", data_type="money"),
            _column("commissions", "Commissions", data_type="money"),
            _calculation(
                "net_effective_rent", "Net effective rent", data_type="money",
                operation="net_effective_rent",
                dependencies=[
                    "base_rent", "concessions", "tenant_improvements",
                    "commissions", "area", "term_months",
                ],
            ),
            _column("options_and_conditions", "Options and conditions"),
        ],
    },
    "disposition": {
        "title": "Disposition bid comparison",
        "row_subject_type": "bid",
        "columns": [
            _column("bidder", "Bidder", required=True),
            _column("gross_price", "Gross price", data_type="money", required=True),
            _column("transaction_costs", "Transaction costs", data_type="money"),
            _column("debt_payoff", "Debt payoff", data_type="money"),
            _calculation(
                "net_proceeds", "Net proceeds", data_type="money",
                operation="net_sale_proceeds",
                dependencies=["gross_price", "transaction_costs", "debt_payoff"],
            ),
            _column("deposit", "Deposit", data_type="money"),
            _column("due_diligence_days", "Due diligence", data_type="integer"),
            _column("financing_condition", "Financing condition"),
            _column("execution_matters", "Execution matters", mode="analysis"),
        ],
    },
    "workout": {
        "title": "Workout alternative comparison",
        "row_subject_type": "custom",
        "columns": [
            _column("alternative", "Alternative", required=True),
            _column("exposure", "Exposure", data_type="money", required=True),
            _column("estimated_recovery", "Estimated recovery", data_type="money"),
            _column("resolution_cost", "Resolution cost", data_type="money"),
            _column("time_to_resolution_months", "Time to resolution", data_type="integer"),
            _calculation(
                "estimated_loss", "Estimated loss", data_type="money",
                operation="subtract", dependencies=["exposure", "estimated_recovery"],
            ),
            _calculation(
                "loss_severity", "Loss severity", data_type="percent",
                operation="divide", dependencies=["estimated_loss", "exposure"],
            ),
            _column("required_consents", "Required consents"),
            _column("execution_risk", "Execution risk", mode="analysis"),
            _column("conditions", "Conditions"),
        ],
    },
    "asset_review": {
        "title": "Asset performance review",
        "row_subject_type": "period",
        "columns": [
            _column("period", "Period", required=True),
            _column("occupancy", "Occupancy", data_type="percent"),
            _column("revenue", "Revenue", data_type="money"),
            _column("operating_expenses", "Operating expenses", data_type="money"),
            _column("noi", "NOI", data_type="money", required=True),
            _column("budget_noi", "Budget NOI", data_type="money"),
            _calculation(
                "noi_variance", "NOI variance", data_type="money",
                operation="subtract", dependencies=["noi", "budget_noi"],
            ),
            _column("debt_compliance", "Debt compliance", mode="analysis"),
            _column("material_matters", "Material matters", mode="analysis"),
        ],
    },
}


# A Deal type is context, not the professional question.  An acquisition can
# require a rent-roll reconciliation, lease review, lender comparison, scenario
# table, or findings register.  These objective recipes therefore take
# precedence over the broad transaction recipe when the instruction is clear.
_OBJECTIVE_RECIPES: dict[str, dict[str, Any]] = {
    "lease_rent_roll_reconciliation": {
        "title": "Lease and rent-roll reconciliation",
        "row_subject_type": "tenant",
        "columns": [
            _column("tenant", "Tenant", required=True),
            _column("premises", "Premises", required=True),
            _column("area", "Area", data_type="area"),
            _column(
                "rent_roll_rent",
                "Rent-roll rent",
                data_type="money",
                instruction="Establish the current rent stated in the rent roll for this tenancy.",
                required=True,
            ),
            _column(
                "current_effective_lease_rent",
                "Current-effective lease rent",
                data_type="money",
                instruction=(
                    "Establish the contractual rent in force at the review date from the controlling "
                    "lease and confirmed amendment chain."
                ),
                required=True,
            ),
            _calculation(
                "rent_variance",
                "Rent variance",
                data_type="money",
                operation="subtract",
                dependencies=["rent_roll_rent", "current_effective_lease_rent"],
                instruction="Calculate rent-roll rent less current-effective contractual rent.",
            ),
            _column(
                "rent_roll_expiry",
                "Rent-roll expiry",
                data_type="date",
                instruction="Establish the lease expiry stated in the rent roll for this tenancy.",
            ),
            _column(
                "current_effective_lease_expiry",
                "Current-effective lease expiry",
                data_type="date",
                instruction=(
                    "Establish the contractual expiry in force at the review date from the controlling "
                    "lease and confirmed amendment chain."
                ),
            ),
            _calculation(
                "expiry_variance_months",
                "Expiry variance",
                data_type="duration",
                operation="date_diff_months",
                dependencies=["rent_roll_expiry", "current_effective_lease_expiry"],
                instruction="Calculate the month difference between the rent-roll and contractual expiries.",
            ),
            _column(
                "controlling_document",
                "Controlling document",
                instruction="Identify the document chain controlling the current contractual terms.",
            ),
            _column(
                "material_exception",
                "Material exception",
                data_type="finding",
                mode="analysis",
                instruction=(
                    "State only unresolved identity, completeness, authority or material term conflicts; "
                    "otherwise return no exception."
                ),
            ),
        ],
    },
    "rent_roll": {
        "title": "Rent roll review",
        "row_subject_type": "tenant",
        "columns": [
            _column("tenant", "Tenant", required=True),
            _column("unit", "Unit or premises"),
            _column("area", "Area", data_type="area"),
            _column("lease_start", "Lease start", data_type="date"),
            _column("lease_expiry", "Lease expiry", data_type="date"),
            _column("current_rent", "Current rent", data_type="money", required=True),
            _column("rent_per_area", "Rent per area", data_type="rent_per_area"),
            _column("escalation", "Escalation", data_type="percent"),
            _column("recoveries", "Recoveries", data_type="money"),
            _column("options", "Options and break rights"),
            _column("source_conflict", "Source conflict", mode="analysis"),
        ],
    },
    "operating_statement": {
        "title": "Operating statement review",
        "row_subject_type": "financial_line",
        "columns": [
            _column("account", "Account", required=True),
            _column("period", "Period"),
            _column("reported_amount", "Reported amount", data_type="money", required=True),
            _column("budget_amount", "Budget amount", data_type="money"),
            _column("normalization", "Normalization", data_type="money", mode="analysis"),
            _calculation(
                "normalized_amount", "Normalized amount", data_type="money",
                operation="add", dependencies=["reported_amount", "normalization"],
            ),
            _calculation(
                "budget_variance", "Budget variance", data_type="money",
                operation="subtract", dependencies=["reported_amount", "budget_amount"],
            ),
            _column("basis", "Basis and source"),
        ],
    },
    "lease_review": {
        "title": "Lease and amendment review",
        "row_subject_type": "lease",
        "columns": [
            _column("lease", "Lease or premises", required=True),
            _column("tenant", "Tenant", required=True),
            _column("controlling_document", "Controlling document"),
            _column("current_term", "Current term"),
            _column("current_rent", "Current rent", data_type="money"),
            _column("escalation", "Escalation", data_type="percent"),
            _column("expiry", "Expiry", data_type="date"),
            _column("options", "Options and rights"),
            _column("obligations", "Material obligations", mode="analysis"),
            _column("conflicts", "Conflicts and unresolved terms", mode="analysis"),
        ],
    },
    "loan_proposal": {
        "title": "Loan proposal comparison",
        "row_subject_type": "loan_proposal",
        "columns": [
            _column("lender", "Lender", required=True),
            _column("proceeds", "Proceeds", data_type="money", required=True),
            _column("rate", "Rate", data_type="percent", required=True),
            _column("term_months", "Term", data_type="integer"),
            _column("amortization_months", "Amortization", data_type="integer"),
            _column("fees", "Fees", data_type="money"),
            _column("recourse", "Recourse"),
            _column("covenants", "Covenants"),
            _column("conditions", "Conditions"),
            _column("material_matters", "Material matters", mode="analysis"),
        ],
    },
    "development_draw": {
        "title": "Development draw review",
        "row_subject_type": "draw",
        "columns": [
            _column("draw", "Draw", required=True),
            _column("period", "Period"),
            _column("requested", "Requested", data_type="money", required=True),
            _column("eligible", "Eligible", data_type="money"),
            _column("funded", "Funded", data_type="money"),
            _column("budget", "Budget", data_type="money"),
            _column("spent_to_date", "Spent to date", data_type="money"),
            _calculation(
                "cost_to_complete", "Cost to complete", data_type="money",
                operation="cost_to_complete", dependencies=["budget", "spent_to_date"],
            ),
            _column("exceptions", "Exceptions", mode="analysis"),
        ],
    },
    "scenario_comparison": {
        "title": "Scenario comparison",
        "row_subject_type": "scenario",
        "columns": [
            _column("scenario", "Scenario", mode="manual", required=True),
            _column("assumptions", "Assumptions", mode="manual"),
            _column("noi", "NOI", data_type="money", mode="analysis"),
            _column("value", "Value", data_type="money", mode="analysis"),
            _column("debt_yield", "Debt yield", data_type="percent", mode="analysis"),
            _column("dscr", "DSCR", data_type="dscr", mode="analysis"),
            _column("irr", "IRR", data_type="percent", mode="analysis"),
            _column("material_matters", "Material matters", mode="analysis"),
        ],
    },
    "comparable_transactions": {
        "title": "Comparable transaction review",
        "row_subject_type": "comparable_transaction",
        "columns": [
            _column("comparable", "Comparable", required=True),
            _column("property", "Property"),
            _column("location", "Location"),
            _column("transaction_date", "Transaction date", data_type="date"),
            _column("price", "Price", data_type="money"),
            _column("price_per_area", "Price per area", data_type="money"),
            _column("cap_rate", "Cap rate", data_type="percent"),
            _column("relevance", "Relevance and adjustments", mode="analysis"),
            _column("source", "Source"),
        ],
    },
    "findings_register": {
        "title": "Material findings register",
        "row_subject_type": "finding",
        "columns": [
            _column("finding", "Finding", required=True),
            _column("subject", "Subject"),
            _column("source", "Source"),
            _column("materiality", "Materiality", data_type="enum", mode="classification"),
            _column("economic_effect", "Economic effect", data_type="money", mode="analysis"),
            _column("required_resolution", "Required resolution", mode="analysis"),
            _column("status", "Status", data_type="enum", mode="classification"),
        ],
    },
    "property_comparison": {
        "title": "Property comparison",
        "row_subject_type": "property",
        "columns": [
            _column("property", "Property", required=True),
            _column("location", "Location"),
            _column("asset_class", "Asset class", data_type="enum"),
            _column("area", "Area", data_type="area"),
            _column("occupancy", "Occupancy", data_type="percent"),
            _column("noi", "NOI", data_type="money"),
            _column("value", "Value", data_type="money"),
            _column("material_matters", "Material matters", mode="analysis"),
        ],
    },
    "deal_comparison": {
        "title": "Deal comparison",
        "row_subject_type": "deal",
        "columns": [
            _column("deal", "Deal", required=True),
            _column("deal_type", "Deal type", data_type="enum"),
            _column("property_or_subject", "Property or subject"),
            _column("commercial_position", "Commercial position"),
            _column("headline_economics", "Headline economics", mode="analysis"),
            _column("critical_date", "Critical date", data_type="date"),
            _column("material_attention", "Material attention", mode="analysis"),
        ],
    },
    "document_review": {
        "title": "Document review",
        "row_subject_type": "document",
        "columns": [
            _column("document", "Document", required=True),
            _column("document_type", "Document type", data_type="enum", mode="classification"),
            _column("parties", "Parties"),
            _column("effective_date", "Effective date", data_type="date"),
            _column("material_terms", "Material terms", mode="analysis"),
            _column("material_matters", "Material matters", mode="analysis"),
        ],
    },
}


_OBJECTIVE_SIGNALS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "lease_rent_roll_reconciliation",
        (
            "reconcile this rent roll",
            "reconcile the rent roll",
            "rent roll reconciliation",
            "rent-roll reconciliation",
            "rent roll against",
            "rent-roll against",
            "lease schedule against the rent roll",
        ),
    ),
    ("rent_roll", ("rent roll", "rent-roll")),
    ("operating_statement", ("operating statement", "income statement", "t12", "t-12")),
    ("lease_review", ("lease amendment", "lease abstract", "lease review", "lease terms")),
    ("loan_proposal", ("loan proposal", "lender proposal", "term sheet", "financing proposal")),
    ("development_draw", ("development draw", "draw request", "draw schedule")),
    ("scenario_comparison", ("scenario", "sensitivity", "downside case", "upside case")),
    ("comparable_transactions", ("comparable transaction", "transaction comparable", "sales comparable", "sale comparable")),
    ("findings_register", ("finding register", "findings register", "issue register", "material findings")),
    ("property_comparison", ("compare properties", "property comparison", "properties against")),
    ("deal_comparison", ("compare deals", "deal comparison", "across our deals")),
    ("document_review", ("compare documents", "document review", "review these documents")),
)


def _objective_recipe(objective: str) -> tuple[str | None, dict[str, Any] | None]:
    normalized = re.sub(r"\s+", " ", objective.casefold()).strip()
    for kind, signals in _OBJECTIVE_SIGNALS:
        if any(signal in normalized for signal in signals):
            return kind, _OBJECTIVE_RECIPES[kind]
    return None, None


@dataclass(frozen=True)
class TabularPlan:
    objective: str
    deal_type: str | None
    asset_class: str | None
    title: str
    plan_kind: str
    row_subject_type: str
    columns: list[dict[str, Any]]
    rationale: str


def plan_tabular(
    *,
    objective: str,
    deal_type: str | None = None,
    asset_class: str | None = None,
    requested_columns: list[dict[str, Any]] | None = None,
    row_subject_type: str | None = None,
    assignment_type: str | None = None,
) -> TabularPlan:
    """Return a validated initial plan; user instructions always remain editable."""
    from cyrenza.cre.tabular import referenced_columns, validate_column_definition

    objective = objective.strip()
    if not objective:
        raise ValueError("A professional objective is required to plan Tabular work")
    if deal_type is not None and deal_type not in DEAL_TYPES:
        raise ValueError("Unsupported CRE Deal type")
    if asset_class is not None and asset_class not in ASSET_CLASSES:
        raise ValueError("Unsupported CRE asset class")
    # Assignment type and Deal type are separate CRE axes. An independent
    # instruction may select a professional table recipe, but it must never
    # manufacture a transaction context.
    effective_deal_type = deal_type
    objective_kind, objective_recipe = _objective_recipe(objective)
    assignment_kind = _ASSIGNMENT_OBJECTIVE_KINDS.get(assignment_type or "")
    assignment_recipe = _OBJECTIVE_RECIPES.get(assignment_kind or "")
    selected_kind = objective_kind or assignment_kind
    recipe = objective_recipe or assignment_recipe or _RECIPES.get(effective_deal_type or "", {
        "title": "Professional comparison",
        "row_subject_type": "document",
        "columns": [
            _column("subject", "Subject", required=True),
            _column("source", "Source"),
            _column("position", "Position"),
            _column("material_terms", "Material terms", mode="analysis"),
            _column("material_matters", "Material matters", mode="analysis"),
        ],
    })
    plan_kind = selected_kind or effective_deal_type or "professional_comparison"
    columns = [dict(column) for column in (requested_columns or recipe["columns"])]
    from cyrenza.cre.tabular import TABULAR_ROW_SUBJECT_TYPES

    planned_row_subject_type = row_subject_type or str(recipe["row_subject_type"])
    if planned_row_subject_type not in TABULAR_ROW_SUBJECT_TYPES:
        raise ValueError("Unsupported Tabular row subject type")
    keys = [str(column.get("key") or "") for column in columns]
    if not keys or not all(keys) or len(keys) != len(set(keys)):
        raise ValueError("A Tabular plan requires unique non-empty column keys")
    known_keys = set(keys)
    for column in columns:
        dependency_keys = list(column.get("dependency_column_keys") or [])
        if not set(dependency_keys).issubset(known_keys):
            raise ValueError("Every planned dependency must refer to another planned column")
        references = referenced_columns(
            dict(column.get("calculation") or {}),
            list(column.get("conditions") or []),
            key_name="column_key",
        )
        if not references.issubset(set(dependency_keys)):
            raise ValueError("Every planned calculation reference must be a declared dependency")
        validate_column_definition(
            mode=str(column.get("mode") or ""),
            data_type=str(column.get("data_type") or "text"),
            instruction=column.get("instruction"),
            dependencies=dependency_keys,
            calculation=dict(column.get("calculation") or {}),
            conditions=list(column.get("conditions") or []),
        )
    return TabularPlan(
        objective=objective,
        deal_type=effective_deal_type,
        asset_class=asset_class,
        title=str(recipe["title"]),
        plan_kind=plan_kind,
        row_subject_type=planned_row_subject_type,
        columns=columns,
        rationale=(
            "This is a governed CRE starting structure derived from the professional objective"
            + (
                f" and the {selected_kind.replace('_', ' ')} objective"
                if selected_kind
                else ""
            )
            + (
                f" and {effective_deal_type.replace('_', ' ')} context"
                if effective_deal_type
                else ""
            )
            + "; the Assistant may revise its subjects and questions without changing authority."
        ),
    )


__all__ = ["TabularPlan", "plan_tabular"]
