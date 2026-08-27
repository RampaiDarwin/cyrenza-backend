"""CRE-only ground-truth query -> agent pairs for routing quality tests."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GroundTruthPair:
    query: str
    acceptable_agents: frozenset[str]
    expected_industry: str
    label: str


def _gt(
    query: str,
    acceptable: list[str] | str,
    label: str,
) -> GroundTruthPair:
    if isinstance(acceptable, str):
        acceptable = [acceptable]
    return GroundTruthPair(
        query=query,
        acceptable_agents=frozenset(acceptable),
        expected_industry="commercial_real_estate",
        label=label,
    )


ALL_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        "Create an acquisition Deal from the uploaded offering memorandum and identify the Property and transaction parties.",
        "cre-deal-intake-lifecycle",
        "acquisition-intake",
    ),
    _gt(
        "Open a refinance intake from the connected Drive folder, but leave the proposed Deal for my confirmation.",
        "cre-deal-intake-lifecycle",
        "connected-refinance-intake",
    ),
    _gt(
        "Show me what is still missing before this development intake can become a Deal.",
        "cre-deal-intake-lifecycle",
        "development-intake-readiness",
    ),
    _gt(
        "Attach these lender term sheets to the debt-placement intake and prepare the proposed Deal scope.",
        "cre-deal-intake-lifecycle",
        "debt-placement-intake",
    ),
    _gt(
        "Interpret the current rent roll, preserve every cell source, and tell me which rows could not be admitted.",
        "cre-evidence-review",
        "rent-roll-admission",
    ),
    _gt(
        "Resolve the controlling terms across the base lease and three amendments, including options and notice dates.",
        "cre-evidence-review",
        "lease-amendment-precedence",
    ),
    _gt(
        "Reconcile the T12 to the rent roll and create explicit variances for every definition or period mismatch.",
        "cre-evidence-review",
        "t12-rent-roll-reconciliation",
    ),
    _gt(
        "Review the title, survey, zoning and environmental reports and add material findings to the diligence register.",
        "cre-evidence-review",
        "technical-diligence-review",
    ),
    _gt(
        "Compare the lender term sheets in a saved review with source-linked fees, covenants and sizing constraints.",
        "cre-evidence-review",
        "term-sheet-review",
    ),
    _gt(
        "Show the unresolved extraction exceptions and document relationships for this Deal package.",
        "cre-evidence-review",
        "document-exceptions",
    ),
    _gt(
        "Underwrite this acquisition from the reviewed rent roll and operating statement with base, downside and upside cases.",
        "cre-analysis-capital",
        "acquisition-analysis",
    ),
    _gt(
        "Size the refinance against DSCR, debt yield and LTV and quantify the maturity shortfall.",
        "cre-analysis-capital",
        "refinance-analysis",
    ),
    _gt(
        "Run the development feasibility case with sources and uses, draw timing, interest carry, lease-up and yield on cost.",
        "cre-analysis-capital",
        "development-analysis",
    ),
    _gt(
        "Calculate landlord NER and NPV for the two lease proposals using the reviewed commercial terms.",
        "cre-analysis-capital",
        "lease-economics",
    ),
    _gt(
        "Compare the disposition bids after transaction costs, debt payoff and execution adjustments.",
        "cre-analysis-capital",
        "disposition-analysis",
    ),
    _gt(
        "Model recovery, time to resolution and loss severity for the modification, foreclosure and sale alternatives.",
        "cre-analysis-capital",
        "workout-analysis",
    ),
    _gt(
        "Retrieve current industrial sale comparables for this market and preserve the CoStar evidence markers.",
        "cre-market-valuation",
        "sale-comparable-evidence",
    ),
    _gt(
        "Research asking and achieved office rents, vacancy and absorption using current cited sources.",
        "cre-market-valuation",
        "leasing-market-evidence",
    ),
    _gt(
        "Value the admitted stabilized NOI by direct capitalization and keep the cap rate as an explicit market assumption.",
        "cre-market-valuation",
        "direct-cap-valuation",
    ),
    _gt(
        "Run a governed DCF and comparable reconciliation from admitted cash flows and market evidence retrieved now.",
        "cre-market-valuation",
        "dcf-comparable-valuation",
    ),
    _gt(
        "Produce the acquisition underwriting memo from the completed analysis and its exact source snapshot.",
        "cre-professional-production",
        "underwriting-memo-production",
    ),
    _gt(
        "Create the lender-facing credit memo as a governed version with acceptance requirements and exclusions.",
        "cre-professional-production",
        "credit-memo-production",
    ),
    _gt(
        "Prepare the investment committee materials, but do not record or imply the committee's decision.",
        "cre-professional-production",
        "decision-materials-production",
    ),
    _gt(
        "Prepare the final investment decision gate with assigned approvers and all material diligence conditions.",
        "cre-decision-governance",
        "decision-gate-preparation",
    ),
    _gt(
        "Show the pending checkpoints and route the final approval to the authorized user; Cyrenza must not decide it.",
        "cre-decision-governance",
        "reserved-decision-authority",
    ),
    _gt(
        "Record this quarter's Property actuals from admitted evidence and test the active DSCR covenant.",
        "cre-property-surveillance",
        "evidence-bound-actuals",
    ),
    _gt(
        "Compare the approved Property period with original underwriting, budget and business plan and surface exceptions.",
        "cre-property-surveillance",
        "actual-versus-plan",
    ),
    _gt(
        "Prepare the surveillance work showing whether a linked asset-review or refinance Deal now requires user action.",
        "cre-property-surveillance",
        "surveillance-lifecycle-trigger",
    ),
    _gt(
        "Find comparable prior acquisition decisions and explain why each precedent is or is not relevant here.",
        "cre-firm-intelligence",
        "decision-precedents",
    ),
    _gt(
        "Apply the active Firm Policy to this analysis and request—not approve—an exception for the failed rule.",
        "cre-firm-intelligence",
        "firm-policy-exception-request",
    ),
]
