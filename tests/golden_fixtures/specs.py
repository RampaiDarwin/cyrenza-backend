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


ALL_FIXTURES: list[tuple[str, RenderSpec]] = [
    ("cma_sea_point", CMA_SEA_POINT),
    ("simple_report", SIMPLE_REPORT),
    ("finance_memo", FINANCE_MEMO),
]
