"""Matter 9 — Aurora Employment Investigation File (Project Cardinal)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx

from .facts import Aurora, EmploymentInvestigation, date_long
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    subtitle,
    title,
)


def gen_complaint_intake(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "COMPLAINT INTAKE — REDACTED", size=13)
    subtitle(doc, f"{EmploymentInvestigation.matter_name}")
    subtitle(doc, f"Filed via NAVEX EthicsPoint — {date_long(EmploymentInvestigation.complaint_date)}")

    paragraph(doc, "ATTORNEY-CLIENT PRIVILEGED — CONFIDENTIAL HR INVESTIGATION FILE", indent=0, bold=True, align="center")

    memo_heading(doc, "Initial Complaint")
    paragraph(
        doc,
        f"On {date_long(EmploymentInvestigation.complaint_date)}, Aurora's "
        f"NAVEX EthicsPoint helpline received a written complaint from "
        f"three Aurora employees (\"Complainants A, B, and C\") "
        f"alleging a pattern of conduct by their senior manager (the "
        f"\"Subject\"). The Complainants are women in mid-level "
        f"individual-contributor roles in Aurora's Mid-Atlantic Sales "
        f"organization. The Subject is a Senior Manager reporting to "
        f"the Regional VP, Mid-Atlantic Sales.",
        align="justify",
    )

    memo_heading(doc, "Allegations Summarized")
    paragraph(doc, "1. Inappropriate Comments — Complainants allege the Subject regularly made comments of a personal nature regarding their physical appearance, personal lives, and relationship status during business meetings (estimated frequency: 2-4 times per week per Complainant).", indent=0, align="justify")
    paragraph(doc, "2. Inappropriate Touching — Complainant B alleges the Subject placed his hand on her shoulder, lower back, and arm without consent during 1:1 meetings on multiple occasions (estimated 8+ instances over a 6-month period).", indent=0, align="justify")
    paragraph(doc, "3. Retaliation — Complainant A alleges the Subject reduced her territory assignment after she declined a social invitation outside of work; she was reassigned to a smaller territory in February 2026.", indent=0, align="justify")
    paragraph(doc, "4. Hostile Work Environment — All three Complainants allege the cumulative effect of the conduct has created a hostile work environment that interferes with their ability to perform their job functions.", indent=0, align="justify")

    memo_heading(doc, "Initial Triage")
    paragraph(doc, f"Complaint reviewed by Aurora HR on {date_long(date(2026, 3, 14))}. Triaged as PRIORITY 1 (sexual harassment + retaliation allegations involving a senior manager). Aurora's General Counsel ({Aurora.gc_name}) was briefed; a hold was placed on any personnel actions affecting the three Complainants pending investigation outcome.", align="justify")
    paragraph(doc, f"Outside counsel engaged: {EmploymentInvestigation.investigator_firm}, with {EmploymentInvestigation.investigator_lead} as lead investigator.", align="justify")

    memo_heading(doc, "Investigation Scope Defined")
    paragraph(doc, "1. Interview each Complainant.", indent=0)
    paragraph(doc, "2. Interview the Subject.", indent=0)
    paragraph(doc, "3. Interview witnesses identified by Complainants and the Subject (estimated 8-12 individuals).", indent=0)
    paragraph(doc, "4. Review documentary evidence (emails, calendar invitations, performance reviews, territory assignments, expense reports).", indent=0)
    paragraph(doc, "5. Provide written findings memo + recommendation by April 30, 2026.", indent=0)

    paragraph(doc, "/s/ Helen K. Rasmussen", indent=0, italic=True)
    paragraph(doc, f"{Aurora.gc_name}, GC + Corporate Secretary", indent=0, bold=True)

    doc.save(str(output_path))


def gen_witness_interview_summary(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "WITNESS INTERVIEW SUMMARIES", size=13)
    subtitle(doc, f"{EmploymentInvestigation.matter_name}")
    subtitle(doc, "Privileged & Confidential — Investigation Work Product")

    memo_heading(doc, f"Interviews Conducted")
    paragraph(doc, f"Total interviews: {EmploymentInvestigation.witness_count} (3 Complainants, 1 Subject, 7 corroborating/peer witnesses). Interviews conducted by {EmploymentInvestigation.investigator_lead} and Associate Andrea L. Beck. Each witness reviewed a summary of their statements and signed an attestation of accuracy.", align="justify")

    memo_heading(doc, "Complainant A (\"CA\")")
    paragraph(doc, "Role: Account Executive, Mid-Atlantic Sales (3 years tenure). Interview duration: 2 hours, 14 minutes.", indent=0, italic=True)
    paragraph(doc, "Key statements: (i) Subject made comments about her clothing 4-6 times per week, including comments such as \"that's a fitting outfit for you\" and \"you look nice when you smile.\" (ii) Subject made comments about her relationship status (e.g., \"why is someone like you single?\"). (iii) After CA declined an invitation to a social event in January 2026, her territory was reassigned in February 2026 (smaller, lower-revenue territory). (iv) CA reported the conduct to her direct supervisor in early February but received no follow-up.", align="justify")

    memo_heading(doc, "Complainant B (\"CB\")")
    paragraph(doc, "Role: Inside Sales Representative, Mid-Atlantic Sales (1.5 years tenure). Interview duration: 1 hour, 47 minutes.", indent=0, italic=True)
    paragraph(doc, "Key statements: (i) Subject placed his hand on her shoulder/back during 1:1s 8+ times over the 6-month period. CB has provided dates and locations for at least 5 of these instances. (ii) Subject made personal comments to CB about physical appearance and weight. (iii) CB began working in a public conference room when meeting with the Subject to avoid 1:1 settings. (iv) Subject reduced CB's commissionable accounts in March 2026 after CB requested a transfer to a different team.", align="justify")

    memo_heading(doc, "Complainant C (\"CC\")")
    paragraph(doc, "Role: Sales Engineer, Mid-Atlantic Sales (4 years tenure). Interview duration: 1 hour, 22 minutes.", indent=0, italic=True)
    paragraph(doc, "Key statements: (i) CC observed the Subject's interactions with CA and CB and was aware of the inappropriate comments and touching. (ii) Subject made comments to CC about her appearance and dating life. (iii) CC believes the team's culture has deteriorated under the Subject's management. (iv) CC's performance review for 2025 was rated \"Meets Expectations\" despite previous \"Exceeds\" ratings under the prior manager.", align="justify")

    memo_heading(doc, "The Subject")
    paragraph(doc, "Role: Senior Manager, Mid-Atlantic Sales (8 years tenure with Aurora). Interview duration: 3 hours, 4 minutes (with counsel).", indent=0, italic=True)
    paragraph(doc, "Key statements: (i) Subject denied making personal comments about Complainants' appearance or relationships. (ii) Subject acknowledged occasional \"professional touching\" (e.g., shoulder pat for encouragement) but denied any inappropriate or unwanted contact. (iii) Subject characterized the territory reassignments as performance-driven and unrelated to social-event participation. (iv) Subject suggested the complaints may be motivated by recent performance feedback. Subject's responses were generally evasive and did not directly address specific incidents put forward by the Complainants.", align="justify")

    memo_heading(doc, "Corroborating Witnesses")
    paragraph(doc, "Witness 1 (peer to Complainants, female, 2-year tenure): Confirmed observing Subject making personal comments to multiple women on the team; also reported witnessing one of the alleged shoulder-touching incidents. Did not personally experience inappropriate conduct.", indent=0, align="justify")
    paragraph(doc, "Witness 2 (female peer, 3-year tenure): Confirmed inappropriate comments and observed Subject's reduced engagement with women on the team after 2024 reorganization. Was not directly affected.", indent=0, align="justify")
    paragraph(doc, "Witness 3 (male peer, 5-year tenure): Acknowledged \"sometimes off-color\" jokes but characterized them as \"banter\" and did not perceive the conduct as inappropriate. Did not observe touching.", indent=0, align="justify")
    paragraph(doc, "Witness 4 (former Complainant A direct supervisor, no longer with Aurora): Confirmed receiving CA's verbal report in February 2026; did not escalate at the time because \"didn't have anything specific to act on.\"", indent=0, align="justify")
    paragraph(doc, "Witnesses 5-7 (Aurora HR personnel + administrative staff): Limited factual contributions; corroborated administrative facts (territory assignments, calendar entries, performance review timing).", indent=0, align="justify")

    paragraph(doc, "\nInterview summaries reviewed and signed by witnesses on dates set forth in the appendix to this summary.", indent=0, italic=True)
    paragraph(doc, f"\n/s/ {EmploymentInvestigation.investigator_lead}", indent=0, italic=True)
    paragraph(doc, f"{EmploymentInvestigation.investigator_lead}", indent=0, bold=True)
    paragraph(doc, f"{EmploymentInvestigation.investigator_firm}", indent=0)

    doc.save(str(output_path))


def gen_findings_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "INVESTIGATION FINDINGS MEMORANDUM", size=14)
    subtitle(doc, f"{EmploymentInvestigation.matter_name}")
    subtitle(doc, f"Date: {date_long(EmploymentInvestigation.investigation_complete)}")
    subtitle(doc, "Privileged & Confidential")

    memo_heading(doc, "I. Executive Summary")
    paragraph(
        doc,
        f"Following an independent investigation conducted by "
        f"{EmploymentInvestigation.investigator_firm} between "
        f"{date_long(EmploymentInvestigation.investigation_start)} and "
        f"{date_long(EmploymentInvestigation.investigation_complete)}, "
        f"we conclude that the allegations against the Subject are "
        f"SUBSTANTIATED. The Subject engaged in a pattern of conduct "
        f"that violated Aurora's Code of Business Conduct, "
        f"Anti-Harassment Policy, and Anti-Retaliation Policy. We "
        f"recommend termination of employment for cause.",
        align="justify",
    )

    memo_heading(doc, "II. Investigation Methodology")
    paragraph(doc, f"Eleven witnesses interviewed including all three Complainants, the Subject (with counsel), and seven corroborating peers. Documentary evidence reviewed: (i) calendar invitations + locations of 1:1 meetings; (ii) email and Slack communications; (iii) performance reviews; (iv) territory assignment records (Salesforce CRM); (v) expense reports.", align="justify")
    paragraph(doc, "Investigation followed the standard investigative methodology used by Littler Mendelson in workplace harassment investigations: parallel-track interviewing of Complainants and Subject; review of documentary corroborating evidence; cross-referencing of witness accounts; opportunity for the Subject to respond to specific allegations; review of consistency over time.", align="justify")

    memo_heading(doc, "III. Findings on Specific Allegations")

    paragraph(doc, "Allegation 1 — Inappropriate Comments. SUBSTANTIATED.", indent=0, bold=True)
    paragraph(doc, "Three Complainants and two corroborating witnesses (peers) provided consistent and credible testimony of the Subject making personal comments to multiple women on the team. Specific comments about appearance, weight, and relationship status occurred with regularity over the 12-month investigation period. The Subject's denial was inconsistent with the testimony of multiple disinterested witnesses.", align="justify")

    paragraph(doc, "Allegation 2 — Inappropriate Touching. SUBSTANTIATED.", indent=0, bold=True)
    paragraph(doc, "Complainant B's testimony was specific and credible. One peer witness (Witness 1) confirmed observing one of the alleged incidents. The dates and locations Complainant B provided correspond to documented 1:1 meetings on the Subject's calendar. The Subject's characterization of \"professional touching\" is not consistent with the specific factual account provided.", align="justify")

    paragraph(doc, "Allegation 3 — Retaliation. SUBSTANTIATED, partially.", indent=0, bold=True)
    paragraph(doc, "Complainant A's territory was reassigned in February 2026 to a less profitable territory. While the Subject claims the reassignment was performance-driven, the timing (immediately following CA's declination of a social invitation) and the absence of documented performance issues prior to the reassignment support the conclusion that the reassignment was retaliatory.", align="justify")
    paragraph(doc, "For Complainant B, the reduction in commissionable accounts in March 2026 occurred after she requested a transfer; the Subject's stated rationale (\"reorganization\") is unsupported by documentation, which suggests retaliation. We do not find sufficient direct evidence of retaliation against Complainant C.", align="justify")

    paragraph(doc, "Allegation 4 — Hostile Work Environment. SUBSTANTIATED.", indent=0, bold=True)
    paragraph(doc, "The cumulative pattern of conduct toward Complainants A and B, combined with the corroborating testimony of peer witnesses, establishes a hostile work environment under both Title VII and Aurora's internal anti-harassment policy. The conduct was severe and pervasive, affected the Complainants' work performance, and would have been so perceived by a reasonable woman in the same position.", align="justify")

    memo_heading(doc, "IV. Recommendations")
    paragraph(doc, "1. Termination of the Subject's employment for cause, effective immediately upon delivery of the termination decision.", indent=0)
    paragraph(doc, "2. Restoration of Complainant A's original territory.", indent=0)
    paragraph(doc, "3. Reversal of Complainant B's commission account reassignment.", indent=0)
    paragraph(doc, "4. Make-whole compensation for Complainants A and B for lost commission opportunities (2026 only): estimated $32,400 and $18,200 respectively (calculations attached).", indent=0)
    paragraph(doc, "5. Consideration of reinstatement of CC's prior performance rating retroactively (subject to discussion with HR + Compensation).", indent=0)
    paragraph(doc, "6. Mandatory anti-harassment training refresh for the entire Mid-Atlantic Sales team.", indent=0)
    paragraph(doc, "7. Review of the former direct supervisor's handling of CA's February report (separate disciplinary review may be appropriate).", indent=0)
    paragraph(doc, "8. Implementation of monthly anonymous engagement check-ins for the Mid-Atlantic Sales team for 6 months post-resolution.", indent=0)

    memo_heading(doc, "V. Communications Plan")
    paragraph(doc, "1. Confidential briefing to CEO and CHRO upon delivery of this memorandum.", indent=0)
    paragraph(doc, "2. Termination meeting with the Subject (HR Director + Aurora outside counsel present).", indent=0)
    paragraph(doc, "3. Resolution conversations with each Complainant (HR + outside counsel + retain counsel for Complainants if requested).", indent=0)
    paragraph(doc, "4. Team announcement to Mid-Atlantic Sales (anonymized; coordinated with HR and Communications).", indent=0)

    paragraph(doc, "/s/ Camille R. Vasquez", indent=0, italic=True)
    paragraph(doc, f"{EmploymentInvestigation.investigator_lead}", indent=0, bold=True)
    paragraph(doc, f"{EmploymentInvestigation.investigator_firm}", indent=0)

    doc.save(str(output_path))


def gen_disciplinary_action_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "DISCIPLINARY ACTION MEMORANDUM", size=13)
    subtitle(doc, f"{EmploymentInvestigation.matter_name}")
    subtitle(doc, "Privileged & Confidential")

    paragraph(doc, "TO:    Aurora Holdings CEO + CHRO + GC + EVP Sales", indent=0)
    paragraph(doc, f"FROM:  {Aurora.gc_name}, General Counsel", indent=0)
    paragraph(doc, f"DATE:  {date_long(date(2026, 5, 2))}", indent=0)
    paragraph(doc, "RE:    Disciplinary Action Recommendation — Project Cardinal", indent=0, bold=True)

    paragraph(doc, "Following review of the independent investigation findings dated April 28, 2026, this memorandum sets forth the recommended disciplinary action and rationale.", align="justify")

    memo_heading(doc, "Recommended Action")
    paragraph(doc, "Termination of employment for the Subject for cause, effective May 6, 2026.", indent=0, bold=True)

    memo_heading(doc, "Rationale")
    paragraph(doc, "1. The investigation substantiated multiple allegations of harassment and retaliation, each of which independently constitutes a \"for cause\" termination basis under Aurora's Employment Handbook § 8.04 (Workplace Harassment) and § 8.06 (Retaliation Prohibited).", indent=0)
    paragraph(doc, "2. The Subject's conduct violated Aurora's Code of Business Conduct in multiple respects.", indent=0)
    paragraph(doc, "3. The Subject's response during the investigation included characterizing complaints as performance-related retaliation by the Complainants, which itself constitutes a violation of Aurora's Anti-Retaliation Policy.", indent=0)
    paragraph(doc, "4. Continued employment of the Subject would expose Aurora to significant legal liability and would compromise the integrity of Aurora's harassment policies in the eyes of the broader Mid-Atlantic Sales team and beyond.", indent=0)

    memo_heading(doc, "Termination Process")
    paragraph(doc, "1. Termination meeting scheduled for May 6, 2026 at 10:00 a.m. ET. Present: HR Director, GC's office, outside employment counsel.", indent=0)
    paragraph(doc, "2. The Subject will be given immediate notice of termination, placed on unpaid administrative leave for the remainder of May 6, 2026, and required to depart Aurora premises promptly.", indent=0)
    paragraph(doc, "3. Aurora-issued IT access revoked at termination meeting.", indent=0)
    paragraph(doc, "4. Subject's commission earnings will be paid through May 5, 2026 in the next regular payroll cycle.", indent=0)
    paragraph(doc, "5. The Subject will be offered a separation agreement consistent with Aurora's policies for involuntary terminations (no severance for for-cause terminations under our standard policy; we will not depart from this).", indent=0)

    memo_heading(doc, "Litigation Risk Assessment")
    paragraph(doc, "1. Risk of wrongful termination claim: LOW. The investigation findings are well-documented and comply with industry best practices. Termination for substantiated harassment is well-supported under Texas law.", indent=0)
    paragraph(doc, "2. Risk of defamation/intentional infliction of emotional distress claim: LOW. Aurora's communications about the termination will be tightly controlled and limited to legitimate business purposes (HR records, internal team communication).", indent=0)
    paragraph(doc, "3. Risk of unemployment compensation claim: LOW for Texas — for-cause termination involving misconduct typically disqualifies claims.", indent=0)

    paragraph(doc, "/s/ Helen K. Rasmussen", indent=0, italic=True)
    paragraph(doc, f"{Aurora.gc_name}", indent=0, bold=True)

    doc.save(str(output_path))


def gen_severance_separation_template(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "SEPARATION AND GENERAL RELEASE AGREEMENT — TEMPLATE", size=12)
    subtitle(doc, "Aurora Standard Form (For-Cause Termination Variant)")

    paragraph(doc, "[NOTE: This is Aurora's standard separation template for for-cause terminations. Modifications subject to individual circumstances.]", indent=0, italic=True)

    paragraph(
        doc,
        f"This Separation and General Release Agreement (this "
        f"\"Agreement\") is entered into as of [DATE] by and between "
        f"[EMPLOYEE NAME] (\"Employee\") and {Aurora.legal_name} "
        f"(\"Company\").",
        align="justify",
    )

    sections = [
        ("1. End of Employment", "Employee's employment with the Company ends effective [DATE] (the \"Separation Date\"). The end of employment is a [for-cause / mutual separation], as determined by the Company in connection with [GENERAL CHARACTERIZATION — e.g., violation of Company policies]."),
        ("2. Final Wages", "Employee will receive payment of all wages and accrued but unused vacation through the Separation Date, in accordance with applicable law and the Company's standard payroll practices."),
        ("3. Severance (For-Cause Modifier)", "Employee acknowledges that the Company's standard severance policy does NOT apply to for-cause separations. Notwithstanding the foregoing, in consideration of the releases set forth in this Agreement, the Company will provide a severance payment of [AMOUNT] / [WEEKS OF BASE PAY], less applicable taxes and withholdings, payable in [LUMP SUM / INSTALLMENTS] following the Effective Date of this Agreement. (For for-cause separations, severance is typically $0; payment may be offered in special circumstances upon GC and CHRO concurrence.)"),
        ("4. Benefits", "Health, dental, and vision benefits will continue through the end of the month containing the Separation Date. COBRA continuation coverage information will be provided separately. Retirement plan benefits vest in accordance with the plan's existing terms."),
        ("5. Return of Property", "Employee shall return all Company property in his possession by the Separation Date, including: (i) Company-issued laptop, mobile device, and all peripherals; (ii) all access cards, keys, and identification; (iii) all confidential and proprietary information; (iv) Employee's company credit card, if any."),
        ("6. Non-Disparagement", "Employee agrees not to make any disparaging statements about the Company, its officers, directors, or employees. The Company agrees to provide only neutral employment verification (dates of employment, last position) in response to inquiries from prospective employers."),
        ("7. Confidentiality of Agreement", "Employee agrees that the existence and terms of this Agreement are confidential and shall not be disclosed except to spouse, attorney, accountant, or as required by law."),
        ("8. Continued Confidentiality of Company Information", "Employee acknowledges and agrees that all confidential and proprietary information of the Company received during employment remains the property of the Company. Employee shall not disclose such information to any third party at any time."),
        ("9. Cooperation Following Separation", "Employee agrees to provide reasonable cooperation to the Company in connection with any pending or future investigation, litigation, or other proceeding involving the Company. The Company will reimburse reasonable out-of-pocket expenses associated with such cooperation."),
        ("10. General Release of Claims", "In consideration of the payments described above, Employee hereby releases and discharges the Company and its officers, directors, agents, employees, successors, and assigns from any and all claims, demands, and causes of action of every kind and nature arising out of or relating to Employee's employment with the Company through and including the Separation Date, including without limitation any claims arising under Title VII of the Civil Rights Act, the Age Discrimination in Employment Act, the Americans with Disabilities Act, the Equal Pay Act, the Family and Medical Leave Act, ERISA, the Sarbanes-Oxley Act, and any state-law equivalents."),
        ("11. ADEA Acknowledgment", "Employee acknowledges that he has been given at least 21 days to consider this Agreement, has been advised to consult with an attorney prior to signing, and has the right to revoke this Agreement within 7 days of signing by written notice to the Company's General Counsel. The Agreement becomes effective on the 8th day following Employee's execution."),
        ("12. Governing Law", "This Agreement shall be governed by the laws of [STATE], without regard to its conflict-of-laws principles."),
        ("13. Entire Agreement", "This Agreement contains the entire understanding between the parties with respect to the subject matter hereof and supersedes all prior agreements, except for any continuing obligations under any non-disclosure, non-competition, or invention-assignment agreements previously executed."),
    ]
    for h, body in sections:
        paragraph(doc, h, indent=0, bold=True)
        paragraph(doc, body, align="justify")

    paragraph(doc, "\n\nEMPLOYEE:", indent=0, bold=True)
    paragraph(doc, "By: " + "_" * 40, indent=0)
    paragraph(doc, "Name: " + "_" * 40, indent=0)
    paragraph(doc, "Date: " + "_" * 20, indent=0)

    paragraph(doc, "\nCOMPANY: " + Aurora.legal_name, indent=0, bold=True)
    paragraph(doc, "By: " + "_" * 40, indent=0)
    paragraph(doc, f"Name: {Aurora.gc_name}", indent=0)
    paragraph(doc, "Title: General Counsel & Corporate Secretary", indent=0)

    doc.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Complaint_Intake_Memo.docx", gen_complaint_intake),
    ("02_Witness_Interview_Summaries.docx", gen_witness_interview_summary),
    ("03_Investigation_Findings_Memo.docx", gen_findings_memo),
    ("04_Disciplinary_Action_Memo.docx", gen_disciplinary_action_memo),
    ("05_Separation_Agreement_Template.docx", gen_severance_separation_template),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
