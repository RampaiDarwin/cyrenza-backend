"""Matter 15 — Aurora Compliance & Vendor Risk Library."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .facts import Aurora, Compliance, date_long
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    subtitle,
    title,
)


def gen_compliance_program_overview(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "AURORA COMPLIANCE PROGRAM OVERVIEW", size=14)
    subtitle(doc, f"{Compliance.matter_name}")
    subtitle(doc, f"Owner: {Compliance.chief_compliance_officer}, Chief Compliance Officer")

    memo_heading(doc, "1. Program Mission")
    paragraph(
        doc,
        f"Aurora's Compliance Program serves Aurora's commitment to "
        f"integrity, regulatory compliance, and ethical conduct across "
        f"all business units, geographies, and stakeholder relationships. "
        f"The Program is sponsored by the CEO and reports independently "
        f"to the Audit Committee through the Chief Compliance Officer.",
        align="justify",
    )

    memo_heading(doc, "2. Program Scope (Five Core Areas)")
    paragraph(doc, "1. Anti-Bribery & Corruption (FCPA + UK Bribery Act).", indent=0)
    paragraph(doc, "2. Trade Sanctions & Export Controls (OFAC; Bureau of Industry and Security).", indent=0)
    paragraph(doc, "3. Antitrust & Competition Law (Sherman Act; Clayton Act; equivalents in EU + Mexico).", indent=0)
    paragraph(doc, "4. Data Privacy & Information Security (GDPR; CCPA; LGPD; HIPAA where applicable).", indent=0)
    paragraph(doc, "5. Anti-Money Laundering (BSA; FinCEN regulations; international equivalents).", indent=0)

    memo_heading(doc, "3. Governance Structure")
    paragraph(doc, "1. Audit Committee — quarterly compliance updates; oversight of program effectiveness.", indent=0)
    paragraph(doc, "2. Compliance Steering Committee — monthly meetings; CCO chair; legal, IT, security, HR, business unit leaders.", indent=0)
    paragraph(doc, "3. Business Unit Compliance Champions — designated in each business unit and geography.", indent=0)
    paragraph(doc, "4. Aurora Compliance Office — 12 FTE: CCO, Deputy CCO, 4 specialty leads (Anti-Bribery, Sanctions, Privacy, AML), 6 analysts.", indent=0)

    memo_heading(doc, "4. Key Program Components")
    paragraph(doc, "Risk Assessment — Annual enterprise-wide risk assessment refreshed each January.", indent=0)
    paragraph(doc, "Policies & Procedures — 47 published policies; reviewed annually; deviations require CCO approval.", indent=0)
    paragraph(doc, "Training & Communications — Annual mandatory Code of Conduct refresh (100% completion required); role-specific training (e.g., Anti-Bribery for international sales; Sanctions for procurement and finance).", indent=0)
    paragraph(doc, "Monitoring & Auditing — Continuous monitoring of high-risk areas; quarterly internal audits.", indent=0)
    paragraph(doc, "Investigation & Response — NAVEX EthicsPoint hotline (2025: 14 reports investigated and closed).", indent=0)
    paragraph(doc, "Vendor Due Diligence — Tiered process; high-risk vendors require enhanced diligence.", indent=0)

    memo_heading(doc, "5. Recent Program Activities — 2026 H1")
    paragraph(doc, "1. FCPA risk assessment refresh including Polaris acquisition target (Mexico operations); identified 3 medium-risk areas requiring follow-up.", indent=0)
    paragraph(doc, "2. New Mexico/Indonesia sanctions screening implementation.", indent=0)
    paragraph(doc, "3. GDPR/CCPA review for Project Compass HR transformation; vendor due diligence on Workday completed.", indent=0)
    paragraph(doc, "4. Data privacy incident at Polaris during pre-closing diligence — investigated and closed; no breach occurred.", indent=0)
    paragraph(doc, "5. Project Cardinal HR investigation cooperation — anti-retaliation training rollout to Mid-Atlantic Sales team in process.", indent=0)

    memo_heading(doc, "6. Q2 2026 Compliance Risk Heat Map")
    paragraph(doc, "Top Risks (in priority order):", indent=0)
    paragraph(doc, "1. Trade Sanctions (medium risk increasing): expansion into Mexico + future SEA operations introduces exposure to OFAC's 50% Rule analysis.", indent=0)
    paragraph(doc, "2. Anti-Bribery (medium risk steady): high-risk geographies (Mexico, Indonesia future); training and enhanced controls in place.", indent=0)
    paragraph(doc, "3. Data Privacy (medium risk increasing): Workday HRIS rollout + customer data integration with Polaris systems.", indent=0)
    paragraph(doc, "4. Competition Law (low risk steady): Polaris acquisition cleared HSR; no overlapping markets identified.", indent=0)
    paragraph(doc, "5. AML (low risk steady): limited cash transactions; standard KYC for new commercial relationships.", indent=0)

    paragraph(doc, "/s/ Aurelia D. Jansen, JD", indent=0, italic=True)
    paragraph(doc, f"{Compliance.chief_compliance_officer}", indent=0, bold=True)

    doc.save(str(output_path))


def gen_vendor_risk_questionnaire(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "VENDOR RISK ASSESSMENT QUESTIONNAIRE", size=12)
    subtitle(doc, f"For: {Compliance.sample_vendor_name}")
    subtitle(doc, f"Tier: HIGH RISK (Country: {Compliance.sample_vendor_country})")
    subtitle(doc, f"Annual Spend: ${Compliance.sample_vendor_annual_spend:,}")

    paragraph(doc, "Aurora's standard vendor due-diligence questionnaire. Required for HIGH-RISK vendor classification.", align="justify")

    memo_heading(doc, "Section 1 — Corporate Information")
    questions_1 = [
        "1.1 Legal name, registration number, and state/country of formation.",
        "1.2 Years in business; year of formation.",
        "1.3 Beneficial ownership (≥10% holders); list names, nationalities, and countries of residence.",
        "1.4 Senior management team (top 5 executives); list names and roles.",
        "1.5 Board of directors composition (member names, roles, and any government affiliations).",
        "1.6 Public-company status (private / public) and any government ownership.",
        "1.7 Any joint ventures, subsidiaries, or affiliated entities.",
        "1.8 Insurance coverage in place (general liability, professional indemnity, cyber).",
    ]
    for q in questions_1:
        paragraph(doc, q, indent=0)

    memo_heading(doc, "Section 2 — Anti-Bribery / FCPA")
    questions_2 = [
        "2.1 Does the vendor have a written Anti-Bribery / Anti-Corruption policy?",
        "2.2 Does the vendor provide annual training on Anti-Bribery to all personnel?",
        "2.3 Has the vendor (or any officer / director / beneficial owner) been subject to investigation, prosecution, or settlement under any anti-corruption law in the past 5 years?",
        "2.4 Does the vendor or its personnel maintain any current government-employment relationships, family relationships with government officials, or other affiliations that could create FCPA exposure?",
        "2.5 Has the vendor made any payments to government officials, political parties, or charities in the past 24 months?",
        "2.6 Does the vendor's billing process include itemized invoices reflecting actual services rendered?",
    ]
    for q in questions_2:
        paragraph(doc, q, indent=0)

    memo_heading(doc, "Section 3 — Trade Sanctions / Export Controls")
    questions_3 = [
        "3.1 Has the vendor (or any officer, director, beneficial owner, or affiliate) been listed on any sanctions list (OFAC SDN, EU sanctions, UN sanctions, UK sanctions)?",
        "3.2 Does the vendor conduct business in or with sanctioned jurisdictions (Iran, Cuba, North Korea, Syria, Crimea, Donetsk/Luhansk)?",
        "3.3 Does the vendor's deliverables to Aurora include any items subject to export controls (EAR, ITAR, DFARS)?",
        "3.4 Has the vendor screened its workforce against sanctions lists in the past 6 months?",
        "3.5 Does the vendor maintain records of customer end-use and end-user information?",
    ]
    for q in questions_3:
        paragraph(doc, q, indent=0)

    memo_heading(doc, "Section 4 — Data Privacy & Information Security")
    questions_4 = [
        "4.1 Will the vendor process Aurora confidential information or personal data?",
        "4.2 Does the vendor have a written information security program?",
        "4.3 Has the vendor obtained any of: ISO 27001, SOC 2 Type II, HITRUST?",
        "4.4 Has the vendor experienced any data breaches, security incidents, or ransomware attacks in the past 24 months?",
        "4.5 Does the vendor's privacy practices comply with applicable laws (GDPR, CCPA, LGPD)?",
        "4.6 Will the vendor sub-process any Aurora data with downstream sub-vendors?",
    ]
    for q in questions_4:
        paragraph(doc, q, indent=0)

    memo_heading(doc, "Section 5 — Financial Stability")
    questions_5 = [
        "5.1 Most recent audited financial statements (or representative-quality financial information for non-public companies).",
        "5.2 D&B credit score / Equifax business credit rating, where applicable.",
        "5.3 Has the vendor experienced any payment defaults, bankruptcies, or material adverse changes in the past 36 months?",
        "5.4 Vendor's primary banking relationships and credit lines.",
        "5.5 Concentrations of revenue (e.g., %% of revenue from largest customer).",
    ]
    for q in questions_5:
        paragraph(doc, q, indent=0)

    memo_heading(doc, "Section 6 — Operational + Legal")
    questions_6 = [
        "6.1 Material litigation in the past 5 years (excluding routine commercial disputes).",
        "6.2 Regulatory investigations, citations, or violations in the past 5 years.",
        "6.3 Country or geographic risk profile of vendor's operations.",
        "6.4 Quality certifications relevant to the services to be provided (ISO 9001, IATF 16949, etc.).",
        "6.5 Disaster recovery / business continuity plans.",
    ]
    for q in questions_6:
        paragraph(doc, q, indent=0)

    memo_heading(doc, "Vendor Self-Certification")
    paragraph(doc, "I certify that the responses above are accurate and complete to the best of my knowledge. I acknowledge that material misrepresentation may result in termination of vendor's relationship with Aurora.", align="justify")

    paragraph(doc, "\nVendor Authorized Signatory:", indent=0, bold=True)
    paragraph(doc, "Name: ___________________________________", indent=0)
    paragraph(doc, "Title: ___________________________________", indent=0)
    paragraph(doc, "Date: ___________________________________", indent=0)

    paragraph(doc, "\n\nFor Aurora Compliance Use Only:", indent=0, bold=True)
    paragraph(doc, "Reviewed by: ____________________________", indent=0)
    paragraph(doc, "Date: ___________________________________", indent=0)
    paragraph(doc, "Risk Tier Confirmed: HIGH / MEDIUM / LOW", indent=0)
    paragraph(doc, "Approval Status: APPROVED / DENIED / CONDITIONAL ON: ____________", indent=0)

    doc.save(str(output_path))


def gen_anti_bribery_policy(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "ANTI-BRIBERY & CORRUPTION POLICY", size=14)
    subtitle(doc, f"Aurora Holdings, Inc. — All Subsidiaries")
    subtitle(doc, f"Effective: January 1, 2026 | Reviewed Quarterly")

    memo_heading(doc, "1. Policy Statement")
    paragraph(
        doc,
        "Aurora prohibits all forms of bribery and corruption, anywhere in "
        "the world, in connection with Aurora's business activities. "
        "This policy applies to all directors, officers, employees, "
        "agents, contractors, and others acting on behalf of Aurora. "
        "Aurora's commitment to ethical conduct is non-negotiable; this "
        "policy must be followed even if it means losing business or "
        "competitive opportunity.",
        align="justify",
    )

    memo_heading(doc, "2. Scope")
    paragraph(doc, "1. All Aurora directors, officers, employees, and contractors.", indent=0)
    paragraph(doc, "2. All Aurora subsidiaries and majority-owned affiliates.", indent=0)
    paragraph(doc, "3. Joint ventures where Aurora has effective control or significant influence.", indent=0)
    paragraph(doc, "4. Third parties and vendors acting on Aurora's behalf or with Aurora's knowledge or consent.", indent=0)

    memo_heading(doc, "3. Prohibited Conduct")
    paragraph(doc, "Aurora prohibits offering, promising, giving, or authorizing the payment of any bribe, including: (i) money; (ii) gifts; (iii) entertainment; (iv) business favors; (v) employment offers; (vi) hospitality; or (vii) charitable contributions, in each case made with the intent to: (a) obtain or retain business; (b) influence any act or decision; (c) gain any improper advantage; or (d) reward any improper conduct.", align="justify")

    memo_heading(doc, "4. Specifically Prohibited")
    paragraph(doc, "1. Payments to government officials in exchange for licenses, permits, or other approvals.", indent=0)
    paragraph(doc, "2. Facilitation payments (e.g., \"grease payments\") to expedite routine government actions.", indent=0)
    paragraph(doc, "3. Payments to commercial counterparties in exchange for business or favorable terms.", indent=0)
    paragraph(doc, "4. Lavish gifts or entertainment exceeding \"de minimis\" thresholds (currently $250).", indent=0)
    paragraph(doc, "5. Hiring children or relatives of government officials or commercial counterparties as a quid pro quo.", indent=0)

    memo_heading(doc, "5. Permitted Conduct (within boundaries)")
    paragraph(doc, "1. Modest business gifts (under $250) consistent with local practice and clearly unrelated to any specific transaction.", indent=0)
    paragraph(doc, "2. Reasonable business meals and entertainment (\"$X\" cap by tier; CCO approval required for amounts above).", indent=0)
    paragraph(doc, "3. Bona fide promotional expenses where pre-approved.", indent=0)
    paragraph(doc, "4. Charitable contributions to qualified non-profits with no expected commercial benefit.", indent=0)
    paragraph(doc, "5. Political contributions only as approved by the GC and consistent with applicable election laws.", indent=0)

    memo_heading(doc, "6. Reporting Suspected Violations")
    paragraph(doc, "All Aurora employees are required to report suspected violations of this policy. Reports may be submitted to: (1) employee's direct supervisor; (2) Aurora HR; (3) Aurora Legal; or (4) NAVEX EthicsPoint hotline (anonymous; 24/7) at 1-800-555-AURORA or auroraethics.com. Aurora prohibits retaliation against any person reporting suspected violations in good faith.", align="justify")

    memo_heading(doc, "7. Consequences of Violations")
    paragraph(doc, "Violations of this policy will be subject to disciplinary action up to and including termination of employment, reporting to enforcement authorities (where required by law or warranted), and pursuit of all available legal remedies including criminal referral.", align="justify")

    memo_heading(doc, "8. Training and Certification")
    paragraph(doc, "All Aurora employees must complete annual Anti-Bribery training. Specific training modules are required for: international sales personnel; procurement staff; finance personnel; legal and compliance team. All employees must annually certify compliance with this policy.", align="justify")

    paragraph(doc, "/s/ Margaret R. Whitfield, CEO + /s/ Aurelia D. Jansen, CCO", indent=0, italic=True)
    paragraph(doc, f"{Aurora.legal_name}", indent=0, bold=True)

    doc.save(str(output_path))


def gen_compliance_dashboard(output_path: Path) -> None:
    """Compliance program dashboard — XLSX."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Compliance Dashboard"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=10)

    ws.merge_cells("A1:E1")
    ws.cell(row=1, column=1, value="AURORA COMPLIANCE PROGRAM DASHBOARD — Q2 2026").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    # Training metrics
    ws.cell(row=3, column=1, value="TRAINING & ATTESTATIONS").font = LBL
    ws.cell(row=3, column=1).fill = PatternFill("solid", fgColor="DDEBF7")
    headers = ["Metric", "Target", "Actual", "Status", "Notes"]
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=4, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL

    rows = [
        ("Code of Conduct annual recertification", "100%", "99.6%", "On Target", "65 employees still in process; due dates ranging June 30"),
        ("Anti-Bribery training (annual)", "100% (high-risk)", "100%", "On Target", "International sales, finance, procurement personnel completed Q2"),
        ("Sanctions training (annual)", "100% (procurement, finance)", "98.4%", "On Target", "10 personnel pending"),
        ("Privacy training (annual)", "100%", "98.7%", "On Target", ""),
    ]
    for i, row in enumerate(rows, start=5):
        for j, v in enumerate(row, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY

    # Vendor metrics
    vendor_row = 5 + len(rows) + 2
    ws.cell(row=vendor_row, column=1, value="VENDOR DUE DILIGENCE").font = LBL
    ws.cell(row=vendor_row, column=1).fill = PatternFill("solid", fgColor="DDEBF7")

    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=vendor_row + 1, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL

    vendor_rows = [
        ("Total vendors registered", "—", str(Compliance.vendor_count_total), "—", ""),
        ("High-risk vendors with current diligence", "100%", "94%", "Behind", "9 high-risk vendors with diligence > 12 months old; refresh in process"),
        ("Critical vendors with current diligence", "100%", "100%", "On Target", ""),
        ("Vendor sanctions screening (monthly)", "100%", "100%", "On Target", "Automated monthly screening complete"),
    ]
    for i, row in enumerate(vendor_rows, start=vendor_row + 2):
        for j, v in enumerate(row, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY

    # Hotline & investigations
    invest_row = vendor_row + 2 + len(vendor_rows) + 2
    ws.cell(row=invest_row, column=1, value="HOTLINE & INVESTIGATIONS — 2026 H1").font = LBL
    ws.cell(row=invest_row, column=1).fill = PatternFill("solid", fgColor="DDEBF7")

    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=invest_row + 1, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL

    invest_rows = [
        ("Total reports received H1", "—", "8", "—", "Industry benchmark for equivalent headcount: 6-12"),
        ("Reports investigated", "100%", "100%", "On Target", ""),
        ("Substantiated violations", "—", "1", "—", "Project Cardinal — see HR investigation file"),
        ("Average time to investigation conclusion", "≤45 days", "32 days", "On Target", ""),
        ("Disclosable matters to Audit Committee", "—", "1", "—", "Project Cardinal — disclosed Q2"),
    ]
    for i, row in enumerate(invest_rows, start=invest_row + 2):
        for j, v in enumerate(row, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY

    widths = [42, 22, 16, 13, 50]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    wb.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Compliance_Program_Overview.docx", gen_compliance_program_overview),
    ("02_Vendor_Risk_Questionnaire.docx", gen_vendor_risk_questionnaire),
    ("03_Anti_Bribery_Policy.docx", gen_anti_bribery_policy),
    ("04_Compliance_Dashboard.xlsx", gen_compliance_dashboard),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
