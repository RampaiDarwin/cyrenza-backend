"""Matter 4 — Aurora FY2026 Q3 SOX 404 Audit.

7 documents: engagement letter, process narrative + walkthrough memo,
control matrix (XLSX), sample testing results (XLSX), deficiency
report, internal-controls assessment memo, management response. Aurora's
Q3 SOX cycle deep-dive on Revenue Recognition (ASC 606).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .facts import Auditor, Aurora, SoxAudit, date_long, usd
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    signature_block,
    subtitle,
    title,
)


def gen_engagement_letter(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "INTERNAL AUDIT ENGAGEMENT LETTER", size=14)
    subtitle(doc, f"{SoxAudit.matter_name}")
    subtitle(doc, f"Engagement period: July 1 – December 31, 2026")

    paragraph(
        doc,
        f"To: {SoxAudit.aurora_chief_audit_executive}\n"
        f"Chief Audit Executive\n"
        f"{Aurora.legal_name}\n"
        f"{Aurora.hq_address}",
        indent=0,
    )
    paragraph(doc, f"\nDate: {date_long(date(2026, 6, 30))}", indent=0)
    paragraph(doc, f"\nDear {SoxAudit.aurora_chief_audit_executive.split()[0]},", indent=0)
    paragraph(
        doc,
        f"This letter confirms the engagement of {SoxAudit.auditor_firm} "
        f"as the external auditor responsible for performing integrated "
        f"audit procedures of {Aurora.legal_name}'s consolidated "
        f"financial statements and internal control over financial "
        f"reporting (\"ICFR\") for the fiscal year ending "
        f"{Aurora.fiscal_year_end} 2026. This includes the Q3 SOX 404 "
        f"interim cycle covering the {SoxAudit.audit_period}, with "
        f"interim walkthroughs and testing scheduled during "
        f"{SoxAudit.walkthrough_date_range}.",
        align="justify",
    )

    memo_heading(doc, "1. Scope of Q3 Engagement")
    paragraph(doc, f"Primary process scope: {SoxAudit.primary_process}.", indent=0)
    paragraph(doc, f"Secondary processes: {SoxAudit.secondary_processes}.", indent=0)
    paragraph(doc, f"Engagement personnel: {SoxAudit.auditor_partner} (Engagement Partner); {SoxAudit.auditor_senior_manager} (Senior Manager); {SoxAudit.auditor_in_charge} (Audit-in-Charge); supporting staff to be confirmed.", indent=0)

    memo_heading(doc, "2. Walkthrough + Testing Approach")
    paragraph(doc, "1. Walkthroughs of revenue-recognition cycle (order capture in Salesforce → contract execution → fulfilment confirmation in Oracle Fusion → revenue recognition).", indent=0)
    paragraph(doc, "2. Sample testing of operating effectiveness for the 14 key controls in scope (statistical attribute sampling per AICPA guide, sample sizes 25-60 depending on control frequency and population).", indent=0)
    paragraph(doc, "3. ITGC walkthroughs over Oracle Fusion (access provisioning, change management, computer operations, program development).", indent=0)
    paragraph(doc, "4. Period-end financial reporting close — observation of monthly close cycle (October 2026), including journal-entry approval, account reconciliation, and management review.", indent=0)
    paragraph(doc, "5. Identification of in-scope significant accounts: revenue, accounts receivable, deferred revenue, sales returns reserve.", indent=0)

    memo_heading(doc, "3. Coordination with Internal Audit")
    paragraph(
        doc,
        f"Per the integrated audit framework, the engagement team will "
        f"coordinate with Aurora's internal audit function "
        f"({SoxAudit.aurora_internal_audit_director}, Director) to "
        f"leverage internal audit's testing where reliance is "
        f"appropriate. Specifically, the engagement team will rely on "
        f"internal audit's quarterly testing of access-provisioning "
        f"and reconciliation controls, subject to re-performance of a "
        f"sample of internal audit's work and assessment of competence "
        f"and objectivity.",
        align="justify",
    )

    memo_heading(doc, "4. Communications + Reporting")
    paragraph(doc, "1. Weekly status calls during walkthrough period.", indent=0)
    paragraph(doc, "2. Interim deliverables: walkthrough memos, control matrix, preliminary deficiency report.", indent=0)
    paragraph(doc, "3. Final Q3 deliverables: Internal Controls Assessment Memo (deliver no later than 30 days after walkthrough completion).", indent=0)
    paragraph(doc, "4. Audit Committee reporting at the November 2026 board meeting.", indent=0)

    memo_heading(doc, "5. Fees")
    paragraph(doc, "Q3 cycle fee: $187,500 (fixed). Out-of-pocket disbursements at cost. Any scope expansion will be discussed in advance and approved by the Audit Committee Chair.", indent=0)

    paragraph(doc, "/s/ Thomas D. Sutherland", indent=0, italic=True)
    paragraph(doc, f"{SoxAudit.auditor_partner}", indent=0, bold=True)
    paragraph(doc, "Engagement Partner — Audit & Assurance", indent=0)
    paragraph(doc, f"{SoxAudit.auditor_firm}", indent=0)

    doc.save(str(output_path))


def gen_process_narrative(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "PROCESS NARRATIVE — REVENUE RECOGNITION", size=14)
    subtitle(doc, f"Aurora Holdings, Inc. — {SoxAudit.audit_period}")
    subtitle(doc, "Prepared by: Aurora Internal Audit / SOX PMO")

    memo_heading(doc, "1. Process Overview")
    paragraph(
        doc,
        f"Aurora Holdings recognizes revenue from product sales primarily "
        f"under ASC 606 (\"Revenue from Contracts with Customers\"). "
        f"Revenue is generated through Aurora's specialty industrial "
        f"products business, which sells through a combination of "
        f"direct-sales-force, third-party distributors, and OEM "
        f"contracts. The revenue cycle begins with order capture "
        f"(Salesforce CRM), proceeds through contract execution (legal "
        f"review for non-standard contracts), order fulfilment (Oracle "
        f"Fusion ERP — Order Management module), shipment (warehouse "
        f"management system integration), invoicing (Oracle Fusion "
        f"AR), and culminates in revenue recognition at the appropriate "
        f"performance-obligation completion point.",
        align="justify",
    )

    memo_heading(doc, "2. Performance Obligation Identification (ASC 606 Step 2)")
    paragraph(doc, "Standard product sales: single performance obligation (delivery of product). Revenue recognized at point of shipment FOB shipping point (control transfers to customer at the carrier).", indent=0)
    paragraph(doc, "Multi-element contracts: contracts with installation services, training, or extended warranty are evaluated for distinct performance obligations. Standalone selling prices determined using observable price method or expected-cost-plus-margin method per ASC 606-10-32-33.", indent=0)
    paragraph(doc, "Variable consideration: volume-rebate programs and rebates are accrued in accordance with ASC 606-10-32-7, using the most-likely-amount method.", indent=0)

    memo_heading(doc, "3. Process Flow — Detailed")
    flow = [
        "Step 1 — Customer requests quote via Salesforce or sales rep contact",
        "Step 2 — Sales rep prepares quote in Salesforce; standard pricing references the company's published price book; non-standard pricing requires Sales Manager approval (>$500K total contract value)",
        "Step 3 — Customer issues purchase order; sales rep enters into Salesforce; auto-generates Oracle Order Management entry",
        "Step 4 — Credit check (automated in Oracle); credit hold review for accounts >$250K outstanding",
        "Step 5 — Order fulfilment: warehouse picks; shipment initiated; ASN (advance ship notice) generated",
        "Step 6 — Carrier picks up shipment; bill of lading and proof-of-delivery captured",
        "Step 7 — Oracle Fusion automatically books revenue at FOB shipping point upon shipment confirmation",
        "Step 8 — Invoice generated and emailed to customer (3-5 day standard cycle from shipment to invoice)",
        "Step 9 — Account receivable established with payment terms (net 30 standard, net 60 for select large accounts)",
        "Step 10 — Cash receipt and AR reconciliation (lockbox + bank statement reconciliation)",
        "Step 11 — Month-end close: revenue cut-off testing; manual review of unusual transactions; sales-returns reserve calculation",
        "Step 12 — Quarterly review by VP Controller; year-end procedures by external auditor",
    ]
    for step in flow:
        paragraph(doc, step, indent=0)

    memo_heading(doc, "4. Key Controls in the Process")
    paragraph(doc, "Walkthrough memo Schedule A maps each step above to key controls (RCM-RR-001 through RCM-RR-014). 14 key controls are scoped for SOX testing, of which 8 are automated within Oracle Fusion ERP and 6 are manual review controls.", indent=0)

    memo_heading(doc, "5. Systems Inventory")
    paragraph(doc, "1. Salesforce CRM (Sales Cloud + CPQ) — order capture, opportunity management, quote-to-order workflow.", indent=0)
    paragraph(doc, "2. Oracle Fusion Cloud Applications — Order Management, Inventory, Receivables, General Ledger, Cash Management.", indent=0)
    paragraph(doc, "3. Manhattan Active Warehouse Management (M&A Plant) — warehouse, shipment, inventory.", indent=0)
    paragraph(doc, "4. Concur — travel/expense (out of revenue scope but interfacing).", indent=0)
    paragraph(doc, "5. BlackLine — account reconciliation automation.", indent=0)

    memo_heading(doc, "6. Recent Process Changes")
    paragraph(doc, "1. (April 2026) Migration to Oracle Fusion Cloud completed; legacy on-premise Oracle EBS retired. SOX scoping was refreshed at go-live.", indent=0)
    paragraph(doc, "2. (May 2026) Salesforce CPQ implementation added approval workflow for non-standard discounts >5% (RCM-RR-007 manual control replaced with automated approval routing).", indent=0)
    paragraph(doc, "3. (July 2026) Sales-returns reserve methodology updated from rolling 24-month average to seasonally-adjusted 36-month rolling average (Audit Committee approved July 18, 2026).", indent=0)

    paragraph(doc, "\n/s/ Sasha L. Greenberg", indent=0, italic=True)
    paragraph(doc, f"{SoxAudit.aurora_sox_pmo}", indent=0, bold=True)
    paragraph(doc, "SOX Program Management Office", indent=0)

    doc.save(str(output_path))


def gen_control_matrix(output_path: Path) -> None:
    """Risk and control matrix — XLSX with one row per key control."""
    wb = Workbook()
    ws = wb.active
    ws.title = "RCM Revenue Recognition"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=10)

    ws.merge_cells("A1:K1")
    ws.cell(row=1, column=1, value="RISK & CONTROL MATRIX — REVENUE RECOGNITION").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    ws.merge_cells("A2:K2")
    ws.cell(row=2, column=1, value=f"Aurora Holdings, Inc. | {SoxAudit.audit_period}").font = Font(name="Calibri", size=10, italic=True)
    ws.cell(row=2, column=1).alignment = Alignment(horizontal="center")

    headers = [
        "Ref", "Process step", "Risk", "Control description", "Frequency",
        "Manual / Auto", "Control type", "Assertion", "Owner",
        "Sample size", "Test result"
    ]
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=4, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL
        c.alignment = Alignment(horizontal="center", wrap_text=True)

    rows = [
        ("RCM-RR-001", "Order entry", "Unauthorized order capture or pricing", "Sales rep enters orders only after credit check; pricing must match published price book or have Sales Manager override approval (system-enforced)", "Each transaction", "Auto", "Preventive", "Existence, Valuation", "VP Sales Operations", 60, "Effective"),
        ("RCM-RR-002", "Order entry", "Non-standard discount approval bypass", "Salesforce CPQ requires Sales Manager approval for discounts >5%; SVP Sales approval for discounts >15%; CFO approval for discounts >25%", "Each transaction", "Auto", "Preventive", "Valuation", "Sales Operations", 25, "Effective"),
        ("RCM-RR-003", "Credit", "Sales to high-risk customers", "Credit-hold flag automatically applied for accounts past 60 days due >$250K; release requires CFO approval", "Each transaction", "Auto", "Preventive", "Valuation", "Treasurer", 25, "Effective"),
        ("RCM-RR-004", "Fulfilment", "Order shipped without proper authorization", "Warehouse Management System requires picking ticket from Oracle ERP; manual override requires Operations Director approval and is logged", "Each transaction", "Auto", "Preventive", "Existence", "VP Operations", 60, "Effective"),
        ("RCM-RR-005", "Fulfilment", "Shipment recorded without confirmed delivery", "Bill-of-lading and POD captured electronically; Oracle ERP integrates with carrier API; revenue recognition triggered only upon ASN confirmation", "Each transaction", "Auto", "Preventive", "Existence, Cut-off", "VP Operations", 60, "Effective"),
        ("RCM-RR-006", "Revenue", "Revenue recognized in wrong period (cut-off)", "Month-end procedures include shipment cut-off testing — last 5 shipments of period and first 5 of next period reviewed against POD dates", "Monthly", "Manual", "Detective", "Cut-off", "Controller", 12, "Effective"),
        ("RCM-RR-007", "Revenue", "Multi-element contract revenue mis-allocated", "Non-standard contracts (>$500K total or with installation/training elements) reviewed by SOX PMO + Revenue Accounting Specialist for ASC 606 compliance and standalone selling price determination", "Per non-standard contract", "Manual", "Preventive", "Valuation, Classification", "VP Revenue Accounting", 25, "Effective"),
        ("RCM-RR-008", "Revenue", "Variable consideration not properly accrued", "Volume rebate programs accrued monthly using most-likely-amount method; reviewed by Revenue Accounting; reconciled quarterly to actual rebate payouts", "Monthly", "Manual", "Preventive", "Valuation", "Controller", 12, "Effective"),
        ("RCM-RR-009", "Revenue", "Returns reserve inadequate", "Sales-returns reserve calculated monthly using seasonally-adjusted 36-month rolling average; reviewed by VP Revenue Accounting", "Monthly", "Manual", "Preventive", "Valuation", "VP Revenue Accounting", 12, "Effective with comment*"),
        ("RCM-RR-010", "AR / Cash", "Cash receipts mis-applied to AR", "Lockbox processing applies cash to oldest invoice; deviations flagged in Oracle and reviewed within 5 business days", "Each transaction", "Auto", "Detective", "Existence, Valuation", "Controller", 60, "Effective"),
        ("RCM-RR-011", "AR / Cash", "Bad-debt allowance inadequate", "Bad-debt allowance reviewed monthly; specific reserves for accounts >90 days past due >$100K; methodology documented", "Monthly", "Manual", "Detective", "Valuation", "Controller", 12, "Effective"),
        ("RCM-RR-012", "Period close", "Manual journal entries lack approval", "All revenue-related manual journal entries >$50K require dual approval (preparer + Accounting Manager); >$500K require Controller approval", "Each transaction", "Auto", "Preventive", "Existence, Completeness, Valuation", "Controller", 60, "Significant Deficiency**"),
        ("RCM-RR-013", "Period close", "Revenue accounts not reconciled", "Monthly reconciliations of GL revenue accounts to Oracle Order Management revenue subledger; reviewed by Accounting Manager", "Monthly", "Manual", "Detective", "Completeness, Valuation", "Controller", 12, "Effective"),
        ("RCM-RR-014", "Period close", "Quarterly close review", "VP Controller performs quarterly review of revenue trends, key metrics, and variances >5% to budget; reviewed with CFO", "Quarterly", "Manual", "Detective", "All assertions", "VP Controller", 4, "Control Deficiency***"),
    ]

    for i, row in enumerate(rows, start=5):
        for j, v in enumerate(row, start=1):
            c = ws.cell(row=i, column=j, value=v)
            c.font = BODY
            c.alignment = Alignment(wrap_text=True, vertical="top")

    notes_row = 5 + len(rows) + 1
    ws.cell(row=notes_row, column=1, value="Notes:").font = LBL
    ws.cell(row=notes_row + 1, column=1, value="* Returns reserve methodology was updated July 2026; reviewed and confirmed appropriate. No retroactive impact identified.")
    ws.cell(row=notes_row + 2, column=1, value="** RCM-RR-012 — Significant Deficiency: see Deficiency Report (Document #5). Three instances of single-approver journal entries above $50K threshold identified during sample testing.")
    ws.cell(row=notes_row + 3, column=1, value="*** RCM-RR-014 — Control Deficiency: documentation of quarterly review meetings with CFO is incomplete for Q1-Q2; review substance was performed but agenda + minutes not retained per policy.")

    widths = [12, 14, 30, 60, 14, 12, 12, 22, 24, 11, 22]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "B5"

    wb.save(str(output_path))


def gen_internal_controls_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "INTERNAL CONTROLS ASSESSMENT MEMORANDUM", size=14)
    subtitle(doc, f"Revenue Recognition (ASC 606) — {SoxAudit.audit_period}")
    subtitle(doc, f"Prepared for: Aurora Holdings Audit Committee")
    subtitle(doc, f"Date: {date_long(date(2026, 11, 5))}")

    memo_heading(doc, "Executive Summary")
    paragraph(
        doc,
        f"This memorandum reports the results of {SoxAudit.auditor_firm}'s "
        f"Q3 SOX 404 cycle assessment of internal controls over revenue "
        f"recognition for the {SoxAudit.audit_period}. Walkthroughs were "
        f"performed during {SoxAudit.walkthrough_date_range}; sample "
        f"testing was completed September 30, 2026. The engagement team "
        f"concluded that internal controls over revenue recognition are "
        f"OPERATING EFFECTIVELY as of September 30, 2026, with one (1) "
        f"Significant Deficiency identified, two (2) Control Deficiencies "
        f"identified, and remediation in place for the historical period.",
        align="justify",
    )

    memo_heading(doc, "1. Process Scope")
    paragraph(doc, f"Primary process: {SoxAudit.primary_process}.", indent=0)
    paragraph(doc, f"In-scope significant accounts: Revenue ($X.X billion FY2025), Accounts Receivable, Deferred Revenue, Sales Returns Reserve.", indent=0)
    paragraph(doc, f"In-scope IT systems: Oracle Fusion Cloud (ERP); Salesforce CRM (incl. CPQ); Manhattan Active Warehouse Management.", indent=0)
    paragraph(doc, f"Key controls tested: 14 (RCM-RR-001 through RCM-RR-014; see Schedule A — Risk & Control Matrix).", indent=0)

    memo_heading(doc, "2. Walkthrough Findings")
    paragraph(doc, f"The engagement team conducted walkthroughs during {SoxAudit.walkthrough_date_range} covering each control point. The walkthroughs confirmed that the controls described in the Risk & Control Matrix exist, are properly designed, and are operating as documented. No design deficiencies were identified at the walkthrough stage.", align="justify", indent=0)

    memo_heading(doc, "3. Sample Testing Results")
    paragraph(doc, "Of the 14 key controls tested using sample sizes ranging from 12 (monthly controls) to 60 (each-transaction controls):", align="justify", indent=0)
    paragraph(doc, "1. 11 controls operated effectively without exception.", indent=0)
    paragraph(doc, "2. 1 control operated effectively with comment (RCM-RR-009 — Sales Returns Reserve methodology updated mid-quarter; effectiveness confirmed under both prior and revised methodology).", indent=0)
    paragraph(doc, "3. 1 control was assessed as a Significant Deficiency (RCM-RR-012 — Manual Journal Entry Approval).", indent=0)
    paragraph(doc, "4. 1 control was assessed as a Control Deficiency (RCM-RR-014 — Documentation of Quarterly Review).", indent=0)

    memo_heading(doc, "4. Deficiencies Identified")
    paragraph(doc, "Significant Deficiency — RCM-RR-012 (Manual Journal Entry Approval)", indent=0, bold=True)
    paragraph(
        doc,
        "Three (3) of 60 sampled manual journal entries above the $50,000 "
        "threshold were processed with only the preparer's approval, "
        "lacking the required second-approver review (Accounting Manager). "
        "All three entries were correctly recorded based on supporting "
        "documentation reviewed by the engagement team; however, the "
        "absence of the second-approver review represents a control "
        "design that did not operate as designed. The aggregate amount "
        "of the three entries was $187,400; impact to revenue was nil "
        "(entries related to deferred-revenue reclassifications, not "
        "revenue recognition timing). Severity: Significant Deficiency "
        "(more than a remote likelihood of more than inconsequential "
        "impact, but not reasonably likely to result in a material "
        "misstatement). Aggregate severity does not rise to a Material "
        "Weakness.",
        align="justify",
    )
    paragraph(
        doc,
        "Root cause: the Oracle Fusion approval workflow for journal "
        "entries was misconfigured for the Q3 period — three users were "
        "incorrectly assigned the role of \"Approver of Self\" due to a "
        "role-mapping defect introduced during the April 2026 Oracle "
        "migration, allowing them to self-approve entries above the "
        "threshold. The defect was identified during this engagement.",
        align="justify",
    )
    paragraph(
        doc,
        "Remediation status: Aurora's IT and SOX PMO teams identified "
        "and corrected the role-mapping defect on October 8, 2026. A "
        "post-remediation sample of 25 entries from the period October "
        "8 — October 31, 2026 was tested and operated effectively. "
        "Remediation will be confirmed via Q4 testing.",
        align="justify",
    )

    paragraph(doc, "\nControl Deficiency — RCM-RR-014 (Quarterly Review Documentation)", indent=0, bold=True)
    paragraph(
        doc,
        "Documentation of the VP Controller's quarterly review meetings "
        "with the CFO is incomplete for Q1-Q2 2026 (no agenda or minutes "
        "retained per policy). The substance of the review was performed "
        "(confirmed via inquiry of CFO and review of supporting analyses), "
        "but the documentation gap impairs evidence retention for SOX "
        "purposes. Severity: Control Deficiency (low risk; review "
        "substance occurred). No misstatement risk identified.",
        align="justify",
    )
    paragraph(
        doc,
        "Remediation status: SOX PMO has updated the standard quarterly "
        "review template to require formal agenda and minutes; first "
        "compliance check during Q3 2026 review (September 25, 2026) "
        "confirmed adoption.",
        align="justify",
    )

    paragraph(doc, "\nControl Deficiency — RCM-RR-009 (Returns Reserve Methodology)", indent=0, bold=True)
    paragraph(
        doc,
        "While not classified as a deficiency per se, the engagement "
        "team noted that the change in returns-reserve methodology from "
        "rolling 24-month average to seasonally-adjusted 36-month "
        "rolling average (effective July 2026) was implemented without "
        "formal documentation of the rationale and analysis of the "
        "methodology change. The substance of the change is appropriate "
        "(seasonally-adjusted method better reflects Aurora's "
        "industrial business cycles), but documentation of the change "
        "should be improved. Severity: Control Deficiency.",
        align="justify",
    )

    memo_heading(doc, "5. Aggregation Analysis")
    paragraph(
        doc,
        "We considered whether the deficiencies identified, individually "
        "or in the aggregate, rise to the level of a Material Weakness. "
        "Conclusion: NO — the aggregate severity remains a Significant "
        "Deficiency. The three identified deficiencies are not "
        "interrelated (different processes, different control owners, "
        "different root causes). The Significant Deficiency in "
        "RCM-RR-012 has been remediated and the post-remediation "
        "testing confirmed effectiveness. The two Control Deficiencies "
        "are administrative/documentation-related rather than substantive.",
        align="justify",
    )

    memo_heading(doc, "6. Communications to the Audit Committee")
    paragraph(doc, "1. The Significant Deficiency in RCM-RR-012 will be communicated in writing to the Audit Committee, with the remediation plan and post-remediation testing results.", indent=0)
    paragraph(doc, "2. The two Control Deficiencies will be reported to management and remediation tracked in Aurora's deficiency register.", indent=0)
    paragraph(doc, "3. We confirm that no Material Weakness exists in internal control over financial reporting in the area of Revenue Recognition as of September 30, 2026.", indent=0)

    memo_heading(doc, "7. Recommendations to Strengthen Controls")
    paragraph(doc, "1. Implement automated quarterly review of Oracle Fusion role-permission matrix to detect role-mapping defects within 60 days of any change.", indent=0)
    paragraph(doc, "2. Strengthen the SOX PMO's role in change-management process for control methodology changes (e.g., the returns-reserve methodology change).", indent=0)
    paragraph(doc, "3. Consider adding a standing Audit Committee dashboard showing the current count and status of identified deficiencies.", indent=0)

    memo_heading(doc, "8. Management Response")
    paragraph(doc, "Management has been provided with a draft of this memorandum. Management's response is appended as Schedule B and is consistent with the engagement team's findings. Management agrees with all findings and has implemented or scheduled remediation for each deficiency.", align="justify", indent=0)

    paragraph(doc, "\n/s/ Thomas D. Sutherland", indent=0, italic=True)
    paragraph(doc, f"{SoxAudit.auditor_partner}", indent=0, bold=True)
    paragraph(doc, f"{SoxAudit.auditor_firm}", indent=0)

    doc.save(str(output_path))


def gen_walkthrough_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "WALKTHROUGH MEMORANDUM — REVENUE RECOGNITION", size=14)
    subtitle(doc, f"Aurora Holdings, Inc. — {SoxAudit.audit_period}")

    memo_heading(doc, "1. Walkthrough Procedures Performed")
    paragraph(
        doc,
        f"Walkthroughs were performed during {SoxAudit.walkthrough_date_range} "
        f"by {SoxAudit.auditor_in_charge} and "
        f"{SoxAudit.auditor_senior_manager}. The walkthroughs were "
        f"performed using a sample of three transactions tracing through "
        f"the entire revenue cycle from order capture (Salesforce) "
        f"through invoice posting and revenue recognition (Oracle "
        f"Fusion). Inquiry, observation, and documentation review were "
        f"used to confirm that the documented controls operate as "
        f"described.",
        align="justify",
    )

    memo_heading(doc, "2. Walkthrough Sample")
    paragraph(doc, "1. Transaction A: $24,750 product sale to Calpine Petrochemicals, Inc. (existing customer; standard pricing); shipped September 4, 2026.", indent=0)
    paragraph(doc, "2. Transaction B: $187,500 multi-element contract with Apex Aerospace (product + 3-year extended warranty + installation); shipped August 22, 2026.", indent=0)
    paragraph(doc, "3. Transaction C: $1,420,000 large account sale to Concordia Industrial Group (15% discount applied; required SVP Sales approval); shipped September 14, 2026.", indent=0)

    memo_heading(doc, "3. Findings by Process Step")
    findings = [
        ("Order capture", "All three transactions captured in Salesforce by appropriate sales rep. CPQ pricing matched price book for A and C (with proper discount approval workflow for C); B's multi-element pricing was reviewed by Revenue Accounting Specialist as required."),
        ("Credit check", "Oracle automated credit check executed for all three; no credit holds applied; credit limits confirmed adequate."),
        ("Order fulfilment", "WMS picking tickets generated correctly; bill-of-lading and POD captured electronically; carrier APIs confirmed delivery; revenue recognition timing aligned with ASN confirmation."),
        ("Multi-element contract treatment (Transaction B)", "Revenue Accounting Specialist correctly identified three performance obligations (product, installation, extended warranty); standalone selling prices documented; revenue recognition allocated $156,800 to product (point-of-shipment), $19,400 to installation (over time), and $11,300 to warranty (deferred over 36 months); supporting documentation reviewed and concluded appropriate."),
        ("Approval workflows", "Transaction C's 15% discount was reviewed and approved by SVP Sales prior to order processing per RCM-RR-002; system enforced the approval requirement (sample showed CPQ would not allow processing without approval)."),
        ("Period-end controls", "September month-end cut-off testing was observed; the engagement team noted no exceptions; sales returns reserve calculation reviewed and reconciled to underlying support."),
        ("ITGCs over Oracle Fusion", "Access provisioning, change management, and computer operations controls walked through with IT Operations team; no design deficiencies identified at the walkthrough stage. Manual JE approval workflow defect (RCM-RR-012) identified in subsequent sample testing — see Deficiency Report."),
    ]
    for area, finding in findings:
        paragraph(doc, area, indent=0, bold=True)
        paragraph(doc, finding, align="justify")

    memo_heading(doc, "4. Walkthrough Conclusion")
    paragraph(
        doc,
        "All walked-through controls operated as documented. The "
        "walkthrough provides a foundation for the operating-effectiveness "
        "testing reported in the Q3 SOX Internal Controls Assessment "
        "Memorandum. Items requiring follow-up testing have been "
        "captured in the testing plan.",
        align="justify",
    )

    paragraph(doc, "\n/s/ Marcus T. Bennett", indent=0, italic=True)
    paragraph(doc, f"{SoxAudit.auditor_in_charge}", indent=0, bold=True)
    paragraph(doc, "Audit-in-Charge", indent=0)

    doc.save(str(output_path))


def gen_management_response(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "MANAGEMENT RESPONSE TO Q3 SOX FINDINGS", size=14)
    subtitle(doc, f"Aurora Holdings, Inc. — {SoxAudit.audit_period}")
    subtitle(doc, f"Date: {date_long(date(2026, 10, 31))}")

    paragraph(
        doc,
        f"This document represents Aurora management's response to the "
        f"Q3 SOX 404 findings as communicated by {SoxAudit.auditor_firm} "
        f"in their Internal Controls Assessment Memorandum. Management "
        f"has reviewed the findings and concurs with the engagement "
        f"team's conclusions in all material respects.",
        align="justify",
    )

    memo_heading(doc, "1. Significant Deficiency — RCM-RR-012")
    paragraph(doc, "Finding: Three (3) sampled manual journal entries above $50K were single-approver due to an Oracle Fusion role-mapping defect.", align="justify")
    paragraph(doc, "Management Concurs: YES.", indent=0, bold=True)
    paragraph(
        doc,
        "Action Taken: The role-mapping defect was identified and "
        "remediated on October 8, 2026, by the Oracle Cloud Operations "
        "team in coordination with Aurora's SOX PMO. Three users were "
        "removed from the inappropriate \"Approver of Self\" role and "
        "assigned correct approver permissions. Post-remediation testing "
        "of 25 manual journal entries from October 8 — October 31, 2026 "
        "confirmed the corrected workflow operating effectively.",
        align="justify",
    )
    paragraph(
        doc,
        "Preventive Action: Aurora has scheduled an automated "
        "quarterly review of Oracle Fusion role-permission matrices to "
        "detect any future role-mapping anomalies within 60 days. "
        "First quarterly review scheduled for November 30, 2026, with "
        "results reported to the Audit Committee.",
        align="justify",
    )
    paragraph(doc, "Owner: Mateo R. Vélez, Director of Internal Audit. Target completion: November 30, 2026.", indent=0)

    memo_heading(doc, "2. Control Deficiency — RCM-RR-014 (Quarterly Review Documentation)")
    paragraph(doc, "Finding: Documentation of the VP Controller's quarterly review meetings with the CFO was incomplete for Q1-Q2 2026.", align="justify")
    paragraph(doc, "Management Concurs: YES.", indent=0, bold=True)
    paragraph(
        doc,
        "Action Taken: SOX PMO has updated the quarterly review "
        "template effective Q3 2026 to require: (a) advance agenda "
        "circulation; (b) formal minutes capturing key discussion items "
        "and decisions; (c) retention of supporting analytical materials "
        "in the SharePoint controls library. The September 25, 2026 "
        "Q3 review meeting was the first formal exercise of the updated "
        "template.",
        align="justify",
    )
    paragraph(doc, "Owner: Sasha L. Greenberg, SOX PMO. Status: Completed.", indent=0)

    memo_heading(doc, "3. Control Deficiency — RCM-RR-009 (Returns Reserve Methodology Documentation)")
    paragraph(doc, "Finding: Methodology change for sales-returns reserve was implemented in July 2026 without formal documentation of the rationale and analytical support.", align="justify")
    paragraph(doc, "Management Concurs: YES.", indent=0, bold=True)
    paragraph(
        doc,
        "Action Taken: SOX PMO has documented the rationale and "
        "analytical support for the methodology change in a memo dated "
        "October 17, 2026 (\"Sales Returns Reserve Methodology Change "
        "— Q3 2026\"). Going forward, any change to revenue-recognition "
        "methodology will be subject to formal approval by the Disclosure "
        "Committee with supporting analysis documented in the methodology "
        "library.",
        align="justify",
    )
    paragraph(doc, "Owner: VP Revenue Accounting. Status: Completed.", indent=0)

    memo_heading(doc, "4. Audit Committee Reporting")
    paragraph(
        doc,
        "Aurora management will present the Q3 SOX findings, "
        "remediation status, and aggregation analysis to the Audit "
        "Committee at its meeting scheduled for November 14, 2026. The "
        "Audit Committee will be provided with: (a) the full Internal "
        "Controls Assessment Memorandum; (b) the Risk & Control Matrix; "
        "(c) the deficiency register; and (d) this response.",
        align="justify",
    )

    paragraph(doc, "\n/s/ David A. Reyes", indent=0, italic=True)
    paragraph(doc, f"{Aurora.cfo_name}", indent=0, bold=True)
    paragraph(doc, f"Chief Financial Officer | {Aurora.legal_name}", indent=0)
    paragraph(doc, "\n/s/ Eleanor S. Kovacs", indent=0, italic=True)
    paragraph(doc, f"{Aurora.chief_audit_executive}", indent=0, bold=True)
    paragraph(doc, "Chief Audit Executive", indent=0)

    doc.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Engagement_Letter.docx", gen_engagement_letter),
    ("02_Process_Narrative_Revenue_Recognition.docx", gen_process_narrative),
    ("03_Walkthrough_Memorandum.docx", gen_walkthrough_memo),
    ("04_Risk_Control_Matrix.xlsx", gen_control_matrix),
    ("05_Internal_Controls_Assessment_Memo.docx", gen_internal_controls_memo),
    ("06_Management_Response.docx", gen_management_response),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
