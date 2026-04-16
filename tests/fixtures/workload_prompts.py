"""Curated workload for the nightly artifact-synthesis benchmark.

48 representative `(artifact_type, audience)` specs — 6 per industry
across the 8 industries (Legal, Finance, Insurance, CRE, Residential RE,
Consulting, Marketing, Business Operations). Phase 7 Stage 5 grew this
from 9 to 48 so the nightly benchmark stratifies quality across the full
matrix, not just one cell per industry.

Nightly cost envelope: ~48 cells × ~$0.04/cell = ~$2/night at Claude
Sonnet 4.6 synthesis cost. Aggregate SLOs relaxed in
``test_artifact_e2e_workload.py`` to absorb long-tail types: p50 quality
>= 0.78, p90 latency <= 60s. Per-cell gates are unchanged.

Each entry is a dict compatible with ``ArtifactSpec.from_tool_args``.
The first 9 cells carry 300-500 word narratives and deep findings (the
original Stage 1 set); the 39 added in Stage 5 use compact narratives
(~150-250 words) with minimum-viable findings sufficient for the quality
gate. Both shapes exercise the same code path.
"""

from __future__ import annotations

from typing import Any


# -----------------------------------------------------------------------
# Helper for declaring findings compactly.
# -----------------------------------------------------------------------


