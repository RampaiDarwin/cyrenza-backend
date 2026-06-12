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
# 2026-06-12 — CRE refocus prune (Phase 1, docs/CYRENZA_NORTH_STAR.md)
# =============================================================================
# Seven verticals are shelved; their agents live under _archived/ and the
# registry never loads them. Pairs whose acceptable_agents contained ONLY
# archived ids moved to SHELVED_GROUND_TRUTH (kept for the earn-back, NOT
# aggregated into ALL_GROUND_TRUTH). Pairs with at least one live agent
# stayed, with archived alternates dropped from acceptable_agents.

# =============================================================================
# FINANCE — pruned to the kept finance agents
# =============================================================================

FINANCE_GROUND_TRUTH: list[GroundTruthPair] = []  # all pairs shelved — see SHELVED_GROUND_TRUTH

# =============================================================================
# LEGAL — shelved vertical
# =============================================================================

LEGAL_GROUND_TRUTH: list[GroundTruthPair] = []  # all pairs shelved — see SHELVED_GROUND_TRUTH

# =============================================================================
# INSURANCE — shelved vertical
# =============================================================================

INSURANCE_GROUND_TRUTH: list[GroundTruthPair] = []  # all pairs shelved — see SHELVED_GROUND_TRUTH

# =============================================================================
# COMMERCIAL REAL ESTATE — the live vertical
# =============================================================================

CRE_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        'Evaluate this downtown office building at a 4.5% cap rate',
        ['cre-investment-memo', 'cre-underwriting', 'cre-valuation'],
        'commercial_real_estate',
        'office cap rate',
    ),
    _gt(
        'Calculate NOI and cap rate for a multi-tenant strip mall',
        ['cre-valuation'],
        'commercial_real_estate',
        'strip mall NOI',
    ),
    _gt(
        'Build a CRE acquisition pipeline with target returns by submarket',
        ['cre-acquisition-pipeline'],
        'commercial_real_estate',
        'acquisition pipeline',
    ),
    _gt(
        'Analyze the asset performance of this industrial property portfolio',
        ['cre-asset-intelligence', 'cre-portfolio-management'],
        'commercial_real_estate',
        'industrial asset analysis',
    ),
    _gt(
        'Source CMBS debt for a $100M mixed-use refinance',
        ['cre-capital-markets'],
        'commercial_real_estate',
        'CMBS refi',
    ),
    _gt(
        'Structure the capital stack for a $50M ground-up development deal',
        ['cre-capital-markets'],
        'commercial_real_estate',
        'capital stack',
    ),
    _gt(
        'Draft an investment memo for a 200k sqft office acquisition',
        ['cre-investment-memo'],
        'commercial_real_estate',
        'office IM',
    ),
    _gt(
        'Analyze portfolio-level risk for a 15-asset multifamily REIT',
        ['cre-portfolio-management'],
        'commercial_real_estate',
        'REIT portfolio',
    ),
    _gt(
        'Research tenant creditworthiness for an anchor lease negotiation',
        ['cre-tenant-research', 'cre-underwriting'],
        'commercial_real_estate',
        'tenant credit',
    ),
    _gt(
        'Underwrite a 100-unit garden apartment acquisition at 5.2% cap',
        ['cre-underwriting'],
        'commercial_real_estate',
        'multifamily UW',
    ),
    _gt(
        'Check zoning compliance for converting office to residential',
        ['cre-zoning-compliance'],
        'commercial_real_estate',
        'office conversion zoning',
    ),
    _gt(
        'Review this ground lease for recapture and extension provisions',
        ['lease-review'],
        'commercial_real_estate',
        'ground lease review',
    ),
    _gt(
        'Analyze this NNN lease for CAM reconciliation issues',
        ['lease-review'],
        'commercial_real_estate',
        'NNN CAM',
    ),
    _gt(
        'Project DSCR and LTV for a stabilized retail center refinance',
        ['cre-capital-markets', 'cre-underwriting'],
        'commercial_real_estate',
        'DSCR LTV refi',
    ),
    _gt(
        'Evaluate exit strategies for a value-add multifamily deal',
        ['cre-investment-memo', 'cre-portfolio-management'],
        'commercial_real_estate',
        'value-add exit',
    ),
    # 2026-06-12 — pairs for the two newest Tier-1 agents
    # (cre-credit-memo lender-side wedge + cre-rent-roll).
    _gt(
        'Draft the lender-side credit memo for a R111m senior facility against a mixed-use property acquisition — DSCR, LTV, debt yield, covenant package, conditions precedent',
        ['cre-credit-memo'],
        'commercial_real_estate',
        'lender credit memo',
    ),
    _gt(
        'Which sizing constraint binds on this property loan request — DSCR, LTV, or debt yield — and at what facility size?',
        ['cre-credit-memo', 'cre-underwriting'],
        'commercial_real_estate',
        'binding constraint sizing',
    ),
    _gt(
        'Normalize this rent roll into a standard tenancy schedule and reconcile it against the underlying leases with a variance register',
        ['cre-rent-roll'],
        'commercial_real_estate',
        'rent roll normalization',
    ),
    _gt(
        'Compute WALT, physical and economic occupancy, and top-tenant concentration from the uploaded tenancy schedule',
        ['cre-rent-roll'],
        'commercial_real_estate',
        'rent roll five numbers',
    ),
]

# =============================================================================
# RESIDENTIAL RE — shelved vertical
# =============================================================================

RESIDENTIAL_GROUND_TRUTH: list[GroundTruthPair] = []  # all pairs shelved — see SHELVED_GROUND_TRUTH

# =============================================================================
# MARKETING — shelved vertical
# =============================================================================

MARKETING_GROUND_TRUTH: list[GroundTruthPair] = []  # all pairs shelved — see SHELVED_GROUND_TRUTH

# =============================================================================
# CONSULTING — shelved vertical
# =============================================================================

CONSULTING_GROUND_TRUTH: list[GroundTruthPair] = []  # all pairs shelved — see SHELVED_GROUND_TRUTH

# =============================================================================
# BUSINESS OPS — shelved vertical
# =============================================================================

BUSINESS_GROUND_TRUTH: list[GroundTruthPair] = []  # all pairs shelved — see SHELVED_GROUND_TRUTH

# =============================================================================
# EXTENDED — cross-vertical extras, pruned to live agents
# =============================================================================

