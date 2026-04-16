"""
Ground-truth query → agent pairs for the routing quality regression suite.

This file is the ACCURACY SAFETY NET for agent routing. When an agent
YAML gets edited — routing_profile tweaked, tags changed, description
rewritten — this file catches the resulting routing drift before it
ships to users.

=============================================================================
How to use
=============================================================================

Run against the real 80-agent registry with embeddings enabled:

    .venv/bin/pytest tests/test_routing_quality.py -v

The test suite asserts every query in GROUND_TRUTH routes to one of its
acceptable agent IDs. If you add a new agent or rename an existing one,
update this file first, then verify the new pairs pass locally.

=============================================================================
Naming convention for acceptable agents
=============================================================================

Each entry is `(query, acceptable_agents, expected_industry, label)`:

  - `query`: the user message to route
  - `acceptable_agents`: a SET of agent_ids that would be a "correct"
    answer. In many cases there's a single clear winner; in others,
    two or three different agents are all defensibly right.
  - `expected_industry`: the industry the selected agent MUST belong to
    (stricter than acceptable_agents — even if the test allows multiple
    agents, they must all be in the same industry)
  - `label`: short human-readable tag for test output

Acceptable agent IDs are drawn from the real 80-agent catalog. A subset
of well-known IDs from the audit benchmark:

  Finance:
    valuation-analysis, credit-risk, deal-diligence, audit-support,
    cost-analysis, financial-reporting, forecast-modeling, fpa-research,
    portfolio-intelligence, treasury-research

  Legal:
    contract-review, case-law-research, compliance-advisory,
    contract-tracking, discovery-research, governance-risk,
    legal-document, legal-knowledge, litigation-support,
    regulatory-research

  Insurance:
    actuarial-modeling, claims-analytics, claims-review,
    coverage-advisory, fraud-insights, insurance-risk,
    policy-renewal, policy-review, reinsurance-research,
    underwriting-research

  CRE:
    cre-acquisition-pipeline, cre-asset-intelligence, cre-capital-markets,
    cre-investment-memo, cre-portfolio-management, cre-tenant-research,
    cre-underwriting, cre-valuation, cre-zoning-compliance, lease-review

  Residential RE:
    buyer-intelligence, client-advisory, deal-evaluation,
    housing-market, listing-optimization, mortgage-research,
    property-research, property-valuation, rental-yield,
    transaction-research

  Marketing:
    brand-strategy, campaign-planning, content-analysis,
    customer-journey, growth-intelligence, media-spend,
    performance-insights, positioning-analysis,
    segmentation-research, trend-intelligence

  Consulting:
    advisory-research, benchmark-analysis,
    client-proposal, competitor-intelligence,
    industry-intelligence, market-research-ops,
    organizational-planning, stakeholder-research,
    strategy-development, transformation-research

  Business:
    business-intelligence, business-research,
    change-planning, client-support,
    compliance-intelligence, hr-talent-management,
    operations-analysis, process-improvement,
    procurement-research, vendor-risk

=============================================================================
Evolution policy
=============================================================================

New entries can be added freely. REMOVING entries or making them more
permissive requires explicit sign-off — each entry represents a concrete
user story, and weakening it weakens the regression suite.

If a ground-truth pair STARTS failing after a legitimate agent YAML
rewrite, update `acceptable_agents` to match the new intended routing.
If a pair fails because routing regressed, fix routing — not the test.
"""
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
    industry: str,
    label: str = "",
) -> GroundTruthPair:
    """Convenience constructor."""
    if isinstance(acceptable, str):
        acceptable = [acceptable]
    return GroundTruthPair(
        query=query,
        acceptable_agents=frozenset(acceptable),
        expected_industry=industry,
        label=label or query[:40],
    )


# =============================================================================
# FINANCE — 15 pairs
# =============================================================================

