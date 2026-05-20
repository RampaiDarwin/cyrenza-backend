"""Closing Checklist — XLSX with all closing-day deliverables tracked."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from ..facts import Aurora, ProjectTriton, date_long


_TITLE = Font(name="Calibri", size=14, bold=True, color="1F4E78")
_HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
_HDR_FILL = PatternFill("solid", fgColor="1F4E78")
_BODY = Font(name="Calibri", size=11)
_LABEL = Font(name="Calibri", size=11, bold=True)
_SECTION_FONT = Font(name="Calibri", size=12, bold=True, color="1F4E78")
_SECTION_FILL = PatternFill("solid", fgColor="DDEBF7")
_THIN = Side(border_style="thin", color="808080")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def generate(output_path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Closing Checklist"

    ws.merge_cells("A1:F1")
    ws.cell(row=1, column=1, value="PROJECT TRITON — CLOSING CHECKLIST").font = _TITLE
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    ws.merge_cells("A2:F2")
    ws.cell(row=2, column=1, value=f"Aurora Holdings, Inc. acquisition of Polaris Materials, Inc. — Target Closing: {date_long(ProjectTriton.target_closing_date)}").font = Font(name="Calibri", size=11, italic=True)
    ws.cell(row=2, column=1).alignment = Alignment(horizontal="center")

    headers = ["#", "Item", "Responsible Party", "Status", "Date Completed", "Notes"]
    for col, text in enumerate(headers, start=1):
        c = ws.cell(row=4, column=col, value=text)
        c.font = _HDR
        c.fill = _HDR_FILL
        c.alignment = Alignment(horizontal="center", wrap_text=True)
        c.border = _BORDER

    sections = [
        ("Pre-Closing Conditions", [
            ("HSR notification filed", "Sterling Crest / Whitman Carrera", "Filed", "May 30, 2026", "30-day waiting period; expires June 29, 2026"),
            ("HSR early termination granted (if applicable)", "DOJ/FTC", "Pending", "—", "Submission requesting early termination; not granted as of LOI"),
            ("Mexican Federal Economic Competition Law notification filed", "Whitman Carrera", "Filed", "Jun 4, 2026", "30-day fast-track procedure"),
            ("Mexican antitrust clearance received", "COFECE", "Pending", "—", "Expected by July 4, 2026"),
            ("ISRA Preliminary Assessment Report filed (Edison)", "Geosyntec", "Filed", "May 12, 2026", "Awaiting NJDEP confirmation; not a closing condition per Section 7.02(a)"),
            ("Calpine Petrochemicals MSA consent received", "Polaris commercial team", "In progress", "—", "Polaris team in active discussion; closing condition"),
            ("Houston Memorial Drive lease consent received", "Polaris GC", "In progress", "—", "Awaiting landlord response; covenant rather than condition"),
            ("Stellartech JDA consent received", "Polaris GC", "Outstanding", "—", "Covenant; not closing condition"),
            ("Stockholder voting and support agreements (≥75% threshold)", "Stockholders + Stockholder Rep", "Executed at signing", "May 22, 2026", "12 stockholders / 78.4% executed at signing"),
            ("Required Stockholder Approval obtained", "Stockholder Rep", "Pending", "—", "Written consent in lieu of meeting; circulated for signature"),
        ]),
        ("Buyer Closing Deliverables", [
            ("Buyer's officer certificate (reps bring-down + covenant compliance)", "Aurora GC", "Drafted", "—", "To be signed by CEO at Closing"),
            ("Wire of Equity Value less Escrow Amount to paying agent", "Aurora Treasury", "Pending", "—", f"$417,350,000 cash"),
            ("Wire of Escrow Amount to Citibank N.A.", "Aurora Treasury", "Pending", "—", f"$24,350,000 cash"),
            ("Executed Escrow Agreement", "Aurora GC + Stockholder Rep + Citibank", "Pending", "—", "Signature pages collected morning of Closing"),
            ("Resolutions of Aurora's board approving acquisition", "Aurora GC", "Adopted", "May 21, 2026", "Adopted at May 2026 board meeting"),
            ("Aurora's good standing certificate (DE)", "DE Secretary of State", "Ordered", "—", "Expected delivery May 19, 2026"),
            ("Funds-flow memorandum (final)", "Sterling Crest + Whitman Carrera", "Pending", "—", "To be circulated 48 hours pre-Closing"),
        ]),
        ("Seller Closing Deliverables", [
            ("Stock certificates duly endorsed + stock powers", "Polaris secretary", "Drafted", "—", "Original certificates held in safe deposit; endorsed at Closing"),
            ("Officer certificate of Polaris (reps bring-down + covenants)", "Polaris GC", "Drafted", "—", "Signed by CEO + CFO at Closing"),
            ("Resignations of designated directors/officers", "Polaris GC", "In progress", "—", "Schedule 2.04(a) — 6 officers + 4 directors"),
            ("Payoff letter for Wells Fargo Senior Secured Credit Agreement", "Wells Fargo + Polaris CFO", "Drafted", "—", "Payoff amount $42,847,000 estimated; refreshed 48 hours pre-Closing"),
            ("UCC-3 termination filings (Wells Fargo collateral)", "Wells Fargo + Whitman Carrera", "Pending", "—", "To be filed concurrently with payoff wire"),
            ("Estimated Closing Statement (Working Capital, Cash, Debt)", "Polaris CFO", "Drafted", "—", "Required 5 BD pre-Closing per Section 2.05(a)"),
            ("Consents from Calpine + Houston landlord + Stellartech", "Polaris commercial team", "In progress", "—", "See Pre-Closing Conditions"),
            ("RSU cancellation acknowledgments", "Polaris GC", "In progress", "—", "187,500 unvested RSUs; aggregate cash $1.6M"),
            ("Polaris good standing certificate (TX)", "TX Secretary of State", "Ordered", "—", "Expected delivery May 19, 2026"),
            ("Polaris bring-down good standing — qualified states", "Polaris GC", "Ordered", "—", "11 qualifying jurisdictions"),
            ("Tax compliance certificate", "Brennan Voss & Co.", "Drafted", "—", "Section 1445 FIRPTA non-foreign certificate"),
            ("Spread sheet allocating Equity Value to each Stockholder pro rata", "Polaris CFO + Stockholder Rep", "Drafted", "—", "Tied to capitalization table at Schedule A"),
        ]),
        ("Insurance Items", [
            ("Tail D&O insurance policy (6-year)", "Marsh + Polaris GC", "Quoted", "—", "Liberty Mutual D&O tail; quote pending; cost approx $185K"),
            ("Reps & Warranties insurance — buyer-side policy", "AON + Sterling Crest", "Bound", "May 18, 2026", "$50M policy / 10% retention; underwriter Beazley; premium $987K"),
            ("Cyber insurance — confirmation of continued coverage", "Polaris CFO", "Confirmed", "May 8, 2026", "$10M Coalition policy; renewable annually"),
        ]),
        ("Documents to Sign at Closing", [
            ("Stock Purchase Agreement — final execution version", "Sterling Crest + Whitman Carrera", "Drafted", "—", "Final-version distribution scheduled May 21, 2026"),
            ("Escrow Agreement", "All three parties", "Drafted", "—", "Citibank counterpart received May 16, 2026"),
            ("Employment Agreement — Andre L. Petrov (CEO)", "Sterling Crest + Polaris CEO counsel", "In negotiation", "—", "2-year employment + 2-year non-compete; bonus protection"),
            ("Employment Agreement — Catherine M. Yoon (CFO)", "Sterling Crest + Polaris CFO counsel", "In negotiation", "—", "1-year transition role; retention bonus $250K"),
            ("Restrictive Covenant Agreements (top 5 sellers)", "Sterling Crest", "Drafted", "—", "3-year non-compete + non-solicit; consideration baked into pro-rata"),
            ("Officer Resignation and Release Letters", "Polaris GC", "In progress", "—", "10 individuals; format provided"),
        ]),
        ("Post-Closing Items (within 30 days)", [
            ("File HSR closing notification (within 30 days)", "Sterling Crest", "Pending", "—", "Required under HSR Act"),
            ("Update D&B / Bloomberg / S&P parent registrations", "Aurora IR", "Pending", "—", "Reflect Polaris as wholly-owned subsidiary"),
            ("Texas Comptroller — change-of-control notification (sales tax)", "Polaris finance", "Pending", "—", ""),
            ("New Jersey DEP — final ISRA filings", "Geosyntec + Whitman Carrera", "Pending", "—", "Within 90 days of Closing"),
            ("Begin 90-day post-closing working capital reconciliation", "Aurora finance", "Pending", "—", "Per Section 2.05(b)"),
            ("Goodwill valuation / purchase price allocation (PPA)", "Brennan Voss + Aurora finance", "Pending", "—", "For 1099-Form 8594 + financial reporting"),
            ("Tax election — Section 338(h)(10) (if applicable)", "Aurora tax + Brennan Voss", "Pending", "—", "Election deadline 8.5 months after Closing"),
        ]),
    ]

    row = 5
    for section_title, items in sections:
        # Section header row
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
        c = ws.cell(row=row, column=1, value=section_title)
        c.font = _SECTION_FONT
        c.fill = _SECTION_FILL
        c.alignment = Alignment(horizontal="left", indent=1)
        c.border = _BORDER
        row += 1

        for n, (item, responsible, status, completed, notes) in enumerate(items, start=1):
            ws.cell(row=row, column=1, value=n).font = _BODY
            ws.cell(row=row, column=1).alignment = Alignment(horizontal="center")
            ws.cell(row=row, column=2, value=item).font = _BODY
            ws.cell(row=row, column=2).alignment = Alignment(wrap_text=True, vertical="top")
            ws.cell(row=row, column=3, value=responsible).font = _BODY
            ws.cell(row=row, column=3).alignment = Alignment(wrap_text=True, vertical="top")
            status_cell = ws.cell(row=row, column=4, value=status)
            status_cell.font = _BODY
            status_cell.alignment = Alignment(horizontal="center")
            status_lower = status.lower()
            if "completed" in status_lower or status == "Filed" or status == "Bound" or status == "Confirmed" or "executed" in status_lower or "adopted" in status_lower:
                status_cell.fill = PatternFill("solid", fgColor="C5E0B4")
            elif "pending" in status_lower or "outstanding" in status_lower:
                status_cell.fill = PatternFill("solid", fgColor="F8CBAD")
            elif "in progress" in status_lower or "drafted" in status_lower or "in negotiation" in status_lower or "ordered" in status_lower or "quoted" in status_lower:
                status_cell.fill = PatternFill("solid", fgColor="FFE699")
            ws.cell(row=row, column=5, value=completed).font = _BODY
            ws.cell(row=row, column=5).alignment = Alignment(horizontal="center")
            ws.cell(row=row, column=6, value=notes).font = Font(name="Calibri", size=10, italic=True, color="595959")
            ws.cell(row=row, column=6).alignment = Alignment(wrap_text=True, vertical="top")
            for col in range(1, 7):
                ws.cell(row=row, column=col).border = _BORDER
            row += 1
        row += 1  # spacer between sections

    # Column widths
    widths = {"A": 5, "B": 60, "C": 28, "D": 15, "E": 16, "F": 50}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A5"
    # Repeat title rows on print
    ws.print_title_rows = "1:4"

    wb.save(str(output_path))
