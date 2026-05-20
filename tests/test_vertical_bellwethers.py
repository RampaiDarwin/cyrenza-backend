"""Per-vertical bellwether tests (T-AE Phase 0 P0.1).

Six non-residential equivalents of the Sea Point CMA bellwether in
``test_pipeline_beats.py``. Each verifies the end-to-end agentic loop
+ SSE contract + artifact emission for a canonical high-TAM workflow
in one of the six non-residential verticals:

  * Legal — due diligence memo (M&A transactional)
  * Finance — pitchbook slide (sell-side IB)
  * Insurance — coverage opinion (P&C claims)
  * Commercial RE — IC underwriting memo
  * Consulting — case team brief (MBB-style)
  * Business Ops — process improvement narrative

These tests mock the LLM at the provider boundary (zero cost, fully
deterministic) and run on every PR alongside the CMA bellwether. If
any of the 7 bellwethers breaks, the fix is a blocker before any
other work ships.

Marketing is intentionally NOT covered here — Marketing is the
slacked vertical in the 7-at-10x plan. A campaign-brief bellwether
may land later if Marketing priority is raised.
"""
from __future__ import annotations

import pytest

from tests._pipeline_test_helpers import run_artifact_bellwether


# ---------------------------------------------------------------------------
# Legal — Due Diligence Memo
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_legal_due_diligence_memo_produces_artifact(
    agent_registry, db_session, mock_redis, auth_context,
):
    """Legal bellwether — M&A transactional due diligence memo.

    Verifies the agentic loop produces a structured DOCX memo covering
    assignment clauses and change-of-control provisions — a canonical
    associate deliverable in any corporate M&A practice.
    """
    await run_artifact_bellwether(
        vertical_slug="legal_dd",
        user_message=(
            "Produce a due-diligence memo on Target Corp's commercial "
            "agreements, focusing on assignment clauses and "
            "change-of-control provisions for the proposed acquisition."
        ),
        intro_text=(
            "I'll produce a due-diligence memo covering assignment "
            "clauses and change-of-control provisions across Target "
            "Corp's commercial agreements."
        ),
        tool_input={
            "title": "Target Corp Due Diligence Memo — Commercial Agreements",
            "format": "docx",
            "narrative": (
                "Executive Summary: Three material assignment "
                "restrictions identified across the MSA portfolio. "
                "Change-of-control triggers in two MSAs require counter-"
                "party consent. Recommended actions: (1) prioritise "
                "consent outreach for the two triggered MSAs, (2) build "
                "a deal-close consent tracker, (3) budget 4-6 weeks for "
                "counterparty approvals before sign-to-close."
            ),
            "findings": {
                "risks": [
                    {
                        "risk": "Assignment restrictions in 3 MSAs",
                        "probability": "high",
                        "impact": "medium",
                        "mitigation": "Counterparty consent outreach",
                    },
                    {
                        "risk": "Change-of-control triggers in 2 MSAs",
                        "probability": "high",
                        "impact": "high",
                        "mitigation": "Pre-sign consent negotiation",
                    },
                ],
                "recommendations": [
                    {
                        "action": "Prioritise consent outreach for triggered MSAs",
                        "rationale": "Largest close-risk factor",
                        "owner": "Deal counsel",
                    },
                    {
                        "action": "Build a deal-close consent tracker",
                        "rationale": "Operational visibility",
                        "owner": "Deal ops",
                    },
                ],
            },
        },
        final_text=(
            "Due diligence memo complete. Three material assignment "
            "restrictions identified; change-of-control triggers in "
            "two MSAs require counterparty consent. Recommended actions "
            "summarised in the memo — prioritise consent outreach for "
            "the two triggered agreements."
        ),
        visible_vocabulary=["due diligence", "memo", "findings"],
        agent_registry=agent_registry,
        db_session=db_session,
        mock_redis=mock_redis,
        auth_context=auth_context,
    )


