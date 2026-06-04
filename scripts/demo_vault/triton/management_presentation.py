"""Management Presentation Notes — CIM-style narrative excerpt."""

from __future__ import annotations

from pathlib import Path

import docx

from ..facts import Aurora, ProjectTriton, date_long, usd_in_millions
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

    title(doc, "PROJECT TRITON")
    subtitle(doc, "Confidential Information Memorandum — Excerpts")
    subtitle(doc, "Management Presentation Notes")
    subtitle(doc, f"Prepared by Halberd Securities, LLC for {ProjectTriton.target_legal_name}")
    subtitle(doc, "March 2026")

    paragraph(doc, "STRICTLY CONFIDENTIAL — DISTRIBUTION RESTRICTED TO PRE-QUALIFIED PROSPECTIVE PURCHASERS UNDER NDA", indent=0, bold=True, align="center")

    page_break(doc)

    memo_heading(doc, "Executive Summary", level=1)
    paragraph(
        doc,
        f"{ProjectTriton.target_legal_name} (\"Polaris\" or the \"Company\") "
        f"is a leading independent manufacturer of specialty industrial "
        f"coatings and adhesives serving the building products, marine, "
        f"aerospace, and heavy-equipment end markets. Founded in 2003 and "
        f"headquartered in {ProjectTriton.target_hq_address.split(',')[1].strip() + ', ' + ProjectTriton.target_hq_address.split(',')[2].strip()}, "
        f"the Company operates two integrated manufacturing facilities "
        f"(Houston, Texas and Monterrey, Mexico) and three regional "
        f"distribution centers (Edison, NJ; Riverside, CA; Atlanta, GA), "
        f"and serves over 1,400 active customer accounts across North "
        f"America.",
        align="justify",
    )

    paragraph(
        doc,
        f"For the fiscal year ended December 31, 2025, Polaris generated "
        f"{usd_in_millions(ProjectTriton.target_revenue_fy2025)} of revenue "
        f"and {usd_in_millions(ProjectTriton.target_ebitda_fy2025)} of "
        f"Adjusted EBITDA, representing a "
        f"{ProjectTriton.target_ebitda_margin}% Adjusted EBITDA margin and "
        f"three-year revenue growth at an 8.6% CAGR. The Company has "
        f"delivered eight consecutive years of revenue and EBITDA growth, "
        f"with margin expansion of approximately 240 basis points over the "
        f"period through a combination of vertical integration of resin "
        f"compounding (completed in 2022), automation of the Houston "
        f"finishing line (2023), and disciplined SG&A management.",
        align="justify",
    )

    memo_heading(doc, "Investment Highlights", level=2)
    for ih in [
        "1.  Specialty positioning in attractive end markets. The Company's "
        "products are technical, specification-driven, and qualified into "
        "specific customer applications — creating high switching costs "
        "and a sticky customer base. Top 10 customer relationships average "
        "11 years in duration, with a 96.4% revenue retention rate over "
        "the trailing five-year period.",
        "2.  Defensible margin profile. The Company's 18.4% Adjusted EBITDA "
        "margin compares favorably to specialty-chemicals peers (industry "
        "median 13–16%) and reflects (a) value-added formulation work, "
        "(b) limited commodity raw-material pass-through risk due to "
        "indexed pricing on top-25 accounts, and (c) the Monterrey plant's "
        "cost advantage on labor-intensive product lines.",
        "3.  Diversified revenue base. No customer represents more than "
        "15.0% of FY 2025 revenue (Calpine Petrochemicals, Inc. at 15.0%), "
        "and the top 10 customers represent 60.6% of revenue. The Company "
        "has limited exposure to any single end market: building products "
        "(31% of FY 2025 revenue), marine (24%), aerospace (16%), heavy "
        "equipment (15%), and other industrial (14%).",
        "4.  Capital-efficient growth. The Company has invested $42.2 "
        "million in capital expenditures over the past three years "
        "(approximately 5% of revenue), primarily in capacity expansion "
        "and automation. Maintenance capex represents approximately 2.5% "
        "of revenue.",
        "5.  Experienced management team with proven operating track "
        "record. The CEO, CFO, and four-of-five direct reports have an "
        "average tenure of 11 years with the Company; the operating team "
        "has navigated multiple commodity cycles, the COVID-19 disruption, "
        "and the 2023 plant consolidation without revenue or margin "
        "compression.",
        "6.  Multiple paths to value creation under new ownership. "
        "Identified opportunities include: (a) M&A roll-up of regional "
        "specialty-coatings competitors at attractive multiples; (b) "
        "geographic expansion into the Pacific Northwest and Southeast "
        "US; (c) penetration of adjacent end markets (transportation OEM, "
        "renewable energy infrastructure); (d) revenue uplift from "
        "cross-selling adhesives into the existing coatings customer base.",
    ]:
        paragraph(doc, ih, align="justify", indent=0.25)

    page_break(doc)

    memo_heading(doc, "Industry Overview", level=1)
    paragraph(
        doc,
        "The U.S. specialty industrial coatings market is estimated at "
        "approximately $11.4 billion (2025), growing at approximately 4.2% "
        "CAGR (2020-2025) and projected to grow at 4.5–5.5% over the next "
        "five years driven by infrastructure investment (IIJA-funded "
        "projects driving heavy-equipment and bridge-coating demand), "
        "marine fleet refurbishment, and aerospace MRO. The industrial "
        "adhesives market is approximately $7.8 billion, growing at "
        "5.0–6.0% CAGR.",
        align="justify",
    )
    paragraph(
        doc,
        "The market is fragmented at the specialty end. National coatings "
        "companies (PPG, Sherwin-Williams, Axalta) dominate commodity and "
        "high-volume architectural segments but are less competitive in "
        "small-batch specialty applications where Polaris excels. Polaris's "
        "principal competitors in its core segments are independent "
        "specialty manufacturers — Carpenter Industrial Coatings, Vexcon "
        "Chemicals, North American Coatings, Inc. — most of which are "
        "private and sub-$200M in revenue.",
        align="justify",
    )

    memo_heading(doc, "Financial Summary", level=2)
    paragraph(
        doc,
        "Three-year financial summary (FY 2023 — FY 2025; $ millions):",
        indent=0,
    )
    table = doc.add_table(rows=5, cols=4)
    table.style = "Light Grid Accent 1"
    hdr = table.rows[0].cells
    for i, h in enumerate(["", "FY 2023", "FY 2024", "FY 2025"]):
        hdr[i].text = h
    rows = [
        ("Revenue", "$251.3", "$264.7", "$283.4"),
        ("Adj. EBITDA", "$43.7", "$48.6", "$52.1"),
        ("Adj. EBITDA Margin", "17.4%", "18.4%", "18.4%"),
        ("Capex", "$12.4", "$13.8", "$15.0"),
    ]
    for i, (label, *vals) in enumerate(rows, start=1):
        cells = table.rows[i].cells
        cells[0].text = label
        for j, v in enumerate(vals, start=1):
            cells[j].text = v

    paragraph(doc, "", indent=0)
    paragraph(
        doc,
        "Revenue growth has been driven by (a) volume increases on existing "
        "customer accounts (particularly Calpine Petrochemicals and Western "
        "Industrial Coatings), (b) net new customer wins averaging "
        "approximately 75 accounts per year over the past three years, "
        "and (c) selective price increases of 2.0–3.5% per annum across "
        "the portfolio. The Company's pricing-to-cost recovery on key raw "
        "materials (epoxy resin, polymer feedstock) has remained above "
        "100% through the period.",
        align="justify",
    )

    memo_heading(doc, "Process Timeline", level=2)
    paragraph(
        doc,
        "Halberd Securities, LLC is conducting a structured auction "
        "process on behalf of the Company. Key milestones are anticipated "
        "as follows: Round 1 indications of interest due February 28, "
        "2026 (received and evaluated). Round 2 management presentations "
        "concluded April 18, 2026. Final round bids requested by May 12, "
        "2026. Definitive agreement targeted for execution by May 22, "
        "2026, with closing expected in Q3 2026 subject to regulatory "
        "approval.",
        align="justify",
    )

    paragraph(
        doc,
        "The Company has retained Whitman Carrera & Bains LLP as legal "
        "counsel for the transaction and has engaged Brennan Voss & Co., "
        "LLP for any seller-side reps-and-warranties insurance "
        "underwriting due diligence.",
        align="justify",
    )

    doc.save(str(output_path))
