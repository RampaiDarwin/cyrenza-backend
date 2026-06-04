"""Buyer's Due Diligence Memo — issues identified during diligence."""

from __future__ import annotations

from pathlib import Path

import docx

from ..facts import Aurora, ProjectTriton, SterlingCrest, date_long, usd, usd_in_millions
from ..styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    page_break,
    paragraph,
    subtitle,
    title,
)


def generate(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc, line_spacing=1.15)
    add_page_numbers(doc)

    # Memo header (real partner-style memo format)
    title(doc, "MEMORANDUM", size=16)
    paragraph(doc, "PRIVILEGED & CONFIDENTIAL — ATTORNEY-CLIENT WORK PRODUCT", indent=0, bold=True, align="center")

    paragraph(doc, f"\nTo:        Aurora Holdings — Project Triton Deal Team", indent=0)
    paragraph(doc, f"From:    {SterlingCrest.lead_partner_name} ({SterlingCrest.legal_name})", indent=0)
    paragraph(doc, f"Date:     {date_long(ProjectTriton.target_signing_date.replace(day=10))}", indent=0)
    paragraph(doc, f"Re:        Project Triton — Diligence Findings and Issues Memo", indent=0, bold=True)

    paragraph(
        doc,
        "This memo summarizes the principal findings of our legal due "
        "diligence review of Polaris Materials, Inc. (the \"Company\") "
        "in connection with Aurora's proposed acquisition. We have reviewed "
        "approximately 1,840 documents made available in the Datasite "
        "data room and have conducted four management Q&A sessions and "
        "two facility visits (Houston and Edison). Specialty diligence "
        "has been performed by Deloitte (financial), Geosyntec "
        "(environmental), and Mercer (employee benefits); their reports "
        "have been incorporated where relevant. The Company's general "
        "counsel and outside counsel (Whitman Carrera & Bains LLP) have "
        "been responsive to our requests.",
        align="justify",
    )
    paragraph(
        doc,
        "Issues are categorized below by severity. CRITICAL issues "
        "warrant negotiated risk allocation in the definitive agreement "
        "(typically a specific indemnity or condition); MATERIAL issues "
        "should be addressed via standard reps + warranties or covenants; "
        "MINOR issues are noted for completeness and do not in our "
        "current view warrant deal-specific allocation.",
        align="justify",
    )

    page_break(doc)
    memo_heading(doc, "I.  Critical Issues", level=1)

    memo_heading(doc, "A. Northgate Bankruptcy — Receivable Concentration + Preference Claim", level=2)
    paragraph(
        doc,
        "On April 14, 2026, the Company's largest single customer in FY "
        "2025, Northgate Building Products, LLC ($24.1M revenue, 8.5% of "
        "total), filed for protection under Chapter 11 of the U.S. "
        "Bankruptcy Code. Two related issues:",
        align="justify",
    )
    paragraph(
        doc,
        "(i) Pre-petition Receivable Exposure. The Company is owed "
        "approximately $1.4M of pre-petition trade receivables from "
        "Northgate. The Company has reserved this amount in full. We "
        "recommend a Specified Indemnification Matter (Schedule 1.01(a)) "
        "for any net recoveries below the reserved amount.",
        align="justify",
    )
    paragraph(
        doc,
        "(ii) Preference Action. On March 28, 2026, the Northgate Chapter "
        "11 trustee filed an adversary proceeding (Adv. Proc. No. "
        "26-50112) seeking to recover approximately $980,000 in alleged "
        "preference payments. The Company believes it has complete "
        "ordinary-course-of-business defenses. We recommend (a) Specified "
        "Indemnification (uncapped) for any preference recovery, and (b) "
        "a covenant requiring Stockholders to provide reasonable "
        "cooperation in the defense.",
        align="justify",
    )

    memo_heading(doc, "B. Cabrera FLSA Collective Action", level=2)
    paragraph(
        doc,
        "Cabrera v. Polaris Materials, Inc. (Cause No. 2025-CI-08147, "
        "295th Judicial District Court of Harris County, Texas) is a "
        "wage-and-hour collective action filed October 14, 2025. Fourteen "
        "named plaintiffs allege unpaid overtime under the FLSA based on "
        "off-the-clock pre-shift activities (donning protective equipment, "
        "shift-handover briefings) and miscalculation of the regular rate "
        "for purposes of overtime premium.",
        align="justify",
    )
    paragraph(
        doc,
        "Outside counsel (Whitman Carrera) estimates exposure at "
        "$1.4–$2.2M if certified as a collective action; under $500K if "
        "limited to the named plaintiffs. The Company has accepted "
        "settlement authority of up to $750,000 (Schedule 5.01) but has "
        "not yet engaged in mediation. We recommend (a) listing as a "
        "Specified Indemnification Matter, (b) a $1.5M sub-cap reserve "
        "carved out from the general escrow basket, and (c) a covenant "
        "requiring Buyer's prior consent for any settlement above $750K.",
        align="justify",
    )

    memo_heading(doc, "C. Houston Plant Air Permit Renewal", level=2)
    paragraph(
        doc,
        "TCEQ Air Permit No. ENV-2018-04412 (Houston facility) expires "
        "July 31, 2026. The Company submitted a timely renewal application "
        "on January 15, 2026, but the renewal had not been issued as of "
        "the most recent diligence date. Our environmental consultant "
        "(Geosyntec) believes the renewal is likely to issue on existing "
        "terms, but TCEQ enforcement priorities have shifted in 2025-26 "
        "and there is non-trivial risk of additional emissions monitoring "
        "or capacity-modification conditions.",
        align="justify",
    )
    paragraph(
        doc,
        "Recommended treatment: (a) covenant requiring the Company to use "
        "reasonable best efforts to obtain renewal; (b) Specified "
        "Indemnification for any compliance investments required by the "
        "renewal in excess of $250,000 individually or $750,000 in "
        "aggregate; (c) potential closing condition tied to receipt of an "
        "interim authorization to operate if the renewal has not issued "
        "by Closing.",
        align="justify",
    )

    page_break(doc)
    memo_heading(doc, "II.  Material Issues", level=1)

    memo_heading(doc, "A. ISRA Compliance — Edison, NJ", level=2)
    paragraph(
        doc,
        "The Edison distribution center is subject to the New Jersey "
        "Industrial Site Recovery Act at any change of control. The "
        "Company has retained Geosyntec to prepare the Preliminary "
        "Assessment Report and Site Investigation Report. Geosyntec's "
        "preliminary findings indicate no remediation is required, but "
        "final filings and NJDEP authorization remain pending. We "
        "recommend a covenant requiring the Stockholders to bear all "
        "costs through final approval of the ISRA filing.",
        align="justify",
    )

    memo_heading(doc, "B. Customer-Consent Items (Calpine, Stellartech, Houston Lease)", level=2)
    paragraph(
        doc,
        "Three counterparty consents have been identified as required:",
        align="justify",
    )
    paragraph(
        doc,
        "(i) Calpine Petrochemicals MSA (Section 17.3) — change-of-"
        "control consent. The Company's commercial team has had "
        "preliminary discussions with Calpine and reports willingness; we "
        "have not seen anything in writing. We recommend a closing "
        "condition.",
        align="justify",
    )
    paragraph(
        doc,
        "(ii) Stellartech Joint Development Agreement (Section 9.1) — "
        "change-of-control consent. The JDA covers a co-developed marine "
        "anti-fouling product currently in laboratory phase; revenue "
        "impact is immaterial near-term, so a covenant rather than "
        "closing condition is sufficient.",
        align="justify",
    )
    paragraph(
        doc,
        "(iii) Houston Memorial Drive lease (Section 22.04) — landlord "
        "consent. The Company's lease counsel has reached out to the "
        "landlord (Houston Industrial Properties) and is awaiting a "
        "response. Recommend covenant + best-efforts requirement; if "
        "consent not obtained by Closing, treat as a continuing covenant "
        "with mitigation rights.",
        align="justify",
    )

    memo_heading(doc, "C. RSU Cancellation (Section 6.07)", level=2)
    paragraph(
        doc,
        "187,500 unvested RSUs are outstanding (granted March 25, 2026). "
        "The Company's RSU plan requires consent of plan participants to "
        "cancellation in exchange for cash compensation. We recommend a "
        "pre-Closing covenant requiring the Company to obtain such "
        "consents and confirming aggregate cash payable from Equity Value "
        "(approximately $1.6M based on current pricing).",
        align="justify",
    )

    memo_heading(doc, "D. HSR + Mexican Antitrust Filings", level=2)
    paragraph(
        doc,
        "HSR filing required at the Size-of-Transaction threshold. We do "
        "not anticipate Second Request risk based on Aurora's existing "
        "specialty-chemicals exposure (none) and the fragmented competitive "
        "landscape. Mexican Federal Economic Competition Law notification "
        "is also required given the Monterrey facility; expected timeline "
        "30-45 days for clearance under simplified procedure. Recommend "
        "covenant for both filings within 10 BD post-signing.",
        align="justify",
    )

    page_break(doc)
    memo_heading(doc, "III.  Minor Issues", level=1)
    paragraph(doc, "1. Form D filings — three historical Reg D filings missing from EDGAR; Company counsel believes filings were timely-made and lost in transition; recommend backup-document covenant.", indent=0)
    paragraph(doc, "2. Vega wrongful-death — covered by Liberty Mutual under CGL policy; defense is being conducted by insurer-appointed counsel.", indent=0)
    paragraph(doc, "3. Texas sales-and-use tax audit — notice received April 2, 2026; routine multi-year audit; ordinary-course covenant adequate.", indent=0)
    paragraph(doc, "4. Form W-2 / 1099 reconciliation — no findings of concern; standard rep adequate.", indent=0)
    paragraph(doc, "5. Trademark / domain — three Polaris-branded domains held by founder personally rather than the Company; pre-Closing transfer covenant recommended.", indent=0)
    paragraph(doc, "6. Customer surveys / NPS data — Company maintains internal NPS scoring; data consistent with management-claimed customer satisfaction; no issues identified.", indent=0)

    page_break(doc)
    memo_heading(doc, "IV.  Recommended Risk Allocation", level=1)
    paragraph(
        doc,
        "Based on the foregoing, we recommend the following structure for "
        "the indemnification provisions of the Definitive Agreement:",
        align="justify",
    )
    paragraph(doc, "1. Standard 5% of equity value escrow (~$24.4M) covering general representation breaches, with 18-month survival.", indent=0)
    paragraph(doc, "2. Specified Indemnification Matters (Schedule 1.01(a)) — uncapped to Equity Value, 5-year survival:", indent=0)
    paragraph(doc, "    (a) Northgate preference action and pre-petition AR shortfall (Issue I.A)", indent=0.5)
    paragraph(doc, "    (b) Cabrera FLSA collective action — sub-cap $1.5M (Issue I.B)", indent=0.5)
    paragraph(doc, "    (c) Houston Plant air permit compliance investments above standard threshold (Issue I.C)", indent=0.5)
    paragraph(doc, "    (d) Vega wrongful-death exposure above insurance limits (Issue III.2)", indent=0.5)
    paragraph(doc, "3. Tax-specific indemnity for pre-Closing tax positions (separate 5-year survival).", indent=0)
    paragraph(doc, "4. Closing conditions: HSR clearance; Calpine consent; favorable resolution of Houston air permit interim authorization.", indent=0)

    paragraph(
        doc,
        "Please contact me with any questions. We will discuss these "
        "items on the deal-team call scheduled for Thursday at 4:00 "
        "p.m. ET.",
        align="justify",
    )

    paragraph(doc, "/s/ Robert J. Halverson", indent=0, italic=True)
    paragraph(doc, f"{SterlingCrest.lead_partner_name}", indent=0, bold=True)
    paragraph(doc, "Partner — Mergers & Acquisitions", indent=0)
    paragraph(doc, f"{SterlingCrest.legal_name}", indent=0)

    doc.save(str(output_path))