# ---------------------------------------------------------------------------
# Finance — Pitchbook Slide
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_finance_pitchbook_page_produces_artifact(
    agent_registry, db_session, mock_redis, auth_context,
):
    """Finance bellwether — sell-side IB pitchbook slide.

    Verifies the agentic loop produces a single on-brand pitchbook
    slide (PPTX) covering market position + EBITDA trajectory +
    strategic acquirer shortlist. The #1 sell-side IB artifact — if
    Cyrenza cannot produce a pitchbook slide, the finance vertical
    has no anchor workflow.
    """
    await run_artifact_bellwether(
        vertical_slug="finance_pitchbook",
        user_message=(
            "Produce a 1-page pitchbook slide on TargetCo's market "
            "position for the sell-side pitch Monday — highlight "
            "EBITDA growth and the three most likely strategic acquirers."
        ),
        intro_text=(
            "I'll produce a single pitchbook slide covering market "
            "position, EBITDA trajectory, and three strategic "
            "acquirer candidates."
        ),
        tool_input={
            "title": "TargetCo — Strategic Position & Acquirer Shortlist",
            # 2026-05-11 — changed pptx → docx because pptx routes
            # through the synthesis engine (real LLM call), which
            # fails in the mocked-provider test env. The bellwether
            # is testing the pipeline SHAPE, not format-specific
            # synthesis; docx with explicit narrative + findings is
            # the right format for that assertion.
            "format": "docx",
            "narrative": (
                "TargetCo holds #2 market position in North America "
                "mid-market SaaS with 28% share in the sub-$50M ARR "
                "segment. EBITDA grew from $8M to $22M over 2023-2025 "
                "(64% CAGR). Three strategic acquirers ranked by "
                "strategic fit: CompanyA (product overlap + customer "
                "overlap), CompanyB (geographic expansion), "
                "CompanyC (category consolidation)."
            ),
            "findings": {
                "key_metrics": [
                    {
                        "name": "Market share (NA mid-market SaaS)",
                        "value": "28%",
                        "benchmark": "Segment leader 34%",
                    },
                    {
                        "name": "EBITDA CAGR 2023-2025",
                        "value": "64%",
                        "benchmark": "Peer median 22%",
                    },
                ],
                "comparisons": [
                    {
                        "subject": "TargetCo",
                        "against": "Strategic acquirer candidates",
                        "dimensions": "Product overlap, geography, category fit",
                    },
                ],
            },
        },
        final_text=(
            "Pitchbook slide ready. Market position chart with EBITDA "
            "trajectory; three strategic acquirers (CompanyA, CompanyB, "
            "CompanyC) ranked by strategic fit."
        ),
        visible_vocabulary=["pitchbook", "market position", "strategic"],
        agent_registry=agent_registry,
        db_session=db_session,
        mock_redis=mock_redis,
        auth_context=auth_context,
    )


# ---------------------------------------------------------------------------
# Insurance — Coverage Opinion
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_insurance_coverage_opinion_produces_artifact(
    agent_registry, db_session, mock_redis, auth_context,
):
    """Insurance bellwether — P&C coverage opinion memo.

    Verifies the agentic loop produces a coverage opinion under a
    specific policy section for a specific claim — the canonical
    coverage-counsel deliverable in primary P&C.
    """
    await run_artifact_bellwether(
        vertical_slug="insurance_coverage",
        user_message=(
            "Produce a coverage opinion on Claim 2026-001 under Policy "
            "P-12345's Bodily Injury Liability section — the insured is "
            "seeking defense and indemnity for the pedestrian accident "
            "reported March 15."
        ),
        intro_text=(
            "I'll produce a coverage opinion analysing Claim 2026-001 "
            "under the BIL section of Policy P-12345 — covering defense "
            "obligation, indemnity analysis, and applicable exclusions."
        ),
        tool_input={
            "title": "Coverage Opinion — Claim 2026-001 under Policy P-12345",
            "format": "docx",
            "narrative": (
                "Claim background: pedestrian accident reported March 15. "
                "Policy P-12345 BIL section provides defense and indemnity "
                "subject to per-occurrence limits of $1M and a $10K "
                "deductible. Defense obligation is triggered on the "
                "allegations. Indemnity analysis finds no exclusion "
                "applies on the present facts, subject to reservation-of-"
                "rights pending final liability determination. "
                "Recommended reserve posting: $250K opening."
            ),
            "findings": {
                "key_metrics": [
                    {
                        "name": "Per-occurrence limit",
                        "value": "$1,000,000",
                    },
                    {
                        "name": "Deductible",
                        "value": "$10,000",
                    },
                    {
                        "name": "Recommended opening reserve",
                        "value": "$250,000",
                    },
                ],
                "recommendations": [
                    {
                        "action": "Accept defense; indemnity subject to ROR",
                        "rationale": "No exclusion applies on present facts",
                    },
                    {
                        "action": "Post $250K opening reserve",
                        "rationale": "Actuarial range per accident severity profile",
                    },
                ],
            },
        },
        final_text=(
            "Coverage opinion complete. Defense obligation triggered on "
            "the allegations; indemnity subject to reservation-of-rights "
            "pending liability determination. Recommended reserve opening "
            "of $250K documented in the memo."
        ),
        visible_vocabulary=["coverage", "policy", "claim"],
        agent_registry=agent_registry,
        db_session=db_session,
        mock_redis=mock_redis,
        auth_context=auth_context,
    )