FINANCE_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        "Build a DCF model for a SaaS company with $10M ARR and 40% growth",
        ["valuation-analysis", "forecast-modeling"],
        "finance",
        "DCF SaaS",
    ),
    _gt(
        "Value this target using comparable company analysis",
        "valuation-analysis",
        "finance",
        "comps valuation",
    ),
    _gt(
        "Calculate WACC for a mid-cap industrial with D/E of 0.6",
        ["valuation-analysis", "forecast-modeling"],
        "finance",
        "WACC calc",
    ),
    _gt(
        "Assess credit risk for this corporate borrower with $50M revenue",
        "credit-risk",
        "finance",
        "credit risk assessment",
    ),
    _gt(
        "Review this company's probability of default given its cash flow profile",
        ["credit-risk", "audit-support"],
        "finance",
        "PD analysis",
    ),
    _gt(
        "Structure an LBO for a $500M target with 6x EBITDA multiple",
        ["valuation-analysis", "deal-diligence"],
        "finance",
        "LBO structuring",
    ),
    _gt(
        "Perform financial due diligence on an acquisition target",
        ["deal-diligence", "audit-support"],
        "finance",
        "M&A diligence",
    ),
    _gt(
        "Analyze the 10-K filing and flag accounting concerns",
        ["audit-support", "financial-reporting", "fpa-research"],
        "finance",
        "10-K analysis",
    ),
    _gt(
        "Forecast next quarter revenue given last 8 quarters of trend data",
        "forecast-modeling",
        "finance",
        "revenue forecast",
    ),
    _gt(
        "Analyze cost drivers and identify margin improvement opportunities",
        ["cost-analysis", "fpa-research"],
        "finance",
        "cost analysis",
    ),
    _gt(
        "Prepare a quarterly financial reporting package with variance analysis",
        ["financial-reporting", "fpa-research"],
        "finance",
        "financial reporting",
    ),
    _gt(
        "Optimize treasury cash management across multiple bank accounts",
        "treasury-research",
        "finance",
        "treasury optimization",
    ),
    _gt(
        "Analyze this investment portfolio's Sharpe ratio and risk-adjusted returns",
        ["portfolio-intelligence", "valuation-analysis"],
        "finance",
        "portfolio analytics",
    ),
    _gt(
        "Build a three-statement financial model for a Series B startup",
        ["forecast-modeling", "valuation-analysis"],
        "finance",
        "3-statement model",
    ),
    _gt(
        "What EV/EBITDA multiple should I use for a mid-market healthcare deal",
        ["valuation-analysis", "deal-diligence"],
        "finance",
        "EV/EBITDA multiples",
    ),
]

# =============================================================================
# LEGAL — 15 pairs
# =============================================================================

LEGAL_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        "Review this NDA and flag unusual termination or indemnification clauses",
        "contract-review",
        "legal",
        "NDA review",
    ),
    _gt(
        "Redline the MSA for one-sided limitation of liability provisions",
        "contract-review",
        "legal",
        "MSA redline",
    ),
    _gt(
        "Compare this SaaS agreement against our standard template",
        ["contract-review", "contract-tracking"],
        "legal",
        "contract compare",
    ),
    _gt(
        "Research recent case law on trade secret misappropriation in Delaware",
        "case-law-research",
        "legal",
        "case law research",
    ),
    _gt(
        "Find precedents for piercing the corporate veil in Texas",
        "case-law-research",
        "legal",
        "Texas case law",
    ),
    _gt(
        "Assess compliance with the new SEC climate disclosure rules",
        ["compliance-advisory", "regulatory-research"],
        "legal",
        "SEC climate",
    ),
    _gt(
        "Build a GDPR compliance checklist for a B2B SaaS operating in the EU",
        ["compliance-advisory", "regulatory-research"],
        "legal",
        "GDPR compliance",
    ),
    _gt(
        "Track all contract renewals expiring in the next 90 days",
        "contract-tracking",
        "legal",
        "renewal tracking",
    ),
    _gt(
        "Review these discovery documents for responsive materials",
        ["discovery-research", "litigation-support"],
        "legal",
        "discovery review",
    ),
    _gt(
        "Map governance risk across this company's subsidiary structure",
        "governance-risk",
        "legal",
        "governance risk map",
    ),
    _gt(
        "Draft a shareholder meeting minutes template with resolution blocks",
        "legal-document",
        "legal",
        "minutes template",
    ),
    _gt(
        "Summarize this Supreme Court opinion and its implications",
        ["legal-knowledge", "case-law-research"],
        "legal",
        "SCOTUS summary",
    ),
    _gt(
        "Prepare a deposition outline for the defendant CTO in a patent case",
        "litigation-support",
        "legal",
        "deposition prep",
    ),
    _gt(
        "Research regulatory requirements for opening a crypto exchange in Singapore",
        "regulatory-research",
        "legal",
        "crypto reg Singapore",
    ),
    _gt(
        "Draft an employment agreement with non-compete and IP assignment clauses",
        ["legal-document", "contract-review"],
        "legal",
        "employment contract",
    ),
]

