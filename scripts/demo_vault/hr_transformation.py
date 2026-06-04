"""Matter 7 — Aurora 2027 HR Transformation Program (Project Compass)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .facts import Aurora, HRTransform, date_long, usd
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    subtitle,
    title,
)


def gen_program_charter(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "PROGRAM CHARTER — PROJECT COMPASS", size=14)
    subtitle(doc, f"Aurora 2027 HR Transformation Program")
    subtitle(doc, f"Sponsored by: {HRTransform.aurora_chro}, CHRO")
    subtitle(doc, f"Approved by: Aurora Executive Committee, November 14, 2026")

    memo_heading(doc, "1. Program Mission")
    paragraph(
        doc,
        f"Project Compass is Aurora's enterprise HR transformation, "
        f"redesigning Aurora's HR operating model, total rewards "
        f"framework, talent-acquisition processes, and HRIS platform "
        f"over an 18-month period to support Aurora's growth from "
        f"approximately {HRTransform.headcount_total:,} employees "
        f"globally to a target of 14,500 by FY2030, and to position "
        f"Aurora's HR function for continued operating excellence as "
        f"the company expands internationally.",
        align="justify",
    )

    memo_heading(doc, "2. Strategic Objectives")
    paragraph(doc, "1. Lift employee engagement score from 71/100 (December 2025 baseline) to 78/100 by December 2027.", indent=0)
    paragraph(doc, "2. Reduce voluntary attrition from 14.2% to 11.0% (industry top-quartile benchmark).", indent=0)
    paragraph(doc, "3. Implement Workday HRIS replacing the current Oracle HCM legacy on-premise system.", indent=0)
    paragraph(doc, "4. Standardize global pay bands across the enterprise (currently 21 bands with regional variability).", indent=0)
    paragraph(doc, "5. Improve time-to-fill on critical roles from 87 days (current average) to 52 days.", indent=0)
    paragraph(doc, "6. Establish global HR business partner model with consistent service levels across all regions.", indent=0)

    memo_heading(doc, "3. Workstreams and Leads")
    table = doc.add_table(rows=5, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Culture & Engagement", HRTransform.workstream_culture),
        ("Total Rewards", HRTransform.workstream_total_rewards),
        ("Talent Acquisition", HRTransform.workstream_talent),
        ("HR Technology (HRIS)", HRTransform.workstream_hris),
    ]
    table.rows[0].cells[0].text = "Workstream"
    table.rows[0].cells[1].text = "Lead"
    for i, (k, v) in enumerate(rows, start=1):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v

    memo_heading(doc, "4. Governance")
    paragraph(doc, "Steering Committee — meets monthly: CEO (Margaret R. Whitfield), CHRO (Vincent O. Achebe), CFO (David A. Reyes), COO (Jonathan T. Marsh), Project Director (Maya P. Westbrook).", indent=0)
    paragraph(doc, "Working Committee — meets weekly: Project Director + 4 workstream leads + Mercer engagement lead.", indent=0)
    paragraph(doc, "Audit Committee briefings — quarterly: progress against Year 1 milestones.", indent=0)

    memo_heading(doc, "5. Budget")
    paragraph(doc, "Total program budget: $14.2M over 18 months.", indent=0)
    paragraph(doc, "  — Mercer engagement fees: $3.8M", indent=0)
    paragraph(doc, "  — Workday HRIS implementation (Workday Professional Services): $5.4M", indent=0)
    paragraph(doc, "  — Internal program team and dedicated resources: $2.6M", indent=0)
    paragraph(doc, "  — Compensation realignment one-time costs: $1.8M", indent=0)
    paragraph(doc, "  — Communications, training, change management: $0.6M", indent=0)

    memo_heading(doc, "6. Phasing")
    paragraph(doc, "Phase 1 (Months 1-4 — Discovery): Current-state assessment across all workstreams; baseline metrics; gap analysis.", indent=0)
    paragraph(doc, "Phase 2 (Months 5-9 — Design): Future-state operating model; pay band redesign; HRIS configuration; comms plan.", indent=0)
    paragraph(doc, "Phase 3 (Months 10-15 — Build): Workday implementation; pay band rollout; recruitment process redesign; HR business partner model implementation.", indent=0)
    paragraph(doc, "Phase 4 (Months 16-18 — Stabilize): Go-live optimization; remediation; benefits realization tracking; lessons learned.", indent=0)

    memo_heading(doc, "7. Critical Success Factors")
    paragraph(doc, "1. Visible CEO + CHRO sponsorship throughout 18 months.", indent=0)
    paragraph(doc, "2. Dedicated change-management team; co-located with technology team during build phase.", indent=0)
    paragraph(doc, "3. Rigorous program management discipline (RAID logs, weekly status, monthly stakeholder updates).", indent=0)
    paragraph(doc, "4. Disciplined scope management — no scope additions without formal change request and Steering Committee approval.", indent=0)
    paragraph(doc, "5. Realistic communication of Year 1 expectations — transformation will be visible incrementally not as a single Big Bang.", indent=0)

    paragraph(doc, "\n/s/ Vincent O. Achebe", indent=0, italic=True)
    paragraph(doc, f"{HRTransform.aurora_chro}", indent=0, bold=True)
    paragraph(doc, "Chief Human Resources Officer | Aurora Holdings, Inc.", indent=0)

    doc.save(str(output_path))


def gen_current_state_assessment(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "CURRENT STATE ASSESSMENT", size=14)
    subtitle(doc, f"Aurora HR Function — December 2025 Baseline")
    subtitle(doc, f"Project Compass — Phase 1 Discovery Deliverable")

    memo_heading(doc, "1. Workforce Composition")
    paragraph(doc, f"1. Total headcount: {HRTransform.headcount_total:,} (US: {HRTransform.headcount_us:,}; international: {HRTransform.headcount_intl:,}).", indent=0)
    paragraph(doc, "2. Hourly: 6,200 (54%); salaried exempt: 4,900 (43%); senior leadership: 300 (3%).", indent=0)
    paragraph(doc, "3. Average tenure: 7.2 years (industry benchmark 6.8 years; favorable).", indent=0)
    paragraph(doc, "4. Diversity: 41% women (industry 38%); 52% URM (industry 49%); 8% women in senior leadership (industry 21% — significant gap).", indent=0)
    paragraph(doc, "5. Geographic distribution: 12 facilities; 8 in US; 1 in Mexico (Polaris-acquired); 3 in Europe (specialty product subsidiaries).", indent=0)

    memo_heading(doc, "2. HR Function Sizing")
    paragraph(doc, "1. Total HR FTEs: 142.", indent=0)
    paragraph(doc, "2. HR-to-employee ratio: 1:80 (industry: 1:100; Aurora is over-resourced).", indent=0)
    paragraph(doc, "3. Distribution: HRBP (47); Recruiting (28); Total Rewards (18); HR Operations (35); HR Technology (12); Talent + L&D (12); CHRO Office (5).", indent=0)

    memo_heading(doc, "3. Engagement Score (Baseline December 2025)")
    paragraph(doc, "Engagement score: 71/100 (industry benchmark 76; Aurora trails).", indent=0)
    paragraph(doc, "Strongest dimensions: Job Engagement (78), Manager Quality (76), Pride in Company (74).", indent=0)
    paragraph(doc, "Weakest dimensions: Career Development (62), Recognition (65), Compensation Fairness (66).", indent=0)
    paragraph(doc, "Manager-rating differential: top 10% of managers' teams score 84 average; bottom 10% of managers' teams score 58 average — significant variance suggests manager development opportunity.", indent=0)

    memo_heading(doc, "4. Voluntary Attrition")
    paragraph(doc, "FY2025 voluntary attrition: 14.2% overall.", indent=0)
    paragraph(doc, "Hourly: 18.4% (industry 22% — favorable).", indent=0)
    paragraph(doc, "Salaried exempt: 11.8% (industry 9% — unfavorable).", indent=0)
    paragraph(doc, "Senior leadership: 4.2% (industry 5.5% — favorable).", indent=0)
    paragraph(doc, "Critical roles attrition (defined: technology, engineering, sales leadership): 16.8% — concerning; affecting growth velocity.", indent=0)
    paragraph(doc, "Cost of attrition: estimated $24M annually (replacement costs + lost productivity at 1.5x base salary for departed exempt employees).", indent=0)

    memo_heading(doc, "5. Compensation Architecture")
    paragraph(doc, f"Current pay bands: {HRTransform.pay_band_count} bands across the global organization, with regional variability that has accumulated over 15 years.", indent=0)
    paragraph(doc, "Issues: (a) market-position drift in some bands (some bands 18% below market median, others 12% above); (b) compression at junior-mid levels; (c) inconsistent equity-grant practices; (d) no formal market refresh in 4 years.", indent=0)
    paragraph(doc, "Total annual compensation spend: $1.32B.", indent=0)
    paragraph(doc, "Bonus pool: $186M (~14% of base; varies by tier).", indent=0)
    paragraph(doc, "LTI (long-term incentive): $48M (granted to ~120 senior managers; restricted stock units with 4-year vesting).", indent=0)

    memo_heading(doc, "6. Talent Acquisition Performance")
    paragraph(doc, "Current time-to-fill: 87 days average (industry top-quartile: 45-55 days).", indent=0)
    paragraph(doc, "Critical-role time-to-fill: 124 days (industry top-quartile: 70 days).", indent=0)
    paragraph(doc, "Cost-per-hire: $9,400 (industry average: $7,600).", indent=0)
    paragraph(doc, "First-year retention of new hires: 87% (industry: 91%).", indent=0)
    paragraph(doc, "Quality-of-hire (manager rating at 12 months): 7.2/10 (industry: 8.0/10).", indent=0)
    paragraph(doc, "Recruiter-to-req ratio: 1:18 (industry: 1:30 — Aurora is under-leveraged).", indent=0)

    memo_heading(doc, "7. HR Technology")
    paragraph(doc, "Core HRIS: Oracle HCM Cloud (legacy on-premise migration to Cloud completed 2022).", indent=0)
    paragraph(doc, "Pain points: (a) limited mobile experience; (b) inconsistent access across regions; (c) limited automation; (d) reporting requires manual extraction; (e) manager self-service underutilized (only 23% of managers use it monthly).", indent=0)
    paragraph(doc, "Recommendation: replatform to Workday — modern UX, mobile-first, full integration with payroll, ATS, LMS, performance management.", indent=0)

    memo_heading(doc, "8. Process Inventory")
    paragraph(doc, "65 distinct HR processes catalogued across hire-to-retire lifecycle.", indent=0)
    paragraph(doc, "32 processes have inconsistent execution across regions (high variability score >40%).", indent=0)
    paragraph(doc, "8 processes are highly manual and prime candidates for automation in the new technology platform.", indent=0)

    memo_heading(doc, "9. Conclusions")
    paragraph(doc, "Aurora's HR function has strong foundations — favorable HR-to-employee ratio, low senior-leadership attrition, strong tenure. However:", align="justify")
    paragraph(doc, "1. Engagement score is 5 points below industry benchmark — biggest opportunity is in career development and recognition programs.", indent=0)
    paragraph(doc, "2. Salaried-exempt attrition is unfavorable; total rewards refresh is overdue.", indent=0)
    paragraph(doc, "3. Talent acquisition is a critical-path constraint on growth; time-to-fill is far above benchmark.", indent=0)
    paragraph(doc, "4. HRIS modernization is overdue and is a precondition for many other initiatives.", indent=0)
    paragraph(doc, "5. Manager development is underdeveloped; significant variance between best and worst manager teams suggests substantial uplift opportunity.", indent=0)

    paragraph(doc, "\n/s/ Maya P. Westbrook", indent=0, italic=True)
    paragraph(doc, f"{HRTransform.program_director}", indent=0, bold=True)
    paragraph(doc, f"Mercer (HR & Compensation) | {HRTransform.transformation_partner}", indent=0)

    doc.save(str(output_path))


def gen_target_operating_model(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "TARGET OPERATING MODEL — HR FUNCTION", size=14)
    subtitle(doc, "Project Compass — Phase 2 Design Deliverable")

    memo_heading(doc, "1. Future-State HR Function")
    paragraph(
        doc,
        "Aurora's future-state HR function will be organized around the "
        "Ulrich-style three-pillar model: Centers of Excellence (deep "
        "specialty expertise), HR Business Partners (embedded with "
        "business units), and HR Operations (standardized service "
        "delivery via the new Workday platform). This is a directional "
        "shift from Aurora's current generalist-heavy organization, "
        "which spreads expertise too thin and limits manager support.",
        align="justify",
    )

    memo_heading(doc, "2. Centers of Excellence (CoE)")
    paragraph(doc, "Five CoEs, each led by a Senior Director:", indent=0)
    paragraph(doc, "1. Total Rewards CoE — pay-band administration, incentive design, equity, executive compensation. (12 FTE; led by VP Total Rewards).", indent=0)
    paragraph(doc, "2. Talent CoE — performance management, succession planning, executive coaching, leadership development. (16 FTE; led by VP Talent Management).", indent=0)
    paragraph(doc, "3. Talent Acquisition CoE — sourcing, recruiting operations, employer branding. (32 FTE; led by VP Talent Acquisition).", indent=0)
    paragraph(doc, "4. Learning & Development CoE — manager development, skill-building, technical training. (8 FTE; led by Senior Director).", indent=0)
    paragraph(doc, "5. HR Strategy & Insights CoE — workforce analytics, HR metrics, future-of-work strategy. (5 FTE; led by Director).", indent=0)

    memo_heading(doc, "3. HR Business Partners (HRBP)")
    paragraph(doc, "32 HRBPs aligned to business units (down from 47 today, more strategic positioning):", indent=0)
    paragraph(doc, "1. Each HRBP supports approximately 350 employees (vs. current 245 average).", indent=0)
    paragraph(doc, "2. Career-laddering structure: HRBP I, HRBP II, Senior HRBP, Lead HRBP, Director.", indent=0)
    paragraph(doc, "3. Coverage focus: organizational design support, manager coaching, change leadership, key talent reviews.", indent=0)
    paragraph(doc, "4. Reduce transactional work via the new Workday self-service capability.", indent=0)

    memo_heading(doc, "4. HR Operations (Shared Service)")
    paragraph(doc, "Centralized HR Operations team (29 FTE — down from 35) provides standardized service delivery via Workday:", indent=0)
    paragraph(doc, "1. Tier 1 employee help desk (response time 4 business hours).", indent=0)
    paragraph(doc, "2. Onboarding administration.", indent=0)
    paragraph(doc, "3. Benefits enrollment and administration.", indent=0)
    paragraph(doc, "4. Leave administration.", indent=0)
    paragraph(doc, "5. Manager toolkit support.", indent=0)
    paragraph(doc, "6. HR data integrity and reporting.", indent=0)

    memo_heading(doc, "5. Future-State Org Sizing")
    paragraph(doc, "Total HR FTE: 134 (down from 142, 5.6% reduction). HR-to-employee ratio: 1:85 (more aligned with industry).", indent=0)
    paragraph(doc, "Net structural change: increase in CoE specialty roles, decrease in transactional HR Operations roles.", indent=0)
    paragraph(doc, "Cost neutrality: $14.8M annual run-rate (vs. $14.6M current).", indent=0)

    memo_heading(doc, "6. Service Levels Defined")
    paragraph(doc, "Tier 1 inquiries (general HR / pay / benefits questions): response within 4 business hours; resolution within 1 business day.", indent=0)
    paragraph(doc, "Workday self-service availability: 99.5% uptime SLA with Workday.", indent=0)
    paragraph(doc, "HRBP response: same-day acknowledgement; no fixed resolution SLA (consultative role).", indent=0)
    paragraph(doc, "Recruiting time-to-fill SLA: 52 days for non-critical roles; 70 days for critical roles.", indent=0)

    memo_heading(doc, "7. Implementation Approach")
    paragraph(doc, "1. Begin with role-design and slotting in Q3 2027 (Phase 3 Build).", indent=0)
    paragraph(doc, "2. Workday go-live concurrent with new operating model rollout (sequence dependency).", indent=0)
    paragraph(doc, "3. HRBP territory and assignment finalized by Q4 2027.", indent=0)
    paragraph(doc, "4. CoE buildout via promotion + selective external hiring.", indent=0)

    paragraph(doc, "\nMercer (HR & Compensation)", indent=0, italic=True)

    doc.save(str(output_path))


def gen_compensation_strategy(output_path: Path) -> None:
    """Compensation strategy memo + workbook."""
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "COMPENSATION STRATEGY", size=14)
    subtitle(doc, "Project Compass — Total Rewards Workstream")

    memo_heading(doc, "1. Strategic Position")
    paragraph(
        doc,
        "Aurora will position cash compensation at the 60th percentile "
        "of relevant industry peers (specialty industrial chemicals + "
        "diversified industrial holdings, scaled at $4-7B revenue), "
        "with total compensation (base + bonus + LTI) at the 65th "
        "percentile. Aurora's premium positioning reflects (a) "
        "competitive labor markets in technical and senior management "
        "roles; (b) Aurora's growth trajectory which warrants premium "
        "pay to attract and retain talent; (c) employee feedback "
        "indicating compensation fairness is a top engagement driver.",
        align="justify",
    )

    memo_heading(doc, "2. Pay Band Structure (Future State)")
    paragraph(doc, "Replace the current 21 pay bands with 14 globally consistent bands:", indent=0)
    paragraph(doc, "Bands 1-4: Hourly / front-line operations (manufacturing, distribution).", indent=0)
    paragraph(doc, "Bands 5-7: Skilled hourly / technical / supervisory.", indent=0)
    paragraph(doc, "Bands 8-10: Salaried exempt — individual contributor / first-line manager.", indent=0)
    paragraph(doc, "Bands 11-13: Senior management (Director, Senior Director, VP).", indent=0)
    paragraph(doc, "Band 14: Executive (Senior VP, EVP, C-suite).", indent=0)

    memo_heading(doc, "3. Geographic Differentiation")
    paragraph(doc, "Bands 5-14 carry regional differentials based on cost-of-labor:", indent=0)
    paragraph(doc, "1. Domestic US — base reference (1.00x).", indent=0)
    paragraph(doc, "2. Mexico (Monterrey) — 0.30x of US base for hourly bands; 0.45x of US base for exempt bands (rising with seniority).", indent=0)
    paragraph(doc, "3. Europe (UK, Germany, Netherlands) — 1.10-1.25x of US base depending on role.", indent=0)
    paragraph(doc, "4. Future Asia operations — 0.65-0.85x of US base depending on country and role.", indent=0)

    memo_heading(doc, "4. Variable Compensation")
    paragraph(doc, "Annual cash bonus targets by band:", indent=0)
    paragraph(doc, "1. Bands 1-7 (hourly + technical): 4-7% of base (varies by tier).", indent=0)
    paragraph(doc, "2. Bands 8-10 (individual contributors / first-line managers): 12-18% of base.", indent=0)
    paragraph(doc, "3. Bands 11-13 (senior management): 25-50% of base.", indent=0)
    paragraph(doc, "4. Band 14 (executives): 60-100% of base.", indent=0)

    memo_heading(doc, "5. Equity / LTI")
    paragraph(doc, "Continue restricted-stock-unit (RSU) program with 4-year vesting (cliff vest at year 1, then ratable).", indent=0)
    paragraph(doc, "Expand LTI eligibility to ~250 employees (currently ~120) — covering Bands 11-14 and selected critical-talent Band 10.", indent=0)
    paragraph(doc, "LTI grant guidelines based on band + performance rating; refresh annually.", indent=0)
    paragraph(doc, "Incremental LTI cost: $34M annually at full implementation.", indent=0)

    memo_heading(doc, "6. Implementation Cost")
    paragraph(doc, "1. One-time market-realignment increases: $18M (specifically targeting bands compressed below market).", indent=0)
    paragraph(doc, "2. Transition costs: $1.8M (program management, system updates, communication).", indent=0)
    paragraph(doc, "3. Annual ongoing run-rate increase: ~$28M (combined effect of market repositioning + LTI expansion + bonus pool adjustments).", indent=0)

    memo_heading(doc, "7. Risks")
    paragraph(doc, "1. Single-event repositioning could create short-term inequity perception. Mitigation: phase rollout over 12-18 months and link to performance review cycles.", indent=0)
    paragraph(doc, "2. Cost commitment exceeds initial budget. Mitigation: budget refresh proposed for Steering Committee review at 6-month milestone.", indent=0)
    paragraph(doc, "3. Tax / regulatory complications in international markets. Mitigation: legal-and-tax review for each jurisdiction prior to rollout.", indent=0)

    paragraph(doc, "\nBrian D. Kowalski, Total Rewards Lead", indent=0, italic=True)
    paragraph(doc, "Workstream sponsor: VP Total Rewards", indent=0)

    doc.save(str(output_path))


def gen_employee_communications_plan(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "EMPLOYEE COMMUNICATIONS PLAN", size=14)
    subtitle(doc, "Project Compass — Change Management Workstream")

    memo_heading(doc, "1. Communications Strategy")
    paragraph(
        doc,
        "Aurora's Project Compass communications strategy is grounded in "
        "three principles: (a) early and frequent — communicate intent "
        "at program launch and refresh monthly; (b) transparent — share "
        "rationale for changes, expected impacts (positive and "
        "challenging), and what employees can expect; (c) two-way — "
        "create explicit channels for employee questions and feedback "
        "that influence implementation.",
        align="justify",
    )

    memo_heading(doc, "2. Key Audiences")
    paragraph(doc, "Audience 1 — All employees: visibility into program purpose, what's coming, when, and why; expectations management.", indent=0)
    paragraph(doc, "Audience 2 — People managers: deeper detail on operating-model changes, tools they'll use, and their role in change leadership.", indent=0)
    paragraph(doc, "Audience 3 — HR team: most detailed engagement; involves them in design, implementation, and rollout. Some HR roles will change; transparency about specific role impacts is essential.", indent=0)
    paragraph(doc, "Audience 4 — Senior leadership: regular updates, decision points, support for cascading change leadership through their organizations.", indent=0)
    paragraph(doc, "Audience 5 — External — board, key investors, regulators: limited communications; align with Aurora's standard external relations cadence.", indent=0)

    memo_heading(doc, "3. Key Messages")
    paragraph(doc, "Message 1: Why Project Compass — Aurora's growth requires modernized HR support; current state has gaps (engagement, attrition, hiring speed); we're investing to close them.", indent=0)
    paragraph(doc, "Message 2: What's Changing — HR organizational structure, total rewards approach, hiring processes, technology platform.", indent=0)
    paragraph(doc, "Message 3: What's Not Changing — Aurora's commitments to its people; employment relationships; core benefits.", indent=0)
    paragraph(doc, "Message 4: Timeline — 18-month phased rollout; major employee-facing changes occur in months 9-15.", indent=0)
    paragraph(doc, "Message 5: Where to Get Help — manager, HR business partner, dedicated Compass mailbox + intranet hub.", indent=0)

    memo_heading(doc, "4. Communications Channels & Cadence")
    paragraph(doc, "Month 0 (Launch): All-hands video from CEO; intranet launch; FAQ document; manager toolkit.", indent=0)
    paragraph(doc, "Months 1-4 (Discovery): Monthly intranet update; town hall every 2 months; weekly manager bulletin.", indent=0)
    paragraph(doc, "Months 5-9 (Design): Increased cadence; quarterly business reviews include Compass standing item; surveying employee input on design choices.", indent=0)
    paragraph(doc, "Months 10-15 (Build): Pre-go-live communications cycle; pre-launch readiness assessments; targeted training rollout.", indent=0)
    paragraph(doc, "Months 16-18 (Stabilize): Post-launch town halls; benefits-realization tracking shared; lessons learned.", indent=0)

    memo_heading(doc, "5. Manager Enablement")
    paragraph(doc, "Manager toolkit refresh aligned with each phase including: presentation slides for team meetings; FAQ updates; talking points for difficult conversations; office-hours availability with HRBPs and program team.", indent=0)
    paragraph(doc, "Manager certification on the new operating model and Workday platform (mandatory; 4 hours of online training + virtual workshops).", indent=0)

    memo_heading(doc, "6. Risks and Mitigations")
    paragraph(doc, "1. Information vacuum / rumor mill — mitigation: high-cadence, transparent communications; named-person responses to escalated concerns.", indent=0)
    paragraph(doc, "2. Resistance to specific changes (e.g., role redesigns, pay band shifts) — mitigation: 1:1 conversations with affected employees with tailored support.", indent=0)
    paragraph(doc, "3. Senior leader misalignment on key messages — mitigation: weekly briefing pack for executives + executive certification before town halls.", indent=0)
    paragraph(doc, "4. Translation / cultural challenges in international locations — mitigation: regional communications leads and translation support.", indent=0)

    paragraph(doc, "\nAdèle K. Müller, Culture & Engagement Lead", indent=0, italic=True)
    paragraph(doc, "with input from Aurora Communications team", indent=0, italic=True)

    doc.save(str(output_path))


def gen_workday_implementation_plan(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "WORKDAY HRIS IMPLEMENTATION PLAN", size=14)
    subtitle(doc, "Project Compass — HR Technology Workstream")

    memo_heading(doc, "1. Scope")
    paragraph(doc, "Replace Aurora's Oracle HCM Cloud with Workday Human Capital Management. Modules in scope:", indent=0)
    paragraph(doc, "1. Core HR — employee master file, organization structure, position management.", indent=0)
    paragraph(doc, "2. Payroll — global payroll engine + integrations with regional payroll providers.", indent=0)
    paragraph(doc, "3. Benefits — health, dental, retirement, leave administration.", indent=0)
    paragraph(doc, "4. Compensation — pay band administration, bonus, equity tracking.", indent=0)
    paragraph(doc, "5. Talent — performance management, succession planning, career development.", indent=0)
    paragraph(doc, "6. Recruiting (ATS) — replace current Greenhouse / Avature implementation.", indent=0)
    paragraph(doc, "7. Learning — replace current Cornerstone OnDemand.", indent=0)
    paragraph(doc, "8. Workforce Planning — forecasting, headcount management.", indent=0)

    memo_heading(doc, "2. Implementation Approach")
    paragraph(doc, "Single Big-Bang go-live for Core HR + Payroll + Benefits + Compensation. Talent + Recruiting + Learning rolled out as Phase 2 (months 14-18).", indent=0)
    paragraph(doc, "Implementation partner: Workday Professional Services (lead) + Aurora's HR-IT team. No third-party SI engaged.", indent=0)

    memo_heading(doc, "3. Schedule")
    paragraph(doc, "Months 1-3: Discovery + design (DD), business process analysis.", indent=0)
    paragraph(doc, "Months 4-7: Configure (Sandbox 1) — first iteration.", indent=0)
    paragraph(doc, "Months 8-9: Configure (Sandbox 2) — second iteration with refined requirements.", indent=0)
    paragraph(doc, "Months 10-12: Test — UAT, parallel payroll, integration testing.", indent=0)
    paragraph(doc, "Month 13: Cut-over weekend + Big Bang go-live.", indent=0)
    paragraph(doc, "Months 14-15: Hypercare (post-go-live support).", indent=0)
    paragraph(doc, "Months 16-18: Phase 2 — Talent + Recruiting + Learning.", indent=0)

    memo_heading(doc, "4. Migration Approach")
    paragraph(doc, "1. Master data migration: ~12,000 employee records (current + recent terms); 47 organization units; ~120 position structures.", indent=0)
    paragraph(doc, "2. Historical data: 36 months of payroll history; 24 months of performance review data.", indent=0)
    paragraph(doc, "3. Integration plan: ~28 inbound and outbound integrations identified (payroll providers, benefits administrators, finance ERP, learning platforms, identity management).", indent=0)
    paragraph(doc, "4. Approach: build-out via Workday Studio + RaaS (Reports-as-a-Service); use of Workday-Adaptive Planning for workforce planning.", indent=0)

    memo_heading(doc, "5. Critical Risks")
    paragraph(doc, "1. Payroll cutover risk — material risk to employee paycheck disruption. Mitigation: 3 parallel payroll runs prior to go-live; contingency window for issues; CFO oversight through cutover weekend.", indent=0)
    paragraph(doc, "2. Integration complexity — 28 integrations may exceed budget/timeline. Mitigation: prioritize Top-10 integrations for go-live; defer others to hypercare; staged go-live for less critical interfaces.", indent=0)
    paragraph(doc, "3. Change-management risk — employee adoption uncertainty. Mitigation: dedicated change-management track with intensive manager + employee training during months 11-12.", indent=0)
    paragraph(doc, "4. Data quality risk — current Oracle data has known gaps (e.g., missing emergency contacts, inconsistent address formats). Mitigation: data cleanup project month 4-7 in parallel with configuration.", indent=0)

    memo_heading(doc, "6. Budget")
    paragraph(doc, "Workday licenses (3-year): $4.2M total contract value.", indent=0)
    paragraph(doc, "Workday Professional Services: $5.4M (implementation labor).", indent=0)
    paragraph(doc, "Aurora internal team (HR-IT): $1.8M (capitalized internal labor + contractor support).", indent=0)
    paragraph(doc, "Integration engineering: $0.8M (Workday Studio + Aurora-built connectors).", indent=0)
    paragraph(doc, "Training, documentation, change management: $0.6M.", indent=0)
    paragraph(doc, "Contingency: $0.5M (5%).", indent=0)
    paragraph(doc, "Total Workday-related budget: $13.3M.", indent=0)

    paragraph(doc, "\nReginald M. Faulkner, HR Technology Lead", indent=0, italic=True)

    doc.save(str(output_path))


def gen_program_dashboard(output_path: Path) -> None:
    """Program dashboard — XLSX summarizing milestones, KPIs, risks."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Program Dashboard"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=10)

    ws.merge_cells("A1:E1")
    ws.cell(row=1, column=1, value="PROJECT COMPASS — PROGRAM DASHBOARD").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    ws.merge_cells("A2:E2")
    ws.cell(row=2, column=1, value="Aurora 2027 HR Transformation — Reporting as of November 30, 2026").font = Font(name="Calibri", size=10, italic=True)

    # Milestones
    ws.cell(row=4, column=1, value="MILESTONE STATUS").font = LBL
    ws.cell(row=4, column=1).fill = PatternFill("solid", fgColor="DDEBF7")
    headers = ["Milestone", "Phase", "Target Date", "Status", "Owner"]
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=5, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL
        c.alignment = Alignment(horizontal="center")

    milestones = [
        ("Steering Committee approval", "Phase 1", "Nov 14, 2026", "COMPLETE", "Vincent O. Achebe"),
        ("Discovery — current state assessment", "Phase 1", "Mar 31, 2027", "ON TRACK", "Maya P. Westbrook"),
        ("Future operating model approved", "Phase 2", "Jul 31, 2027", "PENDING", "Maya P. Westbrook"),
        ("Pay band realignment design", "Phase 2", "Sep 30, 2027", "PENDING", "Brian D. Kowalski"),
        ("Workday configuration complete", "Phase 3", "Mar 31, 2028", "PENDING", "Reginald M. Faulkner"),
        ("Workday go-live", "Phase 3", "May 31, 2028", "PENDING", "Reginald M. Faulkner"),
        ("Hypercare complete", "Phase 4", "Jul 31, 2028", "PENDING", "All"),
    ]
    for i, row in enumerate(milestones, start=6):
        for j, v in enumerate(row, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY
            if j == 4:  # Status
                cell.alignment = Alignment(horizontal="center")
                if v == "COMPLETE":
                    cell.fill = PatternFill("solid", fgColor="C5E0B4")
                elif v == "ON TRACK":
                    cell.fill = PatternFill("solid", fgColor="FFE699")
                else:
                    cell.fill = PatternFill("solid", fgColor="F8CBAD")

    # KPIs
    kpi_row = 14
    ws.cell(row=kpi_row, column=1, value="KEY PERFORMANCE INDICATORS").font = LBL
    ws.cell(row=kpi_row, column=1).fill = PatternFill("solid", fgColor="DDEBF7")
    kpi_headers = ["Metric", "Baseline (Dec 2025)", "Target (Dec 2027)", "Current Status", "Owner"]
    for col, h in enumerate(kpi_headers, start=1):
        c = ws.cell(row=kpi_row + 1, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL

    kpis = [
        ("Employee engagement score", "71/100", "78/100", "Baseline only", "Adèle K. Müller"),
        ("Voluntary attrition (overall)", "14.2%", "11.0%", "Baseline only", "Vincent O. Achebe"),
        ("Time-to-fill (avg)", "87 days", "52 days", "Baseline only", "Priya S. Iyengar"),
        ("Workday platform uptime SLA", "n/a (legacy)", "99.5%", "Pre-launch", "Reginald M. Faulkner"),
        ("HR FTE (post-transformation)", "142", "134", "Pre-rollout", "Maya P. Westbrook"),
        ("Manager engagement quality (top vs. bottom 10%)", "26-pt gap", "<15-pt gap", "Pre-development", "Adèle K. Müller"),
    ]
    for i, row in enumerate(kpis, start=kpi_row + 2):
        for j, v in enumerate(row, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY

    # RAID
    raid_row = kpi_row + 2 + len(kpis) + 2
    ws.cell(row=raid_row, column=1, value="RISKS AND ISSUES (RAID LOG)").font = LBL
    ws.cell(row=raid_row, column=1).fill = PatternFill("solid", fgColor="DDEBF7")
    raid_headers = ["#", "Description", "Impact", "Owner", "Mitigation"]
    for col, h in enumerate(raid_headers, start=1):
        c = ws.cell(row=raid_row + 1, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL

    raids = [
        (1, "Payroll cutover risk during Workday go-live", "HIGH", "Reginald M. Faulkner", "Three parallel payroll runs prior to go-live; CFO oversight"),
        (2, "Pay band realignment may create equity perception issues", "MEDIUM", "Brian D. Kowalski", "Phased rollout aligned with performance review cycle"),
        (3, "Asia operations (future) HR coordination not yet scoped", "MEDIUM", "Maya P. Westbrook", "Asia HR scope to be added in Q2 2027 when SEA operations stand up"),
        (4, "Manager development capacity insufficient for ambitious targets", "MEDIUM", "Adèle K. Müller", "Engage external coaching firm; tier program by manager priority"),
        (5, "Mercer engagement scope creep risk", "LOW", "Maya P. Westbrook", "Quarterly scope reviews; no scope changes without Steering Committee approval"),
    ]
    for i, row in enumerate(raids, start=raid_row + 2):
        for j, v in enumerate(row, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY
            if j == 3:  # Impact
                cell.alignment = Alignment(horizontal="center")
                if v == "HIGH":
                    cell.fill = PatternFill("solid", fgColor="F8CBAD")
                elif v == "MEDIUM":
                    cell.fill = PatternFill("solid", fgColor="FFE699")
                else:
                    cell.fill = PatternFill("solid", fgColor="C5E0B4")

    widths = [42, 32, 18, 26, 50]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    wb.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Program_Charter.docx", gen_program_charter),
    ("02_Current_State_Assessment.docx", gen_current_state_assessment),
    ("03_Target_Operating_Model.docx", gen_target_operating_model),
    ("04_Compensation_Strategy.docx", gen_compensation_strategy),
    ("05_Employee_Communications_Plan.docx", gen_employee_communications_plan),
    ("06_Workday_Implementation_Plan.docx", gen_workday_implementation_plan),
    ("07_Program_Dashboard.xlsx", gen_program_dashboard),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