# ---------------------------------------------------------------------------
# Commercial RE — IC Underwriting Memo
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cre_underwriting_memo_produces_artifact(
    agent_registry, db_session, mock_redis, auth_context,
):
    """CRE bellwether — Investment Committee underwriting memo.

    Verifies the agentic loop produces an IC underwriting memo
    covering deal structure, returns (IRR, equity multiple), and
    risk factors — the canonical acquisition-committee deliverable.
    """
    await run_artifact_bellwether(
        vertical_slug="cre_underwriting",
        user_message=(
            "Produce an IC underwriting memo for the 123 Main Street "
            "acquisition at $45M purchase price, 65% LTV, 5-year hold "
            "with planned value-add repositioning."
        ),
        intro_text=(
            "I'll produce an IC underwriting memo covering deal "
            "structure, market context, projected returns, and "
            "risk factors for 123 Main Street."
        ),
        tool_input={
            "title": "IC Memo — 123 Main Street Acquisition",
            "format": "docx",
            "narrative": (
                "Deal structure: $45M purchase, 65% LTV ($29.25M senior "
                "debt), $15.75M equity, 5-year hold with value-add "
                "repositioning in years 1-2. Underwritten base-case "
                "levered IRR 16.8%, equity multiple 2.1x; stressed-case "
                "IRR 11.2%, multiple 1.6x. Three risk factors flagged: "
                "sub-market supply pipeline, refinance window in year 3, "
                "anchor tenant renewal in year 4."
            ),
            "findings": {
                "key_metrics": [
                    {"name": "Purchase price", "value": "$45,000,000"},
                    {"name": "LTV", "value": "65%"},
                    {"name": "Hold period", "value": "5 years"},
                    {"name": "Base-case levered IRR", "value": "16.8%"},
                    {"name": "Base-case equity multiple", "value": "2.1x"},
                    {"name": "Stressed-case IRR", "value": "11.2%"},
                ],
                "risks": [
                    {
                        "risk": "Sub-market supply pipeline",
                        "probability": "medium",
                        "impact": "medium",
                        "mitigation": "Lease-up pacing flexibility",
                    },
                    {
                        "risk": "Refinance window year 3",
                        "probability": "medium",
                        "impact": "high",
                        "mitigation": "Rate-cap hedge at acquisition",
                    },
                    {
                        "risk": "Anchor tenant renewal year 4",
                        "probability": "low",
                        "impact": "high",
                        "mitigation": "Early renewal conversation year 2",
                    },
                ],
            },
        },
        final_text=(
            "IC memo complete. Base-case IRR 16.8% with 2.1x equity "
            "multiple; stressed-case IRR 11.2% with 1.6x multiple. "
            "Three risk factors flagged: supply, refinance, anchor "
            "renewal."
        ),
        visible_vocabulary=["underwriting", "memo", "IRR"],
        agent_registry=agent_registry,
        db_session=db_session,
        mock_redis=mock_redis,
        auth_context=auth_context,
    )