# =============================================================================
# INSURANCE — 15 pairs
# =============================================================================

INSURANCE_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        "Build a stochastic loss reserve model for commercial auto",
        "actuarial-modeling",
        "insurance",
        "loss reserve model",
    ),
    _gt(
        "Calculate actuarial IBNR for a workers compensation line",
        "actuarial-modeling",
        "insurance",
        "IBNR calc",
    ),
    _gt(
        "Analyze claims frequency and severity trends for the past 5 years",
        ["claims-analytics", "actuarial-modeling"],
        "insurance",
        "claims trends",
    ),
    _gt(
        "Review this homeowner insurance claim for coverage disputes",
        ["claims-review", "claims-analytics"],
        "insurance",
        "claim review",
    ),
    _gt(
        "Advise on coverage adequacy for a cyber liability policy",
        ["coverage-advisory", "policy-review"],
        "insurance",
        "cyber coverage",
    ),
    _gt(
        "Flag fraud signals in this commercial property claim",
        "fraud-insights",
        "insurance",
        "fraud detection",
    ),
    _gt(
        "Detect claims fraud patterns across a batch of submitted claims",
        "fraud-insights",
        "insurance",
        "batch fraud",
    ),
    _gt(
        "Assess enterprise insurance risk for a Fortune 500 manufacturer",
        "insurance-risk",
        "insurance",
        "enterprise risk",
    ),
    _gt(
        "Prepare a policy renewal package with loss runs and exposures",
        ["policy-renewal", "policy-review"],
        "insurance",
        "renewal package",
    ),
    _gt(
        "Review this policy wording for ambiguous exclusions",
        "policy-review",
        "insurance",
        "policy wording",
    ),
    _gt(
        "Research reinsurance treaty pricing for catastrophe XoL",
        "reinsurance-research",
        "insurance",
        "reinsurance pricing",
    ),
    _gt(
        "Underwrite a commercial auto fleet of 50 trucks",
        "underwriting-research",
        "insurance",
        "fleet UW",
    ),
    _gt(
        "Price a general liability policy for a construction contractor",
        ["underwriting-research", "actuarial-modeling"],
        "insurance",
        "GL pricing",
    ),
    _gt(
        "Analyze subrogation potential for this auto claim",
        ["claims-review", "fraud-insights"],
        "insurance",
        "subrogation review",
    ),
    _gt(
        "Evaluate coverage triggers for a pollution exclusion dispute",
        ["coverage-advisory", "policy-review"],
        "insurance",
        "pollution exclusion",
    ),
]

# =============================================================================
# COMMERCIAL REAL ESTATE — 15 pairs
# =============================================================================