EXTENDED_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        'Underwrite a construction draw analysis for our team',
        ['cre-construction-draw-analysis'],
        'commercial_real_estate',
        'cre-construction-draw-analysis: construction_draw_analysis',
    ),
    _gt(
        'I need help with underwriting work — can you handle this?',
        ['cre-construction-draw-analysis'],
        'commercial_real_estate',
        'cre-construction-draw-analysis: archetype',
    ),
    _gt(
        'Underwrite a cre debt placement for our team',
        ['cre-debt-placement'],
        'commercial_real_estate',
        'cre-debt-placement: cre_debt_placement',
    ),
    _gt(
        'Analyze a rfp response for our team',
        ['cre-debt-placement'],
        'commercial_real_estate',
        'cre-debt-placement: rfp_response',
    ),
    _gt(
        'Underwrite a development feasibility memo for our team',
        ['cre-development-feasibility'],
        'commercial_real_estate',
        'cre-development-feasibility: development_feasibility_memo',
    ),
    _gt(
        'Analyze a condo conversion analysis for our team',
        ['cre-development-feasibility'],
        'commercial_real_estate',
        'cre-development-feasibility: condo_conversion_analysis',
    ),
    _gt(
        'Underwrite a net lease memo for our team',
        ['cre-net-lease'],
        'commercial_real_estate',
        'cre-net-lease: net_lease_memo',
    ),
    _gt(
        'Analyze a tenant credit review for our team',
        ['cre-net-lease'],
        'commercial_real_estate',
        'cre-net-lease: tenant_credit_review',
    ),
    _gt(
        'Underwrite a cre workout memo for our team',
        ['cre-receivership'],
        'commercial_real_estate',
        'cre-receivership: cre_workout_memo',
    ),
    _gt(
        'Analyze a disposition memo for our team',
        ['cre-receivership'],
        'commercial_real_estate',
        'cre-receivership: disposition_memo',
    ),
    _gt(
        'Underwrite a cre tax abatement for our team',
        ['cre-tax-abatement'],
        'commercial_real_estate',
        'cre-tax-abatement: cre_tax_abatement',
    ),
    _gt(
        'I need help with underwriting work — can you handle this?',
        ['cre-tax-abatement'],
        'commercial_real_estate',
        'cre-tax-abatement: archetype',
    ),
    _gt(
        'Underwrite a cre waterfall promote for our team',
        ['cre-waterfall-promote'],
        'commercial_real_estate',
        'cre-waterfall-promote: cre_waterfall_promote',
    ),
    _gt(
        'I need help with debt work — can you handle this?',
        ['cre-waterfall-promote'],
        'commercial_real_estate',
        'cre-waterfall-promote: archetype',
    ),
    _gt(
        'Build a credit memo for our team',
        ['finance-credit-memo'],
        'finance',
        'finance-credit-memo: credit_memo',
    ),
    _gt(
        'Model a credit analysis for our team',
        ['finance-credit-memo'],
        'finance',
        'finance-credit-memo: credit_analysis',
    ),
]

# =============================================================================
# SHELVED — pairs for archived verticals (NOT aggregated; preserved for
# the earn-back when a vertical returns per the North Star phase plan)
# =============================================================================

