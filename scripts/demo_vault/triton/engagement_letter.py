"""Engagement Letter — Sterling Crest LLP retained as M&A counsel for Aurora."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx

from ..facts import Aurora, ProjectTriton, SterlingCrest, date_long, usd
from ..styles import (
    add_page_numbers,
    configure_document,
    paragraph,
    signature_block,
    subtitle,
    title,
)


def generate(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    # Letterhead-style top
    p = doc.add_paragraph()
    r = p.add_run("STERLING CREST LLP")
    r.bold = True
    r.font.size = docx.shared.Pt(14)
    p2 = doc.add_paragraph()
    p2.add_run("Counsellors at Law\n885 Third Avenue, 28th Floor\nNew York, New York 10022\n+1 (212) 555-0149")

    paragraph(doc, f"\n{date_long(date(2026, 4, 15))}", indent=0)
    paragraph(doc, f"PRIVILEGED & CONFIDENTIAL — ATTORNEY-CLIENT COMMUNICATION", indent=0, bold=True)

    paragraph(doc, f"{Aurora.ceo_name}", indent=0)
    paragraph(doc, f"Chief Executive Officer", indent=0)
    paragraph(doc, f"{Aurora.legal_name}", indent=0)
    paragraph(doc, f"{Aurora.hq_address}", indent=0)

    paragraph(doc, f"\nRe:  Engagement Letter — Project Triton (Confidential M&A Engagement)", indent=0, bold=True)
    paragraph(doc, f"\nDear {Aurora.ceo_name.split()[0]}:", indent=0)

    paragraph(
        doc,
        f"This letter sets forth the terms upon which {SterlingCrest.legal_name} "
        f"(the \"Firm\" or \"we\") has agreed to represent {Aurora.legal_name} "
        f"(\"{Aurora.short_name}\" or \"you\") in connection with a confidential "
        f"matter we are referring to internally as \"Project Triton\" — your "
        f"proposed acquisition of a target operating in the specialty "
        f"chemicals sector (the \"Engagement\"). We appreciate the opportunity "
        f"to advise you on this matter.",
        align="justify",
    )

    paragraph(doc, "1.  Scope of Engagement.", indent=0, bold=True)
    paragraph(
        doc,
        "The Firm will serve as your principal U.S. transactional counsel in "
        "connection with the Engagement. Our scope includes, without "
        "limitation: (a) advising on transaction structure and the negotiation "
        "of a non-binding letter of intent; (b) conducting and supervising "
        "legal due diligence (corporate, regulatory, employment, "
        "environmental, intellectual property, and material contracts); (c) "
        "drafting and negotiating the definitive acquisition agreement and "
        "ancillary documents (including disclosure schedules, escrow and "
        "voting agreements, and customary closing deliverables); (d) advising "
        "on antitrust and Hart-Scott-Rodino filings and any other regulatory "
        "approvals required for closing; (e) attending closing and "
        "post-closing matters through the survival of representations and "
        "warranties; and (f) such other related services as you may "
        "reasonably request.",
        align="justify",
    )
    paragraph(
        doc,
        "Specialty matters outside our customary practice — including, by "
        "way of example, tax-equity structuring beyond customary federal "
        "income tax advice, foreign-jurisdiction local counsel matters in "
        "Mexico, environmental specialty consulting (Phase II ESAs), and "
        "actuarial review of pension obligations — are not within the scope "
        "of this Engagement. We will discuss with you in advance the "
        "retention of separate specialists when their assistance is "
        "necessary or advisable.",
        align="justify",
    )

    paragraph(doc, "2.  Personnel and Staffing.", indent=0, bold=True)
    paragraph(
        doc,
        f"{SterlingCrest.lead_partner_name}, a partner in our Mergers & "
        f"Acquisitions practice, will serve as the relationship partner and "
        f"principal point of contact for this Engagement. "
        f"{SterlingCrest.associate_name} will serve as the lead associate. "
        f"Additional partners and associates will be staffed as necessary "
        f"based on subject-matter expertise and workload. We will use "
        f"reasonable efforts to staff the matter efficiently and consistent "
        f"with the standards of practice expected for transactions of this "
        f"size and complexity.",
        align="justify",
    )

    paragraph(doc, "3.  Fees.", indent=0, bold=True)
    paragraph(
        doc,
        "Our fees will be based on time spent at the Firm's standard hourly "
        "rates as in effect from time to time. Current 2026 rates for the "
        "primary professionals expected to be staffed on this matter are: "
        f"{SterlingCrest.lead_partner_name} (Partner), {usd(1850)} per hour; "
        f"{SterlingCrest.associate_name} (Sr. Associate), {usd(1075)} per "
        f"hour; mid-level associates, {usd(875)}–{usd(975)} per hour; junior "
        f"associates, {usd(675)}–{usd(795)} per hour; paralegals, "
        f"{usd(395)}–{usd(465)} per hour. Rates are typically reviewed and "
        f"adjusted annually on January 1.",
        align="justify",
    )
    paragraph(
        doc,
        f"Based on the anticipated scope and the Firm's experience with "
        f"comparable transactions, we currently estimate that legal fees for "
        f"the Engagement through closing will fall in the range of "
        f"{usd(1_750_000)} to {usd(2_400_000)}, exclusive of disbursements. "
        f"This estimate is provided for budgetary purposes only and is not a "
        f"cap on fees. Material developments — such as a contested process, "
        f"substantial post-LOI scope changes, complex regulatory issues, or "
        f"significant disclosure-schedule disputes — could cause actual fees "
        f"to exceed this range. We will advise you promptly if the trajectory "
        f"of the matter materially diverges from this estimate.",
        align="justify",
    )

    paragraph(doc, "4.  Disbursements.", indent=0, bold=True)
    paragraph(
        doc,
        "In addition to fees, you will be responsible for reimbursing the Firm "
        "for reasonable out-of-pocket disbursements incurred on your behalf, "
        "including filing fees, court costs, travel expenses (in accordance "
        "with the Firm's travel-and-entertainment policy, available upon "
        "request), document-management vendors, and outside professional "
        "services. We bill disbursements at our cost without markup.",
        align="justify",
    )

    paragraph(doc, "5.  Billing.", indent=0, bold=True)
    paragraph(
        doc,
        "The Firm will issue invoices monthly. Invoices are due upon receipt "
        "and become past due thirty (30) days after the invoice date. Past-due "
        "amounts accrue interest at the rate of one percent (1%) per month or "
        "the maximum rate permitted by applicable law, whichever is less. "
        "Invoices include the description of services performed, time spent "
        "by each timekeeper, and disbursements; you may request additional "
        "detail at any time.",
        align="justify",
    )

    paragraph(doc, "6.  Conflicts.", indent=0, bold=True)
    paragraph(
        doc,
        f"The Firm has conducted a conflicts check with respect to "
        f"{Aurora.legal_name} and the prospective target identified to us. "
        f"We have not identified any matters that would prevent our "
        f"representation of you in the Engagement. The Firm may, however, "
        f"represent other clients in matters unrelated to the Engagement, "
        f"including matters adverse to entities affiliated with the target, "
        f"and we will notify you promptly if any potential conflict arises "
        f"during the course of this representation. By signing this letter, "
        f"you acknowledge our standard conflicts-waiver provisions, which are "
        f"set forth in Annex A.",
        align="justify",
    )

    paragraph(doc, "7.  Confidentiality.", indent=0, bold=True)
    paragraph(
        doc,
        "All information communicated to the Firm in connection with the "
        "Engagement is privileged and confidential. We will protect such "
        "information in accordance with the New York Rules of Professional "
        "Conduct and our internal information-security policies. References "
        "to the Engagement on internal Firm trackers and pitch materials will "
        "be limited to the code name \"Project Triton\" until the transaction "
        "is publicly announced or you authorize wider disclosure.",
        align="justify",
    )

    paragraph(doc, "8.  Termination.", indent=0, bold=True)
    paragraph(
        doc,
        "You may terminate the Engagement at any time. The Firm may withdraw "
        "from the representation at any time consistent with our obligations "
        "under the New York Rules of Professional Conduct. In the event of "
        "termination or withdrawal, you will remain responsible for fees and "
        "disbursements incurred through the date of termination, including "
        "transition matters reasonably necessary to protect your interests.",
        align="justify",
    )

    paragraph(doc, "9.  Governing Law; Disputes.", indent=0, bold=True)
    paragraph(
        doc,
        "This Engagement Letter is governed by the laws of the State of New "
        "York, without regard to its conflict-of-laws principles. Any dispute "
        "arising out of the Engagement that the parties cannot resolve "
        "through good-faith discussion will be resolved by confidential, "
        "binding arbitration before a single arbitrator under the JAMS "
        "Comprehensive Arbitration Rules in effect at the time, conducted in "
        "New York, New York.",
        align="justify",
    )

    paragraph(
        doc,
        "If the foregoing accurately reflects our agreement, please sign in "
        "the space below and return one fully-executed copy to my attention. "
        "We are pleased to work with you on this important matter.",
        align="justify",
    )

    paragraph(doc, "Very truly yours,", indent=0)
    paragraph(doc, "\nSTERLING CREST LLP", indent=0, bold=True)
    paragraph(doc, "\n", indent=0)
    paragraph(doc, f"By: {'_' * 40}", indent=0)
    paragraph(doc, f"      {SterlingCrest.lead_partner_name}, Partner", indent=0)

    paragraph(doc, "\n\nACCEPTED AND AGREED:\n", indent=0, bold=True)
    signature_block(doc, Aurora.legal_name, Aurora.ceo_name, "Chief Executive Officer")

    doc.save(str(output_path))