CRE_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        "Evaluate this downtown office building at a 4.5% cap rate",
        ["cre-valuation", "cre-investment-memo", "cre-underwriting"],
        "commercial_real_estate",
        "office cap rate",
    ),
    _gt(
        "Calculate NOI and cap rate for a multi-tenant strip mall",
        "cre-valuation",
        "commercial_real_estate",
        "strip mall NOI",
    ),
    _gt(
        "Build a CRE acquisition pipeline with target returns by submarket",
        "cre-acquisition-pipeline",
        "commercial_real_estate",
        "acquisition pipeline",
    ),
    _gt(
        "Analyze the asset performance of this industrial property portfolio",
        ["cre-asset-intelligence", "cre-portfolio-management"],
        "commercial_real_estate",
        "industrial asset analysis",
    ),
    _gt(
        "Source CMBS debt for a $100M mixed-use refinance",
        "cre-capital-markets",
        "commercial_real_estate",
        "CMBS refi",
    ),
    _gt(
        "Structure the capital stack for a $50M ground-up development deal",
        "cre-capital-markets",
        "commercial_real_estate",
        "capital stack",
    ),
    _gt(
        "Draft an investment memo for a 200k sqft office acquisition",
        "cre-investment-memo",
        "commercial_real_estate",
        "office IM",
    ),
    _gt(
        "Analyze portfolio-level risk for a 15-asset multifamily REIT",
        "cre-portfolio-management",
        "commercial_real_estate",
        "REIT portfolio",
    ),
    _gt(
        "Research tenant creditworthiness for an anchor lease negotiation",
        ["cre-tenant-research", "cre-underwriting"],
        "commercial_real_estate",
        "tenant credit",
    ),
    _gt(
        "Underwrite a 100-unit garden apartment acquisition at 5.2% cap",
        "cre-underwriting",
        "commercial_real_estate",
        "multifamily UW",
    ),
    _gt(
        "Check zoning compliance for converting office to residential",
        "cre-zoning-compliance",
        "commercial_real_estate",
        "office conversion zoning",
    ),
    _gt(
        "Review this ground lease for recapture and extension provisions",
        "lease-review",
        "commercial_real_estate",
        "ground lease review",
    ),
    _gt(
        "Analyze this NNN lease for CAM reconciliation issues",
        "lease-review",
        "commercial_real_estate",
        "NNN CAM",
    ),
    _gt(
        "Project DSCR and LTV for a stabilized retail center refinance",
        ["cre-capital-markets", "cre-underwriting"],
        "commercial_real_estate",
        "DSCR LTV refi",
    ),
    _gt(
        "Evaluate exit strategies for a value-add multifamily deal",
        ["cre-investment-memo", "cre-portfolio-management"],
        "commercial_real_estate",
        "value-add exit",
    ),
]

# =============================================================================
# RESIDENTIAL REAL ESTATE — 15 pairs
# =============================================================================

RESIDENTIAL_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        "Build a buyer search profile for a family of four in Denver",
        "buyer-intelligence",
        "residential_real_estate",
        "buyer search",
    ),
    _gt(
        "Advise a seller on pricing strategy for a 4-bed Craftsman in Portland",
        ["client-advisory", "listing-optimization"],
        "residential_real_estate",
        "seller pricing",
    ),
    _gt(
        "Evaluate this $1.2M single-family listing in Austin",
        ["deal-evaluation", "property-valuation"],
        "residential_real_estate",
        "single family eval",
    ),
    _gt(
        "Analyze housing market trends in San Francisco over the last 6 months",
        "housing-market",
        "residential_real_estate",
        "SF market trends",
    ),
    _gt(
        "Optimize this MLS listing description for maximum buyer interest",
        "listing-optimization",
        "residential_real_estate",
        "listing copy",
    ),
    _gt(
        "Compare 30-year fixed vs 10-year ARM mortgage options for a first-time buyer",
        "mortgage-research",
        "residential_real_estate",
        "mortgage compare",
    ),
    _gt(
        "Research neighborhood school ratings and walk scores for Brookline",
        ["property-research", "housing-market"],
        "residential_real_estate",
        "neighborhood research",
    ),
    _gt(
        "Value this 3-bedroom condo in Sea Point using comparable sales",
        "property-valuation",
        "residential_real_estate",
        "condo CMA",
    ),
    _gt(
        "Calculate rental yield for this 4-unit building in Oakland",
        "rental-yield",
        "residential_real_estate",
        "rental yield",
    ),
    _gt(
        "Estimate transaction costs and closing timeline for this purchase",
        "transaction-research",
        "residential_real_estate",
        "closing costs",
    ),
    _gt(
        "Compare cap rate vs cash-on-cash for a small SFR investment",
        ["rental-yield", "property-valuation"],
        "residential_real_estate",
        "SFR cap vs cash",
    ),
    _gt(
        "Draft a buyer's offer strategy with escalation clause up to $1.5M",
        ["client-advisory", "deal-evaluation"],
        "residential_real_estate",
        "offer strategy",
    ),
    _gt(
        "Research flood zone exposure and insurance premium implications",
        "property-research",
        "residential_real_estate",
        "flood zone",
    ),
    _gt(
        "Analyze days-on-market trends for luxury homes in Beverly Hills",
        ["housing-market", "listing-optimization"],
        "residential_real_estate",
        "DOM luxury",
    ),
    _gt(
        "Compute comparable market analysis with 6 recent sales within 1 mile",
        "property-valuation",
        "residential_real_estate",
        "CMA comps",
    ),
]