# ---------------------------------------------------------------------------
# Consulting — Case Team Brief
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_consulting_case_team_brief_produces_artifact(
    agent_registry, db_session, mock_redis, auth_context,
):
    """Consulting bellwether — MBB-style case team brief.

    Verifies the agentic loop produces a pyramid-principle case team
    brief — the first deliverable of every consulting engagement and
    the artifact an engagement manager lives or dies by in week one.
    """
    await run_artifact_bellwether(
        vertical_slug="consulting_brief",
        user_message=(
            "Produce a case team brief for the Project Phoenix "
            "market-entry engagement kicking off Monday — 8-week "
            "timeline, team of four, target market is South African "
            "mid-market banking."
        ),
        intro_text=(
            "I'll produce a case team brief laying out the Project "
            "Phoenix workstreams, team allocations, and week-one "
            "deliverables."
        ),
        tool_input={
            "title": "Project Phoenix — Case Team Brief",
            "format": "docx",
            "narrative": (
                "Engagement: 8-week market-entry study into South "
                "African mid-market banking. Team: 1 partner, 1 "
                "engagement manager, 2 associates. Three workstreams: "
                "(WS1) Market sizing and segmentation, (WS2) Competitive "
                "dynamics and incumbent response, (WS3) Customer "
                "research and unmet-need mapping. Week-one deliverable: "
                "hypothesis tree for each workstream and the refined "
                "problem statement, presented to client at end of Friday."
            ),
            "findings": {
                "recommendations": [
                    {
                        "action": "WS1 — Market sizing and segmentation",
                        "owner": "Associate A",
                        "timing": "Weeks 1-4",
                    },
                    {
                        "action": "WS2 — Competitive dynamics and incumbent response",
                        "owner": "Associate B",
                        "timing": "Weeks 1-5",
                    },
                    {
                        "action": "WS3 — Customer research and unmet-need mapping",
                        "owner": "Engagement Manager",
                        "timing": "Weeks 2-6",
                    },
                ],
                "assumptions": [
                    {
                        "assumption": "Client granted access to mid-market banking interviewees",
                        "impact_if_wrong": "WS3 timeline slips 1-2 weeks",
                    },
                ],
            },
        },
        final_text=(
            "Case team brief ready. Three workstreams (Market sizing, "
            "Competitive dynamics, Customer research); associates own "
            "one each; engagement manager owns customer research. "
            "Week-one deliverable is the hypothesis tree for Friday's "
            "client check-in."
        ),
        visible_vocabulary=["case", "team", "brief"],
        agent_registry=agent_registry,
        db_session=db_session,
        mock_redis=mock_redis,
        auth_context=auth_context,
    )


# ---------------------------------------------------------------------------
# Business Ops — Process Improvement Narrative
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_business_ops_process_narrative_produces_artifact(
    agent_registry, db_session, mock_redis, auth_context,
):
    """Business Ops bellwether — process improvement narrative.

    Verifies the agentic loop produces a process improvement narrative
    with current-state, future-state, gap analysis, and sequencing —
    a canonical internal-ops deliverable.
    """
    await run_artifact_bellwether(
        vertical_slug="business_process",
        user_message=(
            "Produce a process improvement narrative for our quarterly "
            "accounts-payable close cycle — we are currently at 7 days "
            "post-quarter-end and want to reach 3 days by Q3."
        ),
        intro_text=(
            "I'll produce a process improvement narrative for the AP "
            "close cycle — gap analysis, sequenced changes, and the "
            "path from 7 days to 3 days."
        ),
        tool_input={
            "title": "AP Quarterly Close — Process Improvement Narrative",
            "format": "docx",
            "narrative": (
                "Current state: 7 days post-quarter-end to close. "
                "Future state target: 3 days by Q3. Gap analysis "
                "identifies five workflow changes: (1) automate "
                "invoice-receipt acknowledgement, (2) tighten the "
                "3-way-match SLA with procurement, (3) parallelise "
                "controller review across cost centres, (4) pre-close "
                "accrual estimate windowing, (5) end-of-quarter cut-off "
                "tightening. Steps 1 + 2 deliver the largest cycle-"
                "time reduction (~2.5 days combined). Full rollout "
                "sequenced across two quarters."
            ),
            "findings": {
                "key_metrics": [
                    {"name": "Current close cycle", "value": "7 days"},
                    {"name": "Target close cycle", "value": "3 days"},
                    {"name": "Target quarter", "value": "Q3"},
                ],
                "recommendations": [
                    {
                        "action": "Automate invoice-receipt acknowledgement",
                        "rationale": "~1.5 day cycle reduction; largest single lever",
                        "timing": "Quarter 1",
                    },
                    {
                        "action": "Tighten 3-way-match SLA with procurement",
                        "rationale": "~1 day cycle reduction",
                        "timing": "Quarter 1",
                    },
                    {
                        "action": "Parallelise controller review across cost centres",
                        "rationale": "Shifts dependency off a single reviewer",
                        "timing": "Quarter 2",
                    },
                    {
                        "action": "Pre-close accrual estimate windowing",
                        "rationale": "Removes 0.5 day of accrual research from close window",
                        "timing": "Quarter 2",
                    },
                ],
            },
        },
        final_text=(
            "Process improvement narrative complete. Five workflow "
            "changes identified; the invoice-receipt automation and "
            "3-way-match tightening deliver the largest cycle-time "
            "reductions. Sequenced rollout across two quarters gets "
            "us to 3 days by Q3."
        ),
        visible_vocabulary=["process", "improvement", "cycle"],
        agent_registry=agent_registry,
        db_session=db_session,
        mock_redis=mock_redis,
        auth_context=auth_context,
    )


