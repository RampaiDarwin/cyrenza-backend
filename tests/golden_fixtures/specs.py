"""Canonical ``RenderSpec`` fixtures for the characterisation test
suite (T12.P4a).

Each fixture exercises a specific feature set the renderers need to
preserve byte-identically across refactors:

  * ``cma_sea_point`` — the product's canonical example. Mixed
    ``[PROV:...]`` + ``[WEB:...]`` + ``[FACT:...]`` citations, trust
    tiers, table data, web-source metadata (T12.P1). This is the
    fixture the Sea Point CMA canary test should anchor on when it
    lands.
  * ``simple_report`` — minimum-viable artifact. Legacy-path
    rendering, no citations, no tables, no charts. Guards against
    regressions on the cheap-and-cheerful free-form narrative
    path.
  * ``finance_memo`` — finance vertical. Exercises
    ``source_type=web`` with mixed trust tiers + a FACT marker
    from a knowledge-graph result (Serper answerBox style).

Adding a fixture:
  1. Append a ``(name, RenderSpec)`` pair to ``ALL_FIXTURES``.
  2. Run ``GOLDEN_UPDATE=1 pytest
     tests/test_artifact_characterisation.py`` to generate the
     expected-bytes files under ``expected/``.
  3. Review the diff on the generated files; commit when correct.
"""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec


# --- fixture 1 — canonical CMA with mixed citations ---------------

_CMA_CONTENT = """# Sea Point 3-bed CMA

## Executive Summary

Recommended listing price of R4,950,000 [PROV:c1:f-1:5] with a
floor of R4,800,000 and a ceiling of R5,100,000 [PROV:c2:f-1:6].
Based on six comparable sales in the same block over the past 90
days. Reuters reported sustained Cape Town luxury demand
[WEB:3f1c3b95dec2:reuters.com:2026-04-18]. Knowledge-graph entry
on the suburb [FACT:a1b2c3d4e5f6:google.com:knowledge_graph]
confirms average price-per-sqm at R52,000.

## Comparable Analysis

Six comps ranged from R4.6M to R5.3M. Adjustments for sea-view
variability and floor level bring the subject's midpoint to
R4.95M [PROV:c1:f-1:5].

## Risks

Rising bond rates per Bloomberg [WEB:abc123def456:bloomberg.com:2026-04-18]
may compress buyer pool. Load-shedding schedule remains a
non-price factor with 15% estimated impact [ESTIMATE].

## Sources

(Sources appendix will be auto-appended by the renderer.)
"""

_CMA_WEB_METADATA = {
    "3f1c3b95dec2": {
        "url": "https://www.reuters.com/world/africa/cape-town-luxury-2026",
        "title": "Cape Town luxury property holds firm in Q1",
        "published_at": "2026-04-15",
        "domain": "reuters.com",
    },
    "abc123def456": {
        "url": "https://www.bloomberg.com/markets/rates/za-bond-2026",
        "title": "South African bond yields tick higher on Fed pause",
        "published_at": "2026-04-16",
        "domain": "bloomberg.com",
    },
}

_CMA_SECTIONS = [
    {"heading": "Executive Summary", "order": 1},
    {"heading": "Comparable Analysis", "order": 2},
    {"heading": "Risks", "order": 3},
    {"heading": "Sources", "order": 4},
]


CMA_SEA_POINT = RenderSpec(
    title="Sea Point 3-bed CMA",
    content=_CMA_CONTENT,
    sections=_CMA_SECTIONS,
    agent_name="residential-cma",
    professional_format=True,
    web_source_metadata=_CMA_WEB_METADATA,
    table_data={
        "sheet_name": "Comparables",
        "headers": ["Address", "Sqm", "Floor", "Sold Price", "R/sqm"],
        "rows": [
            ["12 Beach Rd #801", 95, 8, "R5,100,000", "R53,684"],
            ["14 Beach Rd #702", 98, 7, "R4,950,000", "R50,510"],
            ["18 Beach Rd #501", 92, 5, "R4,600,000", "R50,000"],
            ["22 Beach Rd #905", 100, 9, "R5,300,000", "R53,000"],
            ["26 Beach Rd #604", 96, 6, "R4,870,000", "R50,729"],
            ["30 Beach Rd #1001", 94, 10, "R4,750,000", "R50,532"],
        ],
    },
)