# =============================================================================
# MARKETING — 15 pairs
# =============================================================================

MARKETING_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        "Develop a brand strategy for a premium D2C coffee brand launch",
        "brand-strategy",
        "marketing",
        "D2C brand",
    ),
    _gt(
        "Refresh brand positioning for a 10-year-old B2B SaaS",
        ["brand-strategy", "positioning-analysis"],
        "marketing",
        "brand refresh",
    ),
    _gt(
        "Plan a Q3 integrated campaign for a new AI product launch",
        "campaign-planning",
        "marketing",
        "AI campaign",
    ),
    _gt(
        "Analyze blog content performance and identify underperforming topics",
        "content-analysis",
        "marketing",
        "content audit",
    ),
    _gt(
        "Map the customer journey from awareness to advocacy for fintech",
        "customer-journey",
        "marketing",
        "CJ map",
    ),
    _gt(
        "Identify growth levers across acquisition, activation, and retention",
        "growth-intelligence",
        "marketing",
        "growth levers",
    ),
    _gt(
        "Optimize paid media spend across Google, Meta, and LinkedIn",
        "media-spend",
        "marketing",
        "paid media",
    ),
    _gt(
        "Analyze campaign performance across channels and recommend budget shifts",
        ["media-spend", "performance-insights"],
        "marketing",
        "campaign perf",
    ),
    _gt(
        "Build a positioning statement for a challenger brand against an incumbent",
        "positioning-analysis",
        "marketing",
        "positioning",
    ),
    _gt(
        "Segment our B2B customer base by firmographics and buying behavior",
        "segmentation-research",
        "marketing",
        "B2B segmentation",
    ),
    _gt(
        "Identify emerging category trends in sustainable fashion",
        "trend-intelligence",
        "marketing",
        "fashion trends",
    ),
    _gt(
        "Evaluate influencer campaign ROI against hard KPIs",
        ["performance-insights", "media-spend"],
        "marketing",
        "influencer ROI",
    ),
    _gt(
        "Design an ABM strategy for 100 target enterprise accounts",
        ["campaign-planning", "growth-intelligence"],
        "marketing",
        "ABM strategy",
    ),
    _gt(
        "Audit content for SEO opportunities and keyword gaps",
        "content-analysis",
        "marketing",
        "SEO audit",
    ),
    _gt(
        "Develop persona-level messaging for a persona-based email drip",
        ["customer-journey", "segmentation-research"],
        "marketing",
        "email personas",
    ),
]

# =============================================================================
# CONSULTING — 15 pairs
# =============================================================================

CONSULTING_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        "Build a 3-year strategic plan for a mid-market industrial distributor",
        "strategy-development",
        "consulting",
        "strategic plan",
    ),
    _gt(
        "Develop a market entry strategy for Southeast Asia expansion",
        "strategy-development",
        "consulting",
        "SEA market entry",
    ),
    _gt(
        "Benchmark this company's cost structure against industry peers",
        ["benchmark-analysis", "competitor-intelligence"],
        "consulting",
        "cost benchmark",
    ),
    _gt(
        "Draft a client proposal for a $2M digital transformation engagement",
        "client-proposal",
        "consulting",
        "client proposal",
    ),
    _gt(
        "Analyze top 5 competitors in the enterprise analytics space",
        "competitor-intelligence",
        "consulting",
        "competitor analysis",
    ),
    _gt(
        "Research industry dynamics and Porter's Five Forces for cloud infra",
        ["industry-intelligence", "competitor-intelligence"],
        "consulting",
        "industry dynamics",
    ),
    _gt(
        "Conduct primary market research on SMB fintech adoption",
        "market-research-ops",
        "consulting",
        "SMB fintech research",
    ),
    _gt(
        "Design a new org structure for a scaling engineering team",
        "organizational-planning",
        "consulting",
        "org design",
    ),
    _gt(
        "Map stakeholder influence for a change management initiative",
        "stakeholder-research",
        "consulting",
        "stakeholder map",
    ),
    _gt(
        "Plan a digital transformation roadmap for a legacy manufacturer",
        ["transformation-research", "strategy-development"],
        "consulting",
        "digital transformation",
    ),
    _gt(
        "Research best practices for post-merger integration in healthcare",
        ["transformation-research", "advisory-research"],
        "consulting",
        "PMI research",
    ),
    _gt(
        "Build a TAM/SAM/SOM analysis for a B2B AI platform launch",
        ["market-research-ops", "strategy-development"],
        "consulting",
        "TAM SAM SOM",
    ),
    _gt(
        "Evaluate three strategic options for growth via acquisition",
        ["strategy-development", "advisory-research"],
        "consulting",
        "growth options",
    ),
    _gt(
        "Benchmark operational KPIs against top quartile industry performers",
        "benchmark-analysis",
        "consulting",
        "KPI benchmark",
    ),
    _gt(
        "Research the competitive landscape of generative AI enterprise tools",
        ["competitor-intelligence", "industry-intelligence"],
        "consulting",
        "AI landscape",
    ),
]

