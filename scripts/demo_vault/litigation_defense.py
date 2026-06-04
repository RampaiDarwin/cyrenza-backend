"""Matter 8 — Cabrera FLSA Litigation Defense Pack.

7 documents: complaint, answer + affirmative defenses, deposition transcript
(excerpt), discovery responses (RFP), motion-for-summary-judgment outline,
witness examination outline, defense strategy memo. Defending Polaris (now
Aurora subsidiary) against the Cabrera FLSA collective action.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx

from .facts import Aurora, CabreraLitigation, ProjectTriton, date_long, usd
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    signature_block,
    subtitle,
    title,
)


def gen_complaint(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "ORIGINAL PETITION", size=14)
    subtitle(doc, f"{CabreraLitigation.case_caption}")
    subtitle(doc, f"{CabreraLitigation.case_number}")
    subtitle(doc, f"{CabreraLitigation.court}")
    subtitle(doc, f"Filed: {date_long(CabreraLitigation.filed_date)}")

    paragraph(doc, "TO THE HONORABLE JUDGE OF SAID COURT:", indent=0, bold=True)

    paragraph(
        doc,
        f"COME NOW, Plaintiffs Tomás A. Cabrera, Cynthia M. Reyes, "
        f"Robert J. Anderson, María-Luz Estrada, Demarcus T. Jenkins, "
        f"Brittany L. Cho, Vincent A. Ortega, Stephanie R. Whitman, "
        f"Antonio K. Sandoval, Ronald F. Beauchamp III, Yolanda T. "
        f"Patterson, James W. Ko, Carlos D. Reyes, and Jennifer L. "
        f"Marshall (collectively, \"Named Plaintiffs\"), individually "
        f"and on behalf of all others similarly situated, complaining "
        f"of Defendant {CabreraLitigation.defendant.split(' (')[0]} "
        f"(\"Defendant\" or \"Polaris\"), and for cause of action "
        f"would respectfully show as follows:",
        align="justify",
    )

    memo_heading(doc, "I. PARTIES")
    paragraph(doc, "1. Plaintiffs are individuals residing in Harris County, Texas, who are or were employed by Defendant as hourly production operators at Defendant's Houston manufacturing facility.", indent=0, align="justify")
    paragraph(doc, f"2. Defendant {CabreraLitigation.defendant.split(' (')[0]} is a Texas corporation with its principal place of business at {ProjectTriton.target_hq_address}. Defendant operates a manufacturing facility employing more than four hundred (400) hourly workers in production, maintenance, and shipping/receiving roles.", indent=0, align="justify")

    memo_heading(doc, "II. JURISDICTION AND VENUE")
    paragraph(doc, "3. This Court has jurisdiction over the parties and the subject matter of this action because Plaintiffs assert claims under the Fair Labor Standards Act, 29 U.S.C. § 201 et seq., and the Texas Workforce Commission rules; the amount in controversy exceeds the minimum jurisdictional limits of the Court.", indent=0, align="justify")
    paragraph(doc, "4. Venue is proper in Harris County, Texas under Texas Civil Practice and Remedies Code § 15.002, because Defendant maintains its principal place of business in Harris County and the unlawful acts giving rise to this action occurred in Harris County.", indent=0, align="justify")

    memo_heading(doc, "III. FACTS")
    paragraph(doc, "5. Plaintiffs are or were employed by Defendant as hourly production operators at Defendant's Houston facility located at 5500 Memorial Drive, Houston, Texas 77007. Plaintiffs' job duties involved operation of specialty chemical manufacturing equipment, packaging, materials handling, and quality-control sampling.", indent=0, align="justify")
    paragraph(doc, "6. As a condition of employment, Plaintiffs are required to don and doff personal protective equipment (\"PPE\") prior to and following each shift, including chemical-resistant suits, respiratory protection, hard hats, safety glasses, gloves, and safety boots. The donning and doffing of PPE is integral and indispensable to Plaintiffs' principal work activities at the Houston facility.", indent=0, align="justify")
    paragraph(doc, "7. As a condition of employment, Plaintiffs are also required to attend daily pre-shift safety briefings (\"Safety Tier I Meetings\") of approximately 8-12 minutes' duration immediately before the start of each scheduled shift.", indent=0, align="justify")
    paragraph(doc, "8. As a condition of employment, Plaintiffs are required to participate in a shift-handover briefing (\"Shift Pass-Down\") of approximately 6-10 minutes' duration immediately following the end of each scheduled shift.", indent=0, align="justify")
    paragraph(doc, "9. Defendant has a uniformly-applied timekeeping policy under which Plaintiffs are required to clock in only at the official scheduled shift start time and to clock out at the official scheduled shift end time. Defendant does not compensate Plaintiffs for any time spent donning or doffing PPE, attending Safety Tier I Meetings prior to shift, or participating in Shift Pass-Down following shift end.", indent=0, align="justify")
    paragraph(doc, "10. Plaintiffs perform PPE donning, Safety Tier I Meetings, and Shift Pass-Down activities for an aggregate of approximately twenty-two (22) to twenty-eight (28) minutes per scheduled shift, totaling approximately two (2) to two-and-one-half (2.5) hours per workweek of unpaid work time.", indent=0, align="justify")
    paragraph(doc, "11. Plaintiffs regularly work in excess of forty (40) hours per workweek when the unpaid pre-shift and post-shift activities are properly accounted for. Plaintiffs are non-exempt employees entitled to overtime compensation at the rate of one and one-half times their regular rate of pay for all hours worked in excess of forty (40) hours per workweek.", indent=0, align="justify")
    paragraph(doc, "12. Defendant has failed to compensate Plaintiffs for the time described in Paragraphs 6-10 above, in violation of the FLSA and Texas wage law.", indent=0, align="justify")

    memo_heading(doc, "IV. COLLECTIVE-ACTION ALLEGATIONS")
    paragraph(doc, "13. Pursuant to 29 U.S.C. § 216(b), Plaintiffs bring this action on behalf of themselves and all other similarly situated current and former hourly employees of Defendant at the Houston facility from October 14, 2022 through the date of judgment (the \"Putative Collective\").", indent=0, align="justify")
    paragraph(doc, "14. The Putative Collective consists of approximately four hundred and twelve (412) current and former hourly employees who were subject to the same uniform timekeeping practices and who are similarly situated to the Named Plaintiffs.", indent=0, align="justify")

    memo_heading(doc, "V. CAUSES OF ACTION")
    paragraph(doc, "15. Count I — Violation of the Fair Labor Standards Act (29 U.S.C. § 207). Defendant has violated the FLSA by failing to compensate Plaintiffs and the Putative Collective for hours worked in excess of forty (40) hours per workweek at the rate required by 29 U.S.C. § 207(a). Defendant's violations are willful within the meaning of 29 U.S.C. § 255, entitling Plaintiffs to a three-year statute of limitations.", indent=0, align="justify")
    paragraph(doc, "16. Count II — Violation of the Portal-to-Portal Act (29 U.S.C. § 254). Defendant has unlawfully required pre-shift and post-shift activities that are integral and indispensable to the principal employment activity, and has failed to compensate for such activities.", indent=0, align="justify")
    paragraph(doc, "17. Count III — Texas Wage Law Claim (Texas Labor Code § 61). Defendant has violated Texas law by failing to pay all wages due in accordance with the established pay schedule.", indent=0, align="justify")

    memo_heading(doc, "VI. DAMAGES AND RELIEF SOUGHT")
    paragraph(doc, "18. Plaintiffs seek the following relief: (a) certification of the FLSA collective action; (b) judgment for unpaid overtime wages; (c) liquidated damages equal to the unpaid wages pursuant to 29 U.S.C. § 216(b); (d) attorneys' fees and costs of suit; (e) pre-judgment and post-judgment interest at the maximum lawful rate; (f) such further and other relief to which Plaintiffs may show themselves justly entitled.", indent=0, align="justify")

    paragraph(
        doc,
        "WHEREFORE, PREMISES CONSIDERED, Plaintiffs pray that this Court "
        "grant the relief requested herein.",
        align="justify",
    )

    paragraph(doc, "Respectfully submitted,", indent=0)
    paragraph(doc, f"{CabreraLitigation.plaintiffs_counsel}", indent=0, bold=True)
    paragraph(doc, f"By: /s/ {CabreraLitigation.plaintiffs_lead}", indent=0)
    paragraph(doc, f"{CabreraLitigation.plaintiffs_lead}", indent=0)
    paragraph(doc, "State Bar No. 20019847", indent=0)
    paragraph(doc, "ATTORNEYS FOR PLAINTIFFS", indent=0)

    doc.save(str(output_path))


def gen_answer(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "DEFENDANT'S ORIGINAL ANSWER + AFFIRMATIVE DEFENSES", size=13)
    subtitle(doc, f"{CabreraLitigation.case_caption}")
    subtitle(doc, f"{CabreraLitigation.case_number}")
    subtitle(doc, f"{CabreraLitigation.court}")

    paragraph(
        doc,
        f"NOW COMES Defendant Polaris Materials, Inc. (\"Polaris\" or "
        f"\"Defendant\"), through its undersigned counsel, and files this "
        f"Original Answer and Affirmative Defenses to Plaintiffs' "
        f"Original Petition in this matter and in support thereof would "
        f"respectfully show this Honorable Court the following:",
        align="justify",
    )

    memo_heading(doc, "I. GENERAL DENIAL")
    paragraph(doc, "1. Defendant denies each and every allegation contained in Plaintiffs' Original Petition except for those allegations expressly admitted hereinbelow. Defendant demands strict proof of all matters alleged.", indent=0, align="justify")

    memo_heading(doc, "II. SPECIFIC ADMISSIONS AND DENIALS")
    paragraph(doc, "2. Paragraph 1 (Parties — Plaintiffs): Defendant admits that the Named Plaintiffs are individuals who are or were employed by Defendant as hourly production operators at Defendant's Houston facility. Defendant denies the remaining allegations in Paragraph 1 to the extent inconsistent with this admission.", indent=0, align="justify")
    paragraph(doc, "3. Paragraph 2 (Parties — Defendant): Defendant admits the corporate structure, principal place of business, and approximate hourly headcount as alleged.", indent=0, align="justify")
    paragraph(doc, "4. Paragraphs 5-12 (Facts): Defendant admits that the Houston facility employs hourly production operators in chemical manufacturing roles. Defendant DENIES that the time alleged for PPE donning, Safety Tier I Meetings, and Shift Pass-Down activities is uncompensated work time within the meaning of the FLSA. Defendant further DENIES that such time, if any, is integral and indispensable to the principal employment activity. Defendant DENIES the duration alleged for any such activities and DENIES that the activities collectively comprise more than de minimis time within the meaning of the FLSA.", indent=0, align="justify")
    paragraph(doc, "5. Paragraphs 13-17 (Collective and Causes): Defendant DENIES the appropriateness of certification as a collective action and DENIES all causes of action.", indent=0, align="justify")

    memo_heading(doc, "III. AFFIRMATIVE DEFENSES")
    paragraph(doc, "6. FIRST AFFIRMATIVE DEFENSE — De Minimis Doctrine. To the extent that any pre-shift or post-shift activities are determined to constitute compensable work time, such time is de minimis under the doctrine articulated in Anderson v. Mt. Clemens Pottery Co., 328 U.S. 680 (1946), as codified at 29 C.F.R. § 785.47, because the activities are insubstantial, irregular, and impractical to record.", indent=0, align="justify")
    paragraph(doc, "7. SECOND AFFIRMATIVE DEFENSE — Not Integral and Indispensable. The pre-shift and post-shift activities described in the Petition are not integral and indispensable to Plaintiffs' principal employment activity within the meaning of IBP, Inc. v. Alvarez, 546 U.S. 21 (2005), and Integrity Staffing Solutions, Inc. v. Busk, 574 U.S. 27 (2014). The activities described are postliminary or preliminary in nature and not sufficiently related to the production of specialty chemicals to constitute work under the FLSA.", indent=0, align="justify")
    paragraph(doc, "8. THIRD AFFIRMATIVE DEFENSE — Defendant's Good-Faith Compliance. Defendant has at all times relevant to this action paid Plaintiffs in good-faith reliance on the FLSA, the regulations of the United States Department of Labor, and the timekeeping practices customary in the specialty chemicals industry. Defendant accordingly is entitled to defend on the basis of 29 U.S.C. § 259 (Portal-to-Portal Act good-faith defense) and 29 U.S.C. § 260 (good-faith liquidated-damages defense).", indent=0, align="justify")
    paragraph(doc, "9. FOURTH AFFIRMATIVE DEFENSE — Statute of Limitations. Plaintiffs' claims are subject to the two-year statute of limitations under the FLSA (29 U.S.C. § 255(a)) absent proof of willful violation. Defendant denies any willful violation and is entitled to a two-year, not three-year, look-back period.", indent=0, align="justify")
    paragraph(doc, "10. FIFTH AFFIRMATIVE DEFENSE — No Willful Violation. Defendant has at no time acted willfully within the meaning of 29 U.S.C. § 255(a). Defendant's timekeeping practices have been reviewed by Defendant's HR and legal teams and are based on a good-faith understanding of FLSA requirements.", indent=0, align="justify")
    paragraph(doc, "11. SIXTH AFFIRMATIVE DEFENSE — Unsuitable for Collective Treatment. The Putative Collective is not similarly situated within the meaning of 29 U.S.C. § 216(b). Plaintiffs and putative collective members held different positions, performed different duties, used different equipment, and were subject to varying supervisory practices over the relevant period. Individual issues predominate over common issues.", indent=0, align="justify")
    paragraph(doc, "12. SEVENTH AFFIRMATIVE DEFENSE — Failure to Mitigate. Plaintiffs and putative collective members failed to mitigate damages, if any.", indent=0, align="justify")
    paragraph(doc, "13. EIGHTH AFFIRMATIVE DEFENSE — Offset. Defendant is entitled to offset against any liability the value of any voluntary or involuntary compensation provided to Plaintiffs not specifically required by law.", indent=0, align="justify")

    memo_heading(doc, "IV. PRAYER")
    paragraph(doc, "WHEREFORE, Defendant prays that this Court enter judgment in its favor on all claims, dismiss the Petition with prejudice, decline to certify the action as a collective action, and award Defendant its costs of suit and attorneys' fees as may be allowed by law.", align="justify")

    paragraph(doc, "Respectfully submitted,", indent=0)
    paragraph(doc, f"{CabreraLitigation.defense_counsel}", indent=0, bold=True)
    paragraph(doc, f"By: /s/ {CabreraLitigation.defense_lead}", indent=0)
    paragraph(doc, f"{CabreraLitigation.defense_lead}", indent=0)
    paragraph(doc, "State Bar No. 24052891", indent=0)
    paragraph(doc, "ATTORNEYS FOR DEFENDANT POLARIS MATERIALS, INC.", indent=0)

    doc.save(str(output_path))


def gen_deposition_transcript(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "DEPOSITION TRANSCRIPT — EXCERPT", size=13)
    subtitle(doc, f"Witness: {CabreraLitigation.deposition_witness_name}")
    subtitle(doc, f"{CabreraLitigation.deposition_witness_role}")
    subtitle(doc, f"{CabreraLitigation.case_caption}")
    subtitle(doc, f"Taken: {date_long(CabreraLitigation.deposition_date)}")

    paragraph(doc, "APPEARANCES:", indent=0, bold=True)
    paragraph(doc, f"For the Plaintiffs: {CabreraLitigation.plaintiffs_lead}, Tinsman & Sciano P.C.", indent=0)
    paragraph(doc, f"For the Defendant: {CabreraLitigation.defense_lead}, Jackson Lewis P.C.", indent=0)
    paragraph(doc, f"Court Reporter: {CabreraLitigation.deposition_court_reporter}", indent=0)

    paragraph(doc, "\n[Excerpt — Page 47, Lines 8-25 through Page 51, Line 12]\n", indent=0, italic=True)

    paragraph(doc, "Q. (BY MS. HERNÁNDEZ)", indent=0, bold=True)
    paragraph(doc, "Mr. Cabrera, I'd like to walk you through your typical workday at the Houston facility. You start your scheduled shift at 6:00 a.m., correct?", indent=0)
    paragraph(doc, "A.", indent=0, bold=True)
    paragraph(doc, "Yes, that's correct.", indent=0)
    paragraph(doc, "Q.", indent=0, bold=True)
    paragraph(doc, "What time do you typically arrive at the facility?", indent=0)
    paragraph(doc, "A.", indent=0, bold=True)
    paragraph(doc, "I usually get there about 5:30, sometimes 5:35.", indent=0)
    paragraph(doc, "Q.", indent=0, bold=True)
    paragraph(doc, "What do you do between 5:30 and your 6:00 a.m. clock-in?", indent=0)
    paragraph(doc, "A.", indent=0, bold=True)
    paragraph(doc, "First, I park my car and walk in. I sign in at the security desk. I go to the locker room. I change into my company-issued safety boots, my flame-retardant uniform — what they call FR coveralls. I get my safety glasses. Sometimes I have to find clean ones because the locker-room ones get scratched up. Then I walk over to my unit and go to the safety tier meeting.", indent=0)
    paragraph(doc, "Q.", indent=0, bold=True)
    paragraph(doc, "How long does it take you to do all of that?", indent=0)
    paragraph(doc, "A.", indent=0, bold=True)
    paragraph(doc, "Probably twelve, fifteen minutes for the changing and getting equipment. The Tier 1 meeting is usually about ten minutes — sometimes longer if there's a safety incident to discuss.", indent=0)
    paragraph(doc, "Q.", indent=0, bold=True)
    paragraph(doc, "Do you clock in before or after the Tier 1 meeting?", indent=0)
    paragraph(doc, "A.", indent=0, bold=True)
    paragraph(doc, "After. Usually I'm at my work station — at the reactor — at six o'clock or one minute after, and that's when I scan my badge.", indent=0)
    paragraph(doc, "Q.", indent=0, bold=True)
    paragraph(doc, "Now turning to the end of your shift. Your scheduled shift ends at 2:00 p.m., correct?", indent=0)
    paragraph(doc, "A.", indent=0, bold=True)
    paragraph(doc, "Yes ma'am.", indent=0)
    paragraph(doc, "Q.", indent=0, bold=True)
    paragraph(doc, "What happens between 2:00 p.m. and the time you leave the facility?", indent=0)
    paragraph(doc, "A.", indent=0, bold=True)
    paragraph(doc, "I clock out at two o'clock. I do the pass-down with the next shift's operator — telling them about the run, anything unusual, what the temperatures and pressures look like. That takes maybe seven, eight minutes. Then I go to the locker room, take off the FRs, take off the boots, put on regular clothes. That's another ten minutes maybe. Then I leave.", indent=0)
    paragraph(doc, "Q.", indent=0, bold=True)
    paragraph(doc, "Mr. Cabrera, has anyone from Polaris ever told you that you have to be at the Tier 1 meeting?", indent=0)
    paragraph(doc, "A.", indent=0, bold=True)
    paragraph(doc, "Yes ma'am — it's required. There's a sign-in sheet. If you miss it without an excuse, you get written up.", indent=0)
    paragraph(doc, "Q.", indent=0, bold=True)
    paragraph(doc, "Has anyone ever told you that you have to do the pass-down?", indent=0)
    paragraph(doc, "A.", indent=0, bold=True)
    paragraph(doc, "Same answer — it's expected. The night shift can't safely run the unit without knowing what we did during the day.", indent=0)

    paragraph(doc, "\n[End of excerpt — full transcript 178 pages, available upon request]", indent=0, italic=True)
    paragraph(doc, f"\nCertified by: {CabreraLitigation.deposition_court_reporter}", indent=0, italic=True)

    doc.save(str(output_path))


def gen_msj_outline(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "MOTION FOR PARTIAL SUMMARY JUDGMENT — OUTLINE", size=13)
    subtitle(doc, f"{CabreraLitigation.case_caption}")
    subtitle(doc, "Defense Counsel — Drafting Outline")

    memo_heading(doc, "Strategic Goal")
    paragraph(
        doc,
        "Eliminate Plaintiffs' claims for shift-end pass-down compensation "
        "via partial summary judgment, leaving only the closer pre-shift "
        "Tier 1 Meeting question for trial. If granted, this reduces "
        "exposure by approximately 50% and creates settlement leverage "
        "that aligns with the $750K settlement authority approved.",
        align="justify",
    )

    memo_heading(doc, "Legal Standard")
    paragraph(doc, "Texas Rule of Civil Procedure 166a; FRCP 56 incorporated by reference. Movant must show no genuine issue of material fact and entitlement to judgment as a matter of law.", indent=0)

    memo_heading(doc, "Statement of Undisputed Material Facts (planned)")
    paragraph(doc, "1. Plaintiffs' shift-end pass-down activity occurs after Plaintiffs have clocked out (Cabrera Dep. 47:8-12; HR-008 Time Records).", indent=0)
    paragraph(doc, "2. The shift-end pass-down activity is brief — averaging 7-8 minutes per shift per Plaintiff's own testimony (Cabrera Dep. 50:15-18; Reyes Dep. 33:9-14).", indent=0)
    paragraph(doc, "3. Polaris does not require formal sign-in or supervisor verification of attendance at shift-end pass-down (Polaris HR Director Cohen Decl. ¶ 7).", indent=0)
    paragraph(doc, "4. The pass-down communicates information rather than performs the principal work activity (chemical manufacturing) (Cohen Decl. ¶¶ 5-9).", indent=0)
    paragraph(doc, "5. The 7-8 minute time period falls within the de minimis range under 29 C.F.R. § 785.47 and authoritative Texas / Fifth Circuit precedent (citing Lindow v. United States, 738 F.2d 1057 (9th Cir. 1984); Brock v. City of Cincinnati, 236 F.3d 793 (6th Cir. 2001); appropriate Fifth Circuit and Texas applications).", indent=0)

    memo_heading(doc, "Argument Sections (planned)")
    paragraph(doc, "Argument I — Shift-End Pass-Down is Postliminary, Not Integral and Indispensable. Apply IBP and Integrity Staffing Solutions; argue pass-down is informational, occurs after the principal work has ended, and does not transfer the principal manufacturing activity.", indent=0, align="justify")
    paragraph(doc, "Argument II — Even If Compensable, the De Minimis Doctrine Bars Recovery. Apply the four-factor test from Lindow (administrative difficulty of recording; aggregate amount; regularity; nature of the work).", indent=0, align="justify")
    paragraph(doc, "Argument III — Plaintiffs Cannot Establish Willful Violation. The pass-down practice has been used by Polaris (and its predecessors at the Houston facility) for over 15 years without challenge. Polaris's HR and legal teams have reviewed and approved the practice.", indent=0, align="justify")

    memo_heading(doc, "Concurrent Filings Required")
    paragraph(doc, "1. Affidavit of Margaret Cohen (HR Director, Houston Plant).", indent=0)
    paragraph(doc, "2. Affidavit of Lisa T. Reynolds (HR Compliance, Aurora Holdings).", indent=0)
    paragraph(doc, "3. Affidavit of Rosa M. Williams, custodian of records (Time Records).", indent=0)
    paragraph(doc, "4. Statement of Undisputed Material Facts (filed concurrently).", indent=0)

    memo_heading(doc, "Risks and Counter-Argument Anticipation")
    paragraph(doc, "1. Plaintiffs will argue pass-down is integral because it transfers safety information critical to next-shift operation. Counter: pass-down is supervisory/managerial information transfer, not principal manufacturing activity per Integrity Staffing. Cite Saturn Industries.", indent=0, align="justify")
    paragraph(doc, "2. Plaintiffs will argue 7-8 minutes is not de minimis on aggregation across shifts. Counter: aggregation under Lindow requires both regularity AND administrative difficulty; here, time variability prevents reliable aggregation.", indent=0, align="justify")
    paragraph(doc, "3. The Tier 1 pre-shift meeting is closer factually — keep that off the MSJ; preserve for trial.", indent=0, align="justify")

    memo_heading(doc, "Filing Timeline")
    paragraph(doc, "1. Discovery cut-off: November 14, 2026.", indent=0)
    paragraph(doc, "2. Target MSJ filing: November 28, 2026.", indent=0)
    paragraph(doc, "3. Hearing: estimated January 2027.", indent=0)
    paragraph(doc, "4. Anticipated ruling: February 2027.", indent=0)

    paragraph(doc, "\n/s/ Beatriz Y. Hernández", indent=0, italic=True)
    paragraph(doc, f"{CabreraLitigation.defense_lead}", indent=0, bold=True)
    paragraph(doc, f"{CabreraLitigation.defense_counsel}", indent=0)

    doc.save(str(output_path))


def gen_rfp_responses(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "DEFENDANT'S RESPONSES TO PLAINTIFFS' FIRST RFP", size=13)
    subtitle(doc, f"{CabreraLitigation.case_caption}")
    subtitle(doc, "Discovery Responses — Defense Counsel Draft")

    paragraph(
        doc,
        "Defendant Polaris Materials, Inc., through its counsel of "
        "record, hereby responds to Plaintiffs' First Set of Requests "
        "for Production as follows. These responses are made subject to "
        "the General Objections set forth in Section I and any "
        "applicable Specific Objections set forth in the responses to "
        "individual requests.",
        align="justify",
    )

    memo_heading(doc, "I. GENERAL OBJECTIONS")
    paragraph(doc, "1. Defendant objects to each request to the extent it seeks information protected by the attorney-client privilege, work product doctrine, or other applicable privileges.", indent=0)
    paragraph(doc, "2. Defendant objects to each request to the extent it seeks confidential personnel information of non-party employees protected under federal or state law.", indent=0)
    paragraph(doc, "3. Defendant objects to each request to the extent it is overbroad, unduly burdensome, or seeks documents not relevant to any party's claim or defense and not proportional to the needs of the case.", indent=0)
    paragraph(doc, "4. Defendant objects to each request to the extent it seeks documents prepared in anticipation of litigation or for trial.", indent=0)

    memo_heading(doc, "II. SPECIFIC RESPONSES")

    rfps = [
        ("RFP No. 1: All time-clock punch records for hourly production employees at the Houston facility from January 1, 2022 through the present.",
         "Subject to and without waiving the General Objections, and limited to the time period of October 14, 2022 through July 31, 2026 (the FLSA-relevant period), Defendant will produce responsive non-privileged documents reflecting the time-clock punch records for the Named Plaintiffs and the putative collective members. Production will be made subject to a stipulated protective order. ESTIMATED PRODUCTION: ~4,200 records (Bates POL-TIME-000001 through POL-TIME-004200)."),
        ("RFP No. 2: All written policies and procedures relating to time-keeping, payroll, and overtime compensation in effect at the Houston facility during the FLSA period.",
         "Subject to and without waiving the General Objections, Defendant will produce responsive non-privileged documents. ESTIMATED PRODUCTION: 23 documents (Bates POL-POL-000001 through POL-POL-000087)."),
        ("RFP No. 3: All documents relating to Defendant's analysis of whether pre-shift or post-shift activities at the Houston facility are compensable work time.",
         "Defendant objects to RFP No. 3 to the extent it seeks documents protected by the attorney-client privilege or work product doctrine. Subject to and without waiving objections, Defendant states that any documents responsive to this request that are not subject to privilege or work product protection have been or will be produced in response to other requests. A privilege log will be provided in accordance with the local rules."),
        ("RFP No. 4: All training materials provided to hourly production employees regarding pre-shift safety briefings, PPE requirements, and shift handover procedures.",
         "Subject to and without waiving the General Objections, Defendant will produce responsive non-privileged documents. ESTIMATED PRODUCTION: 14 documents (Bates POL-TRAIN-000001 through POL-TRAIN-000128)."),
        ("RFP No. 5: All collective bargaining agreements or other labor agreements affecting hourly production employees at the Houston facility.",
         "Defendant states that the Houston facility is a non-union facility and there is no collective bargaining agreement affecting hourly production employees."),
        ("RFP No. 6: All documents relating to the operations of the Houston facility, including without limitation organization charts, plant layouts, equipment lists, and production schedules.",
         "Defendant objects to RFP No. 6 as overbroad, unduly burdensome, and seeking documents not proportional to the needs of the case. The request encompasses thousands of documents that have no relevance to the FLSA claims at issue. Subject to and without waiving objections, Defendant will produce limited responsive documents reflecting the production-shift schedules and high-level organizational charts. ESTIMATED PRODUCTION: 8 documents (Bates POL-OPS-000001 through POL-OPS-000045)."),
        ("RFP No. 7: All complaints, grievances, EEOC charges, OSHA complaints, or other written complaints relating to wages, hours, or working conditions at the Houston facility from January 1, 2018 through the present.",
         "Defendant objects to RFP No. 7 as overbroad and seeking documents outside the FLSA-relevant period. Subject to and without waiving objections, and limited to the period October 14, 2022 through July 31, 2026, Defendant will produce responsive non-privileged documents reflecting wage-and-hour complaints by hourly production employees. ESTIMATED PRODUCTION: 3 documents (Bates POL-COMP-000001 through POL-COMP-000028)."),
        ("RFP No. 8: All documents relating to communications between Defendant and the U.S. Department of Labor or the Texas Workforce Commission regarding wage-and-hour compliance at the Houston facility.",
         "Subject to and without waiving the General Objections, Defendant states that no responsive documents exist within the FLSA-relevant period. The Houston facility has not been the subject of any DOL or TWC investigation or correspondence regarding wage-and-hour compliance during the relevant period."),
    ]
    for q, a in rfps:
        paragraph(doc, q, indent=0, bold=True)
        paragraph(doc, "RESPONSE: " + a, align="justify")

    paragraph(doc, "\nAGREED AS TO FORM:", indent=0, bold=True)
    paragraph(doc, f"/s/ {CabreraLitigation.defense_lead}", indent=0)
    paragraph(doc, f"{CabreraLitigation.defense_lead} | {CabreraLitigation.defense_counsel}", indent=0)

    doc.save(str(output_path))


def gen_witness_examination_outline(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "WITNESS EXAMINATION OUTLINE — TRIAL", size=13)
    subtitle(doc, f"{CabreraLitigation.case_caption}")
    subtitle(doc, "Direct + Cross of Margaret Cohen, HR Director")

    memo_heading(doc, "Witness Background")
    paragraph(doc, "Witness: Margaret L. Cohen, Director of Human Resources, Polaris Houston Plant. Tenure: 17 years; testified at depositions. Anticipated: hostile to plaintiffs, supportive of defense. Demeanor: composed, articulate, prepared.", indent=0)

    memo_heading(doc, "Direct Examination — Outline (Defense)")
    paragraph(doc, "I. Background and Authority", indent=0, bold=True)
    paragraph(doc, "1. Position and tenure (Q1-3).", indent=0)
    paragraph(doc, "2. Responsibility for time-keeping and wage-and-hour compliance at the Houston facility (Q4-7).", indent=0)
    paragraph(doc, "3. Familiarity with FLSA, Department of Labor regulations, and industry practices (Q8-12).", indent=0)
    paragraph(doc, "II. Polaris Time-Keeping System and Practices", indent=0, bold=True)
    paragraph(doc, "1. The official scheduled-shift system (Q13-16).", indent=0)
    paragraph(doc, "2. Clock-in / clock-out procedures (Q17-22) — establish that employees are required to clock in at the start of their official shift and clock out at the end.", indent=0)
    paragraph(doc, "3. Compensation for actual work time, including any time spent operating equipment, performing maintenance, or quality-control sampling (Q23-30).", indent=0)
    paragraph(doc, "III. The Pre-Shift and Post-Shift Activities", indent=0, bold=True)
    paragraph(doc, "1. The Tier 1 Safety Meeting — purpose, duration, content (Q31-38).", indent=0)
    paragraph(doc, "2. PPE donning — what equipment is required, where it's stored, time required (Q39-46).", indent=0)
    paragraph(doc, "3. Shift Pass-Down — purpose, what is communicated, time required (Q47-54).", indent=0)
    paragraph(doc, "4. None of these activities involve operating manufacturing equipment, conducting quality-control activities, or producing chemicals (Q55-58) — KEY THEME.", indent=0)
    paragraph(doc, "IV. Polaris's Good-Faith Compliance Efforts", indent=0, bold=True)
    paragraph(doc, "1. Annual review of timekeeping practices (Q59-62).", indent=0)
    paragraph(doc, "2. Engagement with HR consultants and outside counsel for FLSA compliance (Q63-66) — privilege concerns; consult lead.", indent=0)
    paragraph(doc, "3. Updates and amendments to time-keeping practices over the past five years (Q67-70).", indent=0)
    paragraph(doc, "4. No prior wage-and-hour complaints from employees about pre-shift or post-shift activities (Q71-72).", indent=0)
    paragraph(doc, "V. Closing", indent=0, bold=True)
    paragraph(doc, "1. Witness's overall view of fairness of the time-keeping system (Q73-74).", indent=0)

    memo_heading(doc, "Anticipated Cross-Examination Topics (be prepared)")
    paragraph(doc, "1. Sign-in sheets for Tier 1 meetings — exist; will be subject to plaintiff cross to establish that attendance is required.", indent=0)
    paragraph(doc, "2. Disciplinary records of employees written up for missing Tier 1 meetings — exist; not extensive (12 instances over 5 years).", indent=0)
    paragraph(doc, "3. Industry practice — plaintiff will try to challenge by reference to PPG and Akzo's practices; we have evidence of variability across the industry.", indent=0)
    paragraph(doc, "4. Polaris HR's awareness of the Cabrera complaint — must concede awareness post-October 2025; emphasize that no findings were communicated to ops management as a substantive labor concern prior to the suit.", indent=0)
    paragraph(doc, "5. Comparison to overtime calculations — plaintiff will try to draw out admissions about scheduled-shift premium calculations; defend with the integrated-shift methodology.", indent=0)

    paragraph(doc, "\nPrepared by: " + CabreraLitigation.defense_lead, indent=0, italic=True)
    paragraph(doc, "Reviewed by: " + CabreraLitigation.defense_associate, indent=0, italic=True)

    doc.save(str(output_path))


def gen_defense_strategy_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "DEFENSE STRATEGY MEMORANDUM", size=14)
    subtitle(doc, f"{CabreraLitigation.case_caption}")
    subtitle(doc, "Privileged & Confidential — Attorney-Client Communication")

    paragraph(doc, "TO:    Aurora Holdings GC + Polaris GC + Polaris HR Director", indent=0)
    paragraph(doc, f"FROM:  {CabreraLitigation.defense_lead}, Partner — Jackson Lewis P.C.", indent=0)
    paragraph(doc, f"DATE:  {date_long(date(2026, 4, 30))}", indent=0)
    paragraph(doc, f"RE:    {CabreraLitigation.case_caption} — Strategy + Disposition Recommendation", indent=0, bold=True)

    memo_heading(doc, "I. Executive Summary")
    paragraph(
        doc,
        f"This memo recommends a two-track strategy for the Cabrera "
        f"FLSA action: (1) move for partial summary judgment on the "
        f"shift-end pass-down theory, which represents approximately "
        f"50% of the alleged exposure and is the strongest legal "
        f"defense available; (2) concurrently engage in mediation under "
        f"the $750,000 settlement authority approved by Aurora's "
        f"Litigation Reserve Committee. Combined, these tracks should "
        f"resolve the matter for between $475,000 and $750,000 within "
        f"6-9 months from this memo, well below the high end of "
        f"plaintiffs' alleged $1.4M-$2.2M exposure.",
        align="justify",
    )

    memo_heading(doc, "II. Case Posture")
    paragraph(doc, f"Filed: {date_long(CabreraLitigation.filed_date)}. Status: pre-collective-certification; discovery in progress; named Plaintiffs deposed (Cabrera, April 22, 2026; six others scheduled May-June 2026).", align="justify")
    paragraph(doc, "Trial setting: not yet scheduled; estimated Q3 2027 absent earlier resolution.", indent=0)

    memo_heading(doc, "III. Liability Analysis")
    paragraph(doc, "Plaintiffs' theory is straightforward: pre-shift donning + Tier 1 meeting + post-shift pass-down = compensable work time totaling ~22-28 minutes per shift. Across 412 employees over 4-year FLSA period, this aggregates to alleged ~$1.5M to $2.2M in unpaid wages, which doubles under FLSA liquidated damages, plus statutory attorneys' fees.", align="justify")
    paragraph(doc, "Defense strengths: pre-shift donning case is favorable post-Integrity Staffing Solutions; pass-down case is closer but defensible; de minimis arguments available on aggregate exposure.", align="justify")
    paragraph(doc, "Defense weaknesses: Tier 1 meeting is required and tracked via sign-in; this is the closest factual question and could go either way at trial.", align="justify")

    memo_heading(doc, "IV. Damages Modeling")
    paragraph(doc, f"Best case (de minimis prevails on all activities): exposure approximately $0-$200K (statutory fee shifting only).", indent=0)
    paragraph(doc, f"Middle case (Tier 1 finding for plaintiffs; donning + pass-down de minimis): exposure approximately $580K-$725K + plaintiff fees ~$280K = $860K-$1.0M total.", indent=0)
    paragraph(doc, f"Worst case (all activities found compensable; willful violation): exposure approximately $2.0M + plaintiff fees ~$450K = $2.45M total.", indent=0)
    paragraph(doc, f"Settlement authority: ${CabreraLitigation.settlement_authority_approved:,} approved.", indent=0)

    memo_heading(doc, "V. Recommended Strategy")
    paragraph(doc, "Track 1 — Motion for Partial Summary Judgment on Pass-Down (target filing November 28, 2026). If granted, eliminates 40-50% of exposure and creates settlement leverage. Cost: $85K-$125K in fees through hearing.", align="justify")
    paragraph(doc, "Track 2 — Mediation. Recommend mediator: Hon. Roberto Mendoza (retired, JAMS Houston). Target mediation: October 2026 (post-MSJ filing, pre-hearing — maximum leverage). Realistic settlement range: $475K-$650K total resolution.", align="justify")

    memo_heading(doc, "VI. Risk Adjustments for Aurora's Recent Acquisition")
    paragraph(doc, "Per the Stock Purchase Agreement (Schedule 1.01 — Specified Indemnification Matters), the Cabrera litigation is a Sub-Cap Specified Indemnity Matter with a $1.5M sub-cap reserve. Settlement within the sub-cap reserve is fully indemnified by the Polaris stockholders. Aurora's net economic exposure under the deal terms is approximately $0 if settled within $1.5M; the sub-cap structure is therefore aligned with our recommended strategy.", align="justify")

    memo_heading(doc, "VII. Recommendation")
    paragraph(doc, "Proceed with both tracks. Authorize MSJ filing November 28, 2026. Authorize mediation engagement. Settle within $750K range if mediation produces an acceptable resolution; otherwise proceed with MSJ hearing and revisit after the Court's ruling.", align="justify")

    paragraph(doc, "/s/ Beatriz Y. Hernández", indent=0, italic=True)
    paragraph(doc, f"{CabreraLitigation.defense_lead}", indent=0, bold=True)
    paragraph(doc, f"{CabreraLitigation.defense_counsel}", indent=0)

    doc.save(str(output_path))


def gen_witness_outline_index(output_path: Path) -> None:
    """Trial-prep outline indexing all anticipated witnesses."""
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "TRIAL-PREPARATION OUTLINE — WITNESS INDEX", size=13)
    subtitle(doc, f"{CabreraLitigation.case_caption}")

    memo_heading(doc, "I. Plaintiffs' Anticipated Witnesses")
    paragraph(doc, "1. Tomás A. Cabrera (lead-named plaintiff). Prep: Cabrera deposition; consistency with payroll records.", indent=0)
    paragraph(doc, "2. Cynthia M. Reyes (named plaintiff). Prep: production-line operator, similar pattern. Cross focus: variability in actual time spent.", indent=0)
    paragraph(doc, "3. Robert J. Anderson, María-Luz Estrada, Demarcus T. Jenkins (named plaintiffs). Prep: limited factual variation from Cabrera; coordinate cross.", indent=0)
    paragraph(doc, "4. Brittany L. Cho (named plaintiff). Prep: she was a maintenance worker — different equipment; cross her on differences from production work.", indent=0)
    paragraph(doc, "5. Edward J. Tinsman III, Esq. (plaintiffs' counsel). Plaintiffs may put up an HR expert to support the integral-and-indispensable theory.", indent=0)

    memo_heading(doc, "II. Defense's Anticipated Witnesses")
    paragraph(doc, "1. Margaret L. Cohen, HR Director, Polaris Houston Plant — primary defense witness on policies, time-keeping, good faith.", indent=0)
    paragraph(doc, "2. Jonathan T. Marsh, COO, Aurora Holdings (or designated business witness from Polaris) — corporate-level consistency.", indent=0)
    paragraph(doc, "3. Lisa T. Reynolds, HR Compliance, Aurora Holdings — institutional knowledge of FLSA practices.", indent=0)
    paragraph(doc, "4. Designated 30(b)(6) witness on payroll system operation — Polaris payroll lead.", indent=0)
    paragraph(doc, "5. Possible expert: Dr. Michael R. Castaneda, industrial-relations professor (engaged for trial; pre-engagement consultation completed; full retention contingent on MSJ outcome).", indent=0)

    memo_heading(doc, "III. Documentary Evidence — Defense Exhibit List (Preliminary)")
    paragraph(doc, "Ex. 1 — Polaris Time-Keeping Policy Manual (in effect during FLSA period, 4 versions); Bates POL-POL-000001-027.", indent=0)
    paragraph(doc, "Ex. 2 — Time-clock punch records (representative samples for 6 named plaintiffs); Bates POL-TIME-000001-218.", indent=0)
    paragraph(doc, "Ex. 3 — Tier 1 Safety Meeting agenda (typical); Bates POL-TRAIN-000023-044.", indent=0)
    paragraph(doc, "Ex. 4 — Shift Pass-Down protocol; Bates POL-TRAIN-000045-058.", indent=0)
    paragraph(doc, "Ex. 5 — Industry-practice survey (NAM/ACC industry data on PPE compensation); Bates POL-EXPERT-000001-018.", indent=0)
    paragraph(doc, "Ex. 6 — Margaret Cohen's annual compliance reviews; Bates POL-HR-000001-042.", indent=0)
    paragraph(doc, "Ex. 7 — DOL FOIA responses confirming no investigation history; Bates POL-DOL-000001-014.", indent=0)

    memo_heading(doc, "IV. Trial Themes")
    paragraph(doc, "1. \"Polaris pays for the work — the chemical manufacturing.\" Reinforce that production work is fully compensated.", indent=0)
    paragraph(doc, "2. \"Pass-down is a conversation, not a job.\" Differentiate from manufacturing activity.", indent=0)
    paragraph(doc, "3. \"Polaris asked the right questions.\" Highlight HR's good-faith compliance reviews.", indent=0)
    paragraph(doc, "4. \"The math doesn't work.\" Plaintiffs over-estimate aggregate time; demonstrate variability in actual practice.", indent=0)

    memo_heading(doc, "V. Trial Timeline (if matter proceeds to trial)")
    paragraph(doc, "Voir dire: 1 day. Opening statements: 2 hours. Plaintiffs' case-in-chief: 2-3 days. Defense case: 2 days. Closing: 2 hours. Estimated total: 7-9 trial days.", indent=0)

    paragraph(doc, "\n/s/ Marcus K. Threlfall", indent=0, italic=True)
    paragraph(doc, f"{CabreraLitigation.defense_associate}", indent=0, bold=True)
    paragraph(doc, f"{CabreraLitigation.defense_counsel}", indent=0)

    doc.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Original_Petition.docx", gen_complaint),
    ("02_Defendants_Answer.docx", gen_answer),
    ("03_Cabrera_Deposition_Transcript_Excerpt.docx", gen_deposition_transcript),
    ("04_Defense_RFP_Responses.docx", gen_rfp_responses),
    ("05_Motion_Summary_Judgment_Outline.docx", gen_msj_outline),
    ("06_Witness_Examination_Outline.docx", gen_witness_examination_outline),
    ("07_Defense_Strategy_Memo.docx", gen_defense_strategy_memo),
    ("08_Trial_Witness_Index.docx", gen_witness_outline_index),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
