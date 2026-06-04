"""Matter 17 — Aurora Residential Buyer-Side Pack (Westchester Property Search)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx

from .facts import ResidentialBuyer, date_long, usd, usd_in_millions
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    signature_block,
    subtitle,
    title,
)


def gen_buyer_brief(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "BUYER ADVISORY ENGAGEMENT BRIEF", size=14)
    subtitle(doc, f"{ResidentialBuyer.matter_name}")
    subtitle(doc, f"For: {ResidentialBuyer.relocating_executive}")

    memo_heading(doc, "Engagement Overview")
    paragraph(
        doc,
        f"Aurora Holdings has engaged {ResidentialBuyer.buyer_advisor_firm} "
        f"as exclusive buyer's broker to assist {ResidentialBuyer.relocating_executive} "
        f"with the acquisition of a primary residence in Westchester "
        f"County, New York. {ResidentialBuyer.relocating_executive} is "
        f"relocating from California to be closer to Aurora's "
        f"Wilmington, DE headquarters and the New York satellite office.",
        align="justify",
    )

    memo_heading(doc, "Buyer Profile")
    paragraph(doc, f"Name: {ResidentialBuyer.relocating_executive} (\"Buyer\")", indent=0)
    paragraph(doc, "Cash buyer; Aurora Holdings will fund 100% of purchase via private wealth management; no financing contingency required", indent=0)
    paragraph(doc, f"Target purchase price: {usd(ResidentialBuyer.budget_range_low)} - {usd(ResidentialBuyer.budget_range_high)}", indent=0)
    paragraph(doc, "Timeline: target close Q3 2026 (in conjunction with NY office establishment)", indent=0)

    memo_heading(doc, "Search Criteria")
    paragraph(doc, f"Geographic focus: {ResidentialBuyer.target_locations}", indent=0)
    paragraph(doc, f"Property type: detached single-family home", indent=0)
    paragraph(doc, f"Size: {ResidentialBuyer.target_size_sf} square feet", indent=0)
    paragraph(doc, f"Lot: {ResidentialBuyer.target_acreage} acres", indent=0)
    paragraph(doc, "Bedrooms: minimum 4 (5+ preferred)", indent=0)
    paragraph(doc, "Bathrooms: 4+ minimum", indent=0)
    paragraph(doc, "Quality of construction: Class 1 (highest); historic / architecturally significant a plus", indent=0)
    paragraph(doc, "Privacy / setting: substantial setback from road; mature trees; rural feel", indent=0)
    paragraph(doc, "Other: garage capacity for 3+ cars; office/study space; finished lower level desirable", indent=0)

    memo_heading(doc, "Search Strategy")
    paragraph(doc, "1. Active MLS search across Bedford / Pound Ridge / Chappaqua zip codes (10506, 10576, 10514).", indent=0)
    paragraph(doc, "2. Off-market network outreach: Houlihan Lawrence's senior brokers + select neighborhood listings via word-of-mouth.", indent=0)
    paragraph(doc, "3. Initial market check: ~14 active listings meeting criteria; 4-6 considered close enough for site visits.", indent=0)
    paragraph(doc, "4. Formal showings scheduled for May 1-3, 2026.", indent=0)

    memo_heading(doc, "Process")
    paragraph(doc, "1. Comparable sales analysis for each finalist property.", indent=0)
    paragraph(doc, "2. Title search and structural inspection at finalist stage.", indent=0)
    paragraph(doc, "3. Negotiation strategy aligned with Aurora's bidding-discipline framework (no auction-style competing bids; targeted offer at fair value).", indent=0)
    paragraph(doc, "4. Closing coordination with Aurora's tax, legal, and wealth-management teams.", indent=0)

    paragraph(doc, "/s/ Cynthia B. Holmgren-Reed", indent=0, italic=True)
    paragraph(doc, f"{ResidentialBuyer.buyer_advisor_lead}, Senior Vice President — Buyer's Broker", indent=0, bold=True)
    paragraph(doc, f"{ResidentialBuyer.buyer_advisor_firm}", indent=0)

    doc.save(str(output_path))


def gen_property_research_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "PROPERTY RESEARCH MEMORANDUM", size=14)
    subtitle(doc, f"{ResidentialBuyer.candidate_property_address}")
    subtitle(doc, f"List Price: {usd(ResidentialBuyer.candidate_property_list_price)}")

    memo_heading(doc, "Property Overview")
    table = doc.add_table(rows=10, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Address", ResidentialBuyer.candidate_property_address),
        ("List Price", usd(ResidentialBuyer.candidate_property_list_price)),
        ("Days on Market", "47 days (active listing)"),
        ("Size", f"{ResidentialBuyer.candidate_property_size_sf:,} sq ft above grade + 2,300 sq ft finished basement"),
        ("Bedrooms / Bathrooms", f"{ResidentialBuyer.candidate_property_bedrooms} / {ResidentialBuyer.candidate_property_bathrooms}"),
        ("Lot Size", f"{ResidentialBuyer.candidate_property_acres} acres"),
        ("Year Built", str(ResidentialBuyer.candidate_property_year_built)),
        ("Style", "Stone-and-shingle Colonial Revival; architect Mott B. Schmidt"),
        ("Property Tax", "$67,400 annual (Bedford Township assessment)"),
        ("Most Recent Sale", "$2,950,000 in 2014; previous sale $1,840,000 in 2003"),
    ]
    for i, (k, v) in enumerate(rows):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v

    memo_heading(doc, "Property Characteristics")
    paragraph(doc, "1. Architecture: 1998 stone-and-shingle Colonial Revival on 3.4 acres of mature woodland with extensive perennial gardens; 2018 renovation by architect Stewart Skolnick added master-suite addition + family room.", align="justify", indent=0)
    paragraph(doc, "2. Interior: 5 bedrooms (master + 4 guest); 5.5 baths; 2 home offices; family room; library/study; gourmet kitchen with breakfast room; formal dining; living room; finished lower level with media room + wine cellar.", indent=0)
    paragraph(doc, "3. Exterior: heated saltwater pool + spa; pool house with full bath + kitchenette; tennis court; English-style perennial gardens; 3-car attached garage + separate carriage house with 2-car garage and second-floor studio.", indent=0)
    paragraph(doc, "4. Privacy: gated entry; ~600' setback from road; surrounded by 12+ acres of conservation easement to the north and west.", indent=0)
    paragraph(doc, "5. Schools: in-district to Bedford Hills Central School District; private alternatives include Rippowam Cisqua School (PreK-9) and Hackley School (K-12) within 20-minute drive.", indent=0)

    memo_heading(doc, "Comparable Sales — Recent 12 Months")
    paragraph(doc, "1. 23 Cherry Street, Bedford NY — sold $4,150,000 March 2026 (5BR / 5BA / 6,200 SF / 2.8 acres / 1990 build). Comparable; smaller; older.", indent=0)
    paragraph(doc, "2. 89 Highland Hill Road, Bedford NY — sold $4,820,000 January 2026 (6BR / 6.5BA / 7,500 SF / 4.2 acres / 2002 build). Comparable; larger; newer.", indent=0)
    paragraph(doc, "3. 14 Pinnacle Way, Pound Ridge NY — sold $3,985,000 November 2025 (5BR / 4.5BA / 6,400 SF / 3.2 acres / 1995 build). Smaller; older; comparable.", indent=0)
    paragraph(doc, "4. 67 Stone Hill Road, Bedford NY — sold $4,550,000 August 2025 (5BR / 5.5BA / 7,100 SF / 3.8 acres / 2001 build). Comparable; slightly larger.", indent=0)
    paragraph(doc, "5. 8 Long Pond Road, Bedford NY — sold $4,200,000 June 2025 (5BR / 5BA / 6,800 SF / 3.5 acres / 1988 build). Direct comparable.", indent=0)

    memo_heading(doc, "Market Analysis")
    paragraph(doc, f"Subject property at $4,295,000 ($628/SF for 6,840 SF) is positioned above the $580-$610/SF median for Bedford comparable properties but below the $640-$680/SF range for newer construction. The asking price reflects (a) the architectural significance of the original Schmidt design; (b) the 2018 renovation; and (c) the privacy + lot size.", align="justify")
    paragraph(doc, "Days on market (47) is at the higher end of Bedford luxury market median (38 days for properties in this price range; 47-day exposure suggests motivated seller).", align="justify")

    memo_heading(doc, "Recommended Negotiation Strategy")
    paragraph(doc, f"Recommended opening offer: $4,050,000 (94.3% of asking).", indent=0, bold=True)
    paragraph(doc, "Rationale: positions Aurora's Buyer at fair-value relative to comparable sales, with room for negotiated adjustment to ~$4,150,000 final ($60K improvements credit). Initial offer messaging emphasizes Aurora's cash-buyer position, no financing contingency, and ability to close in 21 days post-acceptance.", align="justify")
    paragraph(doc, "Walk-away price: $4,250,000 (98.9% of asking; equivalent to 94 of comparable per-SF).", indent=0)
    paragraph(doc, "Alternative paths: stretch authority $4,295,000 (asking) only if (a) inspection identifies no material concerns; (b) seller accepts 14-day close; (c) seller agrees to pay all NY State transfer taxes (typically split 50/50).", indent=0)

    paragraph(doc, "/s/ Cynthia B. Holmgren-Reed", indent=0, italic=True)
    paragraph(doc, f"{ResidentialBuyer.buyer_advisor_lead}", indent=0, bold=True)
    paragraph(doc, f"{ResidentialBuyer.buyer_advisor_firm}", indent=0)

    doc.save(str(output_path))


def gen_inspection_report(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "PROPERTY INSPECTION REPORT", size=14)
    subtitle(doc, f"{ResidentialBuyer.candidate_property_address}")
    subtitle(doc, "Inspection date: May 5, 2026")
    subtitle(doc, "Conducted by: Pillar To Post Home Inspections — White Plains, NY")

    memo_heading(doc, "Inspection Summary")
    paragraph(doc, "Property is in EXCELLENT CONDITION consistent with a well-maintained 28-year-old custom Colonial. The 2018 master-suite renovation is high quality. No structural defects of material significance identified. Routine maintenance items + identified concerns total approximately $185,000 over the next 5 years; this is normal for a luxury property of this age and complexity.", align="justify")

    memo_heading(doc, "Section-by-Section Findings")
    findings = [
        ("Structure & Foundation", "EXCELLENT. Stone foundation in good order; minor settlement crack at NW corner of basement walls (cosmetic only); no signs of moisture intrusion. Engineered I-beam framing visible at addition (2018) is well-installed."),
        ("Roof & Exterior", "EXCELLENT. Cedar shingle roof installed 2014; remaining serviceable life estimated 8-12 years. Stone exterior: weathered but fully intact; minor mortar repair recommended at one chimney ($1,800)."),
        ("HVAC", "GOOD. Three furnaces (2010, 2015, 2020) in good order. Two AC units (2018, 2021). Boiler for radiator heat (1998 — original) is at end of useful life; replacement recommended within 24 months ($28,000)."),
        ("Plumbing", "GOOD. Mixed copper + PEX; no leaks identified; water pressure adequate. Two hot water heaters (2018, 2021) — one nearing end of life ($3,400 replacement budget)."),
        ("Electrical", "EXCELLENT. 400-amp main service panel with full SquareD QO breakers; 60-amp sub-panel for pool house. Recent updates evident throughout."),
        ("Kitchen", "EXCELLENT. 2018 renovation — high-quality cabinetry, granite + soapstone counters, top-tier appliances (Wolf, Sub-Zero, Bosch); functional condition."),
        ("Bathrooms", "EXCELLENT (5 of 5.5). Master bath has marble surfaces in excellent condition. Guest baths (4) are well-maintained but original (1998); aesthetic refresh recommended over time ($35,000-$50,000 across 2-3 baths if/when desired)."),
        ("Pool & Pool House", "GOOD. Pool was inspected (drained for service); structure sound; pump + heater replaced 2022; recommended retiling at waterline within 24 months ($18,000)."),
        ("Tennis Court", "FAIR. Surface is original (1998); recommend resurfacing within 36 months ($24,000)."),
        ("Basement / Lower Level", "GOOD. Finished basement in excellent decorative condition; minor moisture in unfinished mechanical room corner (no active leak; recommend dehumidifier improvement)."),
        ("Carriage House / Studio", "GOOD. 2014 renovation; full bath + kitchen; suitable for guest cottage or office use."),
        ("Land + Hardscape", "EXCELLENT. Mature trees + perennial gardens; some routine tree removal recommended (3 dead/dying trees identified; estimated $8,000)."),
    ]
    for area, finding in findings:
        paragraph(doc, area, indent=0, bold=True)
        paragraph(doc, finding, align="justify")

    memo_heading(doc, "Identified Material Concerns")
    paragraph(doc, "1. Boiler replacement within 24 months: $28,000.", indent=0)
    paragraph(doc, "2. Pool tile + retiling within 24 months: $18,000.", indent=0)
    paragraph(doc, "3. Tennis court resurfacing within 36 months: $24,000.", indent=0)
    paragraph(doc, "4. Tree removal (3 trees + general arborist consult): $12,000.", indent=0)
    paragraph(doc, "5. Hot water heater replacement (1 of 2): $3,400.", indent=0)
    paragraph(doc, "6. Chimney mortar repair: $1,800.", indent=0)
    paragraph(doc, "Subtotal recommended within 36 months: $87,200.", indent=0, bold=True)

    paragraph(doc, "Optional items (Buyer's discretion):", indent=0, italic=True)
    paragraph(doc, "1. Aesthetic refresh of guest bathrooms: $35,000-$50,000.", indent=0)
    paragraph(doc, "2. Smart-home automation upgrade: $25,000-$45,000.", indent=0)

    memo_heading(doc, "Inspector's Conclusion")
    paragraph(doc, "Property is well-maintained; no material defects warranting termination of the transaction. Recommended remediation items are typical for a luxury property of this age and complexity. Buyer should budget approximately $90,000-$130,000 for routine maintenance + identified items over 36 months.", align="justify")

    paragraph(doc, "/s/ Marcus T. Linville, ASHI Certified Inspector", indent=0, italic=True)
    paragraph(doc, "Pillar To Post Home Inspections", indent=0, bold=True)

    doc.save(str(output_path))


def gen_title_commitment(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "TITLE COMMITMENT EXCERPT", size=13)
    subtitle(doc, f"For: {ResidentialBuyer.candidate_property_address}")
    subtitle(doc, "Issued by: Stewart Title Insurance Company")
    subtitle(doc, "Order No. 12-2026-WC-04287")

    memo_heading(doc, "Schedule A — Insured")
    paragraph(doc, f"Proposed Insured: {ResidentialBuyer.relocating_executive} or his nominee", indent=0)

    memo_heading(doc, "Schedule A — Property")
    paragraph(doc, f"Premises: {ResidentialBuyer.candidate_property_address}", indent=0)
    paragraph(doc, "Town of Bedford, Westchester County, State of New York", indent=0)
    paragraph(doc, "Tax Map ID: Section 38, Block 41, Lot 14.4 (Map Reference)", indent=0)
    paragraph(doc, f"Property described as: {ResidentialBuyer.candidate_property_acres} acres of land with improvements thereon, more particularly described in the legal description attached as Exhibit 1.", indent=0)

    memo_heading(doc, "Schedule B — Title Defects (None of Material Concern)")
    paragraph(doc, "1. Standard exceptions for taxes accruing after the date of policy.", indent=0)
    paragraph(doc, "2. Standard exceptions for matters that would be disclosed by an accurate survey.", indent=0)
    paragraph(doc, "3. Public utility easements as shown on filed map; recorded August 2, 1998 (Liber 8412 Page 234).", indent=0)
    paragraph(doc, "4. Conservation easement granted to Westchester Land Trust; recorded September 14, 2014 (Liber 11247 Page 089) — affects northern 0.6 acres of lot, prohibiting future construction in the easement area but does not prevent normal residential use of the property.", indent=0)
    paragraph(doc, "5. Bedford-Pound Ridge Highway right-of-way along the south boundary, recorded 1922 (Liber 1842 Page 17).", indent=0)
    paragraph(doc, "6. Restrictive covenants pertaining to subdivision \"Bedford Hills Estates\" — recorded 1956 (Liber 4128 Page 412); restricts use to single-family residential and prescribes minimum setback requirements (which the existing residence satisfies).", indent=0)

    memo_heading(doc, "Schedule B — Mortgages and Liens")
    paragraph(doc, "1. Mortgage from Sellers to Wells Fargo Bank, N.A., recorded September 14, 2014 (Liber 11247 Page 091); current balance approximately $1,420,000; will be released at closing pursuant to payoff letter.", indent=0)
    paragraph(doc, "2. No other liens, judgments, or encumbrances of record.", indent=0)

    memo_heading(doc, "Title Commitment Summary")
    paragraph(doc, "Title Insurance Limit: $4,295,000 (matches purchase price).", indent=0)
    paragraph(doc, "Premium Quote: $13,500 (one-time, at closing).", indent=0)
    paragraph(doc, "Closing Date Target: June 14, 2026.", indent=0)
    paragraph(doc, "Conclusion: Title is good and marketable subject to (a) payoff of the existing Wells Fargo mortgage; (b) Buyer's acceptance of the recorded conservation easement (which is location-specific and does not restrict the existing residence); (c) standard closing conditions.", align="justify")

    paragraph(doc, "/s/ Robert J. Whitfield, Sr. (no relation), Sr. Title Examiner", indent=0, italic=True)
    paragraph(doc, "Stewart Title Insurance Company", indent=0, bold=True)

    doc.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Buyer_Advisory_Engagement_Brief.docx", gen_buyer_brief),
    ("02_Property_Research_Memorandum.docx", gen_property_research_memo),
    ("03_Property_Inspection_Report.docx", gen_inspection_report),
    ("04_Title_Commitment_Excerpt.docx", gen_title_commitment),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
