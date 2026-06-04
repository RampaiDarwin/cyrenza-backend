"""Matter 2 — Sea Point Apartment Acquisition (Aurora SA exec housing).

8 documents: property brief, CMA workbook, offer to purchase, conveyancing
instruction, body-corporate disclosure pack, inspection report, title-deed +
zoning summary, transfer memo. Aurora's South African subsidiary acquiring a
3-bed apartment in Sea Point as corporate housing for the relocated regional
head, Nomvula T. Mahlangu.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .facts import Aurora, SeaPoint, date_long_sa, zar, zar_in_millions
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    page_break,
    paragraph,
    signature_block,
    subtitle,
    title,
)


def gen_property_brief(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "PROPERTY ACQUISITION BRIEF", size=15)
    subtitle(doc, f"Sea Point Apartment Acquisition — {SeaPoint.matter_name}")
    subtitle(doc, f"Prepared for: Aurora Holdings Africa (Pty) Ltd Board")
    subtitle(doc, f"Date: {date_long_sa(SeaPoint.offer_date)}")

    paragraph(doc, "PRIVATE & CONFIDENTIAL", indent=0, bold=True, align="center")

    memo_heading(doc, "1. Purpose", level=1)
    paragraph(
        doc,
        f"This brief recommends the acquisition by {SeaPoint.aurora_sa_legal_name} "
        f"(\"Aurora SA\") of {SeaPoint.property_address} (the \"Property\") "
        f"as long-term corporate housing for the Regional Head, Africa, "
        f"{SeaPoint.relocating_executive}, who is relocating from Johannesburg "
        f"to Cape Town effective 1 July 2026 in connection with the "
        f"establishment of Aurora SA's regional centre of excellence at "
        f"Aurora's V&A Waterfront offices.",
        align="justify",
    )

    memo_heading(doc, "2. Property Summary", level=2)
    table = doc.add_table(rows=11, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Address", SeaPoint.property_address),
        ("Floor", f"{SeaPoint.property_floor}th floor of an 11-storey building"),
        ("Size", f"{SeaPoint.property_size_sqm} m² (approximately 1,022 sq ft)"),
        ("Bedrooms", str(SeaPoint.property_bedrooms)),
        ("Bathrooms", str(SeaPoint.property_bathrooms)),
        ("Parking", f"{SeaPoint.property_parking_bays} basement parking bay (secure)"),
        ("View", SeaPoint.property_view),
        ("Year built", str(SeaPoint.property_built_year)),
        ("Levies (body corporate)", f"{zar(SeaPoint.property_levies_zar_per_month)} per month"),
        ("Listing agent", f"{SeaPoint.listing_agent_individual} ({SeaPoint.listing_agent})"),
        ("List price", f"{zar(SeaPoint.list_price_zar)}"),
    ]
    for i, (label, value) in enumerate(rows):
        cells = table.rows[i].cells
        cells[0].text = label
        cells[1].text = value

    memo_heading(doc, "3. Pricing Recommendation", level=2)
    paragraph(
        doc,
        f"Based on the Comparable Market Analysis (Schedule A), recent "
        f"transaction history in the Sea Point Boulevard / Bantry Bay "
        f"corridor, and current market conditions (a softening high-end "
        f"residential market in early 2026 with median days-on-market at "
        f"63 days for properties in the {zar(8_000_000)}–{zar(11_000_000)} "
        f"range), we recommend an opening offer of "
        f"{zar(SeaPoint.offer_price_zar)} ({SeaPoint.offer_price_zar / SeaPoint.list_price_zar * 100:.1f}% "
        f"of asking) with negotiating authority to "
        f"{zar(SeaPoint.final_price_zar)} ({SeaPoint.final_price_zar / SeaPoint.list_price_zar * 100:.1f}% "
        f"of asking).",
        align="justify",
    )

    memo_heading(doc, "4. Total Acquisition Cost", level=2)
    cost_table = doc.add_table(rows=5, cols=2)
    cost_table.style = "Light Grid Accent 1"
    cost_rows = [
        ("Recommended purchase price", zar(SeaPoint.final_price_zar)),
        ("Transfer duty (10% slab band)", zar(SeaPoint.transfer_duties_zar)),
        ("Conveyancing legal fees", zar(SeaPoint.legal_fees_zar)),
        ("Estimated total acquisition cost", zar(SeaPoint.total_purchase_costs_zar)),
        ("ZAR/USD reference rate (acquisition date)", "R18.42 = US$1.00"),
    ]
    for i, (k, v) in enumerate(cost_rows):
        cells = cost_table.rows[i].cells
        cells[0].text = k
        cells[1].text = v

    memo_heading(doc, "5. Why Acquire Rather Than Lease", level=2)
    paragraph(
        doc,
        "The acquisition strategy is preferable to a long-term lease for "
        "the following reasons: (i) the Sea Point premium-residential "
        "market has outperformed Cape Town's broader market by 320 bps "
        "annualized over the last five years, providing a hedge against "
        "ZAR depreciation; (ii) the Property's body-corporate is "
        "well-funded with an audited reserve fund equal to 21 months of "
        "operating expenses; (iii) the asset is fully repurposable as a "
        "rental investment if Aurora SA's executive housing requirements "
        "shift; and (iv) acquisition cost is fully deductible against "
        "South African corporate income tax over the depreciable life "
        "(20 years on the structure component; consult tax advisor).",
        align="justify",
    )

    memo_heading(doc, "6. Risks Identified", level=2)
    paragraph(doc, "1. Sea-front property exposure to climate-related insurance premium increases (modeled at 4-6% per annum over the next decade).", indent=0)
    paragraph(doc, "2. Body-corporate special-levy risk: 2027 facade refurbishment is anticipated; reserve fund covers ~70% of expected cost; potential R140-180k special levy for our unit.", indent=0)
    paragraph(doc, "3. Estate transfer timeline: the seller is the Estate of the Late Reginald F. van der Merwe; Master of the High Court has issued the L&D account but final approval pending.", indent=0)

    memo_heading(doc, "7. Recommendation", level=2)
    paragraph(
        doc,
        f"Approve the acquisition at the recommended pricing range, "
        f"appoint {SeaPoint.buyer_attorney} as buyer's conveyancing "
        f"attorney (lead: {SeaPoint.buyer_attorney_lead}), and authorize "
        f"the CFO to sign the Offer to Purchase. Target transfer date: "
        f"{date_long_sa(SeaPoint.target_transfer_date)}.",
        align="justify",
    )

    paragraph(doc, "/s/ Daniel K. Ortega", indent=0, italic=True)
    paragraph(doc, "Daniel K. Ortega, VP Strategic Development", indent=0, bold=True)
    paragraph(doc, f"On behalf of {SeaPoint.aurora_sa_legal_name}", indent=0)

    doc.save(str(output_path))


def gen_cma_workbook(output_path: Path) -> None:
    """Comparable Market Analysis — the canonical CMA structure."""
    wb = Workbook()
    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=11)
    TOTAL = Font(name="Calibri", size=11, bold=True)
    TOTAL_FILL = PatternFill("solid", fgColor="DDEBF7")

    # Subject property sheet
    ws = wb.active
    ws.title = "Subject Property"
    ws.merge_cells("A1:D1")
    c = ws.cell(row=1, column=1, value="SUBJECT PROPERTY")
    c.font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    c.alignment = Alignment(horizontal="center")

    rows = [
        ("Address", SeaPoint.property_address),
        ("Listing agent", f"{SeaPoint.listing_agent_individual} ({SeaPoint.listing_agent})"),
        ("List price", zar(SeaPoint.list_price_zar)),
        ("Listed on Property24 / Private Property", "1 April 2026"),
        ("Days on market (as of CMA date)", "17 days"),
        ("Bedrooms / bathrooms", f"{SeaPoint.property_bedrooms} / {SeaPoint.property_bathrooms}"),
        ("Size (m²)", str(SeaPoint.property_size_sqm)),
        ("Price per m² (asking)", f"{zar(SeaPoint.list_price_zar / SeaPoint.property_size_sqm)}"),
        ("Floor", str(SeaPoint.property_floor)),
        ("Parking", f"{SeaPoint.property_parking_bays} bay (secure basement)"),
        ("Year built", str(SeaPoint.property_built_year)),
        ("View", SeaPoint.property_view),
        ("Levies (body corporate)", f"{zar(SeaPoint.property_levies_zar_per_month)}/month"),
        ("Body corporate management", SeaPoint.body_corporate_managing_agent),
    ]
    for i, (label, value) in enumerate(rows, start=3):
        ws.cell(row=i, column=1, value=label).font = LBL
        ws.cell(row=i, column=2, value=value).font = BODY
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 60

    # Comparables — 6 recent transactions
    ws2 = wb.create_sheet("Comparable Sales")
    ws2.merge_cells("A1:M1")
    c = ws2.cell(row=1, column=1, value="COMPARABLE SALES — Sea Point / Bantry Bay (Last 6 Months)")
    c.font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    c.alignment = Alignment(horizontal="center")

    headers = [
        "Address", "Sale date", "Sale price", "Bed", "Bath", "Size m²",
        "Price/m²", "Floor", "Parking", "View", "Year built",
        "Days on market", "Notes"
    ]
    for col, h in enumerate(headers, start=1):
        cell = ws2.cell(row=3, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    comps = [
        ("Apt 1102, The Crescent, 123 Beach Road, Sea Point",
         "12 March 2026", 9_650_000, 3, 2, 99, 9, "secure", "full sea", 2012, 41,
         "Same building; 2 floors above subject; full sea view (price premium); est. R250k recent kitchen reno"),
        ("Apt 504, Sea Point Towers, 187 Main Road, Sea Point",
         "8 February 2026", 8_200_000, 3, 2, 92, 6, "secure", "side sea", 2009, 87,
         "Older building; smaller size; lower floor; comparable but modest finishes"),
        ("Apt 901, Capri, 12 Stephan Way, Bantry Bay",
         "22 January 2026", 11_400_000, 3, 2, 102, 4, "double", "full sea", 2014, 32,
         "Bantry Bay premium; double parking; recent finishes; superior building"),
        ("Apt 706, The Crescent, 123 Beach Road, Sea Point",
         "5 December 2025", 8_100_000, 3, 2, 93, 1, "secure", "partial sea", 2012, 102,
         "Same building; sold below market after 102 DOM; estate sale; comparable"),
        ("Apt 1503, Le Foxglove, 5 Sussex Road, Sea Point",
         "18 November 2025", 9_950_000, 3, 2.5, 108, 12, "secure", "full sea + mountain", 2018, 28,
         "Newer building; larger size; superior view; not directly comparable"),
        ("Apt 802, Beach View Manor, 88 Beach Road, Sea Point",
         "30 October 2025", 8_750_000, 3, 2, 91, 1, "secure", "side sea", 2008, 56,
         "Older building; smaller size; same floor as subject; comparable"),
    ]
    for i, c in enumerate(comps, start=4):
        for col, value in enumerate(c, start=1):
            cell = ws2.cell(row=i, column=col, value=value)
            cell.font = BODY
            if col == 3:
                cell.number_format = '"R"#,##0'
            elif col == 7:
                cell.value = round(c[2] / c[5])
                cell.number_format = '"R"#,##0'
            elif col == 13:
                cell.alignment = Alignment(wrap_text=True, vertical="top")

    widths = [54, 14, 13, 6, 6, 9, 12, 7, 9, 16, 11, 10, 60]
    for i, w in enumerate(widths, start=1):
        ws2.column_dimensions[get_column_letter(i)].width = w
    ws2.freeze_panes = "B4"

    # Adjustment grid
    ws3 = wb.create_sheet("Adjustment Grid")
    ws3.merge_cells("A1:H1")
    c = ws3.cell(row=1, column=1, value="ADJUSTED-PRICE ANALYSIS — Subject Property Indicated Value")
    c.font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    c.alignment = Alignment(horizontal="center")

    adj_headers = ["Comp", "Sale price", "Size adj.", "Floor adj.", "View adj.", "Build-quality adj.", "Adjusted price", "Adjusted R/m²"]
    for col, h in enumerate(adj_headers, start=1):
        cell = ws3.cell(row=3, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    # Adjustments — relative to subject (95 m², floor 8, partial sea view, 2012 build)
    adjustments = [
        ("Apt 1102, The Crescent (same bldg, +2 floors, full sea)", 9_650_000, -350_000, -160_000, -550_000, 0, 8_590_000),
        ("Apt 504, Sea Point Towers (older bldg, lower floor)", 8_200_000, 270_000, 240_000, -180_000, 200_000, 8_730_000),
        ("Apt 901, Capri (Bantry Bay, full sea, double parking)", 11_400_000, -560_000, 80_000, -1_100_000, -400_000, 9_420_000),
        ("Apt 706, The Crescent (estate sale, below market)", 8_100_000, 180_000, 320_000, 0, 0, 8_600_000),  # added back below-market discount
        ("Apt 1503, Le Foxglove (newer, larger, superior view)", 9_950_000, -1_280_000, -380_000, -680_000, -560_000, 7_050_000),
        ("Apt 802, Beach View Manor (older, smaller, side view)", 8_750_000, 380_000, 0, -240_000, 320_000, 9_210_000),
    ]
    for i, row in enumerate(adjustments, start=4):
        for col, value in enumerate(row, start=1):
            cell = ws3.cell(row=i, column=col, value=value)
            cell.font = BODY
            if col >= 2 and col <= 7:
                cell.number_format = '"R"#,##0;[Red]"R"(#,##0)'
            if col == 8:  # Adjusted R/m²
                cell.value = round(row[6] / SeaPoint.property_size_sqm)
                cell.number_format = '"R"#,##0'

    # Summary
    sum_row = 4 + len(adjustments) + 1
    ws3.cell(row=sum_row, column=1, value="Average").font = TOTAL
    ws3.cell(row=sum_row, column=1).fill = TOTAL_FILL
    ws3.cell(row=sum_row, column=7, value=f"=AVERAGE(G4:G{4+len(adjustments)-1})").number_format = '"R"#,##0'
    ws3.cell(row=sum_row, column=7).font = TOTAL
    ws3.cell(row=sum_row, column=7).fill = TOTAL_FILL
    ws3.cell(row=sum_row, column=8, value=f"=AVERAGE(H4:H{4+len(adjustments)-1})").number_format = '"R"#,##0'
    ws3.cell(row=sum_row, column=8).font = TOTAL
    ws3.cell(row=sum_row, column=8).fill = TOTAL_FILL

    ws3.cell(row=sum_row + 1, column=1, value="Median").font = TOTAL
    ws3.cell(row=sum_row + 1, column=7, value=f"=MEDIAN(G4:G{4+len(adjustments)-1})").number_format = '"R"#,##0'
    ws3.cell(row=sum_row + 1, column=8, value=f"=MEDIAN(H4:H{4+len(adjustments)-1})").number_format = '"R"#,##0'

    ws3.cell(row=sum_row + 3, column=1, value="Recommended Asking-Range / Negotiating Authority").font = LBL
    ws3.cell(row=sum_row + 4, column=1, value="Opening offer (~93% of asking)")
    ws3.cell(row=sum_row + 4, column=7, value=SeaPoint.offer_price_zar).number_format = '"R"#,##0'
    ws3.cell(row=sum_row + 5, column=1, value="Stretch authority")
    ws3.cell(row=sum_row + 5, column=7, value=SeaPoint.final_price_zar).number_format = '"R"#,##0'

    widths3 = [54, 13, 13, 13, 13, 17, 14, 14]
    for i, w in enumerate(widths3, start=1):
        ws3.column_dimensions[get_column_letter(i)].width = w

    wb.save(str(output_path))


def gen_offer_to_purchase(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "OFFER TO PURCHASE", size=15)
    subtitle(doc, "Sectional Title Property")
    subtitle(doc, f"Effective: {date_long_sa(SeaPoint.offer_date)}")

    paragraph(
        doc,
        f"This Offer to Purchase (the \"Offer\") is made on "
        f"{date_long_sa(SeaPoint.offer_date)} by "
        f"{SeaPoint.aurora_sa_legal_name} (Registration No. "
        f"{SeaPoint.aurora_sa_registration}), a private company "
        f"incorporated in the Republic of South Africa, having its "
        f"registered office at 14 Loop Street, Cape Town 8001 (the "
        f"\"Purchaser\"), to {SeaPoint.seller_name} represented by "
        f"{SeaPoint.seller_executor}, the duly appointed executor of the "
        f"estate (the \"Seller\").",
        align="justify", indent=0,
    )

    sections = [
        ("1. The Property",
         f"The Seller hereby agrees to sell and the Purchaser agrees to "
         f"purchase the property known as Section 802 in the sectional "
         f"title scheme called The Crescent (Scheme No. SS 245/2010), "
         f"situated at {SeaPoint.property_address}, together with the "
         f"undivided share in the common property apportioned to the "
         f"section in accordance with the participation quota, which "
         f"is 1.84% (the \"Property\"), held under Deed of Transfer "
         f"ST 14782/2014."),
        ("2. Purchase Price",
         f"The total purchase price is {zar(SeaPoint.final_price_zar)} "
         f"({zar_in_millions(SeaPoint.final_price_zar)}), payable as follows: "
         f"(a) a deposit of {zar(SeaPoint.final_price_zar // 10)} (10% of the "
         f"purchase price) within 7 business days of acceptance of this "
         f"Offer, to be held in trust by {SeaPoint.buyer_attorney}'s "
         f"trust account; (b) the balance of "
         f"{zar(SeaPoint.final_price_zar - SeaPoint.final_price_zar // 10)} "
         f"on registration of transfer, by way of a guarantee acceptable "
         f"to the Seller's conveyancers."),
        ("3. Suspensive Conditions",
         f"This Offer is subject to the following suspensive conditions: "
         f"(a) the Seller obtaining the Master of the High Court's "
         f"approval of the executor's account in the deceased estate "
         f"within 60 days of acceptance; (b) satisfactory completion by "
         f"the Purchaser of a property inspection within 14 days of "
         f"acceptance, with the Purchaser entitled to terminate this "
         f"Offer if the inspection identifies material defects requiring "
         f"remediation in excess of {zar(150_000)}; and (c) confirmation "
         f"from the body corporate of The Crescent that the Property's "
         f"levies and special levies are paid in full as at the transfer "
         f"date."),
        ("4. Voetstoots",
         "The Property is sold voetstoots (as is), save that this clause "
         "shall not apply to any latent defect of which the Seller is "
         "aware at the date of this Offer and which the Seller has not "
         "disclosed to the Purchaser. The Seller's executor warrants "
         "that, to the best of his knowledge after reasonable enquiry of "
         "the body corporate's records, no latent defect of a material "
         "nature exists."),
        ("5. Occupation and Possession",
         f"Occupation and possession of the Property shall be given to "
         f"the Purchaser on date of registration of transfer. Should "
         f"transfer be delayed beyond {date_long_sa(SeaPoint.target_transfer_date)}, "
         f"occupational rental shall be payable in accordance with "
         f"clause 6 below. The risk in and benefit of the Property "
         f"shall pass to the Purchaser on date of transfer."),
        ("6. Occupational Interest",
         f"Should the Purchaser take occupation of the Property prior to "
         f"transfer, occupational interest shall be payable monthly in "
         f"advance, calculated at 0.85% of the purchase price per month "
         f"(approximately {zar(int(SeaPoint.final_price_zar * 0.0085))})."),
        ("7. Costs",
         "The Purchaser shall be liable for all costs of transfer, "
         "including transfer duty, conveyancing fees, post and petties, "
         "and registration and other Deeds Office fees. Estimated costs "
         "are set out in Annexure A."),
        ("8. Body Corporate Levies",
         f"The Purchaser shall, from date of transfer, become liable for "
         f"all monthly body corporate levies and any approved special "
         f"levies. The current monthly levy of "
         f"{zar(SeaPoint.property_levies_zar_per_month)} shall be "
         f"apportioned pro rata between the Seller and the Purchaser as "
         f"at date of transfer."),
        ("9. Conveyancing Attorneys",
         f"Transfer of the Property shall be attended to by "
         f"{SeaPoint.buyer_attorney} (Cape Town), nominated by the "
         f"Purchaser. The Seller's interests will be represented in the "
         f"transfer process by {SeaPoint.seller_attorney}."),
        ("10. Estate Agent's Commission",
         f"The Seller shall be liable for the estate agent's commission "
         f"of 5.0% of the purchase price (plus VAT), payable to "
         f"{SeaPoint.listing_agent} on date of registration of transfer "
         f"in accordance with the listing mandate."),
        ("11. Acceptance",
         f"This Offer remains open for acceptance until 17:00 on "
         f"{date_long_sa(SeaPoint.acceptance_date)}, after which it shall "
         f"lapse unless extended in writing by the Purchaser. Acceptance "
         f"shall be effected by the Seller signing this Offer in the "
         f"space provided below."),
        ("12. Whole Agreement",
         "This Offer constitutes the whole agreement between the "
         "parties and supersedes any prior negotiations, offers, or "
         "representations. No variation shall be of any force or effect "
         "unless reduced to writing and signed by both parties."),
        ("13. Governing Law and Jurisdiction",
         "This Offer is governed by the laws of the Republic of South "
         "Africa. The parties submit to the exclusive jurisdiction of "
         "the Western Cape Division of the High Court of South Africa "
         "(Cape Town) for any dispute arising hereunder."),
    ]
    for h, body in sections:
        paragraph(doc, h, indent=0, bold=True)
        paragraph(doc, body, align="justify")

    paragraph(doc, "\nSIGNED at Cape Town on this day:\n", indent=0)
    signature_block(doc, SeaPoint.aurora_sa_legal_name, "Margaret R. Whitfield", "Authorized Signatory (CEO, Aurora Holdings, Inc.)")
    paragraph(doc, "\nACCEPTED:", indent=0, bold=True)
    signature_block(doc, f"{SeaPoint.seller_name}", SeaPoint.seller_executor, "Executor")

    doc.save(str(output_path))


def gen_inspection_report(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "PROPERTY INSPECTION REPORT", size=15)
    subtitle(doc, f"{SeaPoint.property_address}")
    subtitle(doc, f"Inspection date: {date_long_sa(SeaPoint.inspection_date)}")
    subtitle(doc, "Conducted by: PropertyCheck SA (Pty) Ltd, NHBRC #B-2018-04412")

    memo_heading(doc, "1. Inspection Summary")
    paragraph(
        doc,
        "PropertyCheck SA (Pty) Ltd was engaged by Aurora Holdings Africa "
        "(Pty) Ltd (the \"Client\") to conduct a pre-purchase property "
        "inspection of the above-mentioned sectional-title unit. The "
        "inspection was conducted on 26 April 2026 by Inspector Karabo M. "
        "Mthembu (NHBRC Practitioner Registration No. P/2018/40115). The "
        "inspection covered the structural, electrical, plumbing, "
        "mechanical, finishes, and security elements of the section, as "
        "well as a visual inspection of the immediately surrounding common "
        "property.",
        align="justify",
    )
    paragraph(
        doc,
        "Overall finding: the Property is in GOOD CONDITION consistent "
        "with its 14-year age and recent partial refurbishment. No latent "
        "or structural defects of a material nature were identified. "
        "Routine maintenance items (described in Section 4) total "
        f"approximately {zar(38_500)}; remediation of identified concerns "
        f"(Section 5) is estimated at {zar(118_000)}. Total identified "
        "remediation cost is below the suspensive-condition threshold of "
        f"{zar(150_000)} set in the Offer to Purchase.",
        align="justify",
    )

    memo_heading(doc, "2. Methodology")
    paragraph(
        doc,
        "The inspection was conducted in accordance with the South "
        "African Bureau of Standards SANS 10400 visual-inspection "
        "guidelines and PropertyCheck SA's standard residential "
        "pre-purchase inspection methodology. The inspection is visual "
        "and non-invasive: surfaces and systems are inspected only to "
        "the extent visible without disassembly, and items behind walls, "
        "under floors, or otherwise concealed are not assessed. The "
        "Inspector reviewed the body corporate's most recent maintenance "
        "register and the section's electrical certificate of "
        "compliance dated 14 February 2025.",
        align="justify",
    )

    memo_heading(doc, "3. Section-by-Section Findings")
    findings = [
        ("Structure & Building Envelope",
         "GOOD. No visible cracks of structural significance. Aluminium "
         "window frames in good order. External tiling on balcony is "
         "intact, no signs of failure of the waterproofing membrane "
         "(rebated detail visible from below)."),
        ("Roof & Common Areas",
         "GOOD (common property). The body corporate's 2025 facade "
         "survey identified the building roof as serviceable through 2032 "
         "with annual maintenance. No leaks reported."),
        ("Plumbing & Hot Water",
         "FAIR. The kitchen mixer tap (Hansgrohe, est. 12 years old) "
         "shows signs of wear and slow-drip from the spout; recommend "
         "replacement at approximately R3,800. Geyser is a 200L Kwikot "
         "(installed 2020 per body corporate records); compliant; "
         "good remaining life."),
        ("Electrical",
         "GOOD. Distribution board is correctly labeled. Earth leakage "
         "(ELCB) tested operative. Certificate of Compliance dated "
         "14 February 2025 reviewed; valid through 13 February 2027. "
         "Plug points: 3 of 22 show minor scorching consistent with "
         "high-load appliance use; recommend replacement of the 3 affected "
         "outlets at approximately R2,200 inclusive."),
        ("Heating, Ventilation & Cooling",
         "GOOD. Air-conditioning unit (Daikin, 2.5kW split) functional, "
         "filter clean, recent service tag. No additional HVAC."),
        ("Kitchen",
         "GOOD. Cabinetry in good order, granite counter-top free of "
         "chips. Built-in oven (Smeg) and induction hob (Bosch) "
         "operational; estimated age 8 years. Dishwasher absent but "
         "plumbing/electrical provisions in place."),
        ("Bathrooms (Two)",
         "FAIR. Master en-suite shower glass shows minor pitting; "
         "regrouting recommended at approximately R12,000. Second "
         "bathroom in good order. Both toilet cisterns operate "
         "correctly."),
        ("Floor Finishes",
         "FAIR. Engineered-oak flooring through reception/dining/bedrooms "
         "shows minor surface scratches consistent with use; refinishing "
         "(sand and re-seal) recommended at approximately R45,000."),
        ("Wall & Ceiling Finishes",
         "GOOD. Recent repaint (within 2 years per body corporate "
         "records). No moisture stains."),
        ("Balcony & External Spaces",
         "GOOD. Balcony tiling intact. Glass balustrade compliant. "
         "Drainage outlets clear."),
        ("Security",
         "GOOD. Building access control (proximity card + biometric "
         "concierge), 24-hour security in lobby. Section has armed-"
         "response panic button, alarm contact at front door."),
        ("Common Areas Visited",
         "Lift in good order, second lift visible inside the shaft was "
         "noted under maintenance (per body corporate records). Hallway "
         "carpet recently replaced. Building generator on the roof; "
         "tested monthly per body corporate records."),
    ]
    for area, finding in findings:
        paragraph(doc, area, indent=0, bold=True)
        paragraph(doc, finding, align="justify")

    memo_heading(doc, "4. Routine Maintenance Items")
    paragraph(doc, "The following items are recommended as routine maintenance:", align="justify")
    maint = [
        ("Replace kitchen mixer tap (Hansgrohe equivalent)", 3_800),
        ("Replace 3 worn plug outlets", 2_200),
        ("Regrout master shower (re-seal corners)", 12_000),
        ("Refinish engineered-oak flooring (sand + 2 coats sealer)", 45_000),
        ("Replace bathroom extractor fans (2 x quiet-fan units)", 4_800),
        ("Service balcony glass balustrade fixings (preventative)", 1_700),
    ]
    table = doc.add_table(rows=len(maint) + 2, cols=2)
    table.style = "Light Grid Accent 1"
    for i, (item, cost) in enumerate(maint, start=1):
        table.rows[i].cells[0].text = item
        table.rows[i].cells[1].text = zar(cost)
    table.rows[0].cells[0].text = "Item"
    table.rows[0].cells[1].text = "Estimated cost"
    table.rows[-1].cells[0].text = "Subtotal"
    table.rows[-1].cells[1].text = zar(sum(c for _, c in maint))

    memo_heading(doc, "5. Identified Concerns & Remediation")
    paragraph(
        doc,
        "1. Master en-suite shower glass — minor pitting at the lower "
        "edge. Recommend replacement of one panel within 12 months; "
        "estimated R28,000.",
        align="justify",
    )
    paragraph(
        doc,
        "2. Section's south-facing window frame seals — early signs of "
        "perishing on two of four sliding aluminium windows. Recommend "
        "re-sealing within 18 months; estimated R14,500.",
        align="justify",
    )
    paragraph(
        doc,
        "3. Built-in oven (Smeg) — fan noise indicates bearing wear; "
        "estimated 18-30 months remaining life. Recommend budgeted "
        "replacement; estimated R28,500.",
        align="justify",
    )
    paragraph(
        doc,
        "4. Body corporate facade refurbishment is anticipated 2027; "
        "this is a special-levy risk separately flagged in the body "
        "corporate disclosure pack. Estimated section-level exposure: "
        "R140,000-R180,000.",
        align="justify",
    )

    memo_heading(doc, "6. Inspector's Conclusion")
    paragraph(
        doc,
        "The Property is presented in good condition for its age. "
        "Identified items are typical of a 14-year-old apartment with "
        "moderate use and do not warrant termination of the Offer. The "
        "buyer should budget approximately R155,000 for the items in "
        "Sections 4 and 5 over the first 24 months of ownership; in "
        "addition, the special-levy exposure described in Section 5 "
        "item 4 should be confirmed with the body corporate prior to "
        "transfer.",
        align="justify",
    )

    paragraph(doc, "\nKarabo M. Mthembu, NHBRC P/2018/40115", indent=0, bold=True)
    paragraph(doc, "PropertyCheck SA (Pty) Ltd", indent=0)
    paragraph(doc, "26 April 2026, Cape Town", indent=0)

    doc.save(str(output_path))


def gen_body_corporate_disclosure(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "BODY CORPORATE DISCLOSURE PACK", size=14)
    subtitle(doc, "The Crescent — Sectional Title Scheme No. SS 245/2010")
    subtitle(doc, f"Disclosure for prospective buyer: {SeaPoint.aurora_sa_legal_name}")
    subtitle(doc, f"Prepared: {date_long_sa(SeaPoint.offer_date)}")

    memo_heading(doc, "1. Scheme Overview")
    paragraph(
        doc,
        "The Crescent is an 11-storey residential sectional-title scheme "
        "located at 123 Beach Road, Sea Point, Cape Town. The scheme "
        "comprises 47 residential units (4 to 6 sections per floor) "
        "across two interconnected blocks. The scheme was registered in "
        "October 2010 with the Cape Town Sectional Titles Registrar "
        "under SS 245/2010. The Property (Section 802) has a "
        "participation quota of 1.84%.",
        align="justify",
    )

    memo_heading(doc, "2. Body Corporate")
    table = doc.add_table(rows=8, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Body corporate name", "The Crescent Body Corporate (SS 245/2010)"),
        ("Managing agent", SeaPoint.body_corporate_managing_agent),
        ("Managing agent contact", "Pieter J. de Wet, Senior Portfolio Manager (021 671 0140)"),
        ("Trustees (current term)", "5 trustees (3 owner-occupiers, 2 investor-owners)"),
        ("Chairperson", "Sandra E. McKenzie (occupier of Apt 401)"),
        ("AGM most recent", "12 March 2026 (minutes attached as Annexure 1)"),
        ("Financial year-end", "30 June"),
        ("Insurance broker", "FNB Insurance Brokers (Pty) Ltd — buildings insurance through Hollard"),
    ]
    for i, (k, v) in enumerate(rows):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v

    memo_heading(doc, "3. Levies and Special Levies")
    paragraph(
        doc,
        f"Monthly levy for the Property: {zar(SeaPoint.property_levies_zar_per_month)}. "
        f"This includes contribution to: (a) the building operating budget; "
        f"(b) the reserve fund (10-year maintenance plan); (c) "
        f"the buildings insurance premium pro rata; and (d) the managing "
        f"agent fee.",
        align="justify",
    )
    paragraph(
        doc,
        "Levy history (last 5 financial years): FY2022 R3,425/month; "
        "FY2023 R3,720/month; FY2024 R3,940/month; FY2025 R4,080/month; "
        "FY2026 R4,200/month (5-year CAGR 4.1%, in line with industry "
        "norms for Cape Town sectional title schemes of this age).",
        align="justify",
    )
    paragraph(
        doc,
        "Special levies levied in last 10 years:",
        align="justify",
    )
    paragraph(doc, "1. 2018 generator replacement — R28,000 per section (paid by previous owner of Section 802).", indent=0)
    paragraph(doc, "2. 2021 lift refurbishment — R45,000 per section (paid by previous owner).", indent=0)
    paragraph(doc, "3. NO special levies are currently outstanding or formally proposed for FY2026 or FY2027.", indent=0, bold=True)

    paragraph(
        doc,
        "MATERIAL DISCLOSURE: A facade refurbishment is anticipated by "
        "the trustees for the 2027 financial year. The 2025 condition "
        "survey (engineer: Goba Consulting) estimated total project cost "
        "at R8.4 million, of which approximately R5.9 million is "
        "expected to be funded from the existing reserve fund. The "
        "shortfall of approximately R2.5 million would be raised by "
        "special levy across the 47 sections. Indicative special-levy "
        "exposure for Section 802 (participation quota 1.84%): R140,000 "
        "to R180,000. The trustees have not yet formally approved the "
        "project or scheduled the special levy.",
        align="justify",
    )

    memo_heading(doc, "4. Reserve Fund")
    paragraph(
        doc,
        "Audited reserve fund balance at 30 June 2025: R5,940,000. "
        "Reserve fund target per the 10-year maintenance plan: "
        "R5,200,000. The reserve fund is over-funded relative to the "
        "10-year plan and is held in a money market account (Investec "
        "Cash Manager) with monthly interest reporting.",
        align="justify",
    )
    paragraph(
        doc,
        "Reserve fund equates to approximately 21 months of operating "
        "expenses, which is well above the 12-month industry guideline.",
        align="justify",
    )

    memo_heading(doc, "5. Insurance")
    paragraph(
        doc,
        "Buildings insurance: Hollard Insurance Company, policy "
        "BC-44871-2026, sum insured R142,000,000 (replacement-cost "
        "valuation, last reviewed October 2025), annual premium "
        "R487,000, expiring 30 June 2026 (renewal in process).",
        align="justify",
    )
    paragraph(
        doc,
        "The buildings insurance does NOT cover the contents of "
        "individual sections. Aurora SA should arrange contents and "
        "tenant-improvement insurance separately.",
        align="justify",
    )

    memo_heading(doc, "6. Disputes and Litigation")
    paragraph(
        doc,
        "The body corporate is not currently party to any litigation. "
        "There are no levy-collection disputes outstanding for any "
        "section. There are no Community Schemes Ombud Service (CSOS) "
        "matters pending.",
        align="justify",
    )

    memo_heading(doc, "7. Conduct Rules — Material Items")
    paragraph(doc, "1. Pets: Permitted with trustee approval. Dogs limited to one per section. Cats permitted without numerical limit (subject to no nuisance).", indent=0)
    paragraph(doc, "2. Short-term letting: Prohibited (no Airbnb / Stayz). Minimum lease term is 6 months.", indent=0)
    paragraph(doc, "3. Renovations: Trustee approval required for any work affecting common property; quiet hours after 17:00 on weekdays and all day Sunday.", indent=0)
    paragraph(doc, "4. Smoking: Prohibited in common areas (lobby, corridors, lifts, gym).", indent=0)
    paragraph(doc, "5. Parking: Each section has a designated bay; visitor parking is limited (4 bays for 47 sections).", indent=0)

    memo_heading(doc, "8. Body Corporate Levy Clearance")
    paragraph(
        doc,
        "As of the date of this disclosure, the levies and any other "
        "amounts payable in respect of Section 802 are paid in full. "
        "The Estate of the Late R.F. van der Merwe is current. A formal "
        "clearance certificate will be issued to the Purchaser's "
        "conveyancers in due course in connection with transfer.",
        align="justify",
    )

    paragraph(doc, "\nIssued by: Trafalgar Property Management on behalf of The Crescent Body Corporate", indent=0, italic=True)
    paragraph(doc, f"Date: {date_long_sa(SeaPoint.offer_date)}", indent=0, italic=True)

    doc.save(str(output_path))


def gen_conveyancing_instruction(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "INSTRUCTION TO CONVEYANCING ATTORNEYS", size=14)
    subtitle(doc, f"Aurora Holdings Africa (Pty) Ltd — Sea Point Apartment Acquisition")
    subtitle(doc, f"Date: {date_long_sa(SeaPoint.acceptance_date)}")

    paragraph(
        doc,
        f"To:    {SeaPoint.buyer_attorney}\n"
        f"        Attention: {SeaPoint.buyer_attorney_lead}, Conveyancer",
        indent=0,
    )

    paragraph(
        doc,
        f"Dear {SeaPoint.buyer_attorney_lead.split()[0]},",
        indent=0,
    )
    paragraph(
        doc,
        f"We confirm appointment of {SeaPoint.buyer_attorney} as transfer "
        f"attorneys in connection with the acquisition by "
        f"{SeaPoint.aurora_sa_legal_name} of Section 802 The Crescent, "
        f"123 Beach Road, Sea Point.",
        align="justify",
    )

    memo_heading(doc, "Transaction Particulars")
    table = doc.add_table(rows=6, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Purchaser", SeaPoint.aurora_sa_legal_name),
        ("Seller", f"{SeaPoint.seller_name} (executor: {SeaPoint.seller_executor})"),
        ("Property", f"Section 802 The Crescent, SS 245/2010"),
        ("Purchase price", zar(SeaPoint.final_price_zar)),
        ("Target transfer", date_long_sa(SeaPoint.target_transfer_date)),
        ("Seller's attorneys", SeaPoint.seller_attorney),
    ]
    for i, (k, v) in enumerate(rows):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v

    memo_heading(doc, "Scope of Engagement")
    paragraph(doc, "1. Receive the Offer to Purchase, satisfy the suspensive conditions, and engage with the Seller's conveyancers.", indent=0)
    paragraph(doc, "2. Hold the deposit in your trust account in terms of section 26 of the Legal Practice Act, with interest accruing for the Purchaser's benefit.", indent=0)
    paragraph(doc, "3. Obtain rates clearance certificates from the City of Cape Town for the section.", indent=0)
    paragraph(doc, "4. Obtain a levy-clearance certificate from the body corporate's managing agent.", indent=0)
    paragraph(doc, "5. Obtain Master of the High Court's confirmation of the executor's authority.", indent=0)
    paragraph(doc, "6. Calculate and arrange payment of transfer duty (estimated R854,500) within 6 months of execution of the Offer.", indent=0)
    paragraph(doc, "7. Prepare deed of transfer and lodge in the Cape Town Deeds Office.", indent=0)
    paragraph(doc, "8. Procure registration of transfer and disbursement of the purchase price to the Seller.", indent=0)
    paragraph(doc, "9. Provide the Purchaser with title deeds and confirmation of registration upon completion.", indent=0)

    memo_heading(doc, "Fees")
    paragraph(
        doc,
        f"Conveyancing fees: per the Law Society Recommended Tariff for "
        f"property of this value, approximately {zar(SeaPoint.legal_fees_zar)} "
        f"(plus VAT and disbursements). Please provide a formal cost "
        f"estimate within 5 business days. Fees are payable on registration "
        f"of transfer.",
        align="justify",
    )

    memo_heading(doc, "Reporting")
    paragraph(
        doc,
        "Please provide weekly status updates to David A. Reyes, CFO of "
        "Aurora Holdings, Inc. (copying me), commencing one week after "
        "this letter and continuing through transfer registration.",
        align="justify",
    )

    paragraph(doc, "\nKind regards,", indent=0)
    paragraph(doc, "Daniel K. Ortega", indent=0, bold=True)
    paragraph(doc, "VP Strategic Development | Aurora Holdings, Inc.", indent=0)
    paragraph(doc, "On behalf of Aurora Holdings Africa (Pty) Ltd", indent=0)

    doc.save(str(output_path))


def gen_title_zoning_summary(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "TITLE DEEDS AND ZONING SUMMARY", size=14)
    subtitle(doc, "Section 802 The Crescent, 123 Beach Road, Sea Point")
    subtitle(doc, f"Prepared by: {SeaPoint.buyer_attorney}")
    subtitle(doc, f"Date: {date_long_sa(SeaPoint.offer_date)}")

    memo_heading(doc, "1. Title Deed Description")
    paragraph(doc, "Property: Section No. 802, as shown and more fully described on Sectional Plan No. SS 245/2010 in the scheme known as The Crescent in respect of the land and building situate at Sea Point, City of Cape Town, Western Cape Province, of which section the floor area according to the said Sectional Plan is 95 square metres in extent; and an undivided share in the common property in the scheme apportioned to the said section in accordance with the participation quota as endorsed on the said Sectional Plan.", align="justify", indent=0)

    paragraph(doc, "Held under: Deed of Transfer ST 14782/2014, registered on 8 May 2014.", indent=0)
    paragraph(doc, "Current registered owner: ESTATE OF THE LATE REGINALD FERDINAND VAN DER MERWE (Identity Number 4407125045088), by virtue of devolution under will dated 14 March 2018, the estate being administered by Hendrik Johannes van Schalkwyk under Letters of Executorship issued by the Master of the High Court (Cape Town) Reference 4452/2024 dated 18 February 2025.", indent=0)

    memo_heading(doc, "2. Title Deed Conditions and Endorsements")
    paragraph(doc, "1. The property is subject to the conditions set out in the sectional title rules of The Crescent Body Corporate (SS 245/2010), as amended from time to time.", indent=0)
    paragraph(doc, "2. The property is subject to a servitude of pedestrian right of way in favour of the City of Cape Town for emergency egress from the building rooftop, recorded against the common property.", indent=0)
    paragraph(doc, "3. No restrictive conditions of title affecting the use of the section have been identified. The property may be let, sold, or used as a primary or secondary residence subject to the body corporate's conduct rules and any applicable City of Cape Town By-Laws.", indent=0)
    paragraph(doc, "4. No mortgage bonds are registered against the property as at the date of this report (the previous bond was cancelled in September 2019 upon repayment).", indent=0)

    memo_heading(doc, "3. Zoning")
    paragraph(
        doc,
        "Site zoning: GR4 (General Residential Zone 4) under the City "
        "of Cape Town Municipal Planning By-Law, 2015 (as amended). The "
        "Crescent is a permitted use within the GR4 zone. There are no "
        "non-conforming use issues. The property may be used for "
        "residential purposes; commercial sub-letting (e.g., short-term "
        "rental beyond 30 days at a time) is restricted by the body "
        "corporate's conduct rules.",
        align="justify",
    )

    memo_heading(doc, "4. Building Plans")
    paragraph(
        doc,
        "Sectional plan SS 245/2010 was approved by the Surveyor General "
        "on 23 September 2010. Building plans for The Crescent were "
        "approved by the City of Cape Town Building Development "
        "Management Department under approval no. BC-2008-487-Sea-Point. "
        "There are no outstanding building-plan approvals or City of "
        "Cape Town directives against the section or the common property.",
        align="justify",
    )

    memo_heading(doc, "5. Municipal Rates and Services")
    paragraph(
        doc,
        "Municipal valuation (City of Cape Town General Valuation 2025): "
        "R7,800,000. Annual rates levied at 0.7235% of valuation: "
        "R56,433. Refuse, sewerage, and water are billed on consumption. "
        "The City has confirmed that all rates are paid in full as at "
        "30 March 2026; the rates clearance certificate will be issued "
        "in due course.",
        align="justify",
    )

    memo_heading(doc, "6. Environmental & Heritage")
    paragraph(
        doc,
        "The property is not within a Heritage Protection Overlay Zone. "
        "The building was constructed in 2012, post-dating the "
        "60-year heritage protection threshold under the National "
        "Heritage Resources Act, 1999. No environmental authorizations "
        "are required for the transfer.",
        align="justify",
    )

    memo_heading(doc, "7. Conclusion")
    paragraph(
        doc,
        "Title is good and marketable. Transfer can proceed subject to "
        "(a) Master of the High Court approval of the executor's "
        "L&D account, expected within 60 days of the Offer date; (b) "
        "issue of rates and levy clearance certificates; and (c) "
        "execution of the deed of transfer in the Deeds Office. No "
        "material title issues have been identified.",
        align="justify",
    )

    paragraph(doc, f"\n{SeaPoint.buyer_attorney_lead}, Director", indent=0, bold=True)
    paragraph(doc, f"{SeaPoint.buyer_attorney}", indent=0)
    paragraph(doc, f"Cape Town, {date_long_sa(SeaPoint.offer_date)}", indent=0, italic=True)

    doc.save(str(output_path))


def gen_transfer_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "TRANSFER MEMO — POST-CLOSING CONFIRMATION", size=13)
    subtitle(doc, f"Section 802 The Crescent — Aurora Holdings Africa (Pty) Ltd")
    subtitle(doc, f"Anticipated transfer: {date_long_sa(SeaPoint.target_transfer_date)}")

    paragraph(
        doc,
        f"This memo records the post-closing housekeeping items expected "
        f"on registration of transfer of Section 802 The Crescent into "
        f"the name of {SeaPoint.aurora_sa_legal_name}.",
        align="justify",
    )

    memo_heading(doc, "1. Documents to be Held by Aurora SA Treasury")
    paragraph(doc, "1. Original Deed of Transfer (delivered by conveyancer).", indent=0)
    paragraph(doc, "2. Sectional Plan SS 245/2010 — copy.", indent=0)
    paragraph(doc, "3. Body corporate's most recent audited financial statements.", indent=0)
    paragraph(doc, "4. Body corporate conduct rules and management rules.", indent=0)
    paragraph(doc, "5. Original signed Offer to Purchase and amendment / acceptance correspondence.", indent=0)
    paragraph(doc, "6. Rates and levy clearance certificates.", indent=0)
    paragraph(doc, "7. Transfer-day funds-flow record (deposit + balance + transfer duty + conveyancing fees).", indent=0)

    memo_heading(doc, "2. Insurance Procurement")
    paragraph(doc, "Procure contents and tenant-improvement insurance (estimated R8,500/year via FNB Insurance Brokers); confirm that buildings insurance is via the body corporate's master policy at Hollard.", indent=0)

    memo_heading(doc, "3. Body Corporate Engagement")
    paragraph(doc, "1. Provide the body corporate managing agent (Trafalgar Property Management) with Aurora SA's billing details and FICA-compliant identification documents.", indent=0)
    paragraph(doc, "2. Register Aurora SA's authorised representative for body corporate communications (proposed: Daniel K. Ortega).", indent=0)
    paragraph(doc, "3. Update Aurora SA's authorised representative for AGM voting purposes (proposed: David A. Reyes, CFO).", indent=0)

    memo_heading(doc, "4. Tenant Onboarding")
    paragraph(
        doc,
        f"Provide {SeaPoint.relocating_executive} (Regional Head, Africa) "
        f"with: (a) the body corporate's conduct rules and emergency "
        f"contact list; (b) keys, access tags, and security register "
        f"updates; (c) handover walk-through with the outgoing "
        f"caretaker (scheduled day after transfer registration).",
        align="justify",
    )

    memo_heading(doc, "5. Tax")
    paragraph(
        doc,
        "Aurora SA will record the property at acquisition cost on its "
        "fixed-asset register. The structure component (estimated 80% "
        "of cost) is depreciable over 20 years for SARS Section 13quin "
        "purposes. SARS Tax Invoice for the transfer duty paid will be "
        "filed in the Aurora SA tax records for 2026/2027 fiscal year.",
        align="justify",
    )

    paragraph(doc, "/s/ Daniel K. Ortega", indent=0, italic=True)
    paragraph(doc, "Daniel K. Ortega, VP Strategic Development", indent=0, bold=True)

    doc.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Property_Acquisition_Brief.docx", gen_property_brief),
    ("02_Comparable_Market_Analysis.xlsx", gen_cma_workbook),
    ("03_Offer_to_Purchase.docx", gen_offer_to_purchase),
    ("04_Property_Inspection_Report.docx", gen_inspection_report),
    ("05_Body_Corporate_Disclosure_Pack.docx", gen_body_corporate_disclosure),
    ("06_Conveyancing_Instruction_Letter.docx", gen_conveyancing_instruction),
    ("07_Title_Deeds_Zoning_Summary.docx", gen_title_zoning_summary),
    ("08_Transfer_Memo_Post_Closing.docx", gen_transfer_memo),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
