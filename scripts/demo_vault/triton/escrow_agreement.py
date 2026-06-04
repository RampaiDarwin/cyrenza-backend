"""Indemnification Escrow Agreement."""

from __future__ import annotations

from pathlib import Path

import docx

from ..facts import Aurora, ProjectTriton, date_long, usd, usd_in_millions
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

    title(doc, "INDEMNIFICATION ESCROW AGREEMENT", size=15)
    subtitle(doc, f"by and among")
    subtitle(doc, f"{Aurora.legal_name}, the Stockholder Representative,")
    subtitle(doc, "and Citibank, N.A., as Escrow Agent")
    subtitle(doc, f"Dated as of {date_long(ProjectTriton.target_closing_date)}")

    paragraph(
        doc,
        f"This Indemnification Escrow Agreement (this \"Agreement\") is "
        f"entered into as of {date_long(ProjectTriton.target_closing_date)}, "
        f"by and among {Aurora.legal_name}, a {Aurora.formation_state} "
        f"corporation (\"Buyer\"); Owen J. Bradley, in his capacity as the "
        f"Stockholder Representative under the Stock Purchase Agreement (as "
        f"defined below) (the \"Stockholder Representative\"); and Citibank, "
        f"N.A., a national banking association, as escrow agent (the "
        f"\"Escrow Agent\").",
        align="justify", indent=0,
    )

    paragraph(doc, "RECITALS", indent=0, bold=True, align="center")
    paragraph(
        doc,
        f"WHEREAS, Buyer, {ProjectTriton.target_legal_name}, the "
        f"stockholders thereof, and the Stockholder Representative are "
        f"parties to that certain Stock Purchase Agreement dated as of "
        f"{date_long(ProjectTriton.target_signing_date)} (the \"Purchase "
        f"Agreement\"), pursuant to which Buyer is acquiring all of the "
        f"issued and outstanding capital stock of "
        f"{ProjectTriton.target_legal_name};",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        f"WHEREAS, the Purchase Agreement provides that an amount equal to "
        f"{usd(ProjectTriton.escrow_amount)} (the \"Escrow Amount\") shall "
        f"be deposited at Closing into an escrow account to be administered "
        f"by the Escrow Agent for the purpose of securing the indemnification "
        f"obligations of the Stockholders thereunder; and",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "WHEREAS, the parties wish to set forth the terms upon which the "
        "Escrow Amount shall be held, invested, distributed, and released;",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "NOW, THEREFORE, in consideration of the mutual covenants set "
        "forth herein and for good and valuable consideration, the receipt "
        "and sufficiency of which are hereby acknowledged, the parties "
        "agree as follows:",
        align="justify", indent=0,
    )

    sections = [
        ("1. Establishment of Escrow Account",
         f"The Escrow Agent hereby establishes an interest-bearing money "
         f"market account in the name \"Project Triton Indemnification "
         f"Escrow\" (the \"Escrow Account\") and acknowledges receipt of "
         f"the Escrow Amount. The Escrow Agent shall hold the Escrow Amount "
         f"and any earnings thereon (collectively, the \"Escrow Fund\") in "
         f"accordance with this Agreement."),
        ("2. Investment of Escrow Fund",
         "Pending disbursement, the Escrow Agent shall invest the Escrow "
         "Fund in (i) U.S. Treasury bills with remaining maturity of less "
         "than 90 days, (ii) money-market funds rated AAA by Standard & "
         "Poor's that invest exclusively in U.S. government obligations, "
         "or (iii) other investments mutually acceptable to Buyer and the "
         "Stockholder Representative. Earnings on the Escrow Fund shall be "
         "added to the Escrow Fund and shall be reported as taxable income "
         "to the Stockholders pro rata."),
        ("3. Claims for Indemnification",
         f"Buyer may make a claim against the Escrow Fund (a \"Claim\") "
         f"for any indemnifiable Loss under Article IX of the Purchase "
         f"Agreement by delivering to the Escrow Agent and the "
         f"Stockholder Representative a written notice of claim setting "
         f"forth in reasonable detail (i) the basis for the Claim, (ii) "
         f"the amount of Loss claimed, and (iii) the provision of the "
         f"Purchase Agreement under which the Claim arises (a \"Claim "
         f"Notice\"). The Stockholder Representative shall have thirty "
         f"(30) days from receipt of a Claim Notice to deliver a written "
         f"objection."),
        ("4. Disbursement Upon Resolved Claims",
         "Disbursements shall be made by the Escrow Agent: (i) within "
         "five (5) Business Days following receipt of joint written "
         "instructions from Buyer and the Stockholder Representative; "
         "(ii) within five (5) Business Days following receipt of a final, "
         "non-appealable Order of a court of competent jurisdiction; or "
         "(iii) thirty (30) days after a Claim Notice is delivered if the "
         "Stockholder Representative has not timely objected. Disputed "
         "amounts shall remain in escrow until resolved in accordance with "
         "the foregoing."),
        ("5. Release Date",
         f"On the date that is "
         f"{ProjectTriton.escrow_release_months} months following the "
         f"Closing Date (the \"Release Date\"), the Escrow Agent shall "
         f"release the remaining Escrow Fund to the Stockholder "
         f"Representative for distribution to the Stockholders pro rata, "
         f"less (a) the aggregate amount of any then-pending unresolved "
         f"Claims (the \"Pending Claim Reserve\") plus (b) such additional "
         f"amount as Buyer may reasonably request to cover threatened "
         f"Claims. The Pending Claim Reserve shall remain in escrow until "
         f"resolution of the underlying Claims."),
        ("6. Fees and Expenses of Escrow Agent",
         "The Escrow Agent shall be entitled to a setup fee of $5,000 "
         "(payable at Closing) and an annual administration fee of "
         "$8,500 (payable in advance), with all such fees split 50/50 "
         "between Buyer and the Stockholders (with the Stockholders' "
         "share paid out of the Escrow Fund). Reasonable out-of-pocket "
         "disbursements (legal fees in connection with disputed claims, "
         "wire-transfer fees) shall be paid out of the Escrow Fund."),
        ("7. Limitation on Escrow Agent's Liability",
         "The Escrow Agent shall not be liable for any action taken or "
         "omitted in good faith in accordance with this Agreement, and "
         "shall be entitled to rely on any written notice or instruction "
         "reasonably believed by the Escrow Agent to be genuine and to "
         "have been signed by the appropriate party. The Escrow Agent's "
         "duties hereunder are purely administrative and ministerial in "
         "nature."),
        ("8. Indemnification of Escrow Agent",
         "Buyer and the Stockholder Representative (on behalf of the "
         "Stockholders), jointly and severally, agree to indemnify and "
         "hold harmless the Escrow Agent from and against any and all "
         "losses, liabilities, claims, actions, damages, and expenses "
         "(including reasonable attorneys' fees) arising out of or in "
         "connection with this Agreement, except to the extent caused by "
         "the Escrow Agent's gross negligence or willful misconduct."),
        ("9. Termination",
         "This Agreement shall terminate upon disbursement of the entire "
         "Escrow Fund in accordance with this Agreement, except that the "
         "indemnification provisions of Section 8 shall survive."),
        ("10. Governing Law; Jurisdiction",
         "This Agreement shall be governed by the laws of the State of "
         "Delaware. Any dispute shall be brought in the Court of Chancery "
         "of the State of Delaware, and each party submits to the "
         "exclusive jurisdiction of such court."),
        ("11. Notices",
         "All notices to the parties shall be delivered to the addresses "
         "set forth in Schedule A hereto. Notices to the Escrow Agent "
         "shall be delivered to: Citibank, N.A., Attn: Corporate Trust "
         "Services — Escrow Administration, 388 Greenwich Street, 14th "
         "Floor, New York, New York 10013."),
        ("12. Counterparts",
         "This Agreement may be executed in counterparts, each of which "
         "shall constitute an original and all of which together shall "
         "constitute one and the same instrument. Execution by electronic "
         "signature shall be effective."),
    ]
    for h, body in sections:
        paragraph(doc, h, indent=0, bold=True)
        paragraph(doc, body, align="justify")

    paragraph(
        doc,
        "\nIN WITNESS WHEREOF, the parties have executed this "
        "Indemnification Escrow Agreement as of the date first above "
        "written.",
        indent=0,
    )

    signature_block(doc, Aurora.legal_name, Aurora.cfo_name, "Chief Financial Officer")
    signature_block(doc, "STOCKHOLDER REPRESENTATIVE", ProjectTriton.target_general_counsel, "Solely in his capacity as Stockholder Representative")
    signature_block(doc, "CITIBANK, N.A., as Escrow Agent", "Sarah K. Lyman", "Vice President, Corporate Trust Services")

    doc.save(str(output_path))