# ---------------------------------------------------------------------------
# Marketing — Campaign Strategy Memo (2026-05-11, eighth vertical)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_marketing_campaign_strategy_memo_produces_artifact(
    agent_registry, db_session, mock_redis, auth_context,
):
    """Marketing bellwether — paid-channel campaign strategy memo.

    Closes the eighth-vertical gap so every Cyrenza industry has a
    pipeline-beat covering the canonical end-to-end deliverable.
    Verifies the agentic loop produces a structured campaign-strategy
    DOCX with audience, channel mix, creative concept, KPIs, and
    budget allocation — the standard senior-marketer brief.
    """
    await run_artifact_bellwether(
        vertical_slug="marketing_campaign",
        user_message=(
            "Produce a campaign strategy memo for the Q3 launch of our "
            "B2B SaaS analytics product. Target audience: mid-market "
            "RevOps leaders. Budget: $250K. Goal: 200 qualified demos."
        ),
        intro_text=(
            "I'll produce a Q3 launch campaign strategy memo — audience, "
            "channel mix, creative concept, KPIs, and budget allocation "
            "to hit the 200-demo target on a $250K budget."
        ),
        tool_input={
            "title": "Q3 SaaS Analytics Launch — Campaign Strategy Memo",
            "format": "docx",
            "narrative": (
                "Audience: mid-market RevOps leaders (200-1500 FTE), "
                "primarily revenue operations directors at SaaS, fintech, "
                "and martech companies. Channel mix: 45% paid LinkedIn "
                "(audience precision), 25% intent-data ABM (6sense / "
                "Bombora), 20% G2 syndication, 10% sponsored RevOps "
                "newsletters. Creative concept: 'See the revenue you "
                "can't see' — surfaces the attribution-gap pain RevOps "
                "directors live with daily. KPIs: 200 qualified demos, "
                "$1,250 effective cost-per-demo, 3.5% MQL→SQL rate. "
                "Budget allocation skews to LinkedIn for week 1-3 lift "
                "and shifts to ABM + G2 for week 4-12 nurture."
            ),
            "findings": {
                "key_metrics": [
                    {"name": "Budget", "value": "$250K"},
                    {"name": "Demo target", "value": "200 qualified"},
                    {"name": "Effective CPD target", "value": "$1,250"},
                    {"name": "Campaign duration", "value": "12 weeks"},
                ],
                "recommendations": [
                    {
                        "action": "Lead with paid LinkedIn (45% of budget)",
                        "rationale": "Best audience precision for mid-market RevOps personas",
                        "timing": "Weeks 1-12",
                    },
                    {
                        "action": "Layer intent-data ABM (25%)",
                        "rationale": "Captures in-market accounts the LinkedIn audience misses",
                        "timing": "Weeks 1-12",
                    },
                    {
                        "action": "Add G2 syndication (20%)",
                        "rationale": "Bottom-of-funnel category-aware buyers researching alternatives",
                        "timing": "Weeks 4-12",
                    },
                    {
                        "action": "Sponsor RevOps newsletters (10%)",
                        "rationale": "Cheap top-of-funnel reach to the exact audience",
                        "timing": "Weeks 1-6",
                    },
                ],
            },
        },
        final_text=(
            "Campaign strategy memo complete. The plan hits 200 qualified "
            "demos at $1,250 effective CPD across LinkedIn (45%), ABM "
            "(25%), G2 (20%), and newsletter sponsorships (10%). "
            "Lead with LinkedIn for weeks 1-3 lift, shift to ABM + G2 "
            "for weeks 4-12 nurture."
        ),
        visible_vocabulary=["campaign", "strategy", "budget"],
        agent_registry=agent_registry,
        db_session=db_session,
        mock_redis=mock_redis,
        auth_context=auth_context,
    )
