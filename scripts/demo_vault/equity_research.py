"""Matter 12 — Equity Research Coverage on RPM International."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .facts import EquityResearch, date_long, usd, usd_in_millions
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    subtitle,
    title,
)


def gen_initiation_report(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "INITIATION OF COVERAGE", size=14)
    subtitle(doc, f"{EquityResearch.target_company} ({EquityResearch.target_ticker})")
    subtitle(doc, f"Specialty Industrial Coatings & Sealants")
    subtitle(doc, f"Aurora Capital Strategy — {date_long(EquityResearch.coverage_initiation_date)}")

    paragraph(doc, f"RATING: {EquityResearch.rating}", indent=0, bold=True)
    paragraph(doc, f"Target Price: ${EquityResearch.target_price:.2f}", indent=0, bold=True)
    paragraph(doc, f"Current Price: ${EquityResearch.current_price:.2f}", indent=0)
    paragraph(doc, f"Implied Upside: {(EquityResearch.target_price / EquityResearch.current_price - 1) * 100:.1f}%", indent=0)
    paragraph(doc, f"Market Cap: {usd_in_millions(EquityResearch.target_market_cap)}", indent=0)

    memo_heading(doc, "Investment Thesis")
    paragraph(
        doc,
        f"We initiate coverage on {EquityResearch.target_company} with a "
        f"BUY rating and ${EquityResearch.target_price:.2f} target price, "
        f"implying {(EquityResearch.target_price / EquityResearch.current_price - 1) * 100:.1f}% "
        f"upside. RPM is a strategically positioned specialty industrial "
        f"coatings and sealants pure-play with structural advantages in "
        f"the higher-margin segments of its end markets, including "
        f"infrastructure, residential repair-and-remodel, and industrial "
        f"protective coatings. Our thesis: (1) margin expansion from MAP "
        f"3025 productivity initiatives still has 100-150bp of upside; "
        f"(2) Stonhard, Tremco, and Carboline brands have pricing power "
        f"the market under-appreciates; (3) M&A optionality provides "
        f"additional upside given RPM's disciplined acquisition track "
        f"record; (4) free cash flow conversion is improving and "
        f"supports continued shareholder returns.",
        align="justify",
    )

    memo_heading(doc, "Company Overview")
    paragraph(
        doc,
        f"{EquityResearch.target_company} is a Medina, Ohio-based "
        f"specialty industrial coatings, sealants, and building-products "
        f"manufacturer with FY{EquityResearch.target_fiscal_year_end} "
        f"revenue of {usd_in_millions(EquityResearch.target_recent_revenue)} "
        f"and EBITDA margins of {EquityResearch.target_recent_ebitda_margin}%. "
        f"Operating segments: (1) Construction Products Group ($2.5B revenue) "
        f"— Tremco, Carboline, illbruck, Sika acquired assets; (2) Performance "
        f"Coatings Group ($1.5B revenue) — Stonhard, Carboline industrial; "
        f"(3) Consumer Group ($2.5B revenue) — Rust-Oleum, Day-Glo, Modern "
        f"Masters; (4) Specialty Products Group ($0.8B revenue) — Restore-A-Deck, "
        f"DAP, Sail-Bright. The Company's portfolio strategy emphasizes "
        f"technically-differentiated specialty products in serviced "
        f"end markets where intellectual property and customer-specific "
        f"qualifications create defensible margins.",
        align="justify",
    )

    memo_heading(doc, "Key Investment Highlights")
    paragraph(doc, "1. Margin expansion runway from MAP 2025/MAP 3025 productivity initiatives — incremental 100-150bp possible through 2027.", indent=0)
    paragraph(doc, "2. Pricing power in specialty coatings — RPM's IP-protected products in Stonhard, Carboline, and Tremco brands command 20-30% gross margin premium versus volume-paint segments.", indent=0)
    paragraph(doc, "3. M&A optionality — RPM has consistently demonstrated bolt-on discipline; we model continued $200-300M annual M&A spend.", indent=0)
    paragraph(doc, "4. Free cash flow conversion improving from 75% to ~90% by FY2028 as working-capital efficiency improves.", indent=0)

    memo_heading(doc, "Risks")
    paragraph(doc, "1. Construction-sector cyclicality — RPM is sensitive to housing-starts and non-residential construction cycles.", indent=0)
    paragraph(doc, "2. Raw-material cost volatility (TiO2, polymers, solvents); pass-through is generally effective but with 1-2 quarter lag.", indent=0)
    paragraph(doc, "3. M&A integration risk — recent Sika/Mascotech transactions have been small but not without challenges.", indent=0)
    paragraph(doc, "4. Tariff exposure — international sourcing represents ~25% of COGS; trade policy changes could pressure margins.", indent=0)

    memo_heading(doc, "Valuation")
    paragraph(doc, f"Our target price of ${EquityResearch.target_price:.2f} is derived from a sum-of-the-parts valuation applying segment-specific EV/EBITDA multiples (CPG 13.0x; PCG 15.0x; CG 11.0x; SPG 12.0x; aggregate 12.4x), discounted modestly to peer-group median (Akzo, Sherwin-Williams, PPG average 14.5x). Our target implies 2027E EV/EBITDA of approximately 12.4x — in line with the 5-year historical average for RPM and below peer median.", align="justify")

    paragraph(doc, "/s/ Iris H. Nakamoto, CFA", indent=0, italic=True)
    paragraph(doc, f"{EquityResearch.research_analyst}", indent=0, bold=True)
    paragraph(doc, "Aurora Capital Strategy — Industrials Coverage", indent=0)

    doc.save(str(output_path))


def gen_peer_comp_workbook(output_path: Path) -> None:
    """Peer-set comparable companies analysis."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Peer Comps"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=10)
    CURRENCY = '"$"#,##0'

    ws.merge_cells("A1:I1")
    ws.cell(row=1, column=1, value=f"PEER COMPARABLES — SPECIALTY INDUSTRIAL COATINGS").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")
    ws.merge_cells("A2:I2")
    ws.cell(row=2, column=1, value=f"Last twelve months ended Q4 2025; pricing as of {date_long(EquityResearch.coverage_initiation_date)}").font = Font(name="Calibri", size=10, italic=True)

    headers = ["Company", "Ticker", "Market Cap (B)", "Revenue (B)", "EBITDA (B)", "EBITDA Margin", "EV/EBITDA", "P/E (Fwd)", "Div Yield"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL

    peers = [
        ("RPM International (subject)", "RPM", 14.7, 7.36, 0.987, 13.4, 14.6, 22.4, 1.7),
        ("PPG Industries", "PPG", 32.5, 18.25, 3.020, 16.5, 13.4, 19.8, 2.1),
        ("Sherwin-Williams", "SHW", 81.2, 22.62, 4.480, 19.8, 17.4, 23.2, 0.9),
        ("Axalta Coating Systems", "AXTA", 7.8, 5.08, 0.798, 15.7, 12.6, 17.4, 0.0),
        ("Akzo Nobel", "AKZA.AS", 18.4, 11.34, 1.620, 14.3, 12.8, 17.1, 3.1),
        ("Nippon Paint Holdings", "4612.T", 23.8, 11.16, 1.700, 15.2, 14.5, 18.7, 1.4),
        ("Asian Paints", "ASIANPAINT.NS", 28.4, 4.32, 0.785, 18.2, 19.4, 28.1, 1.3),
        ("Hempel A/S (private)", "—", "n/a", 2.18, 0.305, 14.0, "n/a", "n/a", "n/a"),
        ("PEER MEDIAN (excl. subject)", "", None, None, None, None, None, None, None),
        ("PEER MEAN (excl. subject)", "", None, None, None, None, None, None, None),
        ("RPM vs Peer Median", "", None, None, None, None, None, None, None),
    ]
    median_metrics = []
    for i, peer in enumerate(peers, start=5):
        for j, v in enumerate(peer, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = LBL if "MEDIAN" in str(peer[0]) or "MEAN" in str(peer[0]) or "vs" in str(peer[0]) else BODY
            if j in (3, 4, 5) and isinstance(v, (int, float)):
                cell.number_format = '"$"#,##0.00"B"'

    # Median formulas (excluding subject row 5 and aggregates)
    median_row = 5 + 8
    mean_row = median_row + 1
    diff_row = mean_row + 1
    for col_idx in [3, 4, 5, 6, 7, 8, 9]:
        col = get_column_letter(col_idx)
        # Median of peer rows 6-12 (PPG through Hempel)
        ws.cell(row=median_row, column=col_idx, value=f"=MEDIAN({col}6:{col}12)")
        ws.cell(row=median_row, column=col_idx).font = LBL
        ws.cell(row=median_row, column=col_idx).fill = PatternFill("solid", fgColor="DDEBF7")
        ws.cell(row=mean_row, column=col_idx, value=f"=AVERAGE({col}6:{col}12)")
        ws.cell(row=mean_row, column=col_idx).font = LBL
        ws.cell(row=diff_row, column=col_idx, value=f"={col}5-{col}{median_row}")
        ws.cell(row=diff_row, column=col_idx).font = Font(name="Calibri", size=11, italic=True)

    widths = [32, 14, 14, 14, 14, 14, 12, 12, 12]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "B5"

    wb.save(str(output_path))


def gen_dcf_model_summary(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "DCF MODEL SUMMARY", size=14)
    subtitle(doc, f"{EquityResearch.target_company} — Discounted Cash Flow Valuation")

    memo_heading(doc, "DCF Output")
    table = doc.add_table(rows=8, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("DCF Valuation Date", "May 2026"),
        ("Forecast Horizon", "FY2026E - FY2030E (5-year explicit period)"),
        ("Terminal Growth Rate", "2.5%"),
        ("Terminal Method", "Perpetuity growth"),
        ("WACC", "8.5%"),
        ("Risk-Free Rate", "4.20% (10-year Treasury)"),
        ("Equity Risk Premium", "5.0%"),
        ("DCF-Implied Equity Value", "$143.40 per share"),
    ]
    for i, (k, v) in enumerate(rows):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v

    memo_heading(doc, "Operational Assumptions (5-Year Explicit Period)")
    paragraph(doc, "Revenue growth: FY26E 4.5%; FY27E 5.0%; FY28E 5.5%; FY29E 5.0%; FY30E 4.5%. Aggregate 5-year CAGR: 4.9%.", indent=0)
    paragraph(doc, "EBITDA margin: FY26E 13.6% (from 13.4% LTM); expanding to FY30E 14.8% via MAP 3025 productivity (110bp aggregate margin uplift).", indent=0)
    paragraph(doc, "Capex / sales: 2.8% steady-state.", indent=0)
    paragraph(doc, "Working-capital % of sales: 10.5% (declining from 11.5% — improvement opportunity).", indent=0)
    paragraph(doc, "Tax rate: 23.5% (federal + state effective).", indent=0)

    memo_heading(doc, "Sensitivity Analysis")
    paragraph(doc, "DCF-implied price sensitivity:", indent=0)
    paragraph(doc, "WACC -100bp / +50bp terminal growth: $156.80 (+9.4%)", indent=0)
    paragraph(doc, "Base case: $143.40", indent=0)
    paragraph(doc, "WACC +100bp / -50bp terminal growth: $128.10 (-10.7%)", indent=0)

    paragraph(doc, "/s/ Levi M. Donovan", indent=0, italic=True)
    paragraph(doc, f"{EquityResearch.research_associate}", indent=0, bold=True)

    doc.save(str(output_path))


def gen_thesis_blast_email(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)

    title(doc, "RESEARCH BLAST — INITIATION OF COVERAGE", size=12)
    subtitle(doc, f"From: Aurora Capital Strategy")
    subtitle(doc, f"{date_long(EquityResearch.coverage_initiation_date)}")

    paragraph(doc, f"Subject: {EquityResearch.target_company} ({EquityResearch.target_ticker}): Initiate BUY, ${EquityResearch.target_price:.2f} TP — Specialty Coatings Pure-Play with Margin Runway", indent=0, bold=True)

    paragraph(doc, f"\nDear Aurora institutional clients,", indent=0)
    paragraph(
        doc,
        f"We are pleased to initiate coverage of "
        f"{EquityResearch.target_company} ({EquityResearch.target_ticker}) "
        f"with a BUY rating and a ${EquityResearch.target_price:.2f} 12-month target price, "
        f"implying approximately {(EquityResearch.target_price / EquityResearch.current_price - 1) * 100:.0f}% upside from current levels. RPM is a "
        f"strategically positioned specialty coatings pure-play with a defensible "
        f"portfolio and meaningful operational runway under MAP 3025.",
        align="justify",
    )

    memo_heading(doc, "Three Reasons We Like RPM Now")
    paragraph(doc, "1. Margin Expansion Continues — MAP 3025 productivity initiatives are 18 months old and have ~100-150bp of incremental margin upside through 2027E. Recent Q3 print confirmed early-stage benefits.", indent=0, align="justify")
    paragraph(doc, "2. Pricing Power Is Underappreciated — RPM's specialty product portfolio (Stonhard, Tremco, Carboline) has IP-protected, technically-qualified positions that the market under-credits. Our channel checks indicate 2-3% sustainable annual price increases.", indent=0, align="justify")
    paragraph(doc, "3. M&A Optionality — RPM's bolt-on M&A track record is 25+ years deep with consistent execution. We model $250M annual M&A spend at 1.5x revenue / 8x EBITDA pricing, accreting EPS by 1-2% annually.", indent=0, align="justify")

    memo_heading(doc, "Catalysts to Watch")
    paragraph(doc, "1. F4Q26 print (mid-July 2026): MAP 3025 contribution incremental to gross margin.", indent=0)
    paragraph(doc, "2. Investor Day (estimated September 2026): updated 5-year financial framework.", indent=0)
    paragraph(doc, "3. Hot weather of Q3 typical for housing-renovation demand peaks.", indent=0)

    paragraph(doc, "\nFull initiation report (28 pages) attached. Discussion welcome — please reach out.", align="justify")
    paragraph(doc, "/s/ Iris H. Nakamoto, CFA — Senior Analyst", indent=0, italic=True)
    paragraph(doc, "/s/ Levi M. Donovan — Associate", indent=0, italic=True)
    paragraph(doc, "Aurora Capital Strategy", indent=0, bold=True)

    doc.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_RPM_Initiation_of_Coverage.docx", gen_initiation_report),
    ("02_Peer_Comps_Workbook.xlsx", gen_peer_comp_workbook),
    ("03_DCF_Model_Summary.docx", gen_dcf_model_summary),
    ("04_Research_Blast_Email.docx", gen_thesis_blast_email),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