# --- fixture 2 — minimum-viable report, no citations --------------

_SIMPLE_CONTENT = """# Quarterly Operations Review

## Overview

Operations ran within budget for the quarter. No incidents of
note. Staffing held steady at 42 FTEs.

## Findings

Utilisation was 78%. Three projects closed ahead of schedule;
one slipped by two weeks due to a vendor delay.

## Recommendations

Maintain current staffing. Revisit the slipped project's vendor
SLA at contract renewal.
"""

SIMPLE_REPORT = RenderSpec(
    title="Q1 Operations Review",
    content=_SIMPLE_CONTENT,
    sections=[
        {"heading": "Overview", "order": 1},
        {"heading": "Findings", "order": 2},
        {"heading": "Recommendations", "order": 3},
    ],
    agent_name="operations-review",
    professional_format=True,
)


# --- fixture 3 — finance vertical with FACT + mixed trust ---------

_FINANCE_CONTENT = """# Q2 Rate-Path Memo

## Summary

FOMC held rates at 5.25-5.50% [WEB:e1f2a3b4c5d6:federalreserve.gov:2026-04-18].
Answer-box consensus [FACT:deadbeefdead:federalreserve.gov:answer_box]
is two cuts by year-end. Our 10-K review
[PROV:c-filer-1:f-q1-10k:8] shows the target's net interest
margin at 3.2%.

## Market View

Bloomberg reported [WEB:bbfeed00feed:bloomberg.com:2026-04-18]
that 10-year yields rose 8bps on the release. The trade press
via CNBC [WEB:cccc00002222:cnbc.com:2026-04-18] noted the
language change was minimal.

## Positioning

Duration-neutral through Q3; revisit post-September dot plot
[ASSUMPTION: Sept FOMC holds current guidance path].
"""

_FINANCE_WEB_METADATA = {
    "e1f2a3b4c5d6": {
        "url": "https://www.federalreserve.gov/monetarypolicy/fomc_20260418.htm",
        "title": "FOMC Statement — April 18, 2026",
        "published_at": "2026-04-18",
        "domain": "federalreserve.gov",
    },
    "bbfeed00feed": {
        "url": "https://www.bloomberg.com/markets/rates/fomc-2026",
        "title": "Yields rise on FOMC hold",
        "published_at": "2026-04-18",
        "domain": "bloomberg.com",
    },
    "cccc00002222": {
        "url": "https://www.cnbc.com/2026/04/18/fed-holds.html",
        "title": "Fed's language barely changed, analysts say",
        "published_at": "2026-04-18",
        "domain": "cnbc.com",
    },
}

FINANCE_MEMO = RenderSpec(
    title="Q2 2026 Rate-Path Memo",
    content=_FINANCE_CONTENT,
    sections=[
        {"heading": "Summary", "order": 1},
        {"heading": "Market View", "order": 2},
        {"heading": "Positioning", "order": 3},
    ],
    agent_name="fpa-research",
    professional_format=True,
    web_source_metadata=_FINANCE_WEB_METADATA,
)


# --- fixture 4 — legal vertical due-diligence memo ----------------

_LEGAL_DD_CONTENT = """# M&A Due Diligence Memo — Project Aurora

## Executive Summary

Targeted acquisition of TargetCo presents three blocking-tier
issues and four major-tier issues identified across 142 reviewed
contracts [PROV:c-cm1:f-data-room:24]. The change-of-control
clause in the master customer agreement [PROV:c-msa1:f-cust-msa:8]
permits termination at counterparty option without cure. Delaware
General Corporation Law § 251 [WEB:f1e2d3c4b5a6:law.cornell.edu:2026-03-12]
governs the merger structure as currently contemplated.

## Material Findings

Contract review identified two unassignable customer agreements
representing $14.2M ARR [PROV:c-rev1:f-revenue-schedule:3]. R&W
insurance market quote [WEB:abc987def654:marsh.com:2026-04-22]
prices coverage at 3.2% of enterprise value with $7.5M retention.

## Recommended Remediation

Negotiate consent and amendment of the two customer MSAs prior
to signing. Add specific indemnity for the change-of-control
exposure. Increase R&W retention to $10M to reduce premium.
"""