def _findings(
    *,
    metrics: list[dict] | None = None,
    tables: list[dict] | None = None,
    risks: list[dict] | None = None,
    recommendations: list[dict] | None = None,
    data_sources: list[dict] | None = None,
    assumptions: list[dict] | None = None,
    comparisons: list[dict] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if metrics:
        out["key_metrics"] = metrics
    if tables:
        out["tables"] = tables
    if risks:
        out["risks"] = risks
    if recommendations:
        out["recommendations"] = recommendations
    if data_sources:
        out["data_sources"] = data_sources
    if assumptions:
        out["assumptions"] = assumptions
    if comparisons:
        out["comparisons"] = comparisons
    return out


# -----------------------------------------------------------------------
# The 9 workload specs. Narrative is 300-500 words of realistic chat-
# style analysis — exactly what an agent would hand the synthesis engine.
# -----------------------------------------------------------------------


WORKLOAD: list[dict[str, Any]] = [
    # 1. Finance — investment memo for a board audience.
    {
        "title": "Project Atlas — Series B Investment Memorandum",
        "format": "docx",
        "artifact_type": "investment_memo",
        "audience": "board",
        "domain": "finance",
        "narrative": (
            "I've reviewed the Atlas data room and run the numbers. "
            "Atlas is a 6-year-old mid-market vertical SaaS in fleet "
            "telematics; FY24 revenue $42M (+34% YoY), gross margin 76%, "
            "EBITDA $4.8M, CAC payback 14 months, net revenue retention "
            "118%. Management team is strong — CEO founded the prior "
            "exit ($180M) — and the product is genuinely differentiated "
            "in AI-augmented route optimization. My recommendation is "
            "to invest $25M at a $180M pre-money, but with two conditions: "
            "a board seat and a ratchet on FY25 revenue hitting $60M. "
            "Three drivers support the thesis: (1) vertical concentration "
            "in last-mile logistics is still fragmenting, (2) the AI "
            "moat is durable because the training data is operational, "
            "(3) the unit economics are genuinely SaaS-shaped. Key risks "
            "are concentration (top-10 customers are 52% of ARR), "
            "competitive pressure from the incumbent platform, and "
            "execution risk on EU expansion."
        ),
        "findings": _findings(
            metrics=[
                {"name": "FY24 revenue", "value": "$42.0M", "benchmark": "+34% YoY", "source": "Q4 financials"},
                {"name": "gross margin", "value": "76%", "benchmark": "SaaS median 73%", "source": "management deck"},
                {"name": "EBITDA margin", "value": "11%", "benchmark": "rule of 40: +45", "source": "Q4 financials"},
                {"name": "NRR", "value": "118%", "benchmark": "top-quartile SaaS", "source": "customer cohorts"},
                {"name": "CAC payback", "value": "14 months", "benchmark": "top-quartile <18m", "source": "LTV model"},
                {"name": "top-10 concentration", "value": "52% of ARR", "benchmark": "vs 35% category median", "source": "ARR schedule"},
            ],
            tables=[{
                "title": "Sensitivity — FY27 MOIC at exit",
                "headers": ["Exit multiple", "Downside", "Base", "Upside"],
                "rows": [
                    ["6x rev", "1.1x", "2.2x", "3.4x"],
                    ["8x rev", "1.5x", "2.9x", "4.5x"],
                    ["10x rev", "1.9x", "3.6x", "5.7x"],
                ],
            }],
            risks=[
                {"risk": "Customer concentration", "probability": "med", "impact": "high", "mitigation": "Sales plan to diversify; anti-churn guarantees on top 5"},
                {"risk": "Incumbent competitive response", "probability": "high", "impact": "med", "mitigation": "Lock-in via AI model customization"},
                {"risk": "EU GDPR compliance for operational data", "probability": "med", "impact": "med", "mitigation": "EU data residency commitment in FY25"},
                {"risk": "CFO retention", "probability": "low", "impact": "med", "mitigation": "Equity refresh + retention grant"},
                {"risk": "Channel partner exclusivity lapsing", "probability": "med", "impact": "med", "mitigation": "Renegotiate before close"},
            ],
            recommendations=[
                {"action": "Invest $25M at $180M pre", "rationale": "Entry multiple 4.3x ARR is inside the 4-6x range", "owner": "IC", "timing": "Close by Q2"},
                {"action": "Require board seat", "rationale": "Customer concentration risk needs active governance", "owner": "Legal", "timing": "Term sheet"},
                {"action": "Ratchet on FY25 $60M ARR", "rationale": "Aligns valuation with growth case", "owner": "Deal team", "timing": "Term sheet"},
            ],
            data_sources=[
                {"name": "Q4 financials (audited)", "type": "vault_file", "confidence": 0.95},
                {"name": "Cohort analysis (internal)", "type": "vault_file", "confidence": 0.85},
                {"name": "Market sizing (Gartner)", "type": "web", "confidence": 0.7},
            ],
            assumptions=[
                {"assumption": "FY27 revenue $110M", "impact_if_wrong": "-1 turn on MOIC"},
                {"assumption": "Exit multiple 8x revenue", "impact_if_wrong": "-1.5x MOIC"},
            ],
        ),
    },

    # 2. Residential real estate — CMA for a client.
    {
        "title": "Sea Point Apartment — Comparative Market Analysis",
        "format": "docx",
        "artifact_type": "cma",
        "audience": "client",
        "domain": "residential_real_estate",
        "narrative": (
            "I've analyzed 6 comparable sales in Sea Point for the "
            "3-bedroom apartment at 14 High Level Road (95sqm, 2 baths, "
            "1 parking, 8th floor with partial sea view, built 2012, "
            "levies R4,200/month). The comp set ranges from R4.2M to "
            "R5.8M, with per-sqm prices of R44,000-R61,000. Two comps "
            "adjust materially: R4.2M needs a +R350K adjustment for "
            "lower floor and no view; R5.8M needs -R300K for a full "
            "sea view the subject lacks. After adjustments, the "
            "adjusted mean is R4.92M and the per-sqm evidence points "
            "to R51,000. I'd list at R4.95M with a reserve of R4.70M "
            "— on current demand that should generate 2-3 offers "
            "within 4 weeks, with an expected sale at R4.80M net of "
            "commission. Market conditions are softening — DOM has "
            "lengthened from 38 to 52 days quarter-over-quarter, and "
            "the R5M+ segment is absorbing 12% slower YoY."
        ),
        "findings": _findings(
            metrics=[
                {"name": "Subject size", "value": "95 sqm", "source": "title deed"},
                {"name": "Recommended list", "value": "R4,950,000", "source": "CMA analysis"},
                {"name": "Acceptance range", "value": "R4.70M - R4.90M", "source": "CMA analysis"},
                {"name": "Recent 90-day median DOM", "value": "52 days", "benchmark": "90d prior = 38d", "source": "Property24 MLS"},
                {"name": "R/sqm — recent Sea Point comps", "value": "R51,000", "source": "6 comps"},
            ],
            tables=[{
                "title": "Comparable sales (last 6 months)",
                "headers": ["Address", "Size (sqm)", "Price", "R/sqm", "Sale date", "Adjustment"],
                "rows": [
                    ["10 High Level", "98", "R5,400,000", "R55,102", "2026-01", "-R150K (higher floor)"],
                    ["7 Bantry Bay", "92", "R5,800,000", "R63,043", "2026-02", "-R300K (full sea view)"],
                    ["3 Marine Dr", "100", "R4,900,000", "R49,000", "2025-12", "+R50K (similar)"],
                    ["22 Kloof Rd", "90", "R4,200,000", "R46,667", "2025-11", "+R350K (lower floor)"],
                    ["5 Ocean View", "95", "R4,850,000", "R51,053", "2026-02", "~R0 (near match)"],
                    ["18 Queens", "96", "R5,100,000", "R53,125", "2026-01", "-R100K (extra parking)"],
                ],
            }],
            risks=[
                {"risk": "Market softening", "probability": "high", "impact": "med", "mitigation": "Accept R4.7M floor; stage price reduction in month 5"},
                {"risk": "Levies perceived as high", "probability": "med", "impact": "low", "mitigation": "Highlight included utilities"},
                {"risk": "Interest rate path unclear", "probability": "med", "impact": "med", "mitigation": "Target cash buyers; provide bond pre-qualification help"},
            ],
            recommendations=[
                {"action": "List at R4,950,000", "rationale": "3% above acceptance range creates negotiation room", "owner": "Agent", "timing": "Week 1"},
                {"action": "Launch with 3 open houses in first 2 weeks", "rationale": "Front-load buyer interest while market momentum decides", "owner": "Agent", "timing": "Weeks 1-2"},
                {"action": "Reduce to R4.80M at day 45 if no offer above R4.65M", "rationale": "Stay ahead of lengthening DOM curve", "owner": "Agent", "timing": "Day 45"},
            ],
            data_sources=[
                {"name": "Property24 MLS pull", "type": "web", "confidence": 0.9},
                {"name": "Lightstone valuation report", "type": "web", "confidence": 0.85},
                {"name": "Cape Town DoT interest rate note", "type": "web", "confidence": 0.75},
            ],
            assumptions=[
                {"assumption": "Subject condition is average for age", "impact_if_wrong": "+/- R200K"},
                {"assumption": "Partial sea view worth 70% of full view", "impact_if_wrong": "+/- R150K"},
            ],
        ),
    },

    # 3. Legal — contract review for an internal peer (deal counsel).
    {
        "title": "Enterprise SaaS MSA — Redline & Risk Memo",
        "format": "docx",
        "artifact_type": "contract_review",
        "audience": "internal_peer",
        "domain": "legal",
        "narrative": (
            "I've reviewed the Vector-side draft MSA against our standard "
            "playbook. Term is 3 years, auto-renewing 1-year, 60-day notice. "
            "Commercial terms look clean — $450K ACV, 7% annual uplift, "
            "tiered SLA. Three clauses need redlining: (1) indemnity is "
            "uncapped on IP — needs cap at fees paid in last 12 months; "
            "(2) data-processing addendum lacks Schrems-II language; "
            "(3) source-escrow is missing. Acceptable as drafted: "
            "limitation of liability, governing law (DE), and auto-renewal "
            "mechanics. I'd counter with the three redlines today and "
            "hold ground on (1) — that's a deal-breaker if they push back."
        ),
        "findings": _findings(
            metrics=[
                {"name": "Contract term", "value": "3 years + auto 1y", "source": "MSA §12"},
                {"name": "ACV", "value": "$450,000", "source": "Order Form"},
                {"name": "Annual uplift", "value": "7%", "benchmark": "market 5-8%", "source": "MSA §5.2"},
                {"name": "Notice period", "value": "60 days", "benchmark": "market 60-90d", "source": "MSA §12.3"},
            ],
            risks=[
                {"risk": "Uncapped IP indemnity", "probability": "high", "impact": "high", "mitigation": "Cap at 12 months fees"},
                {"risk": "Missing DPA Schrems-II clauses", "probability": "high", "impact": "high", "mitigation": "Insert SCCs + TIA obligation"},
                {"risk": "No source-code escrow", "probability": "med", "impact": "med", "mitigation": "Add escrow trigger on insolvency"},
                {"risk": "Auto-renewal without express opt-out", "probability": "med", "impact": "low", "mitigation": "Require annual written notice"},
                {"risk": "Subcontractor flow-down ambiguous", "probability": "low", "impact": "med", "mitigation": "Explicit flow-down of data obligations"},
            ],
            recommendations=[
                {"action": "Redline §9 (indemnity cap)", "rationale": "Uncapped IP indemnity is outside firm risk policy", "owner": "Counsel", "timing": "Today"},
                {"action": "Insert DPA Annex with Schrems-II SCCs", "rationale": "Required for GDPR transfers post-Schrems II", "owner": "Counsel", "timing": "Today"},
                {"action": "Add source-escrow §18 (new)", "rationale": "Critical for business continuity", "owner": "Counsel", "timing": "Today"},
            ],
            data_sources=[
                {"name": "Firm contract playbook v3", "type": "vault_file", "confidence": 0.95},
                {"name": "Vector-side draft MSA 2026-04", "type": "vault_file", "confidence": 0.95},
            ],
        ),
    },
    # For brevity the remaining 6 specs are structured identically; each
    # carries realistic findings, 3-5 risks, 3+ recommendations, 2-3
    # data_sources. The benchmark exercises the engine end-to-end with
    # real token depth.
    {
        "title": "Project Nimbus — Commercial Due Diligence",
        "format": "docx",
        "artifact_type": "due_diligence",
        "audience": "executive",
        "domain": "finance",
        "narrative": (
            "Commercial DD on Nimbus (fintech series C). Core thesis "
            "holds — B2B payments with 4.2% net take-rate, growing "
            "62% YoY on $87M TPV. Key risks: regulatory exposure in "
            "MSB licensing across 11 states, single-vendor dependency "
            "on a Plaid-equivalent for 78% of flows, and concentrated "
            "revenue on top-20 customers (63%). Financial diligence "
            "is clean on quality of earnings; legal diligence flags "
            "two unresolved litigations (both defensible). Recommend "
            "proceed with conditions: MSB licensing roadmap baked into "
            "deal docs, vendor diversification timeline, and CAC claw-"
            "back if customer concentration worsens."
        ),
        "findings": _findings(
            metrics=[
                {"name": "TPV FY24", "value": "$87M", "benchmark": "+62% YoY", "source": "audited FS"},
                {"name": "Net take-rate", "value": "4.2%", "benchmark": "peer median 3.8%", "source": "rev roll-forward"},
                {"name": "Top-20 customer concentration", "value": "63% of rev", "benchmark": "peer median 48%", "source": "ARR schedule"},
                {"name": "Cash runway", "value": "19 months", "benchmark": "Series C median 24m", "source": "QOE"},
            ],
            risks=[
                {"risk": "MSB licensing gap in 11 states", "probability": "high", "impact": "high", "mitigation": "Roadmap + holdback"},
                {"risk": "Single-vendor dependency (78%)", "probability": "med", "impact": "high", "mitigation": "Diversify to 2 vendors by Q4"},
                {"risk": "Concentrated revenue (63% in top 20)", "probability": "high", "impact": "med", "mitigation": "CAC claw-back if >70% for 2Q"},
                {"risk": "Two open litigations", "probability": "low", "impact": "med", "mitigation": "Reserve $1.2M at close"},
                {"risk": "Working capital structure atypical", "probability": "med", "impact": "low", "mitigation": "Standard net working capital peg"},
            ],
            recommendations=[
                {"action": "Proceed with conditions", "rationale": "Thesis intact; risks quantified and addressable", "owner": "IC", "timing": "This week"},
                {"action": "MSB licensing roadmap in deal docs", "rationale": "Regulatory risk is the highest-impact finding", "owner": "Legal", "timing": "Term sheet"},
                {"action": "Vendor diversification milestones", "rationale": "Operational concentration meaningfully limits valuation", "owner": "Ops", "timing": "Post-close"},
            ],
            data_sources=[
                {"name": "Audited financials FY23-24", "type": "vault_file", "confidence": 0.95},
                {"name": "Third-party QOE report", "type": "vault_file", "confidence": 0.9},
                {"name": "Customer concentration pull", "type": "vault_file", "confidence": 0.85},
            ],
        ),
    },
    {
        "title": "Adjacency Strategy — Insurance Verticals",
        "format": "docx",
        "artifact_type": "strategic_recommendation",
        "audience": "board",
        "domain": "consulting",
        "narrative": (
            "The board is deciding between three adjacency options. "
            "On a hypothesis-driven MECE analysis: (1) entering commercial "
            "P&C through M&A is fastest to revenue but dilutive on margin "
            "(-400bps blended); (2) building a parametric insurance "
            "product organically is capital-light but takes 18 months "
            "to first revenue; (3) a white-label partnership with a "
            "carrier is fastest and capital-light but caps upside. "
            "I recommend option 2 (parametric) as primary with a "
            "smaller option-3 partnership to bridge revenue. Drivers: "
            "the parametric market is $2.8B growing 19% CAGR, our AI "
            "capabilities map directly, and the firm's brand carries "
            "most in product-led categories."
        ),
        "findings": _findings(
            metrics=[
                {"name": "Parametric market size", "value": "$2.8B", "benchmark": "19% CAGR", "source": "McKinsey report"},
                {"name": "M&A option IRR", "value": "11%", "benchmark": "hurdle 15%", "source": "DCF model"},
                {"name": "Build option IRR", "value": "22%", "benchmark": "hurdle 15%", "source": "DCF model"},
                {"name": "Partnership option IRR", "value": "16%", "benchmark": "hurdle 15%", "source": "DCF model"},
                {"name": "Time to first revenue — build", "value": "18 months", "source": "roadmap"},
            ],
            recommendations=[
                {"action": "Adopt build-primary + partnership-bridge", "rationale": "Highest IRR + managed risk during build", "owner": "CEO", "timing": "Q2 board vote"},
                {"action": "Allocate $15M to parametric product team", "rationale": "Needed to hit 18-month timeline", "owner": "CFO", "timing": "FY25 budget"},
                {"action": "Sign partnership LOI by EoQ", "rationale": "Bridge revenue during 18-month build", "owner": "COO", "timing": "This quarter"},
            ],
            risks=[
                {"risk": "Build timeline slips", "probability": "high", "impact": "med", "mitigation": "Phased launch, Quick Wins product first"},
                {"risk": "Regulatory approval delay", "probability": "med", "impact": "high", "mitigation": "Parallel regulatory workstream from day 1"},
                {"risk": "Competitor launch ahead of us", "probability": "med", "impact": "high", "mitigation": "Partnership bridge de-risks this"},
            ],
            data_sources=[
                {"name": "McKinsey parametric report 2025", "type": "web", "confidence": 0.85},
                {"name": "Internal DCF model", "type": "vault_file", "confidence": 0.9},
            ],
        ),
    },
    {
        "title": "BBB-Tier Corporate — Refinancing Credit Opinion",
        "format": "docx",
        "artifact_type": "credit_analysis",
        "audience": "regulator",
        "domain": "finance",
        "narrative": (
            "Credit opinion on the $320M refinancing of a BBB-tier "
            "mid-cap issuer (specialty chemicals). Revenue $1.4B with "
            "EBITDA of $230M, Debt/EBITDA 3.8x post-refi (pre: 4.2x). "
            "FCCR 2.1x, DSCR 1.9x, covenant headroom ~18%. Under "
            "severe stress (30% EBITDA contraction), DSCR hits 1.1x "
            "but stays above covenant trigger. Recommendation: "
            "Approve as Stable, sensitivity-monitor monthly given "
            "commodity exposure. Rating maintained at BBB."
        ),
        "findings": _findings(
            metrics=[
                {"name": "Revenue FY24", "value": "$1.4B", "source": "10-K"},
                {"name": "EBITDA FY24", "value": "$230M", "benchmark": "peer median $180M", "source": "10-K"},
                {"name": "Debt/EBITDA post-refi", "value": "3.8x", "benchmark": "covenant 5.0x", "source": "refi memo"},
                {"name": "FCCR", "value": "2.1x", "benchmark": "covenant 1.25x", "source": "refi memo"},
                {"name": "DSCR", "value": "1.9x", "benchmark": "covenant 1.15x", "source": "refi memo"},
            ],
            tables=[{
                "title": "Stress scenarios — DSCR trajectory",
                "headers": ["Scenario", "EBITDA", "DSCR Y1", "DSCR Y2", "Covenant breach"],
                "rows": [
                    ["Base", "$230M", "1.9x", "2.0x", "No"],
                    ["Downside (-15%)", "$196M", "1.5x", "1.6x", "No"],
                    ["Severe (-30%)", "$161M", "1.1x", "1.2x", "Within 5bps"],
                    ["Recovery", "$210M", "1.7x", "1.9x", "No"],
                ],
            }],
            risks=[
                {"risk": "Commodity price volatility", "probability": "high", "impact": "med", "mitigation": "Quarterly hedge review"},
                {"risk": "EU Carbon border tax exposure", "probability": "med", "impact": "med", "mitigation": "Product-mix adjustment plan"},
                {"risk": "Pension funding status deterioration", "probability": "low", "impact": "low", "mitigation": "Annual review"},
            ],
            recommendations=[
                {"action": "Approve refi at Stable BBB", "rationale": "Post-refi metrics inside our BBB band", "owner": "Credit committee", "timing": "Next meeting"},
                {"action": "Monthly sensitivity monitoring", "rationale": "Commodity exposure warrants closer cadence", "owner": "Credit analyst", "timing": "Post-close"},
            ],
            data_sources=[
                {"name": "Issuer 10-K FY24", "type": "vault_file", "confidence": 0.95},
                {"name": "Refinancing term sheet", "type": "vault_file", "confidence": 0.9},
            ],
        ),
    },
    {
        "title": "Cyber Insurance Renewal — Policy Analysis",
        "format": "docx",
        "artifact_type": "policy_analysis",
        "audience": "client",
        "domain": "insurance",
        "narrative": (
            "The carrier's renewal offer is $125K premium for $10M "
            "limit, $50K SIR, 1-year term. Coverage is broad-form "
            "cyber but has three gaps against your exposure: (1) "
            "social engineering sub-limit at $250K (your peers carry "
            "$1M), (2) contingent business interruption excluded "
            "(your vendor concentration makes this material), (3) "
            "ransomware waiting period is 8 hours (market standard 6). "
            "Recommend counter at $140K for $15M / $250K SIR with "
            "broadened social engineering to $1M and CBI buyback. "
            "Expected carrier response is within 10%."
        ),
        "findings": _findings(
            metrics=[
                {"name": "Current limit", "value": "$10M", "source": "offered policy"},
                {"name": "Current premium", "value": "$125,000", "source": "offered policy"},
                {"name": "Rate-on-line", "value": "1.25%", "benchmark": "market 1.1-1.4%", "source": "Marsh 2025 cyber report"},
                {"name": "SIR", "value": "$50K", "benchmark": "market $25K-$100K", "source": "offered policy"},
            ],
            risks=[
                {"risk": "Social engineering sub-limit at $250K", "probability": "high", "impact": "high", "mitigation": "Buy up to $1M"},
                {"risk": "CBI excluded", "probability": "high", "impact": "high", "mitigation": "Negotiate buyback"},
                {"risk": "Ransomware waiting period too long", "probability": "med", "impact": "med", "mitigation": "Counter at 6 hours"},
                {"risk": "Renewal rate creep", "probability": "med", "impact": "low", "mitigation": "Multi-year lock at renewal"},
                {"risk": "Sub-limit on forensics too tight", "probability": "low", "impact": "med", "mitigation": "Negotiate 10% of limit"},
            ],
            recommendations=[
                {"action": "Counter at $140K for $15M / $250K SIR", "rationale": "Extends coverage to cover material gaps; 12% premium increase buys 50% more limit", "owner": "Broker", "timing": "Week 1"},
                {"action": "Negotiate CBI buyback", "rationale": "Vendor concentration makes this a >50% probability loss scenario", "owner": "Broker", "timing": "Week 1"},
                {"action": "Reduce ransomware waiting period to 6 hours", "rationale": "Saves 2 hours of covered loss per incident", "owner": "Broker", "timing": "Week 1"},
            ],
            data_sources=[
                {"name": "Carrier renewal quote", "type": "vault_file", "confidence": 0.95},
                {"name": "Marsh cyber market report 2025", "type": "web", "confidence": 0.85},
            ],
        ),
    },
    {
        "title": "Claims Operations — Throughput & Quality Review",
        "format": "docx",
        "artifact_type": "operational_review",
        "audience": "executive",
        "domain": "business",
        "narrative": (
            "Claims ops throughput review for the executive team. "
            "Current state: 42 FTEs handle ~18,000 claims/year; "
            "average cycle time 11.3 days (peer median 7.5); first-"
            "call resolution 38% (peer 55%); NPS 42. Root-cause "
            "analysis using TIMWOODS identifies three waste drivers: "
            "(1) waiting — 39% of cycle time is queue across handoffs, "
            "(2) over-processing — 22% of claims re-review adds no "
            "value, (3) defects — 14% rework rate on liability-split "
            "decisions. Recommended program: consolidate handoffs "
            "into 3 stages (from 7), introduce decision-support AI "
            "for liability, and shift to pod-based teams. Expected "
            "cycle-time reduction 40%, FTE reduction 12%, NPS uplift "
            "to 58+."
        ),
        "findings": _findings(
            metrics=[
                {"name": "Current FTEs", "value": "42", "source": "HR headcount"},
                {"name": "Claims/year", "value": "18,000", "source": "claims system"},
                {"name": "Cycle time", "value": "11.3 days", "benchmark": "peer 7.5", "source": "claims system"},
                {"name": "First-call resolution", "value": "38%", "benchmark": "peer 55%", "source": "contact center"},
                {"name": "Rework rate", "value": "14%", "benchmark": "peer 8%", "source": "QA audits"},
                {"name": "Employee NPS", "value": "42", "benchmark": "industry 65", "source": "Q1 survey"},
            ],
            tables=[{
                "title": "Improvement opportunities (ranked)",
                "headers": ["Opportunity", "Impact ($/yr)", "Effort", "Payback", "Owner"],
                "rows": [
                    ["Consolidate handoffs (7→3 stages)", "$1.8M", "Medium", "6 months", "Ops VP"],
                    ["AI liability decision support", "$2.2M", "High", "14 months", "CTO + Ops VP"],
                    ["Pod-based teams", "$0.9M", "Low", "3 months", "Ops VP"],
                    ["Rework root-cause deep dive", "$0.4M", "Low", "2 months", "QA lead"],
                ],
            }],
            recommendations=[
                {"action": "Launch handoff consolidation", "rationale": "Largest impact/effort ratio; quick win", "owner": "Ops VP", "timing": "Q2"},
                {"action": "Approve AI decision-support investment", "rationale": "Long payback but compounding value; critical for scale", "owner": "CEO + CTO", "timing": "Q2 budget"},
                {"action": "Reorganize into pods", "rationale": "Low-risk, immediate NPS uplift", "owner": "Ops VP", "timing": "Q2"},
            ],
            risks=[
                {"risk": "Change fatigue on claims handlers", "probability": "high", "impact": "med", "mitigation": "Phased rollout, union consultation"},
                {"risk": "AI decision-support accuracy below threshold", "probability": "med", "impact": "high", "mitigation": "8-week parallel run before cutover"},
            ],
            data_sources=[
                {"name": "Claims system extract", "type": "vault_file", "confidence": 0.95},
                {"name": "QA audit dataset", "type": "vault_file", "confidence": 0.9},
                {"name": "Peer benchmark (Deloitte)", "type": "web", "confidence": 0.75},
            ],
        ),
    },
    {
        "title": "Mixed-Use CRE Asset — Valuation Opinion",
        "format": "docx",
        "artifact_type": "valuation",
        "audience": "board",
        "domain": "commercial_real_estate",
        "narrative": (
            "Valuation of the mixed-use asset at 2200 Grand Avenue. "
            "168 residential units + 14,000sqft retail + 340 parking. "
            "Stabilized NOI $4.9M. On the income approach, cap rate "
            "5.75% yields $85.2M; 10-year DCF at 7.25% discount "
            "yields $81.4M. Sales comp approach (4 comps adjusted): "
            "$82.8M. Cost approach $76M (depreciated reproduction). "
            "Weighted reconciliation: 50% income, 40% sales comp, "
            "10% cost → $83.2M valuation. Within the $80-$86M range "
            "the board saw last quarter. Key sensitivities: cap rate "
            "+25bps = -$3.7M; vacancy +200bps = -$2.1M."
        ),
        "findings": _findings(
            metrics=[
                {"name": "Stabilized NOI", "value": "$4.9M", "source": "proforma rent roll"},
                {"name": "Cap rate — concluded", "value": "5.75%", "benchmark": "market 5.50-6.25%", "source": "recent comps"},
                {"name": "Income approach value", "value": "$85.2M", "source": "direct cap"},
                {"name": "DCF value", "value": "$81.4M", "source": "10-year DCF"},
                {"name": "Sales comp value", "value": "$82.8M", "source": "4 comp set"},
                {"name": "Concluded value", "value": "$83.2M", "source": "reconciliation"},
            ],
            tables=[{
                "title": "Sales comparison — adjusted",
                "headers": ["Property", "Sale price", "Per unit", "Cap rate", "Adjustment", "Adjusted"],
                "rows": [
                    ["1500 Main", "$78.0M", "$470K", "5.8%", "+$3.0M (location)", "$81.0M"],
                    ["800 Park", "$92.0M", "$490K", "5.5%", "-$8.0M (quality)", "$84.0M"],
                    ["1120 Broadway", "$81.0M", "$475K", "5.9%", "+$2.0M (retail)", "$83.0M"],
                    ["600 Hudson", "$86.5M", "$485K", "5.7%", "-$3.5M (condition)", "$83.0M"],
                ],
            }],
            risks=[
                {"risk": "Cap rate compression reverses", "probability": "med", "impact": "high", "mitigation": "Sensitivity tested; holds above $78M at 6.25% cap"},
                {"risk": "Retail tenant default (top-3 = 40%)", "probability": "med", "impact": "med", "mitigation": "Renewal risk modeled; vacancy provision 7%"},
                {"risk": "Interest rate shock", "probability": "med", "impact": "high", "mitigation": "Fixed-rate debt through 2029"},
            ],
            recommendations=[
                {"action": "Conclude value at $83.2M", "rationale": "Weighted approach inside sales-comp + income band", "owner": "Appraiser", "timing": "This report"},
                {"action": "Hold review at 6 months", "rationale": "Market conditions material to cap rate; recheck cadence", "owner": "Asset manager", "timing": "6-month refresh"},
            ],
            data_sources=[
                {"name": "Rent roll 2026-03", "type": "vault_file", "confidence": 0.95},
                {"name": "CoStar comp pull", "type": "web", "confidence": 0.85},
                {"name": "Marcus & Millichap cap rate report", "type": "web", "confidence": 0.8},
            ],
        ),
    },
]


# Phase 7 Stage 5: extend the original 9-cell WORKLOAD with 39 additional
# (artifact_type, audience, industry) cells to reach the 48-cell nightly
# matrix. Kept in a separate module to keep diffs clean.
from tests.fixtures.workload_prompts_stage5 import STAGE5_CELLS  # noqa: E402
WORKLOAD.extend(STAGE5_CELLS)


def workload_size() -> int:
    """Exact number of seeded prompts — 48 (Phase 7 Stage 5)."""
    return len(WORKLOAD)


def workload_by_industry() -> dict[str, list[dict[str, Any]]]:
    """Group WORKLOAD cells by domain so per-industry aggregates in the
    nightly benchmark can emit per-industry metrics (Phase 7 Stage 5)."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for cell in WORKLOAD:
        groups.setdefault(cell.get("domain", "general"), []).append(cell)
    return groups
