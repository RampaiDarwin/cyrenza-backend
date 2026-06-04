"""Mutual Non-Disclosure Agreement — Aurora ↔ Polaris."""

from __future__ import annotations

from pathlib import Path

import docx

from ..facts import Aurora, ProjectTriton, date_long
from ..styles import (
    add_page_numbers,
    configure_document,
    paragraph,
    signature_block,
    title,
)


def generate(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "MUTUAL NON-DISCLOSURE AGREEMENT")

    paragraph(
        doc,
        f"This Mutual Non-Disclosure Agreement (this \"Agreement\") is entered "
        f"into as of {date_long(ProjectTriton.effective_nda_date)} (the "
        f"\"Effective Date\"), by and between {Aurora.legal_name}, a "
        f"{Aurora.formation_state} corporation, with its principal place of "
        f"business at {Aurora.hq_address} (\"Aurora\"), and "
        f"{ProjectTriton.target_legal_name}, a "
        f"{ProjectTriton.target_formation_state} corporation, with its "
        f"principal place of business at {ProjectTriton.target_hq_address} "
        f"(the \"Company\"). Aurora and the Company are each a \"Party\" "
        f"and together the \"Parties.\"",
        align="justify",
    )

    paragraph(
        doc,
        "WHEREAS, the Parties wish to engage in confidential discussions "
        "regarding a possible negotiated business transaction between them "
        "(the \"Possible Transaction\"); and",
        align="justify",
    )
    paragraph(
        doc,
        "WHEREAS, in connection with such discussions, each Party may "
        "disclose to the other certain confidential and proprietary "
        "information that the disclosing Party desires to protect from "
        "unauthorized use or disclosure;",
        align="justify",
    )

    paragraph(
        doc,
        "NOW, THEREFORE, in consideration of the mutual covenants set forth "
        "herein and other good and valuable consideration, the receipt and "
        "sufficiency of which are hereby acknowledged, the Parties agree as "
        "follows:",
        align="justify",
    )

    # Section 1 — Definitions
    paragraph(doc, "1.  Definitions.", indent=0, bold=True)
    paragraph(
        doc,
        "(a) \"Confidential Information\" means any non-public information "
        "disclosed by one Party (the \"Disclosing Party\") to the other "
        "Party (the \"Receiving Party\"), in any form or medium (whether "
        "oral, written, electronic, visual, or otherwise), that is marked "
        "confidential or that, by its nature or the circumstances of its "
        "disclosure, a reasonable person would understand to be "
        "confidential. Confidential Information includes, without "
        "limitation: financial statements; business plans, projections, "
        "and forecasts; customer and supplier lists, pricing, and terms; "
        "trade secrets; technical information, formulae, processes, and "
        "know-how; manufacturing and operating data; employee, "
        "compensation, and personnel information; the existence and status "
        "of the discussions contemplated by this Agreement; and any "
        "analyses, compilations, summaries, or other materials prepared "
        "by the Receiving Party that contain or reflect Confidential "
        "Information.",
        align="justify",
    )
    paragraph(
        doc,
        "(b) \"Representatives\" of a Party means its directors, officers, "
        "employees, financial advisors, attorneys, accountants, and other "
        "professional advisors, and the equivalent persons of its "
        "controlled affiliates, in each case who have a need to know "
        "Confidential Information for purposes of evaluating the Possible "
        "Transaction.",
        align="justify",
    )

    # Section 2 — Confidentiality obligations
    paragraph(doc, "2.  Confidentiality Obligations.", indent=0, bold=True)
    paragraph(
        doc,
        "The Receiving Party shall: (i) hold Confidential Information of the "
        "Disclosing Party in strict confidence and use it solely for the "
        "purpose of evaluating, negotiating, and consummating the Possible "
        "Transaction (the \"Permitted Purpose\"); (ii) not disclose "
        "Confidential Information to any person other than its "
        "Representatives who are bound by obligations of confidentiality at "
        "least as restrictive as those set forth herein and who have been "
        "informed of the confidential nature of the information; (iii) be "
        "responsible for any breach of this Agreement by its "
        "Representatives; and (iv) protect Confidential Information from "
        "unauthorized access, use, or disclosure using at least the same "
        "degree of care it uses to protect its own confidential information "
        "of like kind, but in no event less than reasonable care.",
        align="justify",
    )

    # Section 3 — Exceptions
    paragraph(doc, "3.  Exceptions.", indent=0, bold=True)
    paragraph(
        doc,
        "Confidential Information does not include information that the "
        "Receiving Party can demonstrate by competent evidence: (a) was in "
        "the public domain at the time of disclosure or thereafter became "
        "part of the public domain through no act or omission of the "
        "Receiving Party; (b) was rightfully in the Receiving Party's "
        "possession on a non-confidential basis prior to disclosure by the "
        "Disclosing Party; (c) was rightfully obtained from a third party "
        "without restriction and without breach of any duty of "
        "confidentiality owed to the Disclosing Party; or (d) was "
        "independently developed by the Receiving Party without use of or "
        "reference to the Disclosing Party's Confidential Information.",
        align="justify",
    )

    # Section 4 — Required disclosure
    paragraph(doc, "4.  Required Disclosure.", indent=0, bold=True)
    paragraph(
        doc,
        "If the Receiving Party is required by applicable law, regulation, "
        "or legal process (including subpoena or stock-exchange request) to "
        "disclose any Confidential Information, the Receiving Party shall, "
        "to the extent legally permissible, promptly notify the Disclosing "
        "Party so that the Disclosing Party may seek a protective order or "
        "other appropriate remedy (and the Receiving Party shall, at the "
        "Disclosing Party's expense, reasonably cooperate). The Receiving "
        "Party shall disclose only that portion of the Confidential "
        "Information that it is legally required to disclose and shall use "
        "reasonable efforts to obtain confidential treatment for the "
        "disclosed information.",
        align="justify",
    )

    # Section 5 — No representation
    paragraph(doc, "5.  No Representation; No Agreement to Transact.", indent=0, bold=True)
    paragraph(
        doc,
        "No representation or warranty, express or implied, is made by the "
        "Disclosing Party with respect to the accuracy or completeness of "
        "any Confidential Information. Neither Party shall have any "
        "liability resulting from the use of Confidential Information except "
        "as expressly provided in any subsequent definitive written "
        "agreement between the Parties relating to the Possible Transaction. "
        "This Agreement creates no obligation on either Party to enter into "
        "any further agreement or to consummate any transaction. Either "
        "Party may terminate discussions at any time without liability.",
        align="justify",
    )

    # Section 6 — Non-solicitation
    paragraph(doc, "6.  Non-Solicitation.", indent=0, bold=True)
    paragraph(
        doc,
        "For a period of eighteen (18) months following the Effective Date, "
        "neither Party shall, directly or indirectly, solicit for "
        "employment any officer or senior employee (Director-level or above) "
        "of the other Party with whom such Party first came into contact in "
        "connection with the Possible Transaction; provided, however, that "
        "this Section 6 shall not prohibit (a) general solicitations of "
        "employment not specifically directed at such persons (including "
        "newspaper advertisements, posts on online employment sites, or "
        "general recruiter searches), or (b) the hiring of any person who "
        "responds to such general solicitation or who has ceased to be "
        "employed by the other Party for at least six (6) months prior to "
        "the commencement of employment discussions.",
        align="justify",
    )

    # Section 7 — Standstill
    paragraph(doc, "7.  Standstill.", indent=0, bold=True)
    paragraph(
        doc,
        "For a period of twelve (12) months following the Effective Date, "
        "neither Party nor any of its controlled affiliates shall, without "
        "the prior written consent of the other Party, directly or "
        "indirectly: (a) acquire or offer to acquire (other than through a "
        "negotiated transaction approved in writing by the board of "
        "directors of the other Party) any voting securities, assets, or "
        "businesses of the other Party; (b) make or participate in any "
        "solicitation of proxies; (c) commence any tender or exchange offer; "
        "or (d) propose any merger, consolidation, or other business "
        "combination involving the other Party.",
        align="justify",
    )

    # Section 8 — Return of materials
    paragraph(doc, "8.  Return or Destruction of Materials.", indent=0, bold=True)
    paragraph(
        doc,
        "Upon written request of the Disclosing Party, the Receiving Party "
        "shall, at its option, promptly (and in no event later than "
        "twenty (20) business days following the request) return or destroy "
        "all Confidential Information in its possession or control "
        "(including all copies and excerpts and any notes, analyses, "
        "summaries, or other materials prepared by the Receiving Party that "
        "contain or reflect Confidential Information), and shall certify "
        "such return or destruction in writing. The Receiving Party may, "
        "however, retain (i) copies required to be retained pursuant to "
        "applicable law, regulation, or bona fide records-retention "
        "policies, and (ii) routine, automatically-generated electronic "
        "back-ups, in each case subject to the continuing confidentiality "
        "obligations of this Agreement.",
        align="justify",
    )

    # Section 9 — Term
    paragraph(doc, "9.  Term.", indent=0, bold=True)
    paragraph(
        doc,
        "The obligations of confidentiality set forth in Section 2 shall "
        "survive for a period of three (3) years from the Effective Date, "
        "except that with respect to any item of Confidential Information "
        "constituting a trade secret under applicable law, such obligations "
        "shall continue for so long as such information remains a trade "
        "secret.",
        align="justify",
    )

    # Section 10 — Remedies
    paragraph(doc, "10.  Remedies.", indent=0, bold=True)
    paragraph(
        doc,
        "Each Party acknowledges that breach of this Agreement may cause "
        "irreparable harm for which monetary damages would be inadequate, "
        "and accordingly the non-breaching Party shall be entitled to seek "
        "injunctive relief and other equitable remedies, in addition to any "
        "other remedies available at law or in equity, without the "
        "necessity of posting bond.",
        align="justify",
    )

    # Section 11 — Miscellaneous
    paragraph(doc, "11.  Miscellaneous.", indent=0, bold=True)
    paragraph(
        doc,
        "(a) This Agreement is governed by the laws of the State of New "
        "York, without regard to its conflict-of-laws principles. (b) Any "
        "action arising out of this Agreement shall be brought exclusively "
        "in the state or federal courts located in New York County, New "
        "York, and each Party submits to the exclusive jurisdiction of such "
        "courts and waives any objection to venue therein. (c) This "
        "Agreement may be executed in counterparts and by electronic "
        "signature, each of which shall constitute an original and all of "
        "which together shall constitute one instrument. (d) This Agreement "
        "constitutes the entire agreement between the Parties regarding the "
        "subject matter hereof and supersedes all prior or contemporaneous "
        "communications and understandings.",
        align="justify",
    )

    paragraph(
        doc,
        "\nIN WITNESS WHEREOF, the Parties have executed this Mutual "
        "Non-Disclosure Agreement as of the Effective Date.",
        indent=0,
    )

    signature_block(doc, Aurora.legal_name, Aurora.gc_name, "General Counsel & Corporate Secretary")
    signature_block(doc, ProjectTriton.target_legal_name, ProjectTriton.target_general_counsel, "General Counsel")

    doc.save(str(output_path))