_LEGAL_DD_WEB_METADATA = {
    "f1e2d3c4b5a6": {
        "url": "https://www.law.cornell.edu/uscode/delaware/section-251",
        "title": "DGCL § 251 — Merger or consolidation of domestic corporations",
        "published_at": "2026-03-12",
        "domain": "law.cornell.edu",
    },
    "abc987def654": {
        "url": "https://www.marsh.com/insights/ma-rwi-pricing-2026",
        "title": "R&W Insurance Pricing Index — Q1 2026",
        "published_at": "2026-04-22",
        "domain": "marsh.com",
    },
}

LEGAL_DD_MEMO = RenderSpec(
    title="Project Aurora — M&A Due Diligence Memo",
    content=_LEGAL_DD_CONTENT,
    sections=[
        {"heading": "Executive Summary", "order": 1},
        {"heading": "Material Findings", "order": 2},
        {"heading": "Recommended Remediation", "order": 3},
    ],
    agent_name="legal-ma-due-diligence",
    professional_format=True,
    web_source_metadata=_LEGAL_DD_WEB_METADATA,
)


# --- fixture 5 — insurance vertical coverage opinion --------------

_INSURANCE_OPINION_CONTENT = """# Coverage Opinion — Hurricane Beryl Loss

## Coverage Determination

Property loss at the insured's Tampa facility falls within the
all-risk grant of policy form CP-1030 [PROV:c-pol1:f-policy-form:12].
Anti-concurrent-causation clause [PROV:c-acc1:f-policy-form:14]
applies. NFIP separate flood policy [PROV:c-nfip1:f-flood-policy:1]
covers ground-water inundation.

## Exclusion Analysis

Wind exclusion not invoked: NHC track confirms sustained wind
speeds at the location exceeded named-storm threshold
[WEB:nh1c1c1c1c1c:nhc.noaa.gov:2026-09-15]. Florida § 627.428
[WEB:fl627428000:flsenate.gov:2026-01-01] governs the prompt-
payment timeline.

## Reserve Recommendation

Initial reserve of $4.2M (case + $850k ALAE) per the methodology
in our reserve manual. Trigger for re-evaluation at 60-day mark
or upon receipt of contractor estimate, whichever first.
"""

_INSURANCE_OPINION_WEB_METADATA = {
    "nh1c1c1c1c1c": {
        "url": "https://www.nhc.noaa.gov/data/tcr/AL022026_Beryl.pdf",
        "title": "NHC Tropical Cyclone Report — Hurricane Beryl",
        "published_at": "2026-09-15",
        "domain": "nhc.noaa.gov",
    },
    "fl627428000": {
        "url": "https://www.flsenate.gov/Laws/Statutes/2026/627.428",
        "title": "Florida Statutes § 627.428 — Attorney's fees",
        "published_at": "2026-01-01",
        "domain": "flsenate.gov",
    },
}

INSURANCE_COVERAGE_OPINION = RenderSpec(
    title="Hurricane Beryl Coverage Opinion",
    content=_INSURANCE_OPINION_CONTENT,
    sections=[
        {"heading": "Coverage Determination", "order": 1},
        {"heading": "Exclusion Analysis", "order": 2},
        {"heading": "Reserve Recommendation", "order": 3},
    ],
    agent_name="insurance-coverage-opinion",
    professional_format=True,
    web_source_metadata=_INSURANCE_OPINION_WEB_METADATA,
)


# --- fixture 6 — CRE vertical underwriting memo -------------------

_CRE_UW_CONTENT = """# Investment Committee Memo — 1200 Market St

## Recommendation

Approve acquisition at $48.5M ($385/sf going-in) under the terms
described below. Unleveraged Year-1 yield 5.8%; stabilized
unleveraged yield 7.1%; leveraged IRR 18.4% over 5-year hold.
Cap rate of 5.85% sourced from 4 submarket comparables in past
9 months [PROV:c-comps:f-comp-set:2].

## Underwriting Summary

Going-in NOI of $2.84M based on T-12 actuals [PROV:c-noi:f-t12-pl:1]
adjusted for stabilized vacancy of 6%. Top-5 tenant concentration
at 42% of base rent with WALE of 5.7 years. Treasury reference
rate 4.45% [WEB:t10y2026:treasury.gov:2026-04-18] supports the
exit cap of 6.10% (+25 bps spread to entry).

## Risk Disclosure

Concentration risk to anchor tenant (28% of NOI). Roll-down risk
on two below-market leases expiring in 2027. Refinance assumption
of 5.5% in Year 5 stress-tested up to 7.0% — yields breakeven IRR
above hurdle.
"""

