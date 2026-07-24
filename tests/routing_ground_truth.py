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
        "Underwrite this office acquisition from the rent roll, T12, debt quote, and exit cap assumptions.",
        "cre-underwriting",
        "underwriting-office-acquisition",
    ),
    _gt(
        "Build an investment committee memo for a multifamily acquisition with risks, returns, and recommendation.",
        "cre-investment-memo",
        "ic-memo-multifamily",
    ),
    _gt(
        "Draft a lender-facing credit memo for a construction loan with LTC, DSCR, guarantees, and exit takeout.",
        "cre-credit-memo",
        "lender-credit-memo",
    ),
    _gt(
        "Compare the latest rent roll against the prior roll and flag expirations, vacancies, and rent steps.",
        "cre-rent-roll",
        "rent-roll-variance",
    ),
    _gt(
        "Value this stabilized industrial asset using cap-rate comps and a DCF bridge.",
        "cre-valuation",
        "industrial-valuation",
    ),
    _gt(
        "Assess debt placement options for a refinance: bank, life company, CMBS, agency, and bridge.",
        ["cre-debt-placement", "cre-capital-markets"],
        "refinance-debt-placement",
    ),
    _gt(
        "Analyze capital markets conditions for a bridge-to-perm financing strategy and lender list.",
        "cre-capital-markets",
        "capital-markets-lender-list",
    ),
    _gt(
        "Summarize tenant credit, renewal probability, lease exposure, and concentration risk.",
        "cre-tenant-research",
        "tenant-credit-research",
    ),
    _gt(
        "Review the lease for assignment, renewal, CAM, co-tenancy, SNDA, and estoppel issues.",
        "lease-review",
        "lease-review-clauses",
    ),
    _gt(
        "Evaluate zoning entitlement risk, use permissions, FAR limits, parking, and variance path.",
        "cre-zoning-compliance",
        "zoning-entitlement",
    ),
    _gt(
        "Prepare a development feasibility memo with land basis, hard costs, soft costs, rents, and yield-on-cost.",
        "cre-development-feasibility",
        "development-feasibility",
    ),
    _gt(
        "Analyze monthly construction draw package against budget, lien waivers, contingency, and completion risk.",
        "cre-construction-draw-analysis",
        "construction-draw",
    ),
    _gt(
        "Model promote waterfall distributions under an 8 pref, catch-up, and tiered sponsor promote.",
        "cre-waterfall-promote",
        "waterfall-promote",
    ),
    _gt(
        "Assess tax abatement eligibility, savings schedule, compliance covenants, and clawback risk.",
        "cre-tax-abatement",
        "tax-abatement",
    ),
    _gt(
        "Analyze a triple-net lease acquisition with tenant credit, remaining term, rent bumps, and residual risk.",
        "cre-net-lease",
        "net-lease-acquisition",
    ),
    _gt(
        "Create an asset management plan covering leasing, capex, budget variance, and hold/sell recommendation.",
        "cre-asset-intelligence",
        "asset-management-plan",
    ),
    _gt(
        "Summarize portfolio-level NOI, occupancy, lease rollover, debt maturities, and concentration exposure.",
        "cre-portfolio-management",
        "portfolio-review",
    ),
    _gt(
        "Advise on receivership strategy for a distressed retail center with operating control and sale path.",
        "cre-receivership",
        "receivership-strategy",
    ),
    _gt(
        "Screen acquisition pipeline opportunities and rank assets by basis, yield, lease-up, and conviction.",
        "cre-acquisition-pipeline",
        "pipeline-ranking",
    ),
    _gt(
        "Build a source-and-use bridge for a value-add acquisition and explain the equity check.",
        "cre-underwriting",
        "sources-uses-underwriting",
    ),
    _gt(
        "Draft a refinance memo for an industrial portfolio with DSCR, debt yield, capex reserves, and maturity wall.",
        ["cre-debt-placement", "cre-credit-memo"],
        "industrial-refi-memo",
    ),
    _gt(
        "Review ground lease economics, reversion risk, rent resets, lender protections, and assignment rights.",
        ["lease-review", "cre-net-lease"],
        "ground-lease-review",
    ),
    _gt(
        "Determine whether a proposed self-storage development clears zoning and entitlement constraints.",
        ["cre-zoning-compliance", "cre-development-feasibility"],
        "self-storage-entitlement",
    ),
    _gt(
        "Compare CoStar market rents with in-place rents and flag mark-to-market upside by suite.",
        ["cre-rent-roll", "cre-asset-intelligence"],
        "rent-mark-to-market",
    ),
    _gt(
        "Prepare a disposition memo with broker process, buyer universe, pricing guidance, and execution risks.",
        ["cre-investment-memo", "cre-capital-markets"],
        "disposition-memo",
    ),
    _gt(
        "Assess sponsor guaranty strength, completion risk, repayment sources, and construction loan covenants.",
        ["cre-credit-memo", "cre-construction-draw-analysis"],
        "construction-credit-risk",
    ),
    _gt(
        "Analyze hotel acquisition risk using ADR, RevPAR, occupancy trends, capex, and seasonality.",
        ["cre-underwriting", "cre-valuation"],
        "hotel-acquisition",
    ),
    _gt(
        "Explain whether the office asset should be held, sold, refinanced, or recapitalized this quarter.",
        ["cre-asset-intelligence", "cre-portfolio-management"],
        "hold-sell-refi",
    ),
    _gt(
        "Summarize data-room gaps for a CRE acquisition before IC: missing leases, estoppels, surveys, and debt quotes.",
        ["cre-acquisition-pipeline", "cre-investment-memo"],
        "data-room-gap-list",
    ),
    _gt(
        "Underwrite an affordable housing tax abatement scenario with rent restrictions and compliance risk.",
        ["cre-tax-abatement", "cre-underwriting"],
        "affordable-abatement-underwriting",
    ),
]
