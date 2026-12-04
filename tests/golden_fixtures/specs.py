"""Canonical ``RenderSpec`` fixtures for renderer characterisation."""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec

_CRE_VALUATION_CONTENT = """# Atlantic Quarter CRE Valuation

## Executive Summary

Recommended value of R185,000,000 [PROV:c1:f-1:5] with a
downside value of R168,000,000 and an upside value of R198,000,000
[PROV:c2:f-1:6]. The conclusion reconciles income capitalization
and comparable commercial transactions. Reuters reported sustained Cape
Town office demand
[WEB:3f1c3b95dec2:reuters.com:2026-04-18]. Knowledge-graph entry
on the submarket [FACT:a1b2c3d4e5f6:google.com:knowledge_graph]
confirms recent transaction activity.

## Comparable Analysis

Six office and mixed-use transactions ranged from R17,500 to R22,000
per square metre. Adjustments for tenancy, condition, and location support
the reconciled value [PROV:c1:f-1:5].

## Risks

Rising bond rates per Bloomberg [WEB:abc123def456:bloomberg.com:2026-04-18]
may expand cap rates. Lease rollover and capital expenditure remain
material valuation risks [ESTIMATE].

## Sources

(Sources appendix will be auto-appended by the renderer.)
"""

_CRE_VALUATION_WEB_METADATA = {
    "3f1c3b95dec2": {
        "url": "https://www.reuters.com/world/africa/cape-town-luxury-2026",
        "title": "Cape Town commercial property holds firm in Q1",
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

CRE_VALUATION = RenderSpec(
    title="Atlantic Quarter CRE Valuation",
    content=_CRE_VALUATION_CONTENT,
    sections=[
        {"heading": "Executive Summary", "order": 1},
        {"heading": "Comparable Analysis", "order": 2},
        {"heading": "Risks", "order": 3},
        {"heading": "Sources", "order": 4},
    ],
    agent_name="cre-market-advisory",
    professional_format=True,
    web_source_metadata=_CRE_VALUATION_WEB_METADATA,
    table_data={
        "sheet_name": "Transactions",
        "headers": ["Property", "GLA sqm", "Occupancy", "Sale Price", "R/sqm"],
        "rows": [
            ["Harbour House", 8800, "94%", "R176,000,000", "R20,000"],
            ["Dockside Centre", 10200, "89%", "R183,600,000", "R18,000"],
            ["Foundry Works", 7900, "96%", "R165,900,000", "R21,000"],
            ["Green Point Place", 11000, "92%", "R214,500,000", "R19,500"],
            ["The Exchange", 9400, "90%", "R169,200,000", "R18,000"],
            ["Portside Annex", 9700, "95%", "R203,700,000", "R21,000"],
        ],
    },
)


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
    agent_name="cre-operations-review",
    professional_format=True,
)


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


ALL_FIXTURES: list[tuple[str, RenderSpec]] = [
    ("cre_valuation", CRE_VALUATION),
    ("simple_report", SIMPLE_REPORT),
    ("cre_underwriting_memo", CRE_UNDERWRITING_MEMO),
]
