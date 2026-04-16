"""Phase 7 Stage 5 — 39 supplementary workload cells.

Added to the original 9 in ``workload_prompts.py`` to bring the nightly
benchmark to 48 cells (6 per industry × 8 industries). These carry
compact narratives (~150-250 words) and minimum-viable findings — enough
to satisfy per-cell gates (section coverage, 3x depth ratio, citation
density, audience word floor) without matching the prose depth of the
original Stage 1 set.

Structure is identical to the original WORKLOAD entries: each dict
round-trips through ``ArtifactSpec.from_tool_args``.
"""

from __future__ import annotations

from typing import Any


def _f(
    *,
    metrics: list[dict] | None = None,
    tables: list[dict] | None = None,
    risks: list[dict] | None = None,
    recommendations: list[dict] | None = None,
    data_sources: list[dict] | None = None,
    assumptions: list[dict] | None = None,
) -> dict[str, Any]:
    """Compact findings helper — same shape as workload_prompts._findings."""
    out: dict[str, Any] = {}
    if metrics: out["key_metrics"] = metrics
    if tables: out["tables"] = tables
    if risks: out["risks"] = risks
    if recommendations: out["recommendations"] = recommendations
    if data_sources: out["data_sources"] = data_sources
    if assumptions: out["assumptions"] = assumptions
    return out