SHELVED_GROUND_TRUTH: list[GroundTruthPair] = [
    _gt(
        'Build a DCF model for a SaaS company with $10M ARR and 40% growth',
        ['forecast-modeling', 'valuation-analysis'],
        'finance',
        'DCF SaaS',
    ),
    _gt(
        'Value this target using comparable company analysis',
        ['valuation-analysis'],
        'finance',
        'comps valuation',
    ),
    _gt(
        'Calculate WACC for a mid-cap industrial with D/E of 0.6',
        ['forecast-modeling', 'valuation-analysis'],
        'finance',
        'WACC calc',
    ),
    _gt(
        'Assess credit risk for this corporate borrower with $50M revenue',
        ['credit-risk'],
        'finance',
        'credit risk assessment',
    ),
    _gt(
        "Review this company's probability of default given its cash flow profile",
        ['audit-support', 'credit-risk'],
        'finance',
        'PD analysis',
    ),
    _gt(
        'Structure an LBO for a $500M target with 6x EBITDA multiple',
        ['deal-diligence', 'valuation-analysis'],
        'finance',
        'LBO structuring',
    ),
    _gt(
        'Perform financial due diligence on an acquisition target',
        ['audit-support', 'deal-diligence'],
        'finance',
        'M&A diligence',
    ),
    _gt(
        'Analyze the 10-K filing and flag accounting concerns',
        ['audit-support', 'financial-reporting', 'fpa-research'],
        'finance',
        '10-K analysis',
    ),
    _gt(
        'Forecast next quarter revenue given last 8 quarters of trend data',
        ['forecast-modeling'],
        'finance',
        'revenue forecast',
    ),
    _gt(
        'Analyze cost drivers and identify margin improvement opportunities',
        ['cost-analysis', 'fpa-research'],
        'finance',
        'cost analysis',
    ),
    _gt(
        'Prepare a quarterly financial reporting package with variance analysis',
        ['financial-reporting', 'fpa-research'],
        'finance',
        'financial reporting',
    ),
    _gt(
        'Optimize treasury cash management across multiple bank accounts',
        ['treasury-research'],
        'finance',
        'treasury optimization',
    ),
    _gt(
        "Analyze this investment portfolio's Sharpe ratio and risk-adjusted returns",
        ['portfolio-intelligence', 'valuation-analysis'],
        'finance',
        'portfolio analytics',
    ),
    _gt(
        'Build a three-statement financial model for a Series B startup',
        ['forecast-modeling', 'valuation-analysis'],
        'finance',
        '3-statement model',
    ),
    _gt(
        'What EV/EBITDA multiple should I use for a mid-market healthcare deal',
        ['deal-diligence', 'valuation-analysis'],
        'finance',
        'EV/EBITDA multiples',
    ),
    _gt(
        'Review this NDA and flag unusual termination or indemnification clauses',
        ['contract-review'],
        'legal',
        'NDA review',
    ),
    _gt(
        'Redline the MSA for one-sided limitation of liability provisions',
        ['contract-review'],
        'legal',
        'MSA redline',
    ),
    _gt(
        'Compare this SaaS agreement against our standard template',
        ['contract-review', 'contract-tracking'],
        'legal',
        'contract compare',
    ),
    _gt(
        'Research recent case law on trade secret misappropriation in Delaware',
        ['case-law-research'],
        'legal',
        'case law research',
    ),
    _gt(
        'Find precedents for piercing the corporate veil in Texas',
        ['case-law-research'],
        'legal',
        'Texas case law',
    ),
    _gt(
        'Assess compliance with the new SEC climate disclosure rules',
        ['compliance-advisory', 'regulatory-research'],
        'legal',
        'SEC climate',
    ),
    _gt(
        'Build a GDPR compliance checklist for a B2B SaaS operating in the EU',
        ['compliance-advisory', 'regulatory-research'],
        'legal',
        'GDPR compliance',
    ),
    _gt(
        'Track all contract renewals expiring in the next 90 days',
        ['contract-tracking'],
        'legal',
        'renewal tracking',
    ),
    _gt(
        'Review these discovery documents for responsive materials',
        ['discovery-research', 'litigation-support'],
        'legal',
        'discovery review',
    ),
    _gt(
        "Map governance risk across this company's subsidiary structure",
        ['governance-risk'],
        'legal',
        'governance risk map',
    ),
    _gt(
        'Draft a shareholder meeting minutes template with resolution blocks',
        ['legal-document'],
        'legal',
        'minutes template',
    ),
    _gt(
        'Summarize this Supreme Court opinion and its implications',
        ['case-law-research', 'legal-knowledge'],
        'legal',
        'SCOTUS summary',
    ),
    _gt(
        'Prepare a deposition outline for the defendant CTO in a patent case',
        ['litigation-support'],
        'legal',
        'deposition prep',
    ),
    _gt(
        'Research regulatory requirements for opening a crypto exchange in Singapore',
        ['regulatory-research'],
        'legal',
        'crypto reg Singapore',
    ),
    _gt(
        'Draft an employment agreement with non-compete and IP assignment clauses',
        ['contract-review', 'legal-document'],
        'legal',
        'employment contract',
    ),
    _gt(
        'Build a stochastic loss reserve model for commercial auto',
        ['actuarial-modeling'],
        'insurance',
        'loss reserve model',
    ),
    _gt(
        'Calculate actuarial IBNR for a workers compensation line',
        ['actuarial-modeling'],
        'insurance',
        'IBNR calc',
    ),
    _gt(
        'Analyze claims frequency and severity trends for the past 5 years',
        ['actuarial-modeling', 'claims-analytics'],
        'insurance',
        'claims trends',
    ),
    _gt(
        'Review this homeowner insurance claim for coverage disputes',
        ['claims-analytics', 'claims-review'],
        'insurance',
        'claim review',
    ),
    _gt(
        'Advise on coverage adequacy for a cyber liability policy',
        ['coverage-advisory', 'policy-review'],
        'insurance',
        'cyber coverage',
    ),
    _gt(
        'Flag fraud signals in this commercial property claim',
        ['fraud-insights'],
        'insurance',
        'fraud detection',
    ),
    _gt(
        'Detect claims fraud patterns across a batch of submitted claims',
        ['fraud-insights'],
        'insurance',
        'batch fraud',
    ),
    _gt(
        'Assess enterprise insurance risk for a Fortune 500 manufacturer',
        ['insurance-risk'],
        'insurance',
        'enterprise risk',
    ),
    _gt(
        'Prepare a policy renewal package with loss runs and exposures',
        ['policy-renewal', 'policy-review'],
        'insurance',
        'renewal package',
    ),
    _gt(
        'Review this policy wording for ambiguous exclusions',
        ['policy-review'],
        'insurance',
        'policy wording',
    ),
    _gt(
        'Research reinsurance treaty pricing for catastrophe XoL',
        ['reinsurance-research'],
        'insurance',
        'reinsurance pricing',
    ),
    _gt(
        'Underwrite a commercial auto fleet of 50 trucks',
        ['underwriting-research'],
        'insurance',
        'fleet UW',
    ),
    _gt(
        'Price a general liability policy for a construction contractor',
        ['actuarial-modeling', 'underwriting-research'],
        'insurance',
        'GL pricing',
    ),
    _gt(
        'Analyze subrogation potential for this auto claim',
        ['claims-review', 'fraud-insights'],
        'insurance',
        'subrogation review',
    ),
    _gt(
        'Evaluate coverage triggers for a pollution exclusion dispute',
        ['coverage-advisory', 'policy-review'],
        'insurance',
        'pollution exclusion',
    ),
    _gt(
        'Build a buyer search profile for a family of four in Denver',
        ['residential-buyer-intelligence'],
        'residential_real_estate',
        'buyer search',
    ),
    _gt(
        'Advise a seller on pricing strategy for a 4-bed Craftsman in Portland',
        ['residential-client-advisory', 'residential-listing-optimization'],
        'residential_real_estate',
        'seller pricing',
    ),
    _gt(
        'Evaluate this $1.2M single-family listing in Austin',
        ['residential-deal-evaluation', 'residential-property-valuation'],
        'residential_real_estate',
        'single family eval',
    ),
    _gt(
        'Analyze housing market trends in San Francisco over the last 6 months',
        ['residential-housing-market'],
        'residential_real_estate',
        'SF market trends',
    ),
    _gt(
        'Optimize this MLS listing description for maximum buyer interest',
        ['residential-listing-optimization'],
        'residential_real_estate',
        'listing copy',
    ),
    _gt(
        'Compare 30-year fixed vs 10-year ARM mortgage options for a first-time buyer',
        ['residential-mortgage-research'],
        'residential_real_estate',
        'mortgage compare',
    ),
    _gt(
        'Research neighborhood school ratings and walk scores for Brookline',
        ['residential-housing-market', 'residential-property-research'],
        'residential_real_estate',
        'neighborhood research',
    ),
    _gt(
        'Value this 3-bedroom condo in Sea Point using comparable sales',
        ['residential-property-valuation'],
        'residential_real_estate',
        'condo CMA',
    ),
    _gt(
        'Calculate rental yield for this 4-unit building in Oakland',
        ['residential-rental-yield'],
        'residential_real_estate',
        'rental yield',
    ),
    _gt(
        'Estimate transaction costs and closing timeline for this purchase',
        ['residential-transaction-research'],
        'residential_real_estate',
        'closing costs',
    ),
    _gt(
        'Compare cap rate vs cash-on-cash for a small SFR investment',
        ['residential-property-valuation', 'residential-rental-yield'],
        'residential_real_estate',
        'SFR cap vs cash',
    ),
    _gt(
        "Draft a buyer's offer strategy with escalation clause up to $1.5M",
        ['residential-client-advisory', 'residential-deal-evaluation'],
        'residential_real_estate',
        'offer strategy',
    ),
    _gt(
        'Research flood zone exposure and insurance premium implications',
        ['residential-property-research'],
        'residential_real_estate',
        'flood zone',
    ),
    _gt(
        'Analyze days-on-market trends for luxury homes in Beverly Hills',
        ['residential-housing-market', 'residential-listing-optimization'],
        'residential_real_estate',
        'DOM luxury',
    ),
    _gt(
        'Compute comparable market analysis with 6 recent sales within 1 mile',
        ['residential-property-valuation'],
        'residential_real_estate',
        'CMA comps',
    ),
    _gt(
        'Develop a brand strategy for a premium D2C coffee brand launch',
        ['brand-strategy'],
        'marketing',
        'D2C brand',
    ),
    _gt(
        'Refresh brand positioning for a 10-year-old B2B SaaS',
        ['brand-strategy', 'positioning-analysis'],
        'marketing',
        'brand refresh',
    ),
    _gt(
        'Plan a Q3 integrated campaign for a new AI product launch',
        ['campaign-planning'],
        'marketing',
        'AI campaign',
    ),
    _gt(
        'Analyze blog content performance and identify underperforming topics',
        ['content-analysis'],
        'marketing',
        'content audit',
    ),
    _gt(
        'Map the customer journey from awareness to advocacy for fintech',
        ['customer-journey'],
        'marketing',
        'CJ map',
    ),
    _gt(
        'Identify growth levers across acquisition, activation, and retention',
        ['growth-intelligence'],
        'marketing',
        'growth levers',
    ),
    _gt(
        'Optimize paid media spend across Google, Meta, and LinkedIn',
        ['media-spend'],
        'marketing',
        'paid media',
    ),
    _gt(
        'Analyze campaign performance across channels and recommend budget shifts',
        ['media-spend', 'performance-insights'],
        'marketing',
        'campaign perf',
    ),
    _gt(
        'Build a positioning statement for a challenger brand against an incumbent',
        ['positioning-analysis'],
        'marketing',
        'positioning',
    ),
    _gt(
        'Segment our B2B customer base by firmographics and buying behavior',
        ['segmentation-research'],
        'marketing',
        'B2B segmentation',
    ),
    _gt(
        'Identify emerging category trends in sustainable fashion',
        ['trend-intelligence'],
        'marketing',
        'fashion trends',
    ),
    _gt(
        'Evaluate influencer campaign ROI against hard KPIs',
        ['media-spend', 'performance-insights'],
        'marketing',
        'influencer ROI',
    ),
    _gt(
        'Design an ABM strategy for 100 target enterprise accounts',
        ['campaign-planning', 'growth-intelligence'],
        'marketing',
        'ABM strategy',
    ),
    _gt(
        'Audit content for SEO opportunities and keyword gaps',
        ['content-analysis'],
        'marketing',
        'SEO audit',
    ),
    _gt(
        'Develop persona-level messaging for a persona-based email drip',
        ['customer-journey', 'segmentation-research'],
        'marketing',
        'email personas',
    ),
    _gt(
        'Build a 3-year strategic plan for a mid-market industrial distributor',
        ['strategy-development'],
        'consulting',
        'strategic plan',
    ),
    _gt(
        'Develop a market entry strategy for Southeast Asia expansion',
        ['strategy-development'],
        'consulting',
        'SEA market entry',
    ),
    _gt(
        "Benchmark this company's cost structure against industry peers",
        ['benchmark-analysis', 'competitor-intelligence'],
        'consulting',
        'cost benchmark',
    ),
    _gt(
        'Draft a client proposal for a $2M digital transformation engagement',
        ['client-proposal'],
        'consulting',
        'client proposal',
    ),
    _gt(
        'Analyze top 5 competitors in the enterprise analytics space',
        ['competitor-intelligence'],
        'consulting',
        'competitor analysis',
    ),
    _gt(
        "Research industry dynamics and Porter's Five Forces for cloud infra",
        ['competitor-intelligence', 'industry-intelligence'],
        'consulting',
        'industry dynamics',
    ),
    _gt(
        'Conduct primary market research on SMB fintech adoption',
        ['market-research-ops'],
        'consulting',
        'SMB fintech research',
    ),
    _gt(
        'Design a new org structure for a scaling engineering team',
        ['organizational-planning'],
        'consulting',
        'org design',
    ),
    _gt(
        'Map stakeholder influence for a change management initiative',
        ['stakeholder-research'],
        'consulting',
        'stakeholder map',
    ),
    _gt(
        'Plan a digital transformation roadmap for a legacy manufacturer',
        ['strategy-development', 'transformation-research'],
        'consulting',
        'digital transformation',
    ),
    _gt(
        'Research best practices for post-merger integration in healthcare',
        ['advisory-research', 'transformation-research'],
        'consulting',
        'PMI research',
    ),
    _gt(
        'Build a TAM/SAM/SOM analysis for a B2B AI platform launch',
        ['market-research-ops', 'strategy-development'],
        'consulting',
        'TAM SAM SOM',
    ),
    _gt(
        'Evaluate three strategic options for growth via acquisition',
        ['advisory-research', 'strategy-development'],
        'consulting',
        'growth options',
    ),
    _gt(
        'Benchmark operational KPIs against top quartile industry performers',
        ['benchmark-analysis'],
        'consulting',
        'KPI benchmark',
    ),
    _gt(
        'Research the competitive landscape of generative AI enterprise tools',
        ['competitor-intelligence', 'industry-intelligence'],
        'consulting',
        'AI landscape',
    ),
    _gt(
        'Build a sales dashboard showing top 10 accounts by quarterly revenue',
        ['business-intelligence'],
        'business',
        'sales dashboard',
    ),
    _gt(
        'Research industry trends and write a brief for C-suite review',
        ['business-research'],
        'business',
        'industry brief',
    ),
    _gt(
        'Plan a change management program for migrating to a new CRM',
        ['change-planning'],
        'business',
        'CRM migration',
    ),
    _gt(
        'Triage this customer support escalation about billing errors',
        ['client-support'],
        'business',
        'support escalation',
    ),
    _gt(
        'Develop a compliance monitoring dashboard for SOX controls',
        ['business-intelligence', 'compliance-intelligence'],
        'business',
        'SOX dashboard',
    ),
    _gt(
        'Design a performance review process for remote engineering teams',
        ['hr-talent-management'],
        'business',
        'perf review',
    ),
    _gt(
        'Map hiring needs across departments for Q4',
        ['hr-talent-management'],
        'business',
        'hiring plan',
    ),
    _gt(
        'Analyze operational bottlenecks in our fulfillment workflow',
        ['operations-analysis', 'process-improvement'],
        'business',
        'fulfillment bottleneck',
    ),
    _gt(
        'Propose process improvements to reduce order-to-cash cycle time',
        ['process-improvement'],
        'business',
        'O2C improvement',
    ),
    _gt(
        'Research vendor options for cloud observability tools',
        ['procurement-research', 'vendor-risk'],
        'business',
        'vendor research',
    ),
    _gt(
        'Conduct a vendor risk assessment for a critical cloud provider',
        ['vendor-risk'],
        'business',
        'vendor risk',
    ),
    _gt(
        'Build KPI scorecards for department heads across the org',
        ['business-intelligence'],
        'business',
        'KPI scorecards',
    ),
    _gt(
        'Analyze employee retention and attrition by tenure bucket',
        ['hr-talent-management', 'operations-analysis'],
        'business',
        'retention analysis',
    ),
    _gt(
        'Negotiate an enterprise software renewal for better terms',
        ['procurement-research'],
        'business',
        'software renewal',
    ),
    _gt(
        'Document current-state business processes for digital transformation',
        ['operations-analysis', 'process-improvement'],
        'business',
        'process docs',
    ),
    _gt(
        'Analyze a change management orchestration memo for our team',
        ['business-change-management'],
        'business',
        'business-change-management: change_management_orchestration_memo',
    ),
    _gt(
        'Build a change management plan for our team',
        ['business-change-management'],
        'business',
        'business-change-management: change_management_plan',
    ),
    _gt(
        'Analyze a policy draft for our team',
        ['business-policy-draft'],
        'business',
        'business-policy-draft: policy_draft',
    ),
    _gt(
        'Build a hr policy for our team',
        ['business-policy-draft'],
        'business',
        'business-policy-draft: hr_policy',
    ),
    _gt(
        'Analyze a program portfolio memo for our team',
        ['business-program-portfolio'],
        'business',
        'business-program-portfolio: program_portfolio_memo',
    ),
    _gt(
        'Build a project charter for our team',
        ['business-program-portfolio'],
        'business',
        'business-program-portfolio: project_charter',
    ),
    _gt(
        'Analyze a sox narrative for our team',
        ['business-sox-narrative'],
        'business',
        'business-sox-narrative: sox_narrative',
    ),
    _gt(
        'Build a process documentation for our team',
        ['business-sox-narrative'],
        'business',
        'business-sox-narrative: process_documentation',
    ),
    _gt(
        'Build a case team brief for our team',
        ['consulting-case-team-brief'],
        'consulting',
        'consulting-case-team-brief: case_team_brief',
    ),
    _gt(
        'Analyze a executive summary deck for our team',
        ['consulting-case-team-brief'],
        'consulting',
        'consulting-case-team-brief: executive_summary_deck',
    ),
    _gt(
        'Build a expert network synthesis for our team',
        ['consulting-expert-network-synthesis'],
        'consulting',
        'consulting-expert-network-synthesis: expert_network_synthesis',
    ),
    _gt(
        'I need help with strategy work — can you handle this?',
        ['consulting-expert-network-synthesis'],
        'consulting',
        'consulting-expert-network-synthesis: archetype',
    ),
    _gt(
        'Build a mbb slide for our team',
        ['consulting-mbb-slide-builder'],
        'consulting',
        'consulting-mbb-slide-builder: mbb_slide',
    ),
    _gt(
        'Analyze a executive summary deck for our team',
        ['consulting-mbb-slide-builder'],
        'consulting',
        'consulting-mbb-slide-builder: executive_summary_deck',
    ),
    _gt(
        'Build a org redesign memo for our team',
        ['consulting-org-redesign'],
        'consulting',
        'consulting-org-redesign: org_redesign_memo',
    ),
    _gt(
        'Analyze a org design document for our team',
        ['consulting-org-redesign'],
        'consulting',
        'consulting-org-redesign: org_design_document',
    ),
    _gt(
        'Build a pe value creation memo for our team',
        ['consulting-pe-value-creation'],
        'consulting',
        'consulting-pe-value-creation: pe_value_creation_memo',
    ),
    _gt(
        'Analyze a hundred day plan for our team',
        ['consulting-pe-value-creation'],
        'consulting',
        'consulting-pe-value-creation: hundred_day_plan',
    ),
    _gt(
        'Build a consulting pricing strategy memo for our team',
        ['consulting-pricing-strategy'],
        'consulting',
        'consulting-pricing-strategy: consulting_pricing_strategy_memo',
    ),
    _gt(
        'Analyze a pricing strategy memo for our team',
        ['consulting-pricing-strategy'],
        'consulting',
        'consulting-pricing-strategy: pricing_strategy_memo',
    ),
    _gt(
        'Build a supply chain strategy memo for our team',
        ['consulting-supply-chain'],
        'consulting',
        'consulting-supply-chain: supply_chain_strategy_memo',
    ),
    _gt(
        'I need help with ops work — can you handle this?',
        ['consulting-supply-chain'],
        'consulting',
        'consulting-supply-chain: archetype',
    ),
    _gt(
        'Build a audit walkthrough memo for our team',
        ['finance-audit-support-specialist'],
        'finance',
        'finance-audit-support-specialist: audit_walkthrough_memo',
    ),
    _gt(
        'Model a audit memo for our team',
        ['finance-audit-support-specialist'],
        'finance',
        'finance-audit-support-specialist: audit_memo',
    ),
    _gt(
        'Build a convertible securities memo for our team',
        ['finance-convertibles'],
        'finance',
        'finance-convertibles: convertible_securities_memo',
    ),
    _gt(
        'I need help with ecm-dcm work — can you handle this?',
        ['finance-convertibles'],
        'finance',
        'finance-convertibles: archetype',
    ),
    _gt(
        'Build a equity research for our team',
        ['finance-equity-research'],
        'finance',
        'finance-equity-research: equity_research',
    ),
    _gt(
        'Model a dcf valuation memo for our team',
        ['finance-equity-research'],
        'finance',
        'finance-equity-research: dcf_valuation_memo',
    ),
    _gt(
        'Build a fairness opinion for our team',
        ['finance-fairness-opinion'],
        'finance',
        'finance-fairness-opinion: fairness_opinion',
    ),
    _gt(
        'Model a dcf valuation memo for our team',
        ['finance-fairness-opinion'],
        'finance',
        'finance-fairness-opinion: dcf_valuation_memo',
    ),
    _gt(
        'Build a fixed income research report for our team',
        ['finance-fixed-income-research'],
        'finance',
        'finance-fixed-income-research: fixed_income_research_report',
    ),
    _gt(
        'Model a credit analysis for our team',
        ['finance-fixed-income-research'],
        'finance',
        'finance-fixed-income-research: credit_analysis',
    ),
    _gt(
        'Build a fund formation memo for our team',
        ['finance-fund-formation'],
        'finance',
        'finance-fund-formation: fund_formation_memo',
    ),
    _gt(
        'Model a fund strategy memo for our team',
        ['finance-fund-formation'],
        'finance',
        'finance-fund-formation: fund_strategy_memo',
    ),
    _gt(
        'Build a fx rates advisory memo for our team',
        ['finance-fx-rates'],
        'finance',
        'finance-fx-rates: fx_rates_advisory_memo',
    ),
    _gt(
        'Model a treasury review for our team',
        ['finance-fx-rates'],
        'finance',
        'finance-fx-rates: treasury_review',
    ),
    _gt(
        'Build a hedge fund lp letter for our team',
        ['finance-hedge-fund-lp-comms'],
        'finance',
        'finance-hedge-fund-lp-comms: hedge_fund_lp_letter',
    ),
    _gt(
        'Model a lp letter for our team',
        ['finance-hedge-fund-lp-comms'],
        'finance',
        'finance-hedge-fund-lp-comms: lp_letter',
    ),
    _gt(
        'Build a impairment testing memo for our team',
        ['finance-impairment-testing'],
        'finance',
        'finance-impairment-testing: impairment_testing_memo',
    ),
    _gt(
        'Model a dcf valuation memo for our team',
        ['finance-impairment-testing'],
        'finance',
        'finance-impairment-testing: dcf_valuation_memo',
    ),
    _gt(
        'Build a lbo analysis for our team',
        ['finance-lbo-model-narrative'],
        'finance',
        'finance-lbo-model-narrative: lbo_analysis',
    ),
    _gt(
        'Model a forecast model narrative for our team',
        ['finance-lbo-model-narrative'],
        'finance',
        'finance-lbo-model-narrative: forecast_model_narrative',
    ),
    _gt(
        'Build a lp letter for our team',
        ['finance-lp-letter'],
        'finance',
        'finance-lp-letter: lp_letter',
    ),
    _gt(
        'Model a pcap statement for our team',
        ['finance-lp-letter'],
        'finance',
        'finance-lp-letter: pcap_statement',
    ),
    _gt(
        'Build a pe deal execution memo for our team',
        ['finance-pe-deal-execution'],
        'finance',
        'finance-pe-deal-execution: pe_deal_execution_memo',
    ),
    _gt(
        'Model a lbo analysis for our team',
        ['finance-pe-deal-execution'],
        'finance',
        'finance-pe-deal-execution: lbo_analysis',
    ),
    _gt(
        'Build a pitch book for our team',
        ['finance-pitchbook-production'],
        'finance',
        'finance-pitchbook-production: pitch_book',
    ),
    _gt(
        'Model a sell side advisory memo for our team',
        ['finance-pitchbook-production'],
        'finance',
        'finance-pitchbook-production: sell_side_advisory_memo',
    ),
    _gt(
        'Build a private credit memo for our team',
        ['finance-private-credit'],
        'finance',
        'finance-private-credit: private_credit_memo',
    ),
    _gt(
        'Model a credit memo for our team',
        ['finance-private-credit'],
        'finance',
        'finance-private-credit: credit_memo',
    ),
    _gt(
        'Build a quant strategy memo for our team',
        ['finance-quant-strategy'],
        'finance',
        'finance-quant-strategy: quant_strategy_memo',
    ),
    _gt(
        'Model a equity research for our team',
        ['finance-quant-strategy'],
        'finance',
        'finance-quant-strategy: equity_research',
    ),
    _gt(
        'Build a restructuring advisory memo for our team',
        ['finance-restructuring'],
        'finance',
        'finance-restructuring: restructuring_advisory_memo',
    ),
    _gt(
        'Model a recapitalization memo for our team',
        ['finance-restructuring'],
        'finance',
        'finance-restructuring: recapitalization_memo',
    ),
    _gt(
        'Build a s1 section for our team',
        ['finance-s1-section-drafting'],
        'finance',
        'finance-s1-section-drafting: s1_section',
    ),
    _gt(
        'Model a ipo readiness memo for our team',
        ['finance-s1-section-drafting'],
        'finance',
        'finance-s1-section-drafting: ipo_readiness_memo',
    ),
    _gt(
        'Build a sell side advisory memo for our team',
        ['finance-sell-side-advisory'],
        'finance',
        'finance-sell-side-advisory: sell_side_advisory_memo',
    ),
    _gt(
        'Model a ib selling memorandum for our team',
        ['finance-sell-side-advisory'],
        'finance',
        'finance-sell-side-advisory: ib_selling_memorandum',
    ),
    _gt(
        'Build a spac advisory memo for our team',
        ['finance-spac-advisory'],
        'finance',
        'finance-spac-advisory: spac_advisory_memo',
    ),
    _gt(
        'I need help with ecm-dcm work — can you handle this?',
        ['finance-spac-advisory'],
        'finance',
        'finance-spac-advisory: archetype',
    ),
    _gt(
        'Analyze a agriculture insurance memo for our team',
        ['insurance-agriculture'],
        'insurance',
        'insurance-agriculture: agriculture_insurance_memo',
    ),
    _gt(
        'Assess a broker submission package for our team',
        ['insurance-agriculture'],
        'insurance',
        'insurance-agriculture: broker_submission_package',
    ),
    _gt(
        'Analyze a cat model commentary for our team',
        ['insurance-cat-model-commentary'],
        'insurance',
        'insurance-cat-model-commentary: cat_model_commentary',
    ),
    _gt(
        'Assess a exposure analysis memo for our team',
        ['insurance-cat-model-commentary'],
        'insurance',
        'insurance-cat-model-commentary: exposure_analysis_memo',
    ),
    _gt(
        'Analyze a claims reserve analysis for our team',
        ['insurance-claims-reserve-analysis'],
        'insurance',
        'insurance-claims-reserve-analysis: claims_reserve_analysis',
    ),
    _gt(
        'Assess a loss run analysis for our team',
        ['insurance-claims-reserve-analysis'],
        'insurance',
        'insurance-claims-reserve-analysis: loss_run_analysis',
    ),
    _gt(
        'Analyze a commercial fleet memo for our team',
        ['insurance-commercial-fleet'],
        'insurance',
        'insurance-commercial-fleet: commercial_fleet_memo',
    ),
    _gt(
        'I need help with p c work — can you handle this?',
        ['insurance-commercial-fleet'],
        'insurance',
        'insurance-commercial-fleet: archetype',
    ),
    _gt(
        'Analyze a cyber insurance memo for our team',
        ['insurance-cyber'],
        'insurance',
        'insurance-cyber: cyber_insurance_memo',
    ),
    _gt(
        'Assess a incident response plan for our team',
        ['insurance-cyber'],
        'insurance',
        'insurance-cyber: incident_response_plan',
    ),
    _gt(
        'Analyze a directors officers memo for our team',
        ['insurance-directors-officers'],
        'insurance',
        'insurance-directors-officers: directors_officers_memo',
    ),
    _gt(
        'Assess a d and o application package for our team',
        ['insurance-directors-officers'],
        'insurance',
        'insurance-directors-officers: d_and_o_application_package',
    ),
    _gt(
        'Analyze a energy insurance memo for our team',
        ['insurance-energy'],
        'insurance',
        'insurance-energy: energy_insurance_memo',
    ),
    _gt(
        'I need help with p c work — can you handle this?',
        ['insurance-energy'],
        'insurance',
        'insurance-energy: archetype',
    ),
    _gt(
        'Analyze a environmental insurance memo for our team',
        ['insurance-environmental'],
        'insurance',
        'insurance-environmental: environmental_insurance_memo',
    ),
    _gt(
        'I need help with p c work — can you handle this?',
        ['insurance-environmental'],
        'insurance',
        'insurance-environmental: archetype',
    ),
    _gt(
        'Analyze a group health tpa memo for our team',
        ['insurance-group-health-tpa'],
        'insurance',
        'insurance-group-health-tpa: group_health_tpa_memo',
    ),
    _gt(
        'I need help with l h work — can you handle this?',
        ['insurance-group-health-tpa'],
        'insurance',
        'insurance-group-health-tpa: archetype',
    ),
    _gt(
        'Analyze a ils cat bond memo for our team',
        ['insurance-ils-cat-bond'],
        'insurance',
        'insurance-ils-cat-bond: ils_cat_bond_memo',
    ),
    _gt(
        'Assess a cat model commentary for our team',
        ['insurance-ils-cat-bond'],
        'insurance',
        'insurance-ils-cat-bond: cat_model_commentary',
    ),
    _gt(
        'Analyze a life settlement memo for our team',
        ['insurance-life-settlement'],
        'insurance',
        'insurance-life-settlement: life_settlement_memo',
    ),
    _gt(
        'I need help with l h work — can you handle this?',
        ['insurance-life-settlement'],
        'insurance',
        'insurance-life-settlement: archetype',
    ),
    _gt(
        'Analyze a marine insurance memo for our team',
        ['insurance-marine'],
        'insurance',
        'insurance-marine: marine_insurance_memo',
    ),
    _gt(
        'I need help with p c work — can you handle this?',
        ['insurance-marine'],
        'insurance',
        'insurance-marine: archetype',
    ),
    _gt(
        'Analyze a producer commission ops memo for our team',
        ['insurance-producer-commission-ops'],
        'insurance',
        'insurance-producer-commission-ops: producer_commission_ops_memo',
    ),
    _gt(
        'Assess a broker opinion of value for our team',
        ['insurance-producer-commission-ops'],
        'insurance',
        'insurance-producer-commission-ops: broker_opinion_of_value',
    ),
    _gt(
        'Analyze a professional liability memo for our team',
        ['insurance-professional-liability'],
        'insurance',
        'insurance-professional-liability: professional_liability_memo',
    ),
    _gt(
        'I need help with p c work — can you handle this?',
        ['insurance-professional-liability'],
        'insurance',
        'insurance-professional-liability: archetype',
    ),
    _gt(
        'Analyze a reinsurance treaty memo for our team',
        ['insurance-reinsurance-treaty-review'],
        'insurance',
        'insurance-reinsurance-treaty-review: reinsurance_treaty_memo',
    ),
    _gt(
        'Assess a retrocession placement memo for our team',
        ['insurance-reinsurance-treaty-review'],
        'insurance',
        'insurance-reinsurance-treaty-review: retrocession_placement_memo',
    ),
    _gt(
        'Analyze a workers comp memo for our team',
        ['insurance-workers-comp'],
        'insurance',
        'insurance-workers-comp: workers_comp_memo',
    ),
    _gt(
        'I need help with p c work — can you handle this?',
        ['insurance-workers-comp'],
        'insurance',
        'insurance-workers-comp: archetype',
    ),
    _gt(
        'Draft a restructuring plan memo for our team',
        ['legal-bankruptcy-counsel'],
        'legal',
        'legal-bankruptcy-counsel: restructuring_plan_memo',
    ),
    _gt(
        'Review a motion for our team',
        ['legal-bankruptcy-counsel'],
        'legal',
        'legal-bankruptcy-counsel: motion',
    ),
    _gt(
        'Draft a board pack for our team',
        ['legal-board-pack'],
        'legal',
        'legal-board-pack: board_pack',
    ),
    _gt(
        'Review a board resolution for our team',
        ['legal-board-pack'],
        'legal',
        'legal-board-pack: board_resolution',
    ),
    _gt(
        'Draft a cap table memo for our team',
        ['legal-cap-table-maintenance'],
        'legal',
        'legal-cap-table-maintenance: cap_table_memo',
    ),
    _gt(
        'Review a convertible securities memo for our team',
        ['legal-cap-table-maintenance'],
        'legal',
        'legal-cap-table-maintenance: convertible_securities_memo',
    ),
    _gt(
        'Draft a class certification memo for our team',
        ['legal-class-action'],
        'legal',
        'legal-class-action: class_certification_memo',
    ),
    _gt(
        'Review a litigation strategy memo for our team',
        ['legal-class-action'],
        'legal',
        'legal-class-action: litigation_strategy_memo',
    ),
    _gt(
        'Draft a employment agreement review for our team',
        ['legal-employment-law'],
        'legal',
        'legal-employment-law: employment_agreement_review',
    ),
    _gt(
        'Review a employment counseling memo for our team',
        ['legal-employment-law'],
        'legal',
        'legal-employment-law: employment_counseling_memo',
    ),
    _gt(
        'Draft a energy environmental memo for our team',
        ['legal-energy-environmental'],
        'legal',
        'legal-energy-environmental: energy_environmental_memo',
    ),
    _gt(
        'Review a regulatory compliance memo for our team',
        ['legal-energy-environmental'],
        'legal',
        'legal-energy-environmental: regulatory_compliance_memo',
    ),
    _gt(
        'Draft a government contracts memo for our team',
        ['legal-government-contracts'],
        'legal',
        'legal-government-contracts: government_contracts_memo',
    ),
    _gt(
        'Review a regulatory compliance memo for our team',
        ['legal-government-contracts'],
        'legal',
        'legal-government-contracts: regulatory_compliance_memo',
    ),
    _gt(
        'Draft a hsr analysis for our team',
        ['legal-hsr-filing'],
        'legal',
        'legal-hsr-filing: hsr_analysis',
    ),
    _gt(
        'Review a regulatory filing memo for our team',
        ['legal-hsr-filing'],
        'legal',
        'legal-hsr-filing: regulatory_filing_memo',
    ),
    _gt(
        'Draft a cross border ma memo for our team',
        ['legal-international-counsel'],
        'legal',
        'legal-international-counsel: cross_border_ma_memo',
    ),
    _gt(
        'Review a regulatory compliance memo for our team',
        ['legal-international-counsel'],
        'legal',
        'legal-international-counsel: regulatory_compliance_memo',
    ),
    _gt(
        'Draft a investigation timeline for our team',
        ['legal-investigation-timeline'],
        'legal',
        'legal-investigation-timeline: investigation_timeline',
    ),
    _gt(
        'Review a white collar investigation memo for our team',
        ['legal-investigation-timeline'],
        'legal',
        'legal-investigation-timeline: white_collar_investigation_memo',
    ),
    _gt(
        'Draft a due diligence for our team',
        ['legal-ma-due-diligence'],
        'legal',
        'legal-ma-due-diligence: due_diligence',
    ),
    _gt(
        'Review a contract review for our team',
        ['legal-ma-due-diligence'],
        'legal',
        'legal-ma-due-diligence: contract_review',
    ),
    _gt(
        'Draft a patent memo for our team',
        ['legal-patent-prosecution-support'],
        'legal',
        'legal-patent-prosecution-support: patent_memo',
    ),
    _gt(
        'I need help with ip work — can you handle this?',
        ['legal-patent-prosecution-support'],
        'legal',
        'legal-patent-prosecution-support: archetype',
    ),
    _gt(
        'Draft a privacy compliance program memo for our team',
        ['legal-privacy-counsel'],
        'legal',
        'legal-privacy-counsel: privacy_compliance_program_memo',
    ),
    _gt(
        'Review a dpia for our team',
        ['legal-privacy-counsel'],
        'legal',
        'legal-privacy-counsel: dpia',
    ),
    _gt(
        'Draft a lease abstract for our team',
        ['legal-real-estate-counsel'],
        'legal',
        'legal-real-estate-counsel: lease_abstract',
    ),
    _gt(
        'Review a due diligence for our team',
        ['legal-real-estate-counsel'],
        'legal',
        'legal-real-estate-counsel: due_diligence',
    ),
    _gt(
        'Draft a periodic securities report memo for our team',
        ['legal-securities-counsel'],
        'legal',
        'legal-securities-counsel: periodic_securities_report_memo',
    ),
    _gt(
        'Review a s1 section for our team',
        ['legal-securities-counsel'],
        'legal',
        'legal-securities-counsel: s1_section',
    ),
    _gt(
        'Draft a tax planning memo for our team',
        ['legal-tax-counsel'],
        'legal',
        'legal-tax-counsel: tax_planning_memo',
    ),
    _gt(
        'Review a cross border ma memo for our team',
        ['legal-tax-counsel'],
        'legal',
        'legal-tax-counsel: cross_border_ma_memo',
    ),
    _gt(
        'Draft a trial prep memo for our team',
        ['legal-trial-prep'],
        'legal',
        'legal-trial-prep: trial_prep_memo',
    ),
    _gt(
        'Review a witness examination outline for our team',
        ['legal-trial-prep'],
        'legal',
        'legal-trial-prep: witness_examination_outline',
    ),
    _gt(
        'Draft a white collar investigation memo for our team',
        ['legal-white-collar'],
        'legal',
        'legal-white-collar: white_collar_investigation_memo',
    ),
    _gt(
        'Review a investigation timeline for our team',
        ['legal-white-collar'],
        'legal',
        'legal-white-collar: investigation_timeline',
    ),
    _gt(
        'Design a brand audit for our team',
        ['marketing-brand-audit'],
        'marketing',
        'marketing-brand-audit: brand_audit',
    ),
    _gt(
        'Plan a brand guidelines doc for our team',
        ['marketing-brand-audit'],
        'marketing',
        'marketing-brand-audit: brand_guidelines_doc',
    ),
    _gt(
        'Design a creative brief for our team',
        ['marketing-creative-brief'],
        'marketing',
        'marketing-creative-brief: creative_brief',
    ),
    _gt(
        'Plan a brief for our team',
        ['marketing-creative-brief'],
        'marketing',
        'marketing-creative-brief: brief',
    ),
    _gt(
        'Design a crisis communications plan for our team',
        ['marketing-crisis-comms'],
        'marketing',
        'marketing-crisis-comms: crisis_communications_plan',
    ),
    _gt(
        'Plan a press release for our team',
        ['marketing-crisis-comms'],
        'marketing',
        'marketing-crisis-comms: press_release',
    ),
    _gt(
        'Design a pr plan for our team',
        ['marketing-pr-plan'],
        'marketing',
        'marketing-pr-plan: pr_plan',
    ),
    _gt(
        'Plan a media plan for our team',
        ['marketing-pr-plan'],
        'marketing',
        'marketing-pr-plan: media_plan',
    ),
    _gt(
        'Analyze a residential appraisal narrative for our team',
        ['residential-appraisal-narrative'],
        'residential_real_estate',
        'residential-appraisal-narrative: residential_appraisal_narrative',
    ),
    _gt(
        'I need help with listing work — can you handle this?',
        ['residential-appraisal-narrative'],
        'residential_real_estate',
        'residential-appraisal-narrative: archetype',
    ),
    _gt(
        'Analyze a foreclosure reo memo for our team',
        ['residential-foreclosure-reo'],
        'residential_real_estate',
        'residential-foreclosure-reo: foreclosure_reo_memo',
    ),
    _gt(
        'Prepare a loan modification memo for our team',
        ['residential-foreclosure-reo'],
        'residential_real_estate',
        'residential-foreclosure-reo: loan_modification_memo',
    ),
    _gt(
        'Analyze a residential inspection review for our team',
        ['residential-inspection-review'],
        'residential_real_estate',
        'residential-inspection-review: residential_inspection_review',
    ),
    _gt(
        'I need help with buyer side work — can you handle this?',
        ['residential-inspection-review'],
        'residential_real_estate',
        'residential-inspection-review: archetype',
    ),
    _gt(
        'Analyze a residential title commitment review for our team',
        ['residential-title-commitment-review'],
        'residential_real_estate',
        'residential-title-commitment-review: residential_title_commitment_review',
    ),
    _gt(
        'I need help with tx coord work — can you handle this?',
        ['residential-title-commitment-review'],
        'residential_real_estate',
        'residential-title-commitment-review: archetype',
    ),
]

ALL_GROUND_TRUTH: list[GroundTruthPair] = (
    FINANCE_GROUND_TRUTH
    + LEGAL_GROUND_TRUTH
    + INSURANCE_GROUND_TRUTH
    + CRE_GROUND_TRUTH
    + RESIDENTIAL_GROUND_TRUTH
    + MARKETING_GROUND_TRUTH
    + CONSULTING_GROUND_TRUTH
    + BUSINESS_GROUND_TRUTH
    + EXTENDED_GROUND_TRUTH
)


def industry_ground_truth(industry: str) -> list[GroundTruthPair]:
    """Pairs whose expected industry matches ``industry``."""
    return [p for p in ALL_GROUND_TRUTH if p.expected_industry == industry]