_CRE_UW_WEB_METADATA = {
    "t10y2026": {
        "url": "https://www.treasury.gov/resource-center/data-chart-center/interest-rates/Pages/TextView.aspx?data=yield",
        "title": "U.S. Treasury Yield Curve — April 2026",
        "published_at": "2026-04-18",
        "domain": "treasury.gov",
    },
}

CRE_UNDERWRITING_MEMO = RenderSpec(
    title="1200 Market Street — IC Memo",
    content=_CRE_UW_CONTENT,
    sections=[
        {"heading": "Recommendation", "order": 1},
        {"heading": "Underwriting Summary", "order": 2},
        {"heading": "Risk Disclosure", "order": 3},
    ],
    agent_name="cre-investment-memo",
    professional_format=True,
    web_source_metadata=_CRE_UW_WEB_METADATA,
)


# --- fixture 7 — consulting vertical case-team brief --------------

_CONSULTING_BRIEF_CONTENT = """# Case Team Brief — Atlas Growth Strategy

## Hypothesis

Atlas can capture 18-22% incremental ARR over 24 months by
prioritizing mid-market expansion in the EU and DACH regions
[PROV:c-mkt:f-market-research:5]. Triangulation across top-down
sizing (TAM 12.4B EUR × 14% serviceable × 18% obtainable share)
and bottom-up build (3,400 target accounts × 18% conversion)
converges to $214M-$278M ARR opportunity.

## Workstream Structure

Three workstreams over 14 weeks: (1) Market Intelligence — primary
research with 35 expert interviews via GLG [PROV:c-experts:f-expert-list:2];
(2) Pricing Strategy — value-based pricing analysis using EVC and
conjoint methodology; (3) GTM Operating Model — sales coverage,
partner ecosystem, channel motion design [WEB:gtm26ms:mckinsey.com:2026-03-22].

## Deliverable Plan

Two interim readouts (Week 4, Week 9) and final IC pack (Week 14).
Pyramid-principle structure: SCQA framing per page; named owner
+ recommendation + supporting evidence per slide.
"""

_CONSULTING_BRIEF_WEB_METADATA = {
    "gtm26ms": {
        "url": "https://www.mckinsey.com/industries/technology/insights/b2b-gtm-2026",
        "title": "B2B GTM benchmarks — McKinsey 2026 study",
        "published_at": "2026-03-22",
        "domain": "mckinsey.com",
    },
}

CONSULTING_CASE_BRIEF = RenderSpec(
    title="Atlas Growth Strategy — Case Team Brief",
    content=_CONSULTING_BRIEF_CONTENT,
    sections=[
        {"heading": "Hypothesis", "order": 1},
        {"heading": "Workstream Structure", "order": 2},
        {"heading": "Deliverable Plan", "order": 3},
    ],
    agent_name="consulting-case-team-brief",
    professional_format=True,
    web_source_metadata=_CONSULTING_BRIEF_WEB_METADATA,
)


# --- fixture 8 — business vertical ops process narrative ----------

_BUSINESS_PROCESS_CONTENT = """# Process Improvement Memo — Order-to-Cash Cycle

## Current State

Order-to-cash cycle averages 47 days against industry benchmark
of 32 days [WEB:apqc26otc:apqc.org:2026-02-14]. Root cause analysis
across 240 sampled transactions [PROV:c-otc:f-transaction-log:1]
identifies four bottlenecks: (1) credit-approval latency;
(2) order-entry rework; (3) shipment-confirmation delay; (4) AR
collections cycle.

## Recommended Interventions

Adopt Lean DMAIC for credit-approval workflow. Implement
straight-through processing for orders meeting auto-approval
criteria (estimated 68% of transactions). Deploy automated
shipment-confirmation via EDI integration. Restructure AR
collections cadence with risk-based segmentation
[FACT:apqc26bench:apqc.org:knowledge_graph].

## Expected Impact

Cycle-time reduction from 47 to 34 days within 9 months. NPV
of working-capital release at $4.2M based on $480M annual revenue
× 13-day reduction × 8% cost of capital. Risk-adjusted savings
$3.4M after 20% leakage haircut.
"""