# =============================================================================
# BUSINESS — 15 pairs
# =============================================================================

BUSINESS_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        "Build a sales dashboard showing top 10 accounts by quarterly revenue",
        "business-intelligence",
        "business",
        "sales dashboard",
    ),
    _gt(
        "Research industry trends and write a brief for C-suite review",
        "business-research",
        "business",
        "industry brief",
    ),
    _gt(
        "Plan a change management program for migrating to a new CRM",
        "change-planning",
        "business",
        "CRM migration",
    ),
    _gt(
        "Triage this customer support escalation about billing errors",
        "client-support",
        "business",
        "support escalation",
    ),
    _gt(
        "Develop a compliance monitoring dashboard for SOX controls",
        ["compliance-intelligence", "business-intelligence"],
        "business",
        "SOX dashboard",
    ),
    _gt(
        "Design a performance review process for remote engineering teams",
        "hr-talent-management",
        "business",
        "perf review",
    ),
    _gt(
        "Map hiring needs across departments for Q4",
        "hr-talent-management",
        "business",
        "hiring plan",
    ),
    _gt(
        "Analyze operational bottlenecks in our fulfillment workflow",
        ["operations-analysis", "process-improvement"],
        "business",
        "fulfillment bottleneck",
    ),
    _gt(
        "Propose process improvements to reduce order-to-cash cycle time",
        "process-improvement",
        "business",
        "O2C improvement",
    ),
    _gt(
        "Research vendor options for cloud observability tools",
        ["procurement-research", "vendor-risk"],
        "business",
        "vendor research",
    ),
    _gt(
        "Conduct a vendor risk assessment for a critical cloud provider",
        "vendor-risk",
        "business",
        "vendor risk",
    ),
    _gt(
        "Build KPI scorecards for department heads across the org",
        "business-intelligence",
        "business",
        "KPI scorecards",
    ),
    _gt(
        "Analyze employee retention and attrition by tenure bucket",
        ["hr-talent-management", "operations-analysis"],
        "business",
        "retention analysis",
    ),
    _gt(
        "Negotiate an enterprise software renewal for better terms",
        "procurement-research",
        "business",
        "software renewal",
    ),
    _gt(
        "Document current-state business processes for digital transformation",
        ["process-improvement", "operations-analysis"],
        "business",
        "process docs",
    ),
]


# =============================================================================
# Aggregated ground truth — consumed by test_routing_quality.py
# =============================================================================

ALL_GROUND_TRUTH: list[GroundTruthPair] = (
    FINANCE_GROUND_TRUTH
    + LEGAL_GROUND_TRUTH
    + INSURANCE_GROUND_TRUTH
    + CRE_GROUND_TRUTH
    + RESIDENTIAL_GROUND_TRUTH
    + MARKETING_GROUND_TRUTH
    + CONSULTING_GROUND_TRUTH
    + BUSINESS_GROUND_TRUTH
)


def industry_ground_truth(industry: str) -> list[GroundTruthPair]:
    """Return the ground-truth pairs for a given industry."""
    return [p for p in ALL_GROUND_TRUTH if p.expected_industry == industry]