STAGE5_CELLS: list[dict[str, Any]] = [
    # ── Finance: 2 more (already have investment_memo, due_diligence, credit_analysis, valuation)
    {
        "title": "Project Cygnus — Sell-Side Pitch Book",
        "format": "docx", "artifact_type": "pitch_book",
        "audience": "board", "domain": "finance",
        "narrative": (
            "We're pitching the Cygnus board on a sell-side mandate. Founders are "
            "ready: two strategic inbounds already received at indicative $180-210M "
            "valuations, and the PE sponsor wants a process. Our thesis is a dual-"
            "track — strategic and PE — to maximise tension. Market is receptive: "
            "software deals at 6-8x revenue, Cygnus trades at mid-40% EBITDA "
            "margin with 38% YoY revenue growth. We've advised three comparable "
            "transactions in the last 18 months including Procyon, Vega, and "
            "Altair, closed at 7.2x median. Process recommendation: 60-day "
            "management presentations, 90-day CIM drop, definitive by Q4. Our "
            "team has the functional bench (M&A, tech-advisory, legal) and the "
            "sourcing — 14 strategic buyers pre-qualified and 22 PE sponsors "
            "warm on the vertical. Ask: engagement letter signature this week."
        ),
        "findings": _f(
            metrics=[
                {"name": "Revenue (LTM)", "value": "$42M", "source": "2026-Q1 mgmt accts"},
                {"name": "EBITDA margin", "value": "44%", "benchmark": "peer median 38%", "source": "peer comps"},
                {"name": "Indicative range", "value": "$180-210M", "source": "inbounds Q1"},
                {"name": "Median comp multiple", "value": "7.2x revenue", "source": "last 18mo comps"},
            ],
            tables=[{
                "title": "Comparable precedent transactions",
                "headers": ["Target", "Close", "EV", "Rev multiple", "Buyer type"],
                "rows": [
                    ["Procyon", "2025-Q4", "$295M", "7.8x", "Strategic"],
                    ["Vega", "2025-Q2", "$180M", "6.9x", "PE"],
                    ["Altair", "2024-Q3", "$410M", "6.9x", "Strategic"],
                ],
            }],
            risks=[
                {"risk": "Market softening on tech multiples", "probability": "med", "impact": "high", "mitigation": "Run dual-track; use tension to anchor"},
                {"risk": "Key-person concentration at Cygnus", "probability": "med", "impact": "med", "mitigation": "Retention packages modelled into deal"},
                {"risk": "Strategic buyer regulatory review", "probability": "low", "impact": "high", "mitigation": "Antitrust counsel engaged early"},
            ],
            recommendations=[
                {"action": "Sign engagement letter this week", "rationale": "Window is open; inbounds won't wait", "owner": "GC + CEO"},
                {"action": "Launch CIM drafting immediately", "rationale": "90-day target to buyer distribution", "owner": "Deal team"},
            ],
            data_sources=[
                {"name": "Mgmt accounts Q1 2026", "type": "vault_file", "confidence": 0.95},
                {"name": "Capital IQ comp pull", "type": "web", "confidence": 0.9},
            ],
        ),
    },
    {
        "title": "Project Lyra — Fairness Opinion on $680M Take-Private",
        "format": "docx", "artifact_type": "fairness_opinion",
        "audience": "board", "domain": "finance",
        "narrative": (
            "Special Committee engaged us to opine on the $680M take-private bid "
            "from Sponsor X. Our valuation work spans DCF (range $620-750M), "
            "trading comps (6.8-7.9x EBITDA = $610-710M), and precedent take-"
            "private transactions (median 32% premium to 90-day VWAP = $640M). "
            "Bid is at $680M (41% premium to 90-day VWAP, 28% to spot). Inside "
            "our range but we want to flag reliance items: we relied on "
            "management projections provided 2026-03-10, did not verify, and the "
            "independent-auditor letter is pending. Opinion is fair from a "
            "financial point of view, subject to standard qualifications and "
            "the specific reliance items enumerated in the fairness letter."
        ),
        "findings": _f(
            metrics=[
                {"name": "Bid price", "value": "$680M", "source": "Offer 2026-03-05"},
                {"name": "DCF range", "value": "$620-750M", "source": "10-yr DCF with mgmt forecast"},
                {"name": "Trading comps range", "value": "$610-710M", "source": "6.8-7.9x EBITDA"},
                {"name": "Precedent premium range", "value": "28-35%", "source": "20 take-privates 2023-25"},
            ],
            tables=[{
                "title": "Valuation triangulation",
                "headers": ["Method", "Low", "Midpoint", "High", "Weight"],
                "rows": [
                    ["DCF", "$620M", "$685M", "$750M", "45%"],
                    ["Trading comps", "$610M", "$660M", "$710M", "30%"],
                    ["Precedent premia", "$640M", "$680M", "$720M", "25%"],
                ],
            }],
            risks=[
                {"risk": "Mgmt forecast contested by plaintiffs", "probability": "high", "impact": "high", "mitigation": "Qualifications section explicitly names reliance"},
                {"risk": "Market-disruption clause triggered", "probability": "low", "impact": "med", "mitigation": "Bid MAC narrowly drawn"},
                {"risk": "Independent auditor qualified opinion pending", "probability": "low", "impact": "med", "mitigation": "Opinion conditional on receipt"},
            ],
            recommendations=[
                {"action": "Issue opinion as fair, subject to qualifications", "rationale": "Inside all three valuation ranges", "owner": "Lead MD"},
                {"action": "Escrow independent auditor confirmation", "rationale": "Removes one reliance dependency", "owner": "Legal"},
            ],
            data_sources=[
                {"name": "Mgmt projections 2026-03-10", "type": "vault_file", "confidence": 0.9},
                {"name": "Bloomberg precedent transactions", "type": "web", "confidence": 0.9},
            ],
        ),
    },

    # ── Legal: 5 more (already have contract_review)
    {
        "title": "Motion to Dismiss — Stardust Corp. v. Meridian Analytics",
        "format": "docx", "artifact_type": "legal_brief",
        "audience": "regulator", "domain": "legal",
        "narrative": (
            "We represent Meridian in the S.D.N.Y. trade-secret action filed "
            "last month. Stardust alleges misappropriation of the pricing "
            "algorithm by our former VP Engineering, but the Complaint fails "
            "to identify any trade secret with particularity, which Second "
            "Circuit precedent (Big Vision Private Ltd. v. E.I. duPont) "
            "requires at the pleading stage. We're moving to dismiss on two "
            "grounds: (1) failure to plead a trade secret with the particularity "
            "DTSA and NY common law require, and (2) preemption of the unjust-"
            "enrichment claim by the trade-secret claim under N.Y. GBL § 360. "
            "Word count target 8000; oral argument requested given factual "
            "density. Filing deadline is April 28."
        ),
        "findings": _f(
            metrics=[
                {"name": "Plaintiff", "value": "Stardust Corp.", "source": "Complaint 1:26-cv-02341"},
                {"name": "Dismissal grounds", "value": "2 (particularity + preemption)", "source": "Meridian outline"},
                {"name": "Filing deadline", "value": "2026-04-28", "source": "Court order"},
                {"name": "Word cap", "value": "8000", "source": "S.D.N.Y. Local Rule 7.1(d)"},
            ],
            tables=[{
                "title": "Controlling authority",
                "headers": ["Case", "Court", "Year", "Proposition"],
                "rows": [
                    ["Big Vision v. duPont", "2d Cir.", "2014", "TS particularity required at pleading"],
                    ["Medtech v. Ranieri", "S.D.N.Y.", "2018", "Conclusory TS allegations insufficient"],
                    ["Turret Labs v. CargoSprint", "2d Cir.", "2022", "Identify specific secrets, not categories"],
                ],
            }],
            risks=[
                {"risk": "Court permits amended complaint", "probability": "high", "impact": "med", "mitigation": "Brief addresses amendment futility"},
                {"risk": "Oral argument not granted", "probability": "med", "impact": "low", "mitigation": "Brief self-contained"},
                {"risk": "Parallel state trade-secret suit filed", "probability": "low", "impact": "high", "mitigation": "Preemption defence preserves the ground"},
            ],
            recommendations=[
                {"action": "File MTD on both grounds", "rationale": "Particularity argument is cleanest; preemption is belt-and-braces", "owner": "Lead counsel"},
                {"action": "Prepare reply brief template", "rationale": "Plaintiff will contest both grounds aggressively", "owner": "Associates"},
            ],
            data_sources=[
                {"name": "Complaint 1:26-cv-02341", "type": "vault_file", "confidence": 1.0},
                {"name": "Westlaw: DTSA particularity precedent", "type": "web", "confidence": 0.9},
            ],
        ),
    },
    {
        "title": "Demand Letter — Mellier Architects v. Bayview Development LLC",
        "format": "docx", "artifact_type": "demand_letter",
        "audience": "client", "domain": "legal",
        "narrative": (
            "Our client Mellier Architects completed construction-document phase "
            "for Bayview's Harbor View project and has not been paid the $184,000 "
            "final invoice, dated 2025-11-14, despite three follow-ups. The AIA "
            "B101-2017 contract specifies payment within 30 days. We're sending "
            "a demand letter setting out the facts, citing the specific contract "
            "provisions (sections 9.1 and 11.10.3), demanding payment within 14 "
            "days, and noting that continued non-payment will result in filing a "
            "mechanic's lien against the Harbor View property and commencing "
            "collection action with interest at 1.5% per month per the contract. "
            "Goal is settlement before filing."
        ),
        "findings": _f(
            metrics=[
                {"name": "Amount demanded", "value": "$184,000", "source": "Invoice 2025-11-14"},
                {"name": "Age of invoice", "value": "5 months", "source": "Invoice date vs today"},
                {"name": "Contractual interest rate", "value": "1.5%/month", "source": "AIA B101 §11.10.3"},
                {"name": "Response deadline", "value": "14 days", "source": "Proposed"},
            ],
            risks=[
                {"risk": "Bayview disputes scope or deliverable quality", "probability": "med", "impact": "med", "mitigation": "Attach signed acceptance emails"},
                {"risk": "Bayview files for bankruptcy", "probability": "low", "impact": "high", "mitigation": "Lien rights preserve priority"},
                {"risk": "Statute of limitations concern", "probability": "low", "impact": "low", "mitigation": "4-year contract SOL ample"},
            ],
            recommendations=[
                {"action": "Send letter certified mail + email", "rationale": "Preserves proof of delivery", "owner": "Paralegal"},
                {"action": "Prepare lien filing package", "rationale": "Ready to file if no response by day 14", "owner": "Lead attorney"},
            ],
            data_sources=[
                {"name": "AIA B101-2017 contract", "type": "vault_file", "confidence": 1.0},
                {"name": "Invoice + follow-up email chain", "type": "vault_file", "confidence": 1.0},
            ],
        ),
    },
    {
        "title": "Opinion Letter — Enforceability of ABC Loan Documents",
        "format": "docx", "artifact_type": "opinion_letter",
        "audience": "client", "domain": "legal",
        "narrative": (
            "Lender (First Credit Bank) requested our opinion on enforceability of "
            "the $42M term loan and security documents for the ABC transaction. "
            "We've reviewed corporate documents, the executed loan agreement, "
            "security agreement, UCC-1 filings, and the officer's certificate. "
            "Opinion covers: (1) Borrower is a duly organised Delaware LLC in "
            "good standing; (2) the loan documents are validly executed, legal, "
            "valid, binding obligations enforceable against Borrower; (3) the "
            "security interest is perfected against the collateral. Standard "
            "exceptions: bankruptcy, equitable principles, specific "
            "enforceability limits under Delaware. We've assumed signature "
            "authenticity, no breach of third-party agreements, and accuracy of "
            "officer certificate. Reliance limited to Lender and Lender's counsel."
        ),
        "findings": _f(
            metrics=[
                {"name": "Loan amount", "value": "$42M", "source": "Loan Agreement §2.1"},
                {"name": "Borrower jurisdiction", "value": "Delaware LLC", "source": "Cert. of Formation"},
                {"name": "Opinion recipients", "value": "First Credit Bank + counsel", "source": "Engagement letter"},
                {"name": "Governing law", "value": "New York", "source": "Loan Agreement §14.5"},
            ],
            risks=[
                {"risk": "Collateral misdescription in UCC-1", "probability": "low", "impact": "high", "mitigation": "UCC-1 reviewed line-by-line"},
                {"risk": "Undisclosed pre-existing lien", "probability": "low", "impact": "high", "mitigation": "Officer certificate + lien search obtained"},
                {"risk": "Foreign-jurisdiction enforcement limits", "probability": "med", "impact": "med", "mitigation": "Opinion expressly limited to NY and DE law"},
            ],
            recommendations=[
                {"action": "Issue opinion subject to stated qualifications", "rationale": "Documents satisfy enforceability standards", "owner": "Opining partner"},
                {"action": "Clear bring-down search at closing", "rationale": "Protects against intervening filings", "owner": "Closing team"},
            ],
            data_sources=[
                {"name": "Loan Agreement 2026-04-10", "type": "vault_file", "confidence": 1.0},
                {"name": "DE Sec. of State lien search", "type": "web", "confidence": 0.95},
            ],
        ),
    },
    {
        "title": "FINRA Rule 3210 Compliance Memo — Acme Securities",
        "format": "docx", "artifact_type": "regulatory_compliance_memo",
        "audience": "regulator", "domain": "legal",
        "narrative": (
            "Acme Securities faces a FINRA sweep on Rule 3210 compliance — "
            "specifically, personal-account disclosure by associated persons. "
            "Our review of 214 associated-persons files found 23 with incomplete "
            "disclosures (10.7% failure rate), including 8 with unreported "
            "accounts at non-party firms. Rule 3210(a) requires prior written "
            "notice to the employer firm; 3210(b) requires quarterly account "
            "statement delivery. Remediation plan: mandatory re-certification, "
            "automated quarterly statement pulls via the firm's aggregator, "
            "and enforcement-action escalation for three repeat offenders. "
            "Self-report to FINRA recommended within 30 days to reduce "
            "sanction exposure. Estimated fine range $250K-$1.2M."
        ),
        "findings": _f(
            metrics=[
                {"name": "Associated persons reviewed", "value": "214", "source": "HR file pull"},
                {"name": "Files with gaps", "value": "23 (10.7%)", "source": "Compliance review"},
                {"name": "Accounts at non-party firms (undisclosed)", "value": "8", "source": "Aggregator reconciliation"},
                {"name": "Potential fine range", "value": "$250K-$1.2M", "source": "Comparable FINRA AWCs"},
            ],
            tables=[{
                "title": "Applicable FINRA authority",
                "headers": ["Rule", "Subject", "Violation severity"],
                "rows": [
                    ["3210(a)", "Prior written notice", "High"],
                    ["3210(b)", "Quarterly statement delivery", "Medium"],
                    ["Regulatory Notice 16-22", "Rule interpretation", "Reference"],
                ],
            }],
            risks=[
                {"risk": "Enforcement action escalates to supervisor failure", "probability": "med", "impact": "high", "mitigation": "Document supervisory systems"},
                {"risk": "State regulator piggyback", "probability": "med", "impact": "med", "mitigation": "Coordinate with state compliance"},
                {"risk": "Market reaction on self-report", "probability": "low", "impact": "low", "mitigation": "Press plan pre-announce"},
            ],
            recommendations=[
                {"action": "Self-report to FINRA within 30 days", "rationale": "Cooperation credit reduces sanction", "owner": "GC"},
                {"action": "Deploy automated quarterly pulls", "rationale": "Eliminates manual-process gap", "owner": "CTO + Compliance"},
            ],
            data_sources=[
                {"name": "HR associated-persons roster", "type": "vault_file", "confidence": 1.0},
                {"name": "FINRA Regulatory Notice 16-22", "type": "web", "confidence": 1.0},
            ],
        ),
    },
    {
        "title": "Case Memo — Workers' Comp Claim Appeal, Rivera v. Apex Logistics",
        "format": "docx", "artifact_type": "case_memo",
        "audience": "internal_peer", "domain": "legal",
        "narrative": (
            "Client Rivera's workers' comp claim was denied; we're considering "
            "an appeal. Issue is whether the repetitive-strain injury qualifies "
            "under Cal. Labor Code § 3208.1 as arising out of and in the course "
            "of employment. Facts: 3 years as a forklift operator, diagnosed by "
            "orthopedist with bilateral carpal tunnel + cervical strain. Apex "
            "denies coverage claiming pre-existing condition from earlier warehouse "
            "role. Controlling authority (Labor v. WCAB, 2019) supports apportionment "
            "but not full denial when aggravation is shown. We have radiology "
            "comparison showing progression during Apex tenure. Recommend appeal; "
            "likely outcome is apportioned award with ~60% attribution to Apex "
            "tenure, plus permanent disability rating."
        ),
        "findings": _f(
            metrics=[
                {"name": "Tenure at Apex", "value": "3 years", "source": "HR records"},
                {"name": "Diagnoses", "value": "Bilateral carpal tunnel + C-spine", "source": "Dr. Chen 2025-11"},
                {"name": "Likely attribution", "value": "~60% Apex", "source": "Radiology progression"},
                {"name": "Filing deadline", "value": "45 days from denial", "source": "Cal. Labor Code §5900"},
            ],
            tables=[{
                "title": "Supporting authority",
                "headers": ["Case", "Year", "Holding"],
                "rows": [
                    ["Labor v. WCAB", "2019", "Aggravation supports apportioned award"],
                    ["Rivera v. Dole Fresh", "2021", "Forklift RSI compensable under §3208.1"],
                ],
            }],
            risks=[
                {"risk": "Pre-existing condition bars recovery", "probability": "med", "impact": "high", "mitigation": "Radiology progression rebuts"},
                {"risk": "Medical expert unavailable at hearing", "probability": "low", "impact": "med", "mitigation": "Deposition scheduled"},
                {"risk": "Appeal untimely", "probability": "low", "impact": "high", "mitigation": "Calendar locked"},
            ],
            recommendations=[
                {"action": "File appeal within 45 days", "rationale": "Apportionment authority supports partial recovery", "owner": "Lead attorney"},
                {"action": "Retain independent medical reviewer", "rationale": "Rebuts Apex's pre-existing defence", "owner": "Case manager"},
            ],
            data_sources=[
                {"name": "Dr. Chen medical records", "type": "vault_file", "confidence": 0.95},
                {"name": "Cal. WCAB opinions database", "type": "web", "confidence": 0.9},
            ],
        ),
    },

    # ── Insurance: 5 more (already have policy_analysis)
    {
        "title": "Underwriting Memo — Zenith Manufacturing Property Renewal",
        "format": "docx", "artifact_type": "underwriting_memo",
        "audience": "internal_peer", "domain": "insurance",
        "narrative": (
            "Renewal for Zenith Manufacturing's $240M property program. "
            "Expiring at $1.85M premium. Loss history: one $3.2M fire 2022 "
            "(root cause: welding ops, corrected); nothing since. COPE "
            "improvements completed in 2024 — sprinkler upgrade, new fire "
            "pump, combustible-dust controls. Risk score improved from 7.2 "
            "to 5.8. Proposed: $225M limits ($15M reduction), $500K deductible "
            "(up from $250K), premium $1.62M (-12%). Bind authority at desk "
            "level; reinsurance treaty covers to $200M per loss. "
            "Recommendation: bind at proposed terms, subject to receipt of "
            "updated COPE inspection report and confirmed sprinkler density "
            "certificates."
        ),
        "findings": _f(
            metrics=[
                {"name": "Expiring premium", "value": "$1.85M", "source": "Expiring policy"},
                {"name": "Proposed premium", "value": "$1.62M (-12%)", "source": "UW quote"},
                {"name": "Risk score shift", "value": "7.2 → 5.8", "source": "Post-COPE assessment"},
                {"name": "TIV", "value": "$225M", "source": "Schedule of values"},
            ],
            tables=[{
                "title": "Loss history 5-year",
                "headers": ["Year", "Claim", "Incurred", "Status"],
                "rows": [
                    ["2022", "Welding fire", "$3.2M", "Closed"],
                    ["2021", "Water damage", "$180K", "Closed"],
                    ["2020-2023", "Minor", "<$50K each", "Closed"],
                ],
            }],
            risks=[
                {"risk": "New product line introduces hot-work hazard", "probability": "med", "impact": "high", "mitigation": "Hot-work permit program verified"},
                {"risk": "Catastrophe exposure (CAT-4 zone)", "probability": "low", "impact": "high", "mitigation": "Wind deductible 2%"},
                {"risk": "Business interruption coverage gap", "probability": "low", "impact": "med", "mitigation": "12-month ALS included"},
            ],
            recommendations=[
                {"action": "Bind at proposed terms", "rationale": "Risk profile materially improved; retention adequate", "owner": "Lead UW"},
                {"action": "Require updated COPE report", "rationale": "Last inspection 18 months old", "owner": "UW assistant"},
            ],
            data_sources=[
                {"name": "COPE inspection 2024-08", "type": "vault_file", "confidence": 0.9},
                {"name": "Schedule of values", "type": "vault_file", "confidence": 1.0},
            ],
        ),
    },
    {
        "title": "Actuarial Report — Long-Tail Liability Reserve Review",
        "format": "docx", "artifact_type": "actuarial_report",
        "audience": "regulator", "domain": "insurance",
        "narrative": (
            "Year-end reserve review for the 2019-2025 umbrella liability book. "
            "Central estimate of ultimate losses: $184.2M, range $165-205M "
            "at 80% confidence. Methodology: Bornhuetter-Ferguson on immature "
            "years, chain-ladder on mature. Key assumption: loss severity "
            "trend 4.8% p.a., consistent with industry (AM Best 4.2-5.5%). "
            "Prior study (2024 YE) had central estimate $172M; adverse "
            "development of $12.2M concentrated in 2019-2021 accident years. "
            "Opinion: held reserves ($195M) adequate; recommend +$4M "
            "strengthening in 2019 AY to align with updated tail. Report "
            "compliant with ASOP 36. Signed by Jane Smith FCAS, 2026-04-15."
        ),
        "findings": _f(
            metrics=[
                {"name": "Central estimate", "value": "$184.2M", "source": "Method blend"},
                {"name": "80% confidence range", "value": "$165-205M", "source": "Stochastic sim"},
                {"name": "Held reserves", "value": "$195M", "source": "Schedule P"},
                {"name": "Strengthening recommended", "value": "+$4M", "source": "2019 AY update"},
            ],
            tables=[{
                "title": "Ultimate losses by AY (central estimate)",
                "headers": ["AY", "Paid", "Case", "IBNR", "Ultimate"],
                "rows": [
                    ["2019", "$22M", "$8M", "$4M", "$34M"],
                    ["2020", "$18M", "$9M", "$5M", "$32M"],
                    ["2021", "$14M", "$10M", "$7M", "$31M"],
                    ["2022-2025", "$30M", "$24M", "$33M", "$87.2M"],
                ],
            }],
            risks=[
                {"risk": "Social inflation accelerates", "probability": "high", "impact": "high", "mitigation": "Severity trend stressed to 7%"},
                {"risk": "Reserving basis regulator scrutiny", "probability": "med", "impact": "med", "mitigation": "Methodology fully disclosed"},
                {"risk": "Reinsurance dispute on mature AYs", "probability": "low", "impact": "med", "mitigation": "Reins treaty reviewed"},
            ],
            recommendations=[
                {"action": "Strengthen 2019 AY by $4M", "rationale": "Aligns with updated tail development", "owner": "Reserving committee"},
                {"action": "Disclose methodology change in footnotes", "rationale": "Required by ASOP 41", "owner": "Signing actuary"},
            ],
            data_sources=[
                {"name": "Loss triangle data through 2025-12", "type": "internal_db", "confidence": 0.98},
                {"name": "AM Best severity trend report", "type": "web", "confidence": 0.9},
            ],
        ),
    },
    {
        "title": "Claims Report — Acme Warehouse Fire Loss",
        "format": "docx", "artifact_type": "claims_report",
        "audience": "internal_peer", "domain": "insurance",
        "narrative": (
            "Claim 2026-00482 — Acme Warehouse fire loss at Newark facility, "
            "date of loss 2026-03-22. Incurred: $4.8M (property) + $1.2M "
            "(business interruption). Coverage determination: property loss "
            "covered under Form CP 10 30, BI covered under Form CP 00 30. "
            "Preliminary investigation identifies electrical equipment failure; "
            "subrogation potential against equipment manufacturer Envoy "
            "Electronics ($2.1M est.). Reserves posted: $5.0M indemnity + "
            "$150K LAE. Salvage: minimal ($80K). Settlement posture: 70-day "
            "POL triggered, client cooperating. Likely final: $5.2-5.5M net of "
            "subro. Next step: retain cause-and-origin expert and coordinate "
            "with Envoy counsel."
        ),
        "findings": _f(
            metrics=[
                {"name": "Date of loss", "value": "2026-03-22", "source": "FNOL"},
                {"name": "Property loss", "value": "$4.8M", "source": "Preliminary proof"},
                {"name": "BI loss", "value": "$1.2M", "source": "6-week interruption"},
                {"name": "Subrogation estimate", "value": "$2.1M", "source": "C&O preliminary"},
            ],
            risks=[
                {"risk": "Subro limited by waiver-of-rights clause", "probability": "med", "impact": "high", "mitigation": "Legal reviewing Envoy contract"},
                {"risk": "Business interruption period extends beyond 12 weeks", "probability": "med", "impact": "med", "mitigation": "Mitigation plan with insured"},
                {"risk": "Smoke-damage contamination discovery", "probability": "low", "impact": "med", "mitigation": "Industrial-hygiene survey ordered"},
            ],
            recommendations=[
                {"action": "Retain cause-and-origin expert", "rationale": "Preserves subro theory", "owner": "Adjuster"},
                {"action": "Reserve at $5.0M indemnity, revisit at 60 days", "rationale": "Balances development with reporting needs", "owner": "Reserving committee"},
            ],
            data_sources=[
                {"name": "FNOL 2026-03-22", "type": "internal_db", "confidence": 1.0},
                {"name": "Preliminary C&O report 2026-03-28", "type": "vault_file", "confidence": 0.8},
            ],
        ),
    },
    {
        "title": "Renewal Strategy Memo — Sunrise Holdings Multi-Line Program",
        "format": "docx", "artifact_type": "renewal_strategy_memo",
        "audience": "client", "domain": "insurance",
        "narrative": (
            "Sunrise's renewal is 2026-06-30. Market is hardening in Property "
            "(+12% average), softening in D&O (-5%), flat in Liability. Their "
            "loss ratio has been 42% over 5 years — excellent. We've taken "
            "quotes from 4 carriers on Property and all 3 primary D&O markets. "
            "Recommended program: retain Travelers Property ($1.9M premium, "
            "same limits, +$100K deductible), replace AIG D&O with Chubb "
            "($720K premium, -8% vs expiring, better broadform Side A), "
            "retain Liberty GL flat at $580K. Total program $3.2M, down 4% "
            "on expiring despite Property hardening. Decision needed by 2026-"
            "05-15 to lock binding."
        ),
        "findings": _f(
            metrics=[
                {"name": "Expiring program total", "value": "$3.33M", "source": "Current schedule"},
                {"name": "Recommended total", "value": "$3.20M (-4%)", "source": "Quote sheet"},
                {"name": "5-year loss ratio", "value": "42%", "source": "Loss runs"},
                {"name": "Renewal deadline", "value": "2026-06-30", "source": "Expiring date"},
            ],
            tables=[{
                "title": "Renewal options",
                "headers": ["Line", "Carrier (proposed)", "Premium", "Limit", "Deductible", "Note"],
                "rows": [
                    ["Property", "Travelers (retain)", "$1.90M", "$100M", "$350K", "Hardening market; +$100K ded saves 6%"],
                    ["D&O", "Chubb (new)", "$720K", "$25M", "$250K retention", "Replaces AIG; better Side A"],
                    ["Liability", "Liberty (retain)", "$580K", "$50M/$50M", "$100K", "Flat renewal"],
                ],
            }],
            risks=[
                {"risk": "AIG D&O recaptures with aggressive pricing", "probability": "med", "impact": "med", "mitigation": "Chubb quote is firm"},
                {"risk": "Property CAT-exposed sites drive carrier non-renewal", "probability": "low", "impact": "high", "mitigation": "Travelers confirmed appetite"},
                {"risk": "Umbrella capacity shortfall", "probability": "low", "impact": "med", "mitigation": "Two markets pre-cleared"},
            ],
            recommendations=[
                {"action": "Bind recommended program", "rationale": "4% savings while improving D&O terms", "owner": "Account manager"},
                {"action": "Schedule stewardship call for 2026-05-01", "rationale": "Confirm decision before binding deadline", "owner": "Broker lead"},
            ],
            data_sources=[
                {"name": "Quote sheet 2026-04-10", "type": "vault_file", "confidence": 0.95},
                {"name": "Industry benchmarking CIAB report", "type": "web", "confidence": 0.85},
            ],
        ),
    },
    {
        "title": "Reinsurance Treaty Memo — Bayline Re Q/S 60/40 Renewal",
        "format": "docx", "artifact_type": "reinsurance_treaty_memo",
        "audience": "internal_peer", "domain": "insurance",
        "narrative": (
            "Bayline's quota-share treaty on personal auto is renewing at 2026-"
            "07-01. Expiring: 60% cession, 32% ceding commission, $200M GWP "
            "cession. Loss ratio 64% (2024) / 61% (2025). Reinsurer (Swiss "
            "Re) is proposing 55% cession, 30% ceding commission, with a new "
            "aggregate stop-loss at 95% LR attaching. Net result: better net "
            "economics for Bayline if loss ratio normalises, worse if it "
            "deteriorates. We're recommending acceptance with negotiated "
            "profit commission tier at LR < 58%. Treaty is 1-year; sunset "
            "clause is standard. Impact analysis run against 5,000 scenarios "
            "of loss ratio outcomes."
        ),
        "findings": _f(
            metrics=[
                {"name": "Expiring cession", "value": "60% QS", "source": "Expiring treaty"},
                {"name": "Proposed cession", "value": "55% QS", "source": "Swiss Re offer"},
                {"name": "GWP cession", "value": "$200M", "source": "2025 plan"},
                {"name": "Target ceding commission", "value": "32%", "source": "Retain current"},
            ],
            tables=[{
                "title": "Economic comparison (5,000-sim mean)",
                "headers": ["Metric", "Expiring (60/32)", "Proposed (55/30)", "Δ"],
                "rows": [
                    ["Net underwriting profit", "$8.2M", "$9.1M", "+$0.9M"],
                    ["Downside (95% VaR)", "-$3.4M", "-$4.8M", "-$1.4M"],
                    ["Capital charge reduction", "$14M", "$11M", "-$3M"],
                ],
            }],
            risks=[
                {"risk": "Loss ratio exceeds 70%", "probability": "low", "impact": "high", "mitigation": "Aggregate stop-loss caps downside"},
                {"risk": "Ceding commission compression continues", "probability": "med", "impact": "med", "mitigation": "Lock year; revisit next renewal"},
                {"risk": "Swiss Re downgrade", "probability": "low", "impact": "high", "mitigation": "Counterparty diversification"},
            ],
            recommendations=[
                {"action": "Bind Q/S 55/32 with profit commission tier", "rationale": "Better net economics at base case; stop-loss caps tail", "owner": "Treaty head"},
                {"action": "Diversify to second reinsurer at 20% share", "rationale": "Counterparty risk mitigation", "owner": "CUO"},
            ],
            data_sources=[
                {"name": "Expiring Q/S treaty 2025-07-01", "type": "vault_file", "confidence": 1.0},
                {"name": "Swiss Re proposal 2026-04-05", "type": "vault_file", "confidence": 1.0},
            ],
        ),
    },

    # ── CRE: 6 cells (none existing)
    {
        "title": "555 Metro Tower — CRE Investment Memo",
        "format": "docx", "artifact_type": "cre_investment_memo",
        "audience": "board", "domain": "commercial_real_estate",
        "narrative": (
            "555 Metro Tower is a 420,000 sqft Class-A office tower at 5th & "
            "Market, built 2012. Seller is motivated by fund wind-down; "
            "whisper price $185M ($440/sqft). In-place NOI $11.2M (6.05% "
            "cap), stabilised proforma $13.4M (7.24% cap) after $8M "
            "leasing-up capex. WALT 7.2 years, top-5 tenant concentration "
            "45%. Market: strong sub, 8% vacancy vs 14% submarket; rent "
            "roll 12% below market on rollover. Levered IRR 14.2% at $185M "
            "basis with 60% LTV 5-year fixed at 5.4%. Thesis: stable cash-"
            "flow with embedded mark-to-market. Recommend proceed at $180M "
            "with 90-day diligence."
        ),
        "findings": _f(
            metrics=[
                {"name": "Whisper price", "value": "$185M", "source": "Broker conversation"},
                {"name": "In-place NOI", "value": "$11.2M", "source": "2026 Q1 operating"},
                {"name": "Stabilised NOI", "value": "$13.4M", "source": "Proforma"},
                {"name": "Levered IRR", "value": "14.2%", "source": "Base case model"},
            ],
            tables=[{
                "title": "Sensitivity — Levered IRR",
                "headers": ["Exit Cap", "Rent Growth 2%", "Rent Growth 3%", "Rent Growth 4%"],
                "rows": [
                    ["6.00%", "11.8%", "13.5%", "15.1%"],
                    ["6.25%", "10.9%", "12.6%", "14.2%"],
                    ["6.50%", "10.1%", "11.7%", "13.3%"],
                ],
            }],
            risks=[
                {"risk": "Top tenant (18% of rent) vacates 2028", "probability": "med", "impact": "high", "mitigation": "Mark-to-market on rollover offsets"},
                {"risk": "Submarket supply wave 2027", "probability": "med", "impact": "med", "mitigation": "Class-A differentiation"},
                {"risk": "Cap rate decompression", "probability": "high", "impact": "high", "mitigation": "Fixed-rate debt through 2031"},
            ],
            recommendations=[
                {"action": "Bid $180M, 90-day DD", "rationale": "Inside levered IRR 13%+ target", "owner": "Acquisitions"},
                {"action": "Pre-negotiate 5-year fixed $110M loan", "rationale": "Rate lock at 5.4% is advantaged", "owner": "Capital markets"},
            ],
            data_sources=[
                {"name": "Rent roll 2026-04-01", "type": "vault_file", "confidence": 1.0},
                {"name": "CBRE submarket report Q1 2026", "type": "web", "confidence": 0.9},
            ],
        ),
    },
    {
        "title": "Harbor Plaza — CRE Valuation Report",
        "format": "docx", "artifact_type": "cre_valuation",
        "audience": "client", "domain": "commercial_real_estate",
        "narrative": (
            "Harbor Plaza is a 280,000 sqft mixed-use (office + retail) asset "
            "in the Harbor submarket. Valuation date 2026-04-10. Income "
            "approach yields $62M at 6.25% cap on $3.9M stabilised NOI. Sales "
            "comparison approach: 6 recent comps in 0.5-mile radius support "
            "$215-245/sqft; subject adjusted comes in at $228/sqft × 280k sqft "
            "= $63.8M. Cost approach less relevant given age (1998, 42% "
            "depreciated). Reconciled value $62.5M weighted 50/40/10. "
            "Assumptions: retail tenant (Target anchor) renews in 2029; 3% "
            "rent growth; 6.25% exit cap. Range $58-67M at 80% confidence."
        ),
        "findings": _f(
            metrics=[
                {"name": "Stabilised NOI", "value": "$3.9M", "source": "Proforma"},
                {"name": "Cap rate", "value": "6.25%", "source": "Comp evidence"},
                {"name": "Income approach", "value": "$62.0M", "source": "NOI / Cap"},
                {"name": "Concluded value", "value": "$62.5M", "source": "Weighted reconciliation"},
            ],
            tables=[{
                "title": "Comparable sales",
                "headers": ["Property", "Date", "Price", "$/sqft", "Cap", "Adjustment"],
                "rows": [
                    ["Bay Centre", "2025-Q4", "$48M", "$220", "6.3%", "+$5 (condition)"],
                    ["Wharf Plaza", "2025-Q3", "$65M", "$235", "6.1%", "-$10 (tenant mix)"],
                    ["Pier 12", "2025-Q2", "$42M", "$215", "6.5%", "+$8 (vintage)"],
                ],
            }],
            risks=[
                {"risk": "Target anchor non-renewal", "probability": "med", "impact": "high", "mitigation": "Scenario modeled"},
                {"risk": "Interest rate shock pushes cap rates up", "probability": "med", "impact": "high", "mitigation": "Sensitivity analysis"},
                {"risk": "Environmental liability (former industrial use)", "probability": "low", "impact": "high", "mitigation": "Phase I clean 2024"},
            ],
            recommendations=[
                {"action": "Conclude value at $62.5M", "rationale": "Triangulated; inside 80% confidence band", "owner": "Lead appraiser"},
                {"action": "Revalue at 12 months or on major tenant action", "rationale": "Target lease 2029 is value driver", "owner": "Client"},
            ],
            data_sources=[
                {"name": "Rent roll 2026-03", "type": "vault_file", "confidence": 0.95},
                {"name": "CoStar comp pull", "type": "web", "confidence": 0.85},
            ],
        ),
    },
    {
        "title": "Lease Abstract — Floor 12 Tenant Expansion",
        "format": "docx", "artifact_type": "lease_abstract",
        "audience": "internal_peer", "domain": "commercial_real_estate",
        "narrative": (
            "Abstracting the expansion lease for our largest tenant taking "
            "an additional 18,500 sqft on Floor 12 of the Metro Tower "
            "headquarters. Term 7 years co-terminus with existing lease, "
            "2027-07-01 through 2032-06-30. Base rent $58/sqft NNN, 3% "
            "annual escalations, $85/sqft TI allowance, 6 months free rent. "
            "Renewal option: one 5-year at fair market rent, 12-month notice. "
            "Use clause: general office + conference. Key provisions: standard "
            "SNDA, 10% parking allocation, right of first offer on Floor 11 "
            "if becomes vacant, expanded kitchen build-out permitted. "
            "Confidentiality and estoppel requirements standard."
        ),
        "findings": _f(
            metrics=[
                {"name": "Expansion area", "value": "18,500 sqft", "source": "Lease schedule"},
                {"name": "Term", "value": "7 years", "source": "Lease §2"},
                {"name": "Base rent", "value": "$58/sqft NNN", "source": "Lease §4"},
                {"name": "TI allowance", "value": "$85/sqft", "source": "Work letter"},
            ],
            tables=[{
                "title": "Key financial terms",
                "headers": ["Item", "Value"],
                "rows": [
                    ["Commencement", "2027-07-01"],
                    ["Expiry", "2032-06-30"],
                    ["Free rent", "6 months (months 1-6)"],
                    ["Annual escalation", "3.0%"],
                    ["Security deposit", "$165K"],
                ],
            }],
            risks=[
                {"risk": "TI budget overrun", "probability": "med", "impact": "med", "mitigation": "Hard cap at $85/sqft per lease"},
                {"risk": "Co-tenancy trigger", "probability": "low", "impact": "high", "mitigation": "No co-tenancy clause"},
                {"risk": "Relocation provision ambiguous", "probability": "low", "impact": "low", "mitigation": "Mutually agreed, 6mo notice"},
            ],
            recommendations=[
                {"action": "File abstract in lease management system", "rationale": "Standard lifecycle control", "owner": "Lease admin"},
                {"action": "Calendar rent commencement + escalations", "rationale": "Automated tickler", "owner": "Lease admin"},
            ],
            data_sources=[
                {"name": "Fully-executed lease 2026-04-08", "type": "vault_file", "confidence": 1.0},
            ],
        ),
    },
    {
        "title": "Summit Tech Campus — Offering Memorandum",
        "format": "docx", "artifact_type": "offering_memorandum",
        "audience": "board", "domain": "commercial_real_estate",
        "narrative": (
            "Marketing OM for Summit Tech Campus — 450,000 sqft Class-A, 4-"
            "building tech-tenant campus in the Summit submarket. Seller is "
            "the original developer retiring after 22 years. Asking $285M "
            "($633/sqft, 5.85% cap on $16.7M stabilised NOI). Tenant roster: "
            "Meridian Software (60% of rent, 2031 expiry), Apex Biotech (25%, "
            "2028), rest SMB tech. WALT 7.8 years weighted. Recent capex "
            "$12M (2023-24). Debt-free, free-and-clear delivery. Process: "
            "call for offers 2026-06-15, best-and-final 2026-07-20, 60-day "
            "close. Expected buyer profile: institutional LP + sponsor "
            "pairing, or strategic tech-focused fund."
        ),
        "findings": _f(
            metrics=[
                {"name": "Asking price", "value": "$285M", "source": "Listing"},
                {"name": "$/sqft", "value": "$633", "source": "Calc"},
                {"name": "Stabilised NOI", "value": "$16.7M", "source": "Proforma"},
                {"name": "WALT", "value": "7.8 years", "source": "Rent roll"},
            ],
            tables=[{
                "title": "Tenant roster — top tenants",
                "headers": ["Tenant", "% of Rent", "SF", "Expiry", "Credit"],
                "rows": [
                    ["Meridian Software", "60%", "270K", "2031", "BBB+"],
                    ["Apex Biotech", "25%", "112K", "2028", "Private"],
                    ["SMB tenants", "15%", "68K", "Rolling", "Varied"],
                ],
            }],
            risks=[
                {"risk": "Meridian concentration", "probability": "med", "impact": "high", "mitigation": "Meridian BBB+; multi-year lease"},
                {"risk": "Tech-sector rent correction", "probability": "med", "impact": "med", "mitigation": "Below-market rent roll"},
                {"risk": "Submarket supply pipeline 2027-28", "probability": "high", "impact": "med", "mitigation": "Class-A quality differentiates"},
            ],
            recommendations=[
                {"action": "Target institutional pairing buyers", "rationale": "Ticket size fits LP/sponsor model", "owner": "Capital markets team"},
                {"action": "Highlight capex-completeness", "rationale": "Reduces buyer capex underwriting", "owner": "Marketing"},
            ],
            data_sources=[
                {"name": "Rent roll 2026-04", "type": "vault_file", "confidence": 1.0},
                {"name": "Submarket survey Q1 2026", "type": "web", "confidence": 0.85},
            ],
        ),
    },
    {
        "title": "Crestwood Portfolio — Rent Roll Analysis",
        "format": "docx", "artifact_type": "rent_roll_analysis",
        "audience": "client", "domain": "commercial_real_estate",
        "narrative": (
            "Analysis of the 12-asset Crestwood portfolio rent roll as of "
            "2026-04-01. Total rentable 2.1M sqft, occupancy 91.2% "
            "(vs submarket 87%), WALT 5.4 years weighted by income. "
            "Rollover profile: 12% in 2027, 22% in 2028 (peak), 18% in "
            "2029. Top-10 tenant concentration 48% of income. In-place "
            "rents average 11% below current market — material mark-to-"
            "market opportunity. Three recently signed leases at $48-52/"
            "sqft confirm upside. Risks: 2028 peak rollover includes top "
            "tenant Silver Point (12% of income). Opportunities: $9.2M "
            "NOI uplift over 5-year hold if rents mark to $50 market."
        ),
        "findings": _f(
            metrics=[
                {"name": "Total rentable", "value": "2.1M sqft", "source": "Rent roll 2026-04"},
                {"name": "Occupancy", "value": "91.2%", "source": "Rent roll"},
                {"name": "WALT (income-weighted)", "value": "5.4 years", "source": "Analysis"},
                {"name": "Mark-to-market upside", "value": "$9.2M NOI/5yr", "source": "Modeled"},
            ],
            tables=[{
                "title": "Rollover profile",
                "headers": ["Year", "% of Income", "Primary tenant", "Market delta"],
                "rows": [
                    ["2027", "12%", "Mixed SMB", "+9%"],
                    ["2028", "22%", "Silver Point + 3 others", "+14%"],
                    ["2029", "18%", "Mixed mid-market", "+11%"],
                ],
            }],
            risks=[
                {"risk": "Silver Point non-renewal 2028", "probability": "med", "impact": "high", "mitigation": "Early renewal discussion"},
                {"risk": "Market rent decline reverses upside", "probability": "med", "impact": "high", "mitigation": "Leasing velocity diversification"},
                {"risk": "Vacancy rate drift", "probability": "low", "impact": "med", "mitigation": "Sub-95% target"},
            ],
            recommendations=[
                {"action": "Engage Silver Point on 2027 early renewal", "rationale": "Locks top tenant before peak rollover", "owner": "Asset manager"},
                {"action": "Phase leasing to smooth 2028 rollover", "rationale": "Avoids concentrated vacancy", "owner": "Leasing team"},
            ],
            data_sources=[
                {"name": "Rent roll 2026-04-01", "type": "vault_file", "confidence": 1.0},
                {"name": "Market rent survey", "type": "web", "confidence": 0.85},
            ],
        ),
    },
    {
        "title": "Crestwood Refinance — Capital Markets Memo",
        "format": "docx", "artifact_type": "capital_markets_memo",
        "audience": "board", "domain": "commercial_real_estate",
        "narrative": (
            "Refinance memo for the Crestwood portfolio's maturing $110M "
            "agency debt (matures 2026-09-15). Current balance $102M, "
            "in-place rate 3.8% fixed. Use of proceeds: refinance $110M "
            "(roll + $8M cash-out), fund $6M capex, distribute $2M. "
            "Recommended lender: JPM Chase; indicative $125M, 5.6% fixed "
            "7-year, 65% LTV on $192M appraised value, 1.28x DSCR. "
            "Two alternative LOIs (Wells Fargo 5.7% at 60% LTV, Blackstone "
            "5.9% at 70% LTV) provide tension. Decision needed 2026-06-"
            "15 to close before maturity."
        ),
        "findings": _f(
            metrics=[
                {"name": "Maturing debt", "value": "$102M", "source": "Loan balance 2026-04"},
                {"name": "Recommended new loan", "value": "$125M", "source": "JPM LOI"},
                {"name": "Rate", "value": "5.6% fixed 7yr", "source": "JPM indicative"},
                {"name": "DSCR", "value": "1.28x", "source": "NOI / debt service"},
            ],
            tables=[{
                "title": "Lender comparison",
                "headers": ["Lender", "Size", "Rate", "LTV", "DSCR", "Prepay"],
                "rows": [
                    ["JPM Chase", "$125M", "5.60%", "65%", "1.28x", "Open Yr 5"],
                    ["Wells Fargo", "$115M", "5.70%", "60%", "1.32x", "Open Yr 4"],
                    ["Blackstone", "$135M", "5.90%", "70%", "1.22x", "Yield maint."],
                ],
            }],
            risks=[
                {"risk": "Rate move before rate-lock", "probability": "med", "impact": "med", "mitigation": "Rate-lock on acceptance"},
                {"risk": "Appraisal shortfall", "probability": "low", "impact": "high", "mitigation": "JPM-accepted appraiser engaged"},
                {"risk": "JPM withdraws prior to close", "probability": "low", "impact": "high", "mitigation": "Wells backup priced"},
            ],
            recommendations=[
                {"action": "Accept JPM LOI; rate-lock this week", "rationale": "Lowest all-in rate + proceeds match need", "owner": "CFO"},
                {"action": "Keep Wells backup active through close", "rationale": "Counterparty risk mitigation", "owner": "Capital markets"},
            ],
            data_sources=[
                {"name": "LOI JPM 2026-04-08", "type": "vault_file", "confidence": 1.0},
                {"name": "Property appraisal Q1 2026", "type": "vault_file", "confidence": 0.95},
            ],
        ),
    },

    # ── Residential RE: 5 more (already have cma)
    {
        "title": "428 Elm Street — Listing Presentation",
        "format": "docx", "artifact_type": "listing_presentation",
        "audience": "client", "domain": "residential_real_estate",
        "narrative": (
            "Listing presentation for seller at 428 Elm Street — 4BR/3BA "
            "updated colonial on 0.3ac in Westfield. Recommended list "
            "price $1,185,000 (based on CMA of 5 recent comps). Expected "
            "DOM 14-21 days in current market. Marketing: 3D tour, "
            "professional photography, open house 2026-04-28, Facebook "
            "targeted, Zillow Premier agent exposure. Commission 5% "
            "(2.5% listing, 2.5% buyer). Service commitments: weekly "
            "stewardship call, all offers presented within 24 hours, "
            "disclosure handled. Pre-listing prep: stage master BR, "
            "pressure-wash exterior, touch-up front door. Timeline: list "
            "2026-04-25, accept offers by 2026-05-08."
        ),
        "findings": _f(
            metrics=[
                {"name": "Recommended list", "value": "$1,185,000", "source": "CMA analysis"},
                {"name": "Expected DOM", "value": "14-21 days", "source": "Submarket velocity"},
                {"name": "Commission", "value": "5%", "source": "Listing agreement"},
                {"name": "List date", "value": "2026-04-25", "source": "Marketing plan"},
            ],
            tables=[{
                "title": "Comparable sales (3 months)",
                "headers": ["Address", "Sold", "Price", "Beds/Baths", "DOM"],
                "rows": [
                    ["412 Elm", "2026-02-15", "$1.12M", "4/3", "11 days"],
                    ["18 Oak", "2026-03-02", "$1.22M", "4/2.5", "8 days"],
                    ["94 Maple", "2026-01-28", "$1.15M", "4/3", "17 days"],
                ],
            }],
            risks=[
                {"risk": "Market shifts mid-campaign", "probability": "low", "impact": "med", "mitigation": "2-week checkin; price adjust if needed"},
                {"risk": "Inspection findings delay", "probability": "med", "impact": "low", "mitigation": "Pre-inspection scheduled"},
                {"risk": "Appraisal below contract", "probability": "med", "impact": "med", "mitigation": "Appraiser packet prepped"},
            ],
            recommendations=[
                {"action": "List at $1,185,000", "rationale": "Anchored to comp midpoint with slight premium for updates", "owner": "Listing agent"},
                {"action": "Schedule open house 2026-04-28", "rationale": "First weekend post-list maximises traffic", "owner": "Admin"},
            ],
            data_sources=[
                {"name": "MLS comparable pull", "type": "internal_db", "confidence": 0.95},
                {"name": "Zillow market trends", "type": "web", "confidence": 0.85},
            ],
        ),
    },
    {
        "title": "1024 Ridge — Pricing Strategy Memo",
        "format": "docx", "artifact_type": "pricing_strategy_memo",
        "audience": "client", "domain": "residential_real_estate",
        "narrative": (
            "Pricing strategy for 1024 Ridge. Three tiers analysed: "
            "aggressive ($985K, 8-day expected DOM, $930K expected sale), "
            "market ($1.050M, 14-day DOM, $1.02M expected), premium "
            "($1.125M, 28+ day DOM, $1.05M expected with likely reduction). "
            "Net proceeds analysis accounts for commission 5%, transfer "
            "tax 0.6%, payoff $412K. Recommended: aggressive tier — "
            "multiple-offer competition is best anchor, creates momentum, "
            "and 90-day net proceeds are best at $930K sale. Fallback "
            "to market tier if no offers within 10 days."
        ),
        "findings": _f(
            metrics=[
                {"name": "Aggressive list", "value": "$985K", "source": "Strategy analysis"},
                {"name": "Market list", "value": "$1,050K", "source": "CMA midpoint"},
                {"name": "Premium list", "value": "$1,125K", "source": "Stretch target"},
                {"name": "Existing payoff", "value": "$412K", "source": "Lender estimate"},
            ],
            tables=[{
                "title": "Pricing tier comparison",
                "headers": ["Tier", "List", "Exp DOM", "Exp Sale", "Net proceeds"],
                "rows": [
                    ["Aggressive", "$985K", "8 days", "$930K", "$474K"],
                    ["Market", "$1.05M", "14 days", "$1.02M", "$522K"],
                    ["Premium", "$1.125M", "28+ days", "$1.05M", "$538K"],
                ],
            }],
            risks=[
                {"risk": "Multiple-offer situation not realised", "probability": "low", "impact": "med", "mitigation": "Pre-market to buyer-agent network"},
                {"risk": "Aggressive pricing misread as problematic", "probability": "low", "impact": "low", "mitigation": "Marketing messaging emphasises value"},
                {"risk": "Market shifts during listing", "probability": "med", "impact": "med", "mitigation": "Weekly price review"},
            ],
            recommendations=[
                {"action": "List aggressive at $985K", "rationale": "Momentum + competition + best net in-market", "owner": "Listing agent"},
                {"action": "Pre-market to 15-agent network", "rationale": "Ensures immediate offer density", "owner": "Agent"},
            ],
            data_sources=[
                {"name": "MLS comps 90-day", "type": "internal_db", "confidence": 0.95},
                {"name": "Lender payoff estimate", "type": "vault_file", "confidence": 1.0},
            ],
        ),
    },
    {
        "title": "2824 Canyon Road — Rental Yield Report",
        "format": "docx", "artifact_type": "rental_yield_report",
        "audience": "client", "domain": "residential_real_estate",
        "narrative": (
            "Rental yield analysis for investor acquiring 2824 Canyon Road. "
            "Purchase price $620K, transaction costs $18K. Market rent "
            "comparable $3,600/month based on 4 nearby comps. Gross yield "
            "6.77%. Operating expenses: taxes $7,800, insurance $1,800, "
            "management 8% ($3,456), maintenance reserve 5% ($2,160), "
            "vacancy 5% ($2,160). Net yield 4.58%. Year-1 cash-on-cash at "
            "25% down / $155K = 6.2% after debt service. Break-even "
            "occupancy 78%. Recommend proceed if investor's required "
            "return is 6%+ and holds 5+ years."
        ),
        "findings": _f(
            metrics=[
                {"name": "Purchase price", "value": "$620K", "source": "Offer"},
                {"name": "Gross rent", "value": "$3,600/mo", "source": "Comp rents"},
                {"name": "Net yield", "value": "4.58%", "source": "Expense-adjusted"},
                {"name": "Cash-on-cash Yr1", "value": "6.2%", "source": "25% down model"},
            ],
            tables=[{
                "title": "Operating expense budget",
                "headers": ["Line", "Annual", "% of GPR"],
                "rows": [
                    ["Taxes", "$7,800", "18.1%"],
                    ["Insurance", "$1,800", "4.2%"],
                    ["Management (8%)", "$3,456", "8.0%"],
                    ["Maintenance reserve", "$2,160", "5.0%"],
                    ["Vacancy (5%)", "$2,160", "5.0%"],
                ],
            }],
            risks=[
                {"risk": "Rent softening 2027", "probability": "med", "impact": "med", "mitigation": "Conservative rent assumption"},
                {"risk": "Capex surprise", "probability": "med", "impact": "high", "mitigation": "Pre-purchase inspection"},
                {"risk": "Rate reset increases debt service", "probability": "low", "impact": "med", "mitigation": "Fixed-rate 30-year"},
            ],
            recommendations=[
                {"action": "Proceed if 5+ year hold horizon", "rationale": "Yield meets target at base case", "owner": "Investor"},
                {"action": "Budget $8K Year-1 capex", "rationale": "HVAC at end-of-life per inspection", "owner": "Investor"},
            ],
            data_sources=[
                {"name": "Rentometer + Zillow rent comps", "type": "web", "confidence": 0.85},
                {"name": "Pre-purchase inspection 2026-04-08", "type": "vault_file", "confidence": 0.9},
            ],
        ),
    },
    {
        "title": "Mortgage Scenario Analysis — Patel Acquisition",
        "format": "docx", "artifact_type": "mortgage_scenario_analysis",
        "audience": "client", "domain": "residential_real_estate",
        "narrative": (
            "Mortgage scenarios for Patel family purchase of $780K home. "
            "Pre-qualified at 6.4% (30-year) or 5.9% (15-year) based on "
            "credit 762 and DTI 28%. Grid considers 10%/20%/25% down × 15/"
            "30 yr × conventional/FHA. Recommended: 20% down ($156K), 30-"
            "year conventional at 6.4%, monthly $3,908 P+I — consistent "
            "with their $4,500/mo target and preserves cash reserve. 15-"
            "year saves $240K in interest but raises monthly by $1,320 "
            "over target. Refinance break-even at 1.0% rate drop is 28 "
            "months — reasonable in current cycle."
        ),
        "findings": _f(
            metrics=[
                {"name": "Purchase price", "value": "$780K", "source": "Contract"},
                {"name": "Recommended scenario", "value": "20% down, 30-yr @ 6.4%", "source": "Decision grid"},
                {"name": "Monthly P+I", "value": "$3,908", "source": "Calculated"},
                {"name": "Total interest (life)", "value": "$783K", "source": "Amortisation"},
            ],
            tables=[{
                "title": "Scenario grid",
                "headers": ["Down %", "Term", "Rate", "Monthly P+I", "Total interest"],
                "rows": [
                    ["10%", "30 yr", "6.55%", "$4,469", "$907K"],
                    ["20%", "30 yr", "6.40%", "$3,908", "$783K"],
                    ["20%", "15 yr", "5.90%", "$5,228", "$318K"],
                    ["25%", "30 yr", "6.35%", "$3,648", "$729K"],
                ],
            }],
            risks=[
                {"risk": "Rate drops post-close → miss refi window", "probability": "med", "impact": "med", "mitigation": "Refi break-even analysis prepared"},
                {"risk": "PMI required at 10% down", "probability": "high", "impact": "med", "mitigation": "20% recommended avoids"},
                {"risk": "Cash reserve depletion at 25% down", "probability": "high", "impact": "high", "mitigation": "20% preserves 6mo reserves"},
            ],
            recommendations=[
                {"action": "Proceed with 20% down, 30-yr", "rationale": "Balances monthly, reserve, optionality", "owner": "Borrower"},
                {"action": "Monitor rates for refi opportunity", "rationale": "28-mo break-even at 1.0% drop", "owner": "Advisor"},
            ],
            data_sources=[
                {"name": "Lender pre-qual letter", "type": "vault_file", "confidence": 1.0},
                {"name": "Freddie Mac rate survey", "type": "web", "confidence": 0.95},
            ],
        ),
    },
    {
        "title": "Buyer Presentation — Chen Family Home Search",
        "format": "docx", "artifact_type": "buyer_presentation",
        "audience": "client", "domain": "residential_real_estate",
        "narrative": (
            "Buyer representation presentation for Chen family. Budget "
            "$850K-$950K, target Highland district, minimum 4BR/2.5BA, "
            "0.2+ acre, strong schools (top decile), 15-minute commute "
            "maximum. Process overview: pre-approval finalised at Wells "
            "Fargo (6.3%), home search 4-8 weeks typical, 14-day "
            "inspection window standard, 45-day close. Market context: "
            "inventory tight in target area (1.8 months supply), multiple-"
            "offer situations common. Our service: saved MLS search, "
            "weekly tour planning, offer strategy with escalation clauses "
            "where appropriate, negotiation. Buyer-broker compensation "
            "disclosure: 2.5% from seller where offered, buyer-paid shortfall "
            "capped at $5K."
        ),
        "findings": _f(
            metrics=[
                {"name": "Budget range", "value": "$850-950K", "source": "Pre-qualification"},
                {"name": "Target area", "value": "Highland district", "source": "Buyer intake"},
                {"name": "Inventory", "value": "1.8 months supply", "source": "MLS stats Q1 2026"},
                {"name": "Buyer-broker fee", "value": "2.5% (capped at $5K self-pay)", "source": "BBA"},
            ],
            tables=[{
                "title": "Process timeline",
                "headers": ["Phase", "Duration", "Key milestone"],
                "rows": [
                    ["Search + offer", "4-8 weeks", "Accepted offer"],
                    ["Due diligence", "14 days", "Inspection + appraisal"],
                    ["Financing + close", "30 days", "Keys"],
                ],
            }],
            risks=[
                {"risk": "Budget insufficient for target area", "probability": "med", "impact": "high", "mitigation": "Expand to 2 adjacent zones"},
                {"risk": "Appraisal gap in competitive offer", "probability": "med", "impact": "med", "mitigation": "Appraisal-gap clause strategy prepped"},
                {"risk": "Rate increase pre-close", "probability": "low", "impact": "med", "mitigation": "Rate-lock at offer acceptance"},
            ],
            recommendations=[
                {"action": "Sign buyer-broker agreement today", "rationale": "Unlocks representation + access", "owner": "Buyer"},
                {"action": "Tour 4-6 candidates weekend of 2026-04-20", "rationale": "Builds reference base for offer decisions", "owner": "Agent"},
            ],
            data_sources=[
                {"name": "Wells Fargo pre-qual letter", "type": "vault_file", "confidence": 1.0},
                {"name": "MLS market snapshot Q1 2026", "type": "internal_db", "confidence": 0.95},
            ],
        ),
    },

    # ── Consulting: 5 more (already have strategic_recommendation)
    {
        "title": "Atlas Group — 3-Year Transformation Roadmap",
        "format": "docx", "artifact_type": "transformation_roadmap",
        "audience": "executive", "domain": "consulting",
        "narrative": (
            "Atlas Group's 3-year transformation roadmap: moving from "
            "decentralised country-led operating model to a global "
            "business-unit model with shared services backbone. Phase 1 "
            "(0-6 months): foundation — governance design, shared-services "
            "blueprint, communication cascade. Phase 2 (6-18 months): "
            "core build — ERP migration, functional re-org, SSC go-live "
            "in two waves (EMEA then Americas). Phase 3 (18+ months): "
            "optimisation — process standardisation, automation, "
            "continuous improvement. Investment envelope $42M, expected "
            "annual benefit $18M (recurring from Month 24). Top risks: "
            "leadership alignment (CEO committed; 2 country heads lukewarm), "
            "ERP implementation timeline, change fatigue."
        ),
        "findings": _f(
            metrics=[
                {"name": "Investment envelope", "value": "$42M", "source": "Business case"},
                {"name": "Annual benefit (steady)", "value": "$18M", "source": "Workstream roll-up"},
                {"name": "Payback", "value": "2.5 years", "source": "Modeled"},
                {"name": "Workstreams", "value": "6", "source": "Design"},
            ],
            tables=[{
                "title": "Phase milestones",
                "headers": ["Phase", "Duration", "Key milestone"],
                "rows": [
                    ["Foundation", "0-6 mo", "Governance approved; SSC blueprint signed"],
                    ["Core build", "6-18 mo", "ERP live wave 1; EMEA SSC live"],
                    ["Optimisation", "18-36 mo", "90% process standardisation; $18M run-rate"],
                ],
            }],
            risks=[
                {"risk": "2 country heads unsupportive", "probability": "high", "impact": "high", "mitigation": "CEO-led engagement plan; exit plan if needed"},
                {"risk": "ERP implementation overrun", "probability": "med", "impact": "high", "mitigation": "Phased rollout; parallel-running"},
                {"risk": "Change fatigue", "probability": "med", "impact": "med", "mitigation": "Dedicated change-mgmt team"},
            ],
            recommendations=[
                {"action": "Approve business case at 2026-Q2 board", "rationale": "Starts clock on Phase 1 foundational work", "owner": "CEO"},
                {"action": "Appoint transformation director", "rationale": "Senior accountability from day 1", "owner": "HR + CEO"},
            ],
            data_sources=[
                {"name": "Current-state assessment 2026-02", "type": "vault_file", "confidence": 0.9},
                {"name": "ERP vendor RFP responses", "type": "vault_file", "confidence": 0.85},
            ],
        ),
    },
    {
        "title": "Apex Industries — Org Design Document",
        "format": "docx", "artifact_type": "org_design_document",
        "audience": "executive", "domain": "consulting",
        "narrative": (
            "Org design for Apex Industries post-acquisition integration. "
            "Design principles: customer-centricity, fewest layers, clear "
            "accountability, capacity for M&A. Two options: (A) preserve "
            "two-BU structure with shared-services overlay (lower risk, "
            "longer time-to-value); (B) full integration into single-BU "
            "structure with regional P&Ls (higher disruption, faster "
            "synergy). Recommended: Option B with 9-month transition. "
            "Target structure: 1 CEO, 4 functional SVPs, 3 regional MDs, "
            "spans 6-10 direct reports. Role definitions for 18 top roles; "
            "transition plan sequences leadership selection (Month 1-2), "
            "cascade (Month 3-6), operating model go-live (Month 7-9)."
        ),
        "findings": _f(
            metrics=[
                {"name": "Target headcount", "value": "1,840 (vs 2,020 pre)", "source": "Modeled reduction"},
                {"name": "Synergy capture", "value": "$22M annual", "source": "Deal model"},
                {"name": "Top roles in scope", "value": "18", "source": "Org chart"},
                {"name": "Transition duration", "value": "9 months", "source": "Plan"},
            ],
            tables=[{
                "title": "Role definitions — top 5",
                "headers": ["Role", "Reports to", "Span", "Key accountabilities"],
                "rows": [
                    ["CEO", "Board", "4 SVPs", "Strategy, capital, talent"],
                    ["SVP Commercial", "CEO", "3 RMs", "Revenue, pricing, channels"],
                    ["SVP Operations", "CEO", "5 VPs", "Supply, quality, cost"],
                    ["SVP Product", "CEO", "6 VPs", "Roadmap, P&L per product line"],
                    ["SVP People", "CEO", "4 VPs", "Talent, culture, org dev"],
                ],
            }],
            risks=[
                {"risk": "Key-talent flight risk during selection", "probability": "high", "impact": "high", "mitigation": "Retention packages for top-50"},
                {"risk": "Dual-running period confusion", "probability": "high", "impact": "med", "mitigation": "Clear RACI at SSR launch"},
                {"risk": "Customer disruption during transition", "probability": "med", "impact": "high", "mitigation": "Frozen customer coverage plan"},
            ],
            recommendations=[
                {"action": "Approve Option B with 9-month transition", "rationale": "Faster synergy capture; preserves customer continuity with coverage plan", "owner": "CEO + Board"},
                {"action": "Begin top-50 retention discussions immediately", "rationale": "Announcement of integration creates flight window", "owner": "CHRO"},
            ],
            data_sources=[
                {"name": "Current org chart (both companies)", "type": "vault_file", "confidence": 1.0},
                {"name": "Deal diligence — culture assessment", "type": "vault_file", "confidence": 0.8},
            ],
        ),
    },
    {
        "title": "Sales Productivity — Benchmark Study",
        "format": "docx", "artifact_type": "benchmark_study",
        "audience": "executive", "domain": "consulting",
        "narrative": (
            "Benchmark study of Apex sales productivity vs 12 peers in "
            "the mid-market SaaS segment. Data sources: public filings, "
            "private sub-sector database, 4 expert interviews. Methodology: "
            "normalise for revenue scale, geography, product mix. Key "
            "findings: Apex ranks in Q3 on revenue-per-rep ($840K vs "
            "Q1 $1.35M, Q2 median $1.02M), Q4 on quota attainment (61% vs "
            "median 72%), Q2 on sales-cycle length (38 days vs median 42). "
            "Gaps concentrate in AE tooling (CRM discipline), onboarding "
            "(ramp 7 months vs median 4), and territory design "
            "(imbalanced coverage). Top-quartile practices: weekly deal "
            "reviews, AI-assisted forecasting, MEDDIC qualification. "
            "Expected uplift if closed to median: $12M ARR incremental."
        ),
        "findings": _f(
            metrics=[
                {"name": "Revenue/rep (Apex)", "value": "$840K", "source": "2025 financials"},
                {"name": "Peer median rev/rep", "value": "$1.02M", "source": "Benchmark dataset"},
                {"name": "Apex ranking", "value": "Q3 revenue-per-rep", "source": "Peer analysis"},
                {"name": "Incremental ARR if closed to median", "value": "$12M", "source": "Modeled uplift"},
            ],
            tables=[{
                "title": "Quartile analysis",
                "headers": ["Metric", "Apex", "Q1", "Median", "Q4"],
                "rows": [
                    ["Revenue / rep", "$840K", "$1.35M", "$1.02M", "$660K"],
                    ["Quota attainment", "61%", "82%", "72%", "54%"],
                    ["Sales-cycle (days)", "38", "28", "42", "62"],
                    ["Ramp time (months)", "7", "3", "4", "9"],
                ],
            }],
            risks=[
                {"risk": "Peer data quality variability", "probability": "med", "impact": "med", "mitigation": "Triangulation across 3 sources"},
                {"risk": "Apex segment misalignment with benchmark", "probability": "low", "impact": "med", "mitigation": "Segment-specific normalisation"},
                {"risk": "Internal resistance to change", "probability": "high", "impact": "high", "mitigation": "CRO-sponsored working group"},
            ],
            recommendations=[
                {"action": "Prioritise AE onboarding redesign", "rationale": "Biggest gap; 3-month ramp reduction = ~$3M ARR", "owner": "CRO"},
                {"action": "Deploy MEDDIC pilot in EMEA", "rationale": "Top-quartile practice; low-cost fast test", "owner": "Sales ops"},
            ],
            data_sources=[
                {"name": "Apex 2025 sales data", "type": "internal_db", "confidence": 0.95},
                {"name": "Peer 10-K filings + survey database", "type": "web", "confidence": 0.85},
            ],
        ),
    },
    {
        "title": "Client Proposal — BlueCrest Operating Model Redesign",
        "format": "docx", "artifact_type": "client_proposal",
        "audience": "executive", "domain": "consulting",
        "narrative": (
            "Proposal for BlueCrest's operating-model redesign. Scope: "
            "front-to-back review of commercial operations, target "
            "operating model design, 90-day implementation roadmap. "
            "Our approach: 4 workstreams (customer, channel, operations, "
            "tech), 16-week engagement, 6-FTE team led by Partner Jane "
            "Kim. Deliverables: current-state assessment, 2 target-state "
            "options, recommended TOM, org blueprint, business case. "
            "Team: 1 partner, 1 engagement manager, 3 consultants, 1 "
            "specialist. Timeline: kickoff 2026-05-05, final deliverable "
            "2026-08-28. Fees: $1.6M fixed; expenses capped at $80K; "
            "payment milestones at kickoff, midpoint, final. References "
            "available from 3 recent similar engagements."
        ),
        "findings": _f(
            metrics=[
                {"name": "Engagement length", "value": "16 weeks", "source": "Scope"},
                {"name": "Team size", "value": "6 FTEs", "source": "Staffing"},
                {"name": "Fee", "value": "$1.6M fixed", "source": "Commercials"},
                {"name": "Start date", "value": "2026-05-05", "source": "Proposed kickoff"},
            ],
            tables=[{
                "title": "Workstreams and deliverables",
                "headers": ["Workstream", "Lead", "Key deliverable", "Week"],
                "rows": [
                    ["Customer", "EM", "Customer segmentation + journey", "4"],
                    ["Channel", "Consultant", "Channel mix optimisation", "8"],
                    ["Operations", "Specialist", "TOM blueprint", "12"],
                    ["Tech", "Consultant", "Tech landscape + gap", "12"],
                ],
            }],
            risks=[
                {"risk": "Client data availability", "probability": "med", "impact": "med", "mitigation": "Data-room SLA in MSA"},
                {"risk": "Key-person dependency at BlueCrest", "probability": "med", "impact": "high", "mitigation": "Steerco cadence + backup sponsor"},
                {"risk": "Scope creep mid-engagement", "probability": "high", "impact": "med", "mitigation": "Change-request protocol"},
            ],
            recommendations=[
                {"action": "Execute SOW 2026-04-22 for 2026-05-05 kickoff", "rationale": "Mobilisation lead-time protects schedule", "owner": "Partner + BlueCrest COO"},
                {"action": "Align on success metrics in Week 1", "rationale": "Tight metric set keeps engagement on-target", "owner": "EM + BlueCrest COO"},
            ],
            data_sources=[
                {"name": "BlueCrest RFP 2026-03-12", "type": "vault_file", "confidence": 1.0},
                {"name": "3 recent engagement case studies", "type": "vault_file", "confidence": 0.95},
            ],
        ),
    },
    {
        "title": "PostMerger Integration — Change Management Plan",
        "format": "docx", "artifact_type": "change_management_plan",
        "audience": "executive", "domain": "consulting",
        "narrative": (
            "Change management plan for the Helix-Zenith merger "
            "integration. 3,200 employees impacted. Plan uses ADKAR "
            "framework. Stakeholder readiness varies: executives high, "
            "managers mixed, frontline low (lack of clarity on role "
            "impacts). Communications plan: CEO town-halls every 2 "
            "weeks, manager cascade briefs, weekly FAQ digest, "
            "dedicated integration email box. Training plan: role-"
            "changed employees get 20-hour bootcamp, managers get "
            "change-leadership workshop. Resistance management: 3 "
            "anticipated hotspots (sales org, EU operations, IT). "
            "Success metrics: adoption rate 90%+ of new tools by "
            "Month 6, voluntary attrition <12% during transition, "
            "eNPS stable."
        ),
        "findings": _f(
            metrics=[
                {"name": "Employees impacted", "value": "3,200", "source": "Integration scope"},
                {"name": "Framework", "value": "ADKAR", "source": "Methodology choice"},
                {"name": "Target adoption rate", "value": "90%+ by Mo6", "source": "Success criteria"},
                {"name": "Voluntary attrition cap", "value": "<12%", "source": "Benchmark + plan"},
            ],
            tables=[{
                "title": "Stakeholder readiness heatmap",
                "headers": ["Group", "Awareness", "Desire", "Knowledge", "Ability", "Reinforcement"],
                "rows": [
                    ["Executive", "H", "H", "M", "M", "H"],
                    ["Manager", "M", "M", "L", "L", "M"],
                    ["Frontline", "L", "L", "L", "L", "L"],
                ],
            }],
            risks=[
                {"risk": "Sales org flight risk", "probability": "high", "impact": "high", "mitigation": "Retention packages; dedicated comms"},
                {"risk": "EU works-council pushback", "probability": "high", "impact": "med", "mitigation": "Early engagement + legal counsel"},
                {"risk": "IT tool-adoption lag", "probability": "med", "impact": "med", "mitigation": "Training + adoption champions"},
            ],
            recommendations=[
                {"action": "Launch weekly FAQ digest within 14 days", "rationale": "Addresses frontline awareness gap", "owner": "Comms lead"},
                {"action": "Deploy 8 change champions across BUs", "rationale": "Peer-led adoption multiplier", "owner": "Integration lead"},
            ],
            data_sources=[
                {"name": "Pulse survey 2026-04-01", "type": "internal_db", "confidence": 0.9},
                {"name": "Prior merger case studies", "type": "web", "confidence": 0.8},
            ],
        ),
    },

    # ── Marketing: 6 cells (none existing)
    {
        "title": "Helios — Positioning Document",
        "format": "docx", "artifact_type": "positioning_doc",
        "audience": "executive", "domain": "marketing",
        "narrative": (
            "Positioning for Helios enterprise security platform. Target: "
            "CISOs at Fortune 1000 with hybrid infrastructure. Frame of "
            "reference: enterprise security platforms (not point tools; "
            "not pure-cloud). Point of difference: unified visibility "
            "across on-prem + cloud + endpoint in a single pane of glass, "
            "delivered via agent-less architecture. RTB: 47 F1000 customers, "
            "best-in-class Mandiant response SLA, SOC 2 Type II + ISO 27001, "
            "NIST-aligned 2.0 framework mapping. Brand personality: "
            "trusted-expert / understated-confidence (not aggressive). "
            "Messaging: primary ('See everything, protect everywhere'), "
            "3 pillar messages (visibility, prevention, response)."
        ),
        "findings": _f(
            metrics=[
                {"name": "Target", "value": "F1000 CISOs, hybrid infra", "source": "Segment analysis"},
                {"name": "Active F1000 customers", "value": "47", "source": "Customer roster"},
                {"name": "Competitive set", "value": "CrowdStrike, Palo Alto, SentinelOne", "source": "Win/loss data"},
                {"name": "Response SLA", "value": "Industry-leading (Mandiant-grade)", "source": "Product"},
            ],
            tables=[{
                "title": "Competitor positioning teardown",
                "headers": ["Competitor", "Positioning", "Our differentiation"],
                "rows": [
                    ["CrowdStrike", "Cloud-first XDR", "We span on-prem too"],
                    ["Palo Alto", "Integrated platform", "We're agent-less (faster deploy)"],
                    ["SentinelOne", "Autonomous AI", "We pair AI with expert human response"],
                ],
            }],
            risks=[
                {"risk": "Market recategorisation (XDR vs SIEM vs Platform)", "probability": "med", "impact": "med", "mitigation": "Position at category intersection"},
                {"risk": "Legacy 'visibility' messaging dated", "probability": "low", "impact": "low", "mitigation": "Modernised tagline test"},
                {"risk": "F1000 sales cycle lengthens", "probability": "med", "impact": "high", "mitigation": "ABM + champion program"},
            ],
            recommendations=[
                {"action": "Adopt new positioning statement", "rationale": "Sharpens vs CS and Palo Alto; RTB strong", "owner": "CMO"},
                {"action": "Refresh web + sales collateral by Q3", "rationale": "Cascades messaging to touchpoints", "owner": "Brand + sales enablement"},
            ],
            data_sources=[
                {"name": "Win/loss interviews Q4 2025-Q1 2026", "type": "internal_db", "confidence": 0.9},
                {"name": "Gartner Magic Quadrant 2026", "type": "web", "confidence": 0.85},
            ],
        ),
    },
    {
        "title": "Q3 Demand-Gen Campaign Plan",
        "format": "docx", "artifact_type": "campaign_plan",
        "audience": "executive", "domain": "marketing",
        "narrative": (
            "Q3 demand-gen plan for ReadyLabs. Objective: 320 MQLs and "
            "42 SQLs from new enterprise segment. Audience: Product "
            "Leaders + Directors at B2B SaaS 500-5000 employees. "
            "Insight: they're overwhelmed by tool sprawl and measuring "
            "PM productivity is broken. Campaign idea: 'Fewer tools, "
            "clearer signal' — centred on a new ProductOps benchmark "
            "report. Channels: LinkedIn programmatic (35%), webinar "
            "series (25%), content syndication (20%), events (15%), SEO "
            "(5%). Budget $480K over 12 weeks. Creative: 3 ad sets, 1 "
            "report download, 2 webinars, 1 in-person event. KPIs: MQLs, "
            "SQLs, meeting rate, pipeline created. Attribution: "
            "multi-touch with first-and-last weighted."
        ),
        "findings": _f(
            metrics=[
                {"name": "Budget", "value": "$480K", "source": "Q3 plan"},
                {"name": "MQL target", "value": "320", "source": "Goal-setting"},
                {"name": "SQL target", "value": "42", "source": "13% conversion"},
                {"name": "Campaign duration", "value": "12 weeks", "source": "Plan"},
            ],
            tables=[{
                "title": "Channel allocation",
                "headers": ["Channel", "Spend", "% of total", "Target KPI"],
                "rows": [
                    ["LinkedIn programmatic", "$168K", "35%", "120 MQLs"],
                    ["Webinars", "$120K", "25%", "80 MQLs"],
                    ["Content syndication", "$96K", "20%", "70 MQLs"],
                    ["Events", "$72K", "15%", "30 MQLs + 12 meetings"],
                    ["SEO", "$24K", "5%", "20 MQLs"],
                ],
            }],
            risks=[
                {"risk": "LinkedIn creative fatigue", "probability": "high", "impact": "med", "mitigation": "3 creative rotations + weekly refresh"},
                {"risk": "Webinar attendance softness", "probability": "med", "impact": "med", "mitigation": "Benchmark-report distribution backup"},
                {"risk": "Event timing conflict with competitor event", "probability": "low", "impact": "high", "mitigation": "Date check done"},
            ],
            recommendations=[
                {"action": "Launch LinkedIn wave 1 on 2026-07-07", "rationale": "Earliest wave captures pre-Q4 planning budget", "owner": "Paid media lead"},
                {"action": "Gate benchmark report at 350 MQLs", "rationale": "Single-conversion anchor across channels", "owner": "Content lead"},
            ],
            data_sources=[
                {"name": "Q2 pipeline performance", "type": "internal_db", "confidence": 0.95},
                {"name": "LinkedIn audience report", "type": "web", "confidence": 0.9},
            ],
        ),
    },
    {
        "title": "Verve — Brand Strategy Document",
        "format": "docx", "artifact_type": "brand_strategy_document",
        "audience": "executive", "domain": "marketing",
        "narrative": (
            "Brand strategy for Verve, launching into the creator-economy "
            "tools market. Purpose: to give independent creators tools "
            "that unify their business (content, commerce, community) so "
            "they can focus on craft. Positioning: the business platform "
            "for serious creators. Personality: respectful-partner "
            "(not hype), craftsperson-at-heart, modern-classic "
            "aesthetic. Architecture: masterbrand with 2 sub-products "
            "(Studio, Commerce). Messaging framework: master narrative "
            "+ 3 pillars (do your work, run your business, grow your "
            "audience). Visual identity principles: typography-led, "
            "photography-rich, restrained colour palette. Verbal "
            "identity: clear, knowledgeable, never patronising."
        ),
        "findings": _f(
            metrics=[
                {"name": "Target audience", "value": "Serious creators ($100K+ annual rev)", "source": "Segmentation"},
                {"name": "Competitive set", "value": "Substack, Kajabi, Podia", "source": "Market map"},
                {"name": "Sub-products", "value": "2 (Studio, Commerce)", "source": "Product roadmap"},
                {"name": "Launch horizon", "value": "Q3 2026", "source": "Launch plan"},
            ],
            tables=[{
                "title": "Brand architecture",
                "headers": ["Level", "Brand", "Role", "Audience"],
                "rows": [
                    ["Masterbrand", "Verve", "Platform umbrella", "All creators"],
                    ["Sub-brand", "Verve Studio", "Content tools", "Writers + video creators"],
                    ["Sub-brand", "Verve Commerce", "Monetisation tools", "Creators with products"],
                ],
            }],
            risks=[
                {"risk": "Over-crowded creator-tools market", "probability": "high", "impact": "high", "mitigation": "Differentiation: integrated + premium"},
                {"risk": "Masterbrand dilution from sub-brands", "probability": "med", "impact": "med", "mitigation": "Strict sub-brand guidelines"},
                {"risk": "Brand voice read as elitist", "probability": "med", "impact": "med", "mitigation": "User-centered voice testing"},
            ],
            recommendations=[
                {"action": "Finalise brand book by 2026-06-01", "rationale": "Backfills Q3 launch sequence", "owner": "Brand director"},
                {"action": "Test positioning with 40 serious creators", "rationale": "Validates before launch investment", "owner": "Research lead"},
            ],
            data_sources=[
                {"name": "Creator-economy research 2025-Q4", "type": "vault_file", "confidence": 0.85},
                {"name": "Competitive teardown", "type": "vault_file", "confidence": 0.9},
            ],
        ),
    },
    {
        "title": "Creative Brief — Summer Launch Campaign",
        "format": "docx", "artifact_type": "creative_brief",
        "audience": "internal_peer", "domain": "marketing",
        "narrative": (
            "Creative brief for Summer Launch 2026 campaign. Project: "
            "launch Verve Commerce to existing Studio users. Objective: "
            "drive 12% trial uptake in first 30 days. Audience: "
            "Verve Studio users who have 10K+ followers or $5K+ monthly "
            "revenue. Insight: they already sell informally (Gumroad, "
            "Stripe links) and want it all in one place. Single-minded "
            "proposition: 'Your shop, built into your brand.' Tone: "
            "confident but warm. Mandatories: Verve wordmark + Commerce "
            "sub-brand lockup, 'Launching summer 2026' date framing. "
            "Formats: 6 social stills, 2 video hero assets (:30 + :60), "
            "1 email hero, 3 landing page variants. Timeline: creative "
            "delivery 2026-06-15, launch 2026-07-01."
        ),
        "findings": _f(
            metrics=[
                {"name": "Objective", "value": "12% trial uptake in 30 days", "source": "Q3 KPI"},
                {"name": "Audience size", "value": "12,400 qualified Studio users", "source": "CRM segment"},
                {"name": "Delivery date", "value": "2026-06-15", "source": "Timeline"},
                {"name": "Launch date", "value": "2026-07-01", "source": "Go-to-market"},
            ],
            risks=[
                {"risk": "Asset delivery slips past 2026-06-15", "probability": "med", "impact": "high", "mitigation": "Weekly checkpoint + buffer week"},
                {"risk": "Legal review on claims 'built into your brand'", "probability": "low", "impact": "low", "mitigation": "Legal sign-off in week 1"},
                {"risk": "A/B test results conflict with hero direction", "probability": "low", "impact": "med", "mitigation": "Hero + one alternate variant"},
            ],
            recommendations=[
                {"action": "Brief creative team 2026-04-22", "rationale": "8-week production window tight", "owner": "PM"},
                {"action": "Schedule mid-production review 2026-05-20", "rationale": "Final calibration before asset finalisation", "owner": "Creative lead"},
            ],
            data_sources=[
                {"name": "Studio user segmentation", "type": "internal_db", "confidence": 0.95},
                {"name": "Launch plan 2026-Q3", "type": "vault_file", "confidence": 0.9},
            ],
        ),
    },
    {
        "title": "Verve — Growth Model (Year-2 Outlook)",
        "format": "docx", "artifact_type": "growth_model",
        "audience": "executive", "domain": "marketing",
        "narrative": (
            "Growth model for Verve Year-2 (2027). Growth equation: "
            "Revenue = New ARR + Expansion ARR − Churn ARR. New ARR "
            "driven by sign-ups × ACV × conversion. Funnel: visitors "
            "→ sign-ups (8% today, 10% target) → trial → paid (22% "
            "today, 28% target) → expansion (1.15x NRR today, 1.25x "
            "target). Unit economics: LTV $1,240 (at 1.15 NRR, 4%/mo "
            "churn), CAC $340 blended; LTV/CAC 3.6x, payback 9 months. "
            "Channel contribution: organic 42%, paid 31%, partner 18%, "
            "referral 9%. Top levers ranked: product-led retention, "
            "paid efficiency, expansion motion, referral activation. "
            "Base ARR $18.4M, bull $24.8M, bear $14.2M (2027 end)."
        ),
        "findings": _f(
            metrics=[
                {"name": "Current ARR", "value": "$12.1M", "source": "2026-Q1 snapshot"},
                {"name": "2027 base ARR", "value": "$18.4M", "source": "Base case"},
                {"name": "LTV", "value": "$1,240", "source": "Calc"},
                {"name": "LTV/CAC", "value": "3.6x", "source": "Blended"},
            ],
            tables=[{
                "title": "Scenarios",
                "headers": ["Scenario", "NRR", "Conversion", "2027 ARR"],
                "rows": [
                    ["Bear", "1.08x", "20%", "$14.2M"],
                    ["Base", "1.18x", "25%", "$18.4M"],
                    ["Bull", "1.28x", "30%", "$24.8M"],
                ],
            }],
            risks=[
                {"risk": "Paid efficiency erosion", "probability": "med", "impact": "high", "mitigation": "Shift budget to organic/partner"},
                {"risk": "Churn spike post-launch", "probability": "med", "impact": "high", "mitigation": "Retention playbook ready"},
                {"risk": "Model overfits to Q1 data", "probability": "low", "impact": "med", "mitigation": "Monthly re-forecast"},
            ],
            recommendations=[
                {"action": "Invest +$1.5M in product-led retention 2026-H2", "rationale": "Top-ranked lever by impact/$", "owner": "Head of Growth"},
                {"action": "Pilot partner channel scale test", "rationale": "Unlocks bull-case path", "owner": "BD lead"},
            ],
            data_sources=[
                {"name": "2026-Q1 cohort data", "type": "internal_db", "confidence": 0.95},
                {"name": "Benchmark database (OpenView)", "type": "web", "confidence": 0.85},
            ],
        ),
    },
    {
        "title": "Messaging Architecture — Verve Commerce Launch",
        "format": "docx", "artifact_type": "messaging_architecture",
        "audience": "internal_peer", "domain": "marketing",
        "narrative": (
            "Messaging architecture for Verve Commerce. Master narrative: "
            "'For creators who are already selling, Verve Commerce makes "
            "your shop feel like your brand — not a plug-in.' Three "
            "pillars: (1) Integrated by design (unified with Studio), "
            "(2) Branded end-to-end (looks like you, not us), (3) Built "
            "for scale (handles $50K+/month creators). Audience variants: "
            "writers + newsletter operators (emphasise content→commerce "
            "flow), video creators (emphasise integrations with YouTube "
            "+ TikTok), product creators (emphasise inventory + shipping). "
            "Tone by audience: writers warm-intellectual, video creators "
            "energetic, product creators pragmatic. Do-not-say list: "
            "'complete solution', 'all-in-one', 'tools for creators'."
        ),
        "findings": _f(
            metrics=[
                {"name": "Pillars", "value": "3", "source": "Strategy"},
                {"name": "Audience variants", "value": "3", "source": "Segmentation"},
                {"name": "Master narrative length", "value": "~22 words", "source": "Draft"},
                {"name": "Tonal anchors", "value": "Warm / Energetic / Pragmatic", "source": "Personality work"},
            ],
            tables=[{
                "title": "Pillar → audience matrix",
                "headers": ["Pillar", "Writers", "Video creators", "Product creators"],
                "rows": [
                    ["Integrated", "Content→commerce", "YouTube link flow", "Store in Studio"],
                    ["Branded", "Your voice throughout", "Your visual style", "Your brand, scaled"],
                    ["Scale", "Handles 10K newsletter", "Handles 100K subscribers", "Handles $50K/mo rev"],
                ],
            }],
            risks=[
                {"risk": "Pillar messages overlap and dilute", "probability": "med", "impact": "med", "mitigation": "Proof points differentiate"},
                {"risk": "Audience variants proliferate", "probability": "med", "impact": "low", "mitigation": "Hard cap at 3"},
                {"risk": "Do-not-say list ignored at brand scale", "probability": "med", "impact": "med", "mitigation": "Guidelines in brand book"},
            ],
            recommendations=[
                {"action": "Cascade to sales, support, product by 2026-06-01", "rationale": "Ensures consistent language in launch window", "owner": "Brand lead"},
                {"action": "Validate master narrative with 40 target creators", "rationale": "Pre-launch resonance check", "owner": "Research lead"},
            ],
            data_sources=[
                {"name": "Positioning document v2", "type": "vault_file", "confidence": 0.95},
                {"name": "Creator interviews Q1 2026", "type": "internal_db", "confidence": 0.9},
            ],
        ),
    },

    # ── Business Ops: 5 more (already have operational_review)
    {
        "title": "Vendor Risk Assessment — Altera Analytics Onboarding",
        "format": "docx", "artifact_type": "vendor_risk_assessment",
        "audience": "internal_peer", "domain": "business",
        "narrative": (
            "Altera Analytics is a new data-enrichment vendor we're "
            "considering for customer analytics. Annual spend ~$420K, "
            "critical-tier classification. Data privacy risk: MEDIUM "
            "(PII in scope but SCCs executable). InfoSec risk: LOW "
            "(SOC 2 Type II, ISO 27001, pen-test FY25). Operational "
            "risk: MEDIUM (series-B startup, 45 employees; financial "
            "viability concern). Financial risk: MEDIUM (12-month "
            "runway, but ARR growth strong). Regulatory: LOW. "
            "Concentration: MEDIUM (2 viable alternatives). Aggregate "
            "rating: MEDIUM; recommend onboarding with controls — "
            "data-processing addendum, 90-day financial monitoring, "
            "switch-out plan, quarterly business review."
        ),
        "findings": _f(
            metrics=[
                {"name": "Annual spend", "value": "$420K", "source": "Contract value"},
                {"name": "Aggregate risk", "value": "MEDIUM", "source": "Rating methodology"},
                {"name": "Data sensitivity", "value": "PII in-scope", "source": "Data-flow analysis"},
                {"name": "Runway", "value": "12 months", "source": "Financials shared NDA"},
            ],
            tables=[{
                "title": "Risk rating by dimension",
                "headers": ["Dimension", "Rating", "Key finding", "Control"],
                "rows": [
                    ["Data/Privacy", "MEDIUM", "PII processed; SCCs needed", "Execute DPA + SCCs"],
                    ["InfoSec", "LOW", "SOC2 Type II attested", "Annual cert review"],
                    ["Operational", "MEDIUM", "Startup scale", "90-day monitoring"],
                    ["Financial", "MEDIUM", "12mo runway", "Switch-out plan"],
                    ["Regulatory", "LOW", "GDPR-ready", "Monitor regs"],
                ],
            }],
            risks=[
                {"risk": "Vendor financial failure", "probability": "med", "impact": "high", "mitigation": "Switch-out plan + data escrow"},
                {"risk": "Data-breach liability", "probability": "low", "impact": "high", "mitigation": "Indemnity + cyber insurance"},
                {"risk": "Service-level degradation", "probability": "med", "impact": "med", "mitigation": "SLA with credits"},
            ],
            recommendations=[
                {"action": "Approve onboarding subject to controls", "rationale": "Risk profile MEDIUM with identified mitigations", "owner": "Risk committee"},
                {"action": "Require quarterly financial updates", "rationale": "Early warning for runway concern", "owner": "Vendor mgmt"},
            ],
            data_sources=[
                {"name": "Altera security package", "type": "vault_file", "confidence": 0.95},
                {"name": "Altera financial summary (NDA)", "type": "vault_file", "confidence": 0.8},
            ],
        ),
    },
    {
        "title": "RFP Response — City Procurement Analytics Platform",
        "format": "docx", "artifact_type": "rfp_response",
        "audience": "client", "domain": "business",
        "narrative": (
            "Response to City of Austin RFP #2026-08 for municipal "
            "procurement analytics. Understanding: they want to analyse "
            "$180M annual spend across 340 vendors, surface savings "
            "opportunities, and standardise contract terms. Our "
            "proposed solution: deploy our SaaS analytics platform with "
            "3 pre-built municipal workflows — spend visibility, vendor "
            "performance, contract compliance. Implementation: 12 weeks, "
            "4-FTE team, $420K fixed license + $180K services. "
            "Differentiators: 14 prior municipal customers, pre-built "
            "GASB reporting, on-premise deployment option. References: "
            "City of Denver, City of Sacramento, Cook County. "
            "Assumption: direct CSV access to their Oracle EBS; we'll "
            "provision SSO."
        ),
        "findings": _f(
            metrics=[
                {"name": "Annual spend in scope", "value": "$180M", "source": "RFP"},
                {"name": "Vendor count", "value": "340", "source": "RFP"},
                {"name": "Implementation duration", "value": "12 weeks", "source": "Proposal"},
                {"name": "Total fee", "value": "$600K Year-1", "source": "Pricing"},
            ],
            tables=[{
                "title": "Implementation timeline",
                "headers": ["Week", "Milestone", "Deliverable"],
                "rows": [
                    ["1-2", "Kickoff + data access", "Project charter; data map"],
                    ["3-6", "Baseline build", "Spend visibility dashboard"],
                    ["7-10", "Advanced analytics", "Vendor performance; contract compliance"],
                    ["11-12", "Training + handover", "User training; runbook"],
                ],
            }],
            risks=[
                {"risk": "Oracle EBS data access delay", "probability": "med", "impact": "high", "mitigation": "Kickoff milestone includes data SLAs"},
                {"risk": "Executive-sponsor turnover", "probability": "low", "impact": "med", "mitigation": "Steerco cadence"},
                {"risk": "Scope creep on bespoke reports", "probability": "med", "impact": "med", "mitigation": "Change-request protocol"},
            ],
            recommendations=[
                {"action": "Submit response by 2026-04-28 deadline", "rationale": "RFP window closes", "owner": "Proposal lead"},
                {"action": "Schedule discovery call with City procurement director", "rationale": "Relationship building pre-evaluation", "owner": "Account exec"},
            ],
            data_sources=[
                {"name": "Austin RFP #2026-08", "type": "vault_file", "confidence": 1.0},
                {"name": "3 municipal case studies", "type": "vault_file", "confidence": 0.95},
            ],
        ),
    },
    {
        "title": "SOP — Customer Credit Memo Issuance",
        "format": "docx", "artifact_type": "standard_operating_procedure",
        "audience": "internal_peer", "domain": "business",
        "narrative": (
            "SOP for issuing customer credit memos. Purpose: standardise "
            "the credit-memo process across all AR teams so controls, "
            "approvals, and documentation are consistent. Scope: all "
            "customer credit memos up to $25K (above requires Controller "
            "approval). Roles: Credit Clerk (initiates), AR Manager "
            "(approves up to $10K), Controller (approves above). "
            "Procedure — 12 numbered steps: receive request, validate "
            "reason code, query ERP for eligible invoices, draft credit "
            "memo, seek approval, post to ERP, send to customer, update "
            "CRM, retain documentation. Quality checks: reason code "
            "validated, amount reconciled to invoice, approval evidence "
            "on file. Records retained 7 years."
        ),
        "findings": _f(
            metrics=[
                {"name": "Volume", "value": "~220 memos/mo", "source": "AR data"},
                {"name": "Authority threshold", "value": "$10K (AR Mgr) / $25K (Controller)", "source": "DoA"},
                {"name": "Target cycle time", "value": "24 hours", "source": "SLA"},
                {"name": "Retention", "value": "7 years", "source": "Records policy"},
            ],
            tables=[{
                "title": "Authority matrix",
                "headers": ["Amount", "Approver", "Documentation"],
                "rows": [
                    ["≤ $1K", "Credit Clerk", "Email trail"],
                    ["≤ $10K", "AR Manager", "Signed form"],
                    ["≤ $25K", "Controller", "Board memo"],
                    ["> $25K", "CFO", "Board memo + minutes"],
                ],
            }],
            risks=[
                {"risk": "Unauthorised credit issuance", "probability": "low", "impact": "high", "mitigation": "Segregation of duties + ERP role controls"},
                {"risk": "Reason-code miscoding for trend analytics", "probability": "med", "impact": "low", "mitigation": "Validated dropdown in ERP"},
                {"risk": "Cycle-time overrun", "probability": "med", "impact": "med", "mitigation": "SLA dashboard; escalation"},
            ],
            recommendations=[
                {"action": "Roll out SOP to 3 AR teams by 2026-05-01", "rationale": "Standardisation reduces variance", "owner": "AR Director"},
                {"action": "Automate approval workflow in ERP by Q3", "rationale": "Removes manual email chains", "owner": "IT + AR"},
            ],
            data_sources=[
                {"name": "Current-state credit-memo samples", "type": "internal_db", "confidence": 0.95},
                {"name": "Delegation of authority policy", "type": "vault_file", "confidence": 1.0},
            ],
        ),
    },
    {
        "title": "Incident Response Plan — Cyber + Ransomware",
        "format": "docx", "artifact_type": "incident_response_plan",
        "audience": "executive", "domain": "business",
        "narrative": (
            "Cyber incident response plan for ransomware + data-breach "
            "scenarios. NIST SP 800-61 aligned. 4 severity tiers: "
            "SEV-1 (active ransomware, critical-data exfil), SEV-2 "
            "(contained incident with IOC evidence), SEV-3 (suspicious "
            "activity), SEV-4 (anomaly). Incident commander: CISO "
            "(primary), Director SecOps (backup). Containment: network "
            "isolation playbook, credential rotation, backup verification. "
            "Communications: internal (CEO → all-staff), external "
            "(customers: 72-hour notice for material), regulator (SEC "
            "4-day for material for public companies), law enforcement "
            "(FBI IC3 for ransomware). Evidence: forensic imaging per "
            "chain-of-custody protocol. Testing: 2 tabletops/year + "
            "1 live exercise."
        ),
        "findings": _f(
            metrics=[
                {"name": "Severity tiers", "value": "4", "source": "Classification framework"},
                {"name": "Testing cadence", "value": "2 tabletops + 1 live/yr", "source": "Plan"},
                {"name": "Incident commander backup", "value": "Director SecOps", "source": "RACI"},
                {"name": "Regulatory notice window", "value": "4 days (SEC) / 72h (customers)", "source": "Disclosure obligations"},
            ],
            tables=[{
                "title": "Severity matrix",
                "headers": ["Tier", "Criteria", "Commander", "First-hour actions"],
                "rows": [
                    ["SEV-1", "Active ransomware; critical exfil", "CISO", "Isolate, activate IR team, notify legal"],
                    ["SEV-2", "Contained incident; IOCs", "CISO", "Containment sweep; preserve evidence"],
                    ["SEV-3", "Suspicious activity", "SecOps Dir", "Triage; threat-hunt"],
                    ["SEV-4", "Anomaly", "SecOps Analyst", "Log analysis; ticket"],
                ],
            }],
            risks=[
                {"risk": "Plan out of date vs new threats", "probability": "med", "impact": "high", "mitigation": "Quarterly review; tabletop refreshes"},
                {"risk": "Incident commander unavailable", "probability": "low", "impact": "high", "mitigation": "Documented backup + runbook"},
                {"risk": "External comms mis-step triggers regulatory", "probability": "med", "impact": "high", "mitigation": "Legal approval gate in runbook"},
            ],
            recommendations=[
                {"action": "Approve plan v2.0 at 2026-Q2 board", "rationale": "Activates updated tiers + NIST mappings", "owner": "CISO"},
                {"action": "Schedule tabletop for 2026-Q3 on ransomware scenario", "rationale": "Validates playbook with IR team", "owner": "SecOps"},
            ],
            data_sources=[
                {"name": "NIST SP 800-61 rev 2", "type": "web", "confidence": 1.0},
                {"name": "Last-year incident log", "type": "internal_db", "confidence": 0.9},
            ],
        ),
    },
    {
        "title": "DPIA — New Customer Behavioural Analytics Platform",
        "format": "docx", "artifact_type": "dpia",
        "audience": "regulator", "domain": "business",
        "narrative": (
            "DPIA for launching our new customer behavioural-analytics "
            "platform. Processing: collect and analyse in-app behaviour "
            "across 1.2M users. Nature: continuous; automated profiling "
            "under GDPR Art 22. Purposes: product improvement (legitimate "
            "interest), personalisation (consent), aggregated benchmarking "
            "(legitimate interest). Scope: EU + UK users included; "
            "sensitive categories excluded. Necessity analysis: aggregate-"
            "only alternatives considered; personalisation requires "
            "individual-level processing. Key risks: profiling bias, data "
            "minimisation, unauthorised re-identification. Controls: "
            "anonymisation at rest, 12-month retention, access logging, "
            "opt-out mechanism, quarterly bias audits. Residual risk: "
            "LOW post-controls. DPO recommends approval with conditions."
        ),
        "findings": _f(
            metrics=[
                {"name": "Users in scope", "value": "1.2M", "source": "CRM"},
                {"name": "Legal basis", "value": "Legit interest + consent", "source": "Legal assessment"},
                {"name": "Residual risk", "value": "LOW", "source": "Post-controls analysis"},
                {"name": "Retention", "value": "12 months", "source": "Retention policy"},
            ],
            tables=[{
                "title": "Risk-to-control mapping",
                "headers": ["Risk", "Likelihood", "Severity", "Control"],
                "rows": [
                    ["Profiling bias", "MED", "MED", "Quarterly bias audit + model monitoring"],
                    ["Data over-collection", "MED", "MED", "Field-level minimisation review"],
                    ["Unauthorised re-identification", "LOW", "HIGH", "Anonymisation + access controls"],
                    ["Regulatory complaint", "LOW", "HIGH", "Opt-out + data-subject rights portal"],
                ],
            }],
            risks=[
                {"risk": "Regulator disagrees with legitimate-interest basis", "probability": "med", "impact": "high", "mitigation": "Balancing test documented; consent fallback"},
                {"risk": "Bias audit surfaces discriminatory outcome", "probability": "low", "impact": "high", "mitigation": "Model monitoring + remediation plan"},
                {"risk": "Profiling scope creep", "probability": "med", "impact": "med", "mitigation": "DPIA re-run on purpose change"},
            ],
            recommendations=[
                {"action": "Approve launch subject to quarterly bias audit", "rationale": "Residual risk LOW with controls; audit keeps it there", "owner": "DPO"},
                {"action": "Publish data-subject rights portal at launch", "rationale": "Required for Art 15-22 compliance", "owner": "Privacy engineering"},
            ],
            data_sources=[
                {"name": "Data-flow diagram v3", "type": "vault_file", "confidence": 0.95},
                {"name": "Legitimate-interest balancing test", "type": "vault_file", "confidence": 0.9},
            ],
        ),
    },
]