_BUSINESS_PROCESS_WEB_METADATA = {
    "apqc26otc": {
        "url": "https://www.apqc.org/benchmarks/order-to-cash-2026",
        "title": "APQC Open Standards Benchmarks — Order-to-Cash 2026",
        "published_at": "2026-02-14",
        "domain": "apqc.org",
    },
}

BUSINESS_PROCESS_NARRATIVE = RenderSpec(
    title="Order-to-Cash Process Improvement Memo",
    content=_BUSINESS_PROCESS_CONTENT,
    sections=[
        {"heading": "Current State", "order": 1},
        {"heading": "Recommended Interventions", "order": 2},
        {"heading": "Expected Impact", "order": 3},
    ],
    agent_name="business-process-improvement",
    professional_format=True,
    web_source_metadata=_BUSINESS_PROCESS_WEB_METADATA,
)


# --- fixture 9 — marketing vertical campaign brief ----------------

_MARKETING_BRIEF_CONTENT = """# Q3 Campaign Brief — Apex SaaS Mid-Market Expansion

## Campaign Objective

Drive $8.4M new-pipeline ARR from US mid-market segment
(200-1,000 employees) over Q3 2026. Per-segment LTV/CAC target
4.5x with payback under 14 months [PROV:c-cac:f-historical-cac:1].

## Channel Strategy

Per-channel allocation grounded in MTA marginal-ROI from prior
4-quarter MMM run [PROV:c-mmm:f-mmm-output:3]: LinkedIn ABM 38%
($1.6M); paid-search 22% ($928k); content syndication 18%
($760k); per-vertical webinar series 12% ($507k); per-segment
podcast sponsorship 10% ($422k). All targets validated against
incrementality test holdout designed at 80% statistical power
[WEB:mmm26gt:gartner.com:2026-04-08].

## Measurement Framework

Per-channel scorecard: CAC + per-cohort LTV + per-channel
marginal-ROI + per-segment payback. Anomaly detection on per-
channel CAC at +2σ from baseline triggers reallocation review.
GA4 + Adobe Analytics + Segment CDP feeding per-stakeholder
dashboard at per-week cadence.
"""

_MARKETING_BRIEF_WEB_METADATA = {
    "mmm26gt": {
        "url": "https://www.gartner.com/en/marketing/insights/mmm-2026",
        "title": "Marketing Mix Modeling Benchmarks 2026",
        "published_at": "2026-04-08",
        "domain": "gartner.com",
    },
}

MARKETING_CAMPAIGN_BRIEF = RenderSpec(
    title="Apex SaaS Q3 Mid-Market Campaign Brief",
    content=_MARKETING_BRIEF_CONTENT,
    sections=[
        {"heading": "Campaign Objective", "order": 1},
        {"heading": "Channel Strategy", "order": 2},
        {"heading": "Measurement Framework", "order": 3},
    ],
    agent_name="marketing-campaign-brief",
    professional_format=True,
    web_source_metadata=_MARKETING_BRIEF_WEB_METADATA,
)


ALL_FIXTURES: list[tuple[str, RenderSpec]] = [
    ("cma_sea_point", CMA_SEA_POINT),
    ("simple_report", SIMPLE_REPORT),
    ("finance_memo", FINANCE_MEMO),
    ("legal_dd_memo", LEGAL_DD_MEMO),
    ("insurance_coverage_opinion", INSURANCE_COVERAGE_OPINION),
    ("cre_underwriting_memo", CRE_UNDERWRITING_MEMO),
    ("consulting_case_brief", CONSULTING_CASE_BRIEF),
    ("business_process_narrative", BUSINESS_PROCESS_NARRATIVE),
    ("marketing_campaign_brief", MARKETING_CAMPAIGN_BRIEF),
]
