"""Letter of Intent — Aurora's offer to acquire Polaris."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import docx

from ..facts import Aurora, ProjectTriton, date_long, usd, usd_in_millions
from ..styles import (
    add_page_numbers,
    configure_document,
    paragraph,
    signature_block,
)


def generate(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    # Letterhead-style top
    p = doc.add_paragraph()
    r = p.add_run("AURORA HOLDINGS, INC.")
    r.bold = True
    r.font.size = docx.shared.Pt(13)
    p2 = doc.add_paragraph()
    p2.add_run(f"{Aurora.hq_address}")

    paragraph(doc, f"\n{date_long(ProjectTriton.effective_loi_date)}", indent=0)
    paragraph(doc, "PRIVILEGED & CONFIDENTIAL", indent=0, bold=True)

    paragraph(doc, "\nMr. " + ProjectTriton.target_ceo_name, indent=0)
    paragraph(doc, "Chief Executive Officer", indent=0)
    paragraph(doc, ProjectTriton.target_legal_name, indent=0)
    paragraph(doc, ProjectTriton.target_hq_address, indent=0)

    paragraph(doc, "\nRe:  Non-Binding Letter of Intent — Proposed Acquisition", indent=0, bold=True)
    paragraph(doc, f"\nDear {ProjectTriton.target_ceo_name.split()[0]}:", indent=0)

    paragraph(
        doc,
        f"On behalf of {Aurora.legal_name} (\"Aurora\" or the \"Buyer\"), I "
        f"am pleased to set forth in this letter (the \"Letter\") Aurora's "
        f"non-binding indication of interest to acquire one hundred percent "
        f"(100%) of the issued and outstanding equity interests of "
        f"{ProjectTriton.target_legal_name} (the \"Company\"). Following our "
        f"productive meetings with Company management, our review of the "
        f"materials made available to us in the data room, and the work of "
        f"our financial and legal advisors, Aurora is prepared to advance "
        f"toward a definitive agreement on the principal terms summarized "
        f"below (the \"Proposed Transaction\").",
        align="justify",
    )

    paragraph(doc, "1.  Form of Transaction.", indent=0, bold=True)
    paragraph(
        doc,
        "Aurora proposes to acquire one hundred percent (100%) of the "
        "issued and outstanding capital stock of the Company (and any "
        "options, warrants, or other rights to acquire stock) from the "
        "Company's stockholders in a privately-negotiated, all-cash "
        "transaction structured as a stock purchase. The transaction would "
        "be effected pursuant to a definitive Stock Purchase Agreement "
        "(the \"Definitive Agreement\") containing customary "
        "representations, warranties, covenants, conditions, and "
        "indemnification provisions for transactions of this size and "
        "type.",
        align="justify",
    )

    paragraph(doc, "2.  Purchase Price; Consideration.", indent=0, bold=True)
    paragraph(
        doc,
        f"Aurora is prepared to pay an aggregate enterprise value of "
        f"{usd_in_millions(ProjectTriton.enterprise_value)} (the \"Enterprise "
        f"Value\"), payable in cash at closing, on a cash-free, debt-free "
        f"basis and assuming the delivery to Aurora of a normalized level "
        f"of working capital (the \"Working Capital Target\"). The Enterprise "
        f"Value translates to a total equity purchase price of approximately "
        f"{usd_in_millions(ProjectTriton.equity_value)} (the \"Equity "
        f"Value\"), based on the Company's reported net debt of "
        f"approximately {usd_in_millions(ProjectTriton.target_net_debt)} as "
        f"of December 31, 2025. The proposed Equity Value implies a "
        f"multiple of approximately {ProjectTriton.ebitda_multiple:.1f}x the "
        f"Company's reported FY 2025 Adjusted EBITDA of "
        f"{usd_in_millions(ProjectTriton.target_ebitda_fy2025)}.",
        align="justify",
    )
    paragraph(
        doc,
        f"The Working Capital Target shall be set at "
        f"{usd_in_millions(ProjectTriton.working_capital_target)}, "
        f"determined as the trailing twelve-month average of the Company's "
        f"net working capital using a methodology customary for "
        f"transactions of this type and to be specified in the Definitive "
        f"Agreement. The purchase price shall be subject to a "
        f"dollar-for-dollar adjustment outside a "
        f"{usd_in_millions(ProjectTriton.working_capital_collar)} collar, "
        f"based on the difference between estimated closing-date working "
        f"capital and the Working Capital Target.",
        align="justify",
    )

    paragraph(doc, "3.  Indemnification Escrow.", indent=0, bold=True)
    paragraph(
        doc,
        f"At closing, an amount equal to "
        f"{int(ProjectTriton.escrow_pct * 100)}% of the Equity Value "
        f"(approximately {usd_in_millions(ProjectTriton.escrow_amount)}) "
        f"will be deposited into an escrow account with a mutually "
        f"acceptable institutional escrow agent. The escrow shall be the "
        f"sole and exclusive source of recovery for breaches of "
        f"representations and warranties (other than fundamental "
        f"representations and Specified Indemnification Matters), and "
        f"shall be released to the seller representative "
        f"{ProjectTriton.escrow_release_months} months after closing, "
        f"subject to retention for then-pending claims.",
        align="justify",
    )

    paragraph(doc, "4.  Survival of Representations and Warranties.", indent=0, bold=True)
    paragraph(
        doc,
        f"General representations and warranties shall survive closing for "
        f"a period of {ProjectTriton.general_rep_survival_months} months. "
        f"Fundamental representations (organization, capitalization, "
        f"authority, title to shares, brokers' fees) and tax "
        f"representations shall survive for "
        f"{ProjectTriton.fundamental_rep_survival_years} years. Covenants "
        f"shall survive in accordance with their terms.",
        align="justify",
    )

    paragraph(doc, "5.  No-Shop; Exclusivity.", indent=0, bold=True)
    paragraph(
        doc,
        "In recognition of the substantial costs Aurora will incur in "
        "conducting confirmatory due diligence and negotiating the "
        "Definitive Agreement, by countersigning this Letter the Company "
        "agrees that, for a period of forty-five (45) days from the date "
        "of countersignature (the \"Exclusivity Period\"), neither the "
        "Company nor any of its officers, directors, employees, "
        "stockholders, or representatives shall, directly or indirectly: "
        "(a) initiate, solicit, encourage, or facilitate any inquiry or "
        "proposal regarding any acquisition of the Company or its assets, "
        "or any merger, consolidation, recapitalization, or similar "
        "transaction (an \"Alternative Proposal\"); (b) engage in any "
        "discussions or negotiations regarding an Alternative Proposal; or "
        "(c) furnish any non-public information to any third party in "
        "connection with an Alternative Proposal. The Company shall "
        "promptly notify Aurora of any inquiry or proposal received during "
        "the Exclusivity Period, and shall use commercially reasonable "
        "efforts to terminate any pending discussions with third parties.",
        align="justify",
    )

    paragraph(doc, "6.  Due Diligence.", indent=0, bold=True)
    paragraph(
        doc,
        "Aurora has substantially completed business and financial due "
        "diligence based on the materials made available to date. The "
        "Proposed Transaction is subject to the completion of confirmatory "
        "legal, regulatory, environmental, employment, and tax diligence "
        "customary for transactions of this type. The Company shall "
        "provide Aurora and its representatives with reasonable access to "
        "personnel, properties, books, records, and contracts during the "
        "Exclusivity Period, subject to reasonable advance notice and "
        "during normal business hours.",
        align="justify",
    )

    paragraph(doc, "7.  Conditions to Closing.", indent=0, bold=True)
    paragraph(
        doc,
        "Closing shall be subject to customary conditions for transactions "
        "of this type, including: (a) execution of the Definitive "
        "Agreement and ancillary documents; (b) accuracy of representations "
        "and warranties as of closing (subject to materiality qualifiers "
        "and customary bring-down standards); (c) compliance with "
        "covenants; (d) absence of any Material Adverse Effect; (e) "
        "expiration or early termination of any applicable Hart-Scott-"
        "Rodino waiting period; (f) receipt of required third-party "
        "consents identified during diligence; (g) delivery of customary "
        "closing certificates and opinions of counsel; and (h) execution "
        "of voting and support agreements by holders representing not less "
        "than seventy-five percent (75%) of the Company's outstanding "
        "voting securities.",
        align="justify",
    )

    paragraph(doc, "8.  Financing.", indent=0, bold=True)
    paragraph(
        doc,
        "The Proposed Transaction is not conditioned on Aurora's receipt "
        "of financing. Aurora intends to fund the purchase price from a "
        "combination of cash on hand and committed debt financing under "
        "its existing senior credit facility; Aurora has confirmed "
        "available capacity sufficient to fund the Equity Value at closing. "
        "Aurora is prepared to deliver, concurrently with execution of the "
        "Definitive Agreement, a customary debt commitment letter from its "
        "lead arranger.",
        align="justify",
    )

    paragraph(doc, "9.  Regulatory Approvals.", indent=0, bold=True)
    paragraph(
        doc,
        "Aurora has determined that the Proposed Transaction will require "
        "filings under the Hart-Scott-Rodino Antitrust Improvements Act of "
        "1976, as amended, and may require notifications under the "
        "Mexican Federal Economic Competition Law (Ley Federal de "
        "Competencia Económica) in connection with the Company's Monterrey "
        "operations. The Definitive Agreement shall include customary "
        "covenants requiring the parties to use reasonable best efforts to "
        "obtain such approvals.",
        align="justify",
    )

    paragraph(doc, "10.  Expenses.", indent=0, bold=True)
    paragraph(
        doc,
        "Each party shall bear its own legal, accounting, and advisory "
        "expenses incurred in connection with the Proposed Transaction, "
        "whether or not the Proposed Transaction is consummated.",
        align="justify",
    )

    paragraph(doc, "11.  Confidentiality.", indent=0, bold=True)
    paragraph(
        doc,
        f"The existence and terms of this Letter, and all discussions and "
        f"information exchanged in connection with the Proposed "
        f"Transaction, are confidential and subject to the Mutual "
        f"Non-Disclosure Agreement between the parties dated "
        f"{date_long(ProjectTriton.effective_nda_date)} (the \"NDA\"), "
        f"which remains in full force and effect.",
        align="justify",
    )

    paragraph(doc, "12.  Non-Binding Effect.", indent=0, bold=True)
    paragraph(
        doc,
        "Except for Sections 5 (No-Shop; Exclusivity), 10 (Expenses), 11 "
        "(Confidentiality), 12 (Non-Binding Effect), and 13 (Governing "
        "Law), which are intended to be legally binding on the parties, "
        "this Letter is non-binding and reflects only Aurora's current "
        "intent to proceed in good faith toward a definitive agreement on "
        "the terms outlined herein. No legal obligation to consummate the "
        "Proposed Transaction shall arise unless and until a Definitive "
        "Agreement is executed and delivered by the parties.",
        align="justify",
    )

    paragraph(doc, "13.  Governing Law.", indent=0, bold=True)
    paragraph(
        doc,
        "This Letter is governed by the laws of the State of Delaware, "
        "without regard to its conflict-of-laws principles. Any dispute "
        "arising out of the binding provisions of this Letter shall be "
        "brought exclusively in the Court of Chancery of the State of "
        "Delaware.",
        align="justify",
    )

    paragraph(doc, "14.  Expiration.", indent=0, bold=True)
    paragraph(
        doc,
        f"This Letter shall expire if not countersigned by the Company and "
        f"returned to Aurora by 5:00 p.m. Eastern Time on "
        f"{date_long(ProjectTriton.effective_loi_date + timedelta(days=5))}. "
        f"Aurora reserves the right to withdraw this Letter at any time "
        f"prior to its acceptance.",
        align="justify",
    )

    paragraph(
        doc,
        "We are excited about the prospect of bringing the Company into "
        "the Aurora platform and look forward to working with you and your "
        "team toward a successful closing.",
        align="justify",
    )

    paragraph(doc, "Sincerely,", indent=0)
    paragraph(doc, "\nAURORA HOLDINGS, INC.", indent=0, bold=True)
    paragraph(doc, f"\nBy: {'_' * 40}", indent=0)
    paragraph(doc, f"      {Aurora.ceo_name}", indent=0)
    paragraph(doc, "      Chief Executive Officer", indent=0)

    paragraph(doc, "\n\nACCEPTED AND AGREED — Subject to the binding provisions identified in Section 12 only:", indent=0, bold=True)
    signature_block(doc, ProjectTriton.target_legal_name, ProjectTriton.target_ceo_name, "Chief Executive Officer")

    doc.save(str(output_path))
