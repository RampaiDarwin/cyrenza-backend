"""Form of Stockholder Voting and Support Agreement."""

from __future__ import annotations

from pathlib import Path

import docx

from ..facts import Aurora, ProjectTriton, date_long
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

    title(doc, "VOTING AND SUPPORT AGREEMENT", size=15)
    subtitle(doc, "[Form to be Executed by Each Significant Stockholder]")
    subtitle(doc, f"Dated as of {date_long(ProjectTriton.target_signing_date)}")

    paragraph(
        doc,
        f"This Voting and Support Agreement (this \"Agreement\") is entered "
        f"into as of {date_long(ProjectTriton.target_signing_date)}, by and "
        f"between {Aurora.legal_name}, a {Aurora.formation_state} corporation "
        f"(\"Buyer\"), and the undersigned stockholder (the \"Stockholder\") "
        f"of {ProjectTriton.target_legal_name}, a "
        f"{ProjectTriton.target_formation_state} corporation (the "
        f"\"Company\").",
        align="justify", indent=0,
    )

    paragraph(doc, "RECITALS", indent=0, bold=True, align="center")
    paragraph(
        doc,
        "WHEREAS, concurrently with the execution of this Agreement, "
        "Buyer, the Company, the stockholders of the Company, and the "
        "Stockholder Representative are entering into a Stock Purchase "
        "Agreement (the \"Purchase Agreement\") providing for the "
        "acquisition by Buyer of all of the issued and outstanding shares "
        "of capital stock of the Company; and",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "WHEREAS, as a condition to the willingness of Buyer to enter "
        "into the Purchase Agreement, Buyer has required that the "
        "Stockholder enter into this Agreement;",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "NOW, THEREFORE, in consideration of the mutual covenants set "
        "forth herein and for other good and valuable consideration, the "
        "parties agree as follows:",
        align="justify", indent=0,
    )

    sections = [
        ("1. Definitions",
         "Capitalized terms used but not defined herein have the meanings "
         "ascribed to them in the Purchase Agreement. \"Subject Shares\" "
         "means all shares of capital stock of the Company beneficially "
         "owned by the Stockholder as of the date hereof, together with "
         "any additional shares acquired by the Stockholder after the "
         "date hereof and prior to the Closing."),
        ("2. Agreement to Vote in Favor",
         "The Stockholder irrevocably and unconditionally agrees that, at "
         "any meeting of the stockholders of the Company called to consider "
         "the transactions contemplated by the Purchase Agreement (a "
         "\"Stockholders' Meeting\"), or in connection with any written "
         "consent of the stockholders of the Company in lieu of such "
         "meeting, the Stockholder shall: (a) appear at such meeting (in "
         "person or by proxy) or otherwise cause the Subject Shares to be "
         "counted as present for purposes of establishing a quorum; and "
         "(b) vote, or cause to be voted, all of the Subject Shares (i) "
         "in favor of the adoption of the Purchase Agreement and the "
         "transactions contemplated thereby; (ii) in favor of any proposal "
         "to adjourn or postpone a Stockholders' Meeting if there are "
         "insufficient votes to adopt the Purchase Agreement; and (iii) "
         "against any Acquisition Proposal or any other action that would "
         "reasonably be expected to impede, interfere with, prevent, or "
         "materially delay the consummation of the transactions "
         "contemplated by the Purchase Agreement."),
        ("3. Restrictions on Transfer",
         "From the date hereof until the earlier of (a) the Closing and "
         "(b) the termination of this Agreement in accordance with "
         "Section 8, the Stockholder shall not, directly or indirectly, "
         "(i) sell, assign, transfer, pledge, or otherwise dispose of the "
         "Subject Shares; (ii) grant any proxies or powers of attorney "
         "with respect to the Subject Shares (other than to grant Buyer "
         "the proxy contemplated by Section 4); (iii) deposit the Subject "
         "Shares into a voting trust or enter into a voting agreement "
         "with respect to such shares; or (iv) enter into any contract or "
         "commitment to do any of the foregoing."),
        ("4. Irrevocable Proxy",
         "By execution of this Agreement, the Stockholder hereby "
         "irrevocably grants to and appoints Buyer (or any designee of "
         "Buyer) as the Stockholder's proxy and attorney-in-fact (with "
         "full power of substitution) for and in the name, place, and "
         "stead of the Stockholder, to vote the Subject Shares, and to "
         "execute written consents in respect of the Subject Shares, in "
         "accordance with Section 2 of this Agreement. This proxy is "
         "coupled with an interest, is given to secure the obligations of "
         "the Stockholder under this Agreement, and is irrevocable until "
         "the termination of this Agreement."),
        ("5. No-Shop Obligations",
         "The Stockholder shall comply with the obligations of Section "
         "6.04 of the Purchase Agreement (No-Shop; Acquisition Proposals) "
         "as if the Stockholder were a party thereto in the same capacity "
         "as the Company."),
        ("6. Representations of the Stockholder",
         "The Stockholder represents and warrants to Buyer that: (a) the "
         "Stockholder has full power and authority to execute, deliver, "
         "and perform this Agreement; (b) this Agreement has been duly "
         "executed and delivered by the Stockholder and constitutes a "
         "valid and binding obligation of the Stockholder; (c) the "
         "Stockholder is the record and beneficial owner of the Subject "
         "Shares set forth on the signature page hereto, free and clear "
         "of all Encumbrances; and (d) the execution and delivery of this "
         "Agreement do not conflict with or violate any agreement to "
         "which the Stockholder is party or by which the Stockholder is "
         "bound."),
        ("7. No Solicitation of Other Bids",
         "The Stockholder shall not, directly or indirectly: (i) solicit, "
         "initiate, encourage, or knowingly facilitate any Acquisition "
         "Proposal or any inquiry that could reasonably be expected to "
         "lead to an Acquisition Proposal; (ii) participate in any "
         "discussions or negotiations regarding, or furnish any non-public "
         "information in connection with, any Acquisition Proposal; or "
         "(iii) approve, endorse, or recommend any Acquisition Proposal."),
        ("8. Termination",
         "This Agreement shall terminate upon the earliest to occur of "
         "(a) the Closing; (b) the termination of the Purchase Agreement "
         "in accordance with its terms; (c) any amendment of the Purchase "
         "Agreement that decreases the consideration payable to the "
         "Stockholders or otherwise materially adversely affects the "
         "Stockholder; and (d) the mutual written agreement of the "
         "parties."),
        ("9. Stockholder Capacity Only",
         "The Stockholder is entering into this Agreement solely in the "
         "Stockholder's capacity as a stockholder of the Company and not "
         "in any other capacity (including, where applicable, in his or "
         "her capacity as a director or officer of the Company), and "
         "nothing herein shall limit or restrict the Stockholder from "
         "exercising fiduciary duties to the Company in any other "
         "capacity."),
        ("10. Specific Performance",
         "The parties acknowledge that monetary damages would be "
         "inadequate to remedy a breach of this Agreement, and that Buyer "
         "shall be entitled to seek specific performance and injunctive "
         "relief, in addition to any other remedies available at law or "
         "in equity, without the necessity of posting bond."),
        ("11. Governing Law; Jurisdiction",
         "This Agreement shall be governed by the laws of the State of "
         "Delaware. Any dispute shall be brought exclusively in the Court "
         "of Chancery of the State of Delaware."),
        ("12. Counterparts",
         "This Agreement may be executed in counterparts, each of which "
         "shall constitute an original and all of which together shall "
         "constitute one and the same instrument."),
    ]
    for h, body in sections:
        paragraph(doc, h, indent=0, bold=True)
        paragraph(doc, body, align="justify")

    paragraph(
        doc,
        "\nIN WITNESS WHEREOF, the parties have executed this Voting and "
        "Support Agreement as of the date first above written.",
        indent=0,
    )

    paragraph(doc, "BUYER:", indent=0, bold=True)
    signature_block(doc, Aurora.legal_name, Aurora.gc_name, "General Counsel & Corporate Secretary")

    paragraph(doc, "\nSTOCKHOLDER:", indent=0, bold=True)
    paragraph(doc, "By: " + "_" * 40, indent=0)
    paragraph(doc, "Name (printed): _____________________________________", indent=0)
    paragraph(doc, "Number of Shares Subject to this Agreement: _________", indent=0)
    paragraph(doc, "Date: _____________________________________", indent=0)

    doc.save(str(output_path))
