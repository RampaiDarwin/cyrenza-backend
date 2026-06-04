"""Draft Stock Purchase Agreement — the lead M&A document.

Substantive draft that mirrors the structure and register of a real
mid-market public-target acquisition agreement: definitions, purchase price
mechanics, working-capital adjustment, reps + warranties, covenants
(including the No-Shop section that the demo workflow targets),
conditions precedent, termination provisions, and indemnification.
"""

from __future__ import annotations

from pathlib import Path

import docx

from ..facts import Aurora, ProjectTriton, date_long, usd, usd_in_millions
from ..styles import (
    add_page_numbers,
    article_heading,
    configure_document,
    page_break,
    paragraph,
    section,
    signature_block,
    subtitle,
    title,
)


def generate(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    # Cover / title block
    title(doc, "STOCK PURCHASE AGREEMENT", size=18)
    subtitle(doc, "by and among")
    title(doc, "AURORA HOLDINGS, INC.,", size=13)
    subtitle(doc, "as Buyer,")
    title(doc, "POLARIS MATERIALS, INC.,", size=13)
    subtitle(doc, "as the Company,")
    title(doc, "THE STOCKHOLDERS OF POLARIS MATERIALS, INC.", size=12)
    subtitle(doc, "and")
    title(doc, "OWEN J. BRADLEY,", size=12)
    subtitle(doc, f"as Stockholder Representative")
    subtitle(doc, "")
    subtitle(doc, f"Dated as of {date_long(ProjectTriton.target_signing_date)}")
    subtitle(doc, "")
    subtitle(doc, "[DRAFT — SUBJECT TO REVIEW; PRIVILEGED & CONFIDENTIAL]")

    page_break(doc)

    # Preamble
    paragraph(
        doc,
        f"This STOCK PURCHASE AGREEMENT (this \"Agreement\"), dated as of "
        f"{date_long(ProjectTriton.target_signing_date)}, is entered into by "
        f"and among (a) {Aurora.legal_name}, a {Aurora.formation_state} "
        f"corporation (\"Buyer\"); (b) {ProjectTriton.target_legal_name}, a "
        f"{ProjectTriton.target_formation_state} corporation (the "
        f"\"Company\"); (c) each of the holders of issued and outstanding "
        f"shares of capital stock of the Company set forth on Schedule A "
        f"hereto (each, a \"Stockholder\" and collectively, the "
        f"\"Stockholders\"); and (d) Owen J. Bradley, in his capacity as "
        f"the representative of the Stockholders (the \"Stockholder "
        f"Representative\"). Buyer, the Company, the Stockholders, and the "
        f"Stockholder Representative are each a \"Party\" and together the "
        f"\"Parties.\"",
        align="justify", indent=0,
    )

    paragraph(
        doc,
        "WHEREAS, the Stockholders own, beneficially and of record, all of "
        "the issued and outstanding shares of capital stock of the Company "
        "(the \"Shares\"), as more particularly set forth on Schedule A;",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "WHEREAS, the Stockholders desire to sell, and Buyer desires to "
        "purchase, all of the Shares on the terms and subject to the "
        "conditions set forth herein;",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "WHEREAS, the board of directors of each of Buyer and the Company "
        "has determined that this Agreement and the transactions "
        "contemplated hereby are advisable and in the best interests of "
        "such party and its respective stockholders, and has approved this "
        "Agreement and the transactions contemplated hereby;",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "NOW, THEREFORE, in consideration of the mutual covenants and "
        "agreements set forth herein, and for other good and valuable "
        "consideration, the receipt and sufficiency of which are hereby "
        "acknowledged, the Parties agree as follows:",
        align="justify", indent=0,
    )

    # ===================================================================
    # ARTICLE I — Definitions
    # ===================================================================
    article_heading(doc, "I", "Definitions")

    section(
        doc, "1.01", "Defined Terms",
        "As used in this Agreement, the following terms have the meanings "
        "set forth below. Capitalized terms used but not defined in this "
        "Section 1.01 have the meanings ascribed to them elsewhere in this "
        "Agreement.",
    )
    _defined(doc, "Acquisition Proposal",
             "any inquiry, proposal, or offer (other than from Buyer or any "
             "of its Affiliates) regarding any (i) merger, consolidation, "
             "share exchange, or other business combination involving the "
             "Company; (ii) sale of fifteen percent (15%) or more of the "
             "outstanding voting securities of the Company; (iii) sale, "
             "lease, license, or other disposition of fifteen percent "
             "(15%) or more of the consolidated assets of the Company; or "
             "(iv) any other transaction the consummation of which would "
             "reasonably be expected to impede, interfere with, prevent, "
             "or materially delay the transactions contemplated by this "
             "Agreement.")
    _defined(doc, "Adjustment Amount",
             "the amount, if any, by which the Closing Working Capital "
             "exceeds the upper bound of the Working Capital Collar (such "
             "excess, an upward adjustment in favor of the Stockholders), "
             "or by which the Closing Working Capital falls below the "
             "lower bound of the Working Capital Collar (such shortfall, "
             "a downward adjustment in favor of Buyer), in each case "
             "determined in accordance with Section 2.05.")
    _defined(doc, "Affiliate",
             "with respect to any Person, any other Person that directly "
             "or indirectly, through one or more intermediaries, controls, "
             "is controlled by, or is under common control with such "
             "Person.")
    _defined(doc, "Business Day",
             "any day other than a Saturday, Sunday, or other day on which "
             "commercial banks in New York, New York are authorized or "
             "required by law to close.")
    _defined(doc, "Closing",
             "the closing of the purchase and sale of the Shares pursuant "
             "to this Agreement.")
    _defined(doc, "Closing Date",
             "the date on which the Closing actually occurs.")
    _defined(doc, "Closing Working Capital",
             "the Working Capital of the Company calculated as of "
             "11:59 p.m. Eastern Time on the day immediately preceding the "
             "Closing Date, in accordance with the Working Capital "
             "Methodology set forth on Schedule 2.05(a).")
    _defined(doc, "Code",
             "the Internal Revenue Code of 1986, as amended.")
    _defined(doc, "Company Material Adverse Effect",
             "any change, event, circumstance, occurrence, or effect that, "
             "individually or in the aggregate with all other such changes, "
             "events, circumstances, occurrences, or effects, has had or "
             "would reasonably be expected to have a material adverse "
             "effect on (i) the business, operations, financial condition, "
             "or results of operations of the Company, taken as a whole, "
             "or (ii) the ability of the Company or any of the "
             "Stockholders to perform its or their respective obligations "
             "under this Agreement or to consummate the transactions "
             "contemplated hereby; provided, however, that none of the "
             "following shall constitute, or be taken into account in "
             "determining whether there has occurred, a Company Material "
             "Adverse Effect: (a) changes in the economy, financial "
             "markets, or geopolitical conditions generally; (b) changes "
             "in the industries in which the Company operates generally; "
             "(c) changes in applicable Law or in GAAP; (d) acts of war, "
             "terrorism, or pandemic; (e) any failure of the Company to "
             "meet internal or third-party financial projections (provided "
             "that the underlying causes of such failure may be considered "
             "if not otherwise excluded); (f) the announcement or "
             "performance of this Agreement; or (g) any action expressly "
             "required to be taken by the Company under this Agreement; "
             "except that, in the case of clauses (a) through (d), to the "
             "extent the Company is disproportionately affected relative "
             "to other participants in the industries in which it "
             "operates, only such disproportionate effect may be taken "
             "into account.")
    _defined(doc, "Enterprise Value",
             f"{usd(ProjectTriton.enterprise_value)}.")
    _defined(doc, "Equity Value",
             f"{usd(ProjectTriton.equity_value)}, equal to the Enterprise "
             f"Value minus Indebtedness as of the Closing Date plus Cash "
             f"and Cash Equivalents as of the Closing Date.")
    _defined(doc, "Escrow Agent",
             "[Citibank, N.A.] or such other institutional escrow agent as "
             "the Parties may mutually agree.")
    _defined(doc, "Escrow Amount",
             f"{usd(ProjectTriton.escrow_amount)}, representing five "
             f"percent (5%) of the Equity Value.")
    _defined(doc, "Fundamental Representations",
             "the representations and warranties set forth in Section 3.01 "
             "(Organization and Qualification), Section 3.02 (Authority), "
             "Section 3.03 (Capitalization), Section 3.04 (Title to "
             "Shares), Section 3.16 (Taxes), and Section 3.20 "
             "(Brokers).")
    _defined(doc, "GAAP",
             "United States generally accepted accounting principles, "
             "consistently applied.")
    _defined(doc, "Governmental Authority",
             "any federal, state, local, foreign, or supranational "
             "government or any political subdivision, agency, "
             "instrumentality, or court thereof.")
    _defined(doc, "Indebtedness",
             "(i) all indebtedness for borrowed money; (ii) all "
             "obligations evidenced by notes, bonds, debentures, or "
             "similar instruments; (iii) all obligations under leases "
             "required to be capitalized in accordance with GAAP; (iv) "
             "all letters of credit and similar instruments to the extent "
             "drawn; (v) any accrued but unpaid interest on the foregoing; "
             "and (vi) any prepayment premiums, breakage costs, or fees "
             "payable upon repayment in connection with the Closing.")
    _defined(doc, "Knowledge",
             "with respect to the Company, the actual knowledge of "
             "Andre L. Petrov (Chief Executive Officer), Catherine M. Yoon "
             "(Chief Financial Officer), Owen J. Bradley (General Counsel), "
             "Maria E. Castillo (Vice President, Operations), and "
             "Nicholas R. Hartman (Director, Environmental Health & "
             "Safety), in each case after reasonable inquiry of their "
             "direct reports.")
    _defined(doc, "Law",
             "any federal, state, local, foreign, or supranational "
             "statute, law, ordinance, regulation, rule, code, order, "
             "constitution, treaty, common law, or other requirement of "
             "any Governmental Authority.")
    _defined(doc, "Order",
             "any order, writ, judgment, injunction, decree, stipulation, "
             "determination, or award entered by or with any Governmental "
             "Authority.")
    _defined(doc, "Person",
             "any individual, corporation, partnership, limited liability "
             "company, joint venture, trust, association, organization, or "
             "Governmental Authority.")
    _defined(doc, "Specified Indemnification Matters",
             "the matters set forth on Schedule 1.01(a).")
    _defined(doc, "Superior Proposal",
             "a bona fide written Acquisition Proposal received by the "
             "Company that the Company's board of directors determines in "
             "good faith (after consultation with its outside legal and "
             "financial advisors and after taking into account all "
             "relevant factors, including conditions to consummation, the "
             "regulatory approvals required, the financial and strategic "
             "benefits, the certainty of consummation, the time required "
             "for consummation, and the financial position and reputation "
             "of the Person making such Acquisition Proposal): (i) is "
             "reasonably likely to be consummated on the terms proposed; "
             "and (ii) if consummated, would result in a transaction more "
             "favorable to the Company's stockholders from a financial "
             "point of view than the transactions contemplated by this "
             "Agreement, taking into account any changes to this Agreement "
             "proposed by Buyer in response to such Acquisition Proposal "
             "pursuant to Section 6.04(d).")
    _defined(doc, "Working Capital",
             "(i) the consolidated current assets of the Company minus "
             "(ii) the consolidated current liabilities of the Company, "
             "in each case calculated in accordance with the Working "
             "Capital Methodology and excluding (a) Cash and Cash "
             "Equivalents, (b) Indebtedness, (c) deferred Tax assets and "
             "liabilities, and (d) the items expressly excluded on "
             "Schedule 2.05(a).")
    _defined(doc, "Working Capital Collar",
             f"a range from {usd(ProjectTriton.working_capital_target - ProjectTriton.working_capital_collar)} "
             f"to {usd(ProjectTriton.working_capital_target + ProjectTriton.working_capital_collar)} "
             f"(i.e., plus or minus {usd_in_millions(ProjectTriton.working_capital_collar)} "
             f"around the Working Capital Target).")
    _defined(doc, "Working Capital Target",
             f"{usd(ProjectTriton.working_capital_target)}.")

    page_break(doc)

    # ===================================================================
    # ARTICLE II — Purchase and Sale; Closing
    # ===================================================================
    article_heading(doc, "II", "Purchase and Sale; Closing")

    section(
        doc, "2.01", "Purchase and Sale of Shares",
        "On the terms and subject to the conditions set forth in this "
        "Agreement, at the Closing, each Stockholder shall sell, assign, "
        "transfer, convey, and deliver to Buyer, and Buyer shall purchase "
        "and accept from each Stockholder, all right, title, and interest "
        "in and to the Shares set forth opposite such Stockholder's name "
        "on Schedule A, free and clear of all Encumbrances.",
    )

    section(
        doc, "2.02", "Purchase Price",
        f"The aggregate purchase price for the Shares (the \"Purchase "
        f"Price\") shall equal the Equity Value, subject to adjustment as "
        f"provided in Section 2.05. At Closing, Buyer shall pay (i) to the "
        f"Stockholders, an amount equal to the Equity Value minus the "
        f"Escrow Amount, allocated among the Stockholders pro rata in "
        f"accordance with Schedule A, by wire transfer of immediately "
        f"available funds; and (ii) to the Escrow Agent, the Escrow Amount, "
        f"to be held in escrow pursuant to the Escrow Agreement.",
    )

    section(
        doc, "2.03", "Closing",
        f"The Closing shall take place by remote exchange of executed "
        f"documents and wire transfers on the third (3rd) Business Day "
        f"following satisfaction or waiver of the conditions set forth in "
        f"Article VII (other than those conditions that by their nature "
        f"are to be satisfied at Closing, but subject to such satisfaction "
        f"or waiver), or on such other date as the Parties may mutually "
        f"agree (the \"Closing Date\"). The target Closing Date is "
        f"{date_long(ProjectTriton.target_closing_date)}.",
    )

    section(
        doc, "2.04", "Closing Deliverables",
        "(a) At Closing, the Stockholders shall deliver to Buyer: (i) "
        "stock certificates evidencing the Shares, duly endorsed in blank "
        "or accompanied by stock powers duly executed in blank; (ii) the "
        "officer's certificate contemplated by Section 7.02(c); (iii) "
        "executed Escrow Agreement; (iv) the Stockholders' counterpart of "
        "the Working Capital Methodology Certificate; (v) resignations of "
        "all directors and the officers identified on Schedule 2.04(a); "
        "(vi) evidence of the termination of the Indebtedness identified "
        "on Schedule 2.04(b); (vii) good standing certificates for the "
        "Company; and (viii) such other documents and instruments as Buyer "
        "may reasonably request. (b) At Closing, Buyer shall deliver: (i) "
        "the Equity Value (less the Escrow Amount) to the Stockholders; "
        "(ii) the Escrow Amount to the Escrow Agent; (iii) the executed "
        "Escrow Agreement; and (iv) the officer's certificate contemplated "
        "by Section 7.03(c).",
    )

    section(
        doc, "2.05", "Working Capital Adjustment",
        f"(a) Pre-Closing Statement. Not later than five (5) Business Days "
        f"prior to the Closing, the Company shall deliver to Buyer a "
        f"statement setting forth the Company's good-faith estimate of "
        f"Closing Working Capital, prepared in accordance with the Working "
        f"Capital Methodology (the \"Estimated Closing Statement\"). (b) "
        f"Post-Closing Reconciliation. Within ninety (90) days following "
        f"the Closing, Buyer shall prepare and deliver to the Stockholder "
        f"Representative a statement setting forth Buyer's calculation of "
        f"Closing Working Capital (the \"Buyer's Closing Statement\"). The "
        f"Stockholder Representative shall have thirty (30) days following "
        f"receipt to deliver a written objection setting forth its disputed "
        f"items in reasonable detail. Disputed items not resolved through "
        f"good-faith discussion within fifteen (15) Business Days shall be "
        f"submitted to a mutually-agreed independent accounting firm "
        f"(initially proposed: Deloitte & Touche LLP), whose determination "
        f"shall be final and binding. (c) Adjustment Payment. If the final "
        f"Closing Working Capital exceeds the upper bound of the Working "
        f"Capital Collar, Buyer shall pay the excess to the Stockholders "
        f"within five (5) Business Days. If the final Closing Working "
        f"Capital is below the lower bound of the Working Capital Collar, "
        f"the shortfall shall be paid to Buyer from the Escrow Amount "
        f"within five (5) Business Days.",
    )

    page_break(doc)

    # ===================================================================
    # ARTICLE III — Reps and Warranties of the Company and Stockholders
    # ===================================================================
    article_heading(
        doc, "III",
        "Representations and Warranties of the Company and the Stockholders",
    )

    paragraph(
        doc,
        "Subject to the matters disclosed on the Disclosure Schedules "
        "delivered by the Company to Buyer concurrently with the execution "
        "of this Agreement (the \"Disclosure Schedules\"), the Company and "
        "each Stockholder, jointly and severally, represent and warrant to "
        "Buyer as of the date hereof and as of the Closing Date as "
        "follows:",
    )

    section(doc, "3.01", "Organization and Qualification",
            "The Company is a corporation duly organized, validly "
            "existing, and in good standing under the laws of the State "
            "of Texas. The Company has all requisite corporate power and "
            "authority to own, lease, and operate its properties and to "
            "carry on its business as now conducted. The Company is duly "
            "qualified or licensed to do business and is in good standing "
            "in each jurisdiction listed on Schedule 3.01.")

    section(doc, "3.02", "Authority",
            "The Company has all requisite corporate power and authority "
            "to execute, deliver, and perform this Agreement. The "
            "execution, delivery, and performance of this Agreement by "
            "the Company has been duly authorized by all requisite "
            "corporate action. This Agreement has been duly executed and "
            "delivered by the Company and constitutes the legal, valid, "
            "and binding obligation of the Company, enforceable against "
            "it in accordance with its terms, except as enforceability "
            "may be limited by bankruptcy, insolvency, reorganization, "
            "moratorium, or similar laws affecting creditors' rights "
            "generally, and by general equitable principles.")

    section(doc, "3.03", "Capitalization",
            "The authorized capital stock of the Company consists of "
            "10,000,000 shares of common stock, par value $0.01 per share, "
            "of which 4,815,000 shares are issued and outstanding and 0 "
            "shares are held in treasury. All of the issued and "
            "outstanding shares of the Company are duly authorized, "
            "validly issued, fully paid, and non-assessable. There are no "
            "outstanding options, warrants, convertible securities, or "
            "other rights to acquire any shares of capital stock of the "
            "Company, except for the unvested restricted stock units "
            "described on Schedule 3.03 (which shall be cancelled at "
            "Closing in accordance with Section 6.07).")

    section(doc, "3.04", "Title to Shares",
            "Each Stockholder owns of record and beneficially the Shares "
            "set forth opposite such Stockholder's name on Schedule A, "
            "free and clear of all Encumbrances other than transfer "
            "restrictions imposed by applicable securities Laws and the "
            "Company's bylaws, in each case as in effect on the date "
            "hereof. Upon delivery of the Shares to Buyer at Closing in "
            "accordance with this Agreement, Buyer will acquire good and "
            "marketable title to the Shares, free and clear of all "
            "Encumbrances other than transfer restrictions arising under "
            "applicable securities Laws.")

    section(doc, "3.05", "No Conflicts; Consents",
            "The execution, delivery, and performance of this Agreement "
            "by the Company and the Stockholders, and the consummation of "
            "the transactions contemplated hereby, do not and will not: "
            "(a) conflict with or violate the certificate of "
            "incorporation or bylaws of the Company; (b) conflict with or "
            "violate any Law or Order applicable to the Company or any "
            "Stockholder; (c) require any consent or notice to any "
            "Governmental Authority, except as set forth on Schedule "
            "3.05(c); or (d) result in a violation, breach, or default "
            "under any Material Contract, except as set forth on "
            "Schedule 3.05(d).")

    section(doc, "3.06", "Financial Statements",
            "The audited consolidated balance sheets of the Company as of "
            "December 31, 2024 and December 31, 2025 and the related "
            "consolidated statements of operations, stockholders' equity, "
            "and cash flows for the years then ended (collectively, the "
            "\"Financial Statements\") have been prepared in accordance "
            "with GAAP applied on a consistent basis throughout the "
            "periods covered (except as may be indicated in the notes "
            "thereto), and fairly present in all material respects the "
            "consolidated financial position of the Company as of the "
            "respective dates and the consolidated results of operations "
            "and cash flows for the periods then ended.")

    section(doc, "3.07", "Absence of Changes",
            "Since December 31, 2025 (the \"Reference Date\"), there has "
            "not been any Company Material Adverse Effect, nor has the "
            "Company taken any of the actions listed on Schedule 3.07.")

    section(doc, "3.08", "Material Contracts",
            "Schedule 3.08 sets forth a true and complete list of all "
            "Material Contracts of the Company. Each Material Contract is "
            "in full force and effect and is the legal, valid, and "
            "binding obligation of the Company and, to the Knowledge of "
            "the Company, each counterparty thereto. The Company is not "
            "in material breach of, or in default under, any Material "
            "Contract, and to the Knowledge of the Company, no other "
            "party to any Material Contract is in material breach thereof "
            "or in default thereunder.")

    section(doc, "3.09", "Real Property",
            "Schedule 3.09(a) sets forth all real property owned by the "
            "Company (the \"Owned Real Property\"). Schedule 3.09(b) sets "
            "forth all real property leased by the Company (the \"Leased "
            "Real Property\"). The Company has good and marketable title "
            "to the Owned Real Property and a valid leasehold interest in "
            "the Leased Real Property, in each case free and clear of "
            "Encumbrances other than Permitted Encumbrances.")

    section(doc, "3.10", "Intellectual Property",
            "Schedule 3.10 sets forth all registered Intellectual "
            "Property owned by the Company. The Company owns or has the "
            "right to use all Intellectual Property necessary for the "
            "conduct of its business as currently conducted. To the "
            "Knowledge of the Company, the conduct of the Company's "
            "business does not infringe, misappropriate, or violate any "
            "Intellectual Property of any third party in any material "
            "respect.")

    section(doc, "3.11", "Litigation",
            "Except as set forth on Schedule 3.11, there are no actions, "
            "suits, claims, or proceedings pending or, to the Knowledge "
            "of the Company, threatened against the Company before any "
            "Governmental Authority that, if adversely determined, would "
            "reasonably be expected to result in liability to the Company "
            "in excess of $250,000 individually or $750,000 in the "
            "aggregate.")

    section(doc, "3.12", "Compliance with Laws; Permits",
            "The Company is in compliance in all material respects with "
            "all applicable Laws. The Company holds all Permits required "
            "for the conduct of its business as currently conducted, and "
            "all such Permits are in full force and effect and are listed "
            "on Schedule 3.12.")

    section(doc, "3.13", "Environmental Matters",
            "Except as set forth on Schedule 3.13: (a) the Company is in "
            "compliance in all material respects with applicable "
            "Environmental Laws; (b) the Company holds all Environmental "
            "Permits required for the operation of its business; (c) "
            "there are no pending or, to the Knowledge of the Company, "
            "threatened material Environmental Claims; and (d) no "
            "Hazardous Substances have been Released by the Company in a "
            "manner that would reasonably be expected to result in "
            "material liability under any Environmental Law.")

    section(doc, "3.14", "Employee Benefits",
            "Schedule 3.14 lists each material Employee Benefit Plan. "
            "Each Employee Benefit Plan has been operated and administered "
            "in all material respects in compliance with its terms and "
            "applicable Laws, including ERISA. No Employee Benefit Plan "
            "is a multiemployer plan within the meaning of Section 3(37) "
            "of ERISA.")

    section(doc, "3.15", "Labor Matters",
            "The Company is not party to any collective bargaining "
            "agreement. There are no labor strikes, slowdowns, lockouts, "
            "or work stoppages pending or, to the Knowledge of the "
            "Company, threatened against the Company. The Company is in "
            "material compliance with applicable Laws relating to wages, "
            "hours, classification, equal employment opportunity, "
            "harassment, and similar matters.")

    section(doc, "3.16", "Taxes",
            "The Company has timely filed all material Tax Returns "
            "required to be filed and has paid all material Taxes that "
            "have become due. All such Tax Returns are true, complete, "
            "and correct in all material respects. There are no pending "
            "or, to the Knowledge of the Company, threatened audits, "
            "examinations, or claims with respect to Taxes of the Company "
            "(other than as set forth on Schedule 3.16).")

    section(doc, "3.17", "Insurance",
            "Schedule 3.17 lists all material insurance policies "
            "maintained by the Company. All such policies are in full "
            "force and effect, and the Company is not in material default "
            "with respect to any obligation thereunder.")

    section(doc, "3.18", "Customers and Suppliers",
            "Schedule 3.18 lists the top ten (10) customers and top ten "
            "(10) suppliers of the Company by revenue and spend, "
            "respectively, for the fiscal year ended December 31, 2025. "
            "Since the Reference Date, no such customer or supplier has "
            "delivered written notice of intent to terminate or "
            "materially reduce its relationship with the Company.")

    section(doc, "3.19", "Affiliated Transactions",
            "Schedule 3.19 sets forth all transactions, agreements, and "
            "arrangements between the Company, on the one hand, and any "
            "Affiliate (other than a wholly-owned Subsidiary of the "
            "Company) or any officer, director, or stockholder of the "
            "Company, on the other hand, in each case other than in the "
            "ordinary course of employment.")

    section(doc, "3.20", "Brokers",
            "Other than fees payable to Halberd Securities, LLC pursuant "
            "to an engagement letter dated February 11, 2026 (such fees "
            "to be paid by the Stockholders out of the Equity Value), no "
            "broker, finder, or investment banker is entitled to any "
            "brokerage, finder's, or other fee or commission in connection "
            "with the transactions contemplated by this Agreement based "
            "upon arrangements made by or on behalf of the Company or any "
            "Stockholder.")

    page_break(doc)

    # ===================================================================
    # ARTICLE IV — Buyer Reps
    # ===================================================================
    article_heading(doc, "IV", "Representations and Warranties of Buyer")

    paragraph(
        doc,
        "Buyer represents and warrants to the Company and the Stockholders "
        "as of the date hereof and as of the Closing Date as follows:",
    )

    section(doc, "4.01", "Organization",
            "Buyer is a corporation duly organized, validly existing, and "
            "in good standing under the laws of the State of Delaware.")

    section(doc, "4.02", "Authority",
            "Buyer has all requisite corporate power and authority to "
            "execute, deliver, and perform this Agreement. The execution, "
            "delivery, and performance of this Agreement by Buyer has "
            "been duly authorized by all requisite corporate action. This "
            "Agreement has been duly executed and delivered by Buyer and "
            "constitutes the legal, valid, and binding obligation of Buyer.")

    section(doc, "4.03", "No Conflicts",
            "The execution, delivery, and performance of this Agreement "
            "by Buyer do not and will not (a) conflict with or violate "
            "the certificate of incorporation or bylaws of Buyer; (b) "
            "conflict with or violate any Law applicable to Buyer; or "
            "(c) require any consent or notice to any Governmental "
            "Authority, except for the filings under the HSR Act and as "
            "set forth on Schedule 4.03.")

    section(doc, "4.04", "Sufficient Funds",
            "Buyer has, and at the Closing will have, immediately "
            "available cash sufficient to pay the Equity Value and to "
            "perform all of its obligations under this Agreement. Buyer "
            "acknowledges that the obligations of Buyer to consummate the "
            "transactions contemplated by this Agreement are not subject "
            "to any condition or contingency relating to financing.")

    section(doc, "4.05", "No Litigation",
            "There is no action, suit, claim, or proceeding pending or, "
            "to the Knowledge of Buyer, threatened against Buyer that "
            "would reasonably be expected to materially delay or prevent "
            "the consummation of the transactions contemplated by this "
            "Agreement.")

    section(doc, "4.06", "Brokers",
            "Other than fees payable to Ridgepoint Capital Partners "
            "(which fees shall be paid by Buyer), no broker, finder, or "
            "investment banker is entitled to any brokerage, finder's, "
            "or other fee or commission in connection with the "
            "transactions contemplated by this Agreement based upon "
            "arrangements made by or on behalf of Buyer.")

    page_break(doc)

    # ===================================================================
    # ARTICLE V — Pre-Closing Covenants
    # ===================================================================
    article_heading(doc, "V", "Pre-Closing Covenants")

    section(doc, "5.01", "Conduct of Business",
            "From the date hereof until the Closing or earlier "
            "termination of this Agreement, except as otherwise "
            "contemplated by this Agreement, as set forth on Schedule "
            "5.01, or as Buyer may otherwise consent in writing (which "
            "consent shall not be unreasonably withheld, conditioned, or "
            "delayed), the Company shall, and the Stockholders shall "
            "cause the Company to: (a) conduct its business in the "
            "ordinary course consistent with past practice; (b) use "
            "commercially reasonable efforts to preserve intact its "
            "business organization, retain its officers and key "
            "employees, and preserve its relationships with customers, "
            "suppliers, and other Persons with whom it has business "
            "dealings; and (c) not take any of the actions listed on "
            "Schedule 5.01.")

    section(doc, "5.02", "Access and Information",
            "From the date hereof until the Closing, the Company shall "
            "afford Buyer and its representatives reasonable access, "
            "during normal business hours and upon reasonable advance "
            "notice, to the offices, properties, books, records, "
            "officers, and employees of the Company. All such access "
            "shall be coordinated through the Company's General Counsel "
            "and shall not unreasonably interfere with the operation of "
            "the Company's business.")

    section(doc, "5.03", "Regulatory Approvals",
            "(a) HSR Filings. Each of Buyer and the Company shall, as "
            "promptly as practicable and in any event within ten (10) "
            "Business Days after the date hereof, file the notification "
            "and report forms required under the Hart-Scott-Rodino "
            "Antitrust Improvements Act of 1976, as amended (the \"HSR "
            "Act\"), with respect to the transactions contemplated by "
            "this Agreement. (b) Each of Buyer and the Company shall use "
            "reasonable best efforts to obtain expiration or termination "
            "of the HSR waiting period and any other required regulatory "
            "approvals as promptly as practicable. (c) Each Party shall "
            "promptly notify the other of any communication received from "
            "any Governmental Authority concerning the transactions "
            "contemplated by this Agreement and shall reasonably consult "
            "with the other regarding the substance of any such "
            "communication.")

    section(
        doc, "6.04", "No-Shop; Acquisition Proposals",
        ""
    )
    paragraph(
        doc,
        "(a) From the date hereof until the earlier of the Closing and the "
        "termination of this Agreement in accordance with Article VIII, "
        "neither the Company nor any Stockholder shall, and the Company "
        "shall cause its Subsidiaries, officers, directors, employees, and "
        "Representatives not to, directly or indirectly: (i) initiate, "
        "solicit, propose, knowingly encourage, or knowingly facilitate "
        "any inquiry, proposal, or offer that constitutes, or would "
        "reasonably be expected to lead to, an Acquisition Proposal; (ii) "
        "engage in, continue, or otherwise participate in any discussions "
        "or negotiations regarding, or furnish to any Person any "
        "non-public information in connection with, any Acquisition "
        "Proposal; (iii) approve, endorse, or recommend any Acquisition "
        "Proposal; or (iv) enter into any letter of intent, memorandum of "
        "understanding, or definitive agreement relating to any "
        "Acquisition Proposal.",
        align="justify",
    )
    paragraph(
        doc,
        "(b) Notwithstanding Section 6.04(a), if at any time prior to "
        "obtaining the Required Stockholder Approval the Company receives "
        "a bona fide written Acquisition Proposal that did not result from "
        "a breach of this Section 6.04 and the Company's board of "
        "directors determines in good faith, after consultation with its "
        "outside legal and financial advisors, that such Acquisition "
        "Proposal constitutes or is reasonably likely to lead to a "
        "Superior Proposal, then the Company may, subject to compliance "
        "with this Section 6.04: (i) engage in discussions and "
        "negotiations with the Person making such Acquisition Proposal; "
        "and (ii) furnish information to such Person pursuant to a "
        "confidentiality agreement no less restrictive than the NDA.",
        align="justify",
    )
    paragraph(
        doc,
        "(c) The Company shall promptly (and in any event within "
        "twenty-four (24) hours) notify Buyer in writing of: (i) any "
        "Acquisition Proposal received; (ii) the identity of the Person "
        "making such Acquisition Proposal; and (iii) the material terms "
        "thereof, and shall provide Buyer with copies of all written "
        "materials received in connection therewith. Thereafter, the "
        "Company shall keep Buyer reasonably informed of the status and "
        "material terms of any such Acquisition Proposal and any "
        "discussions or negotiations with respect thereto, including any "
        "material modifications.",
        align="justify",
    )
    paragraph(
        doc,
        f"(d) Match Right. The Company shall not enter into a definitive "
        f"agreement with respect to a Superior Proposal or change its "
        f"recommendation in connection with any Acquisition Proposal "
        f"unless (i) the Company has notified Buyer in writing at least "
        f"{ProjectTriton.match_rights_business_days} Business Days in "
        f"advance of the determination by the Company's board of "
        f"directors that such Acquisition Proposal constitutes a Superior "
        f"Proposal (which notice shall include the material terms of and "
        f"a copy of the proposed definitive agreement relating to such "
        f"Acquisition Proposal), and (ii) during such "
        f"{ProjectTriton.match_rights_business_days}-Business-Day "
        f"period, the Company has, and has caused its Representatives to, "
        f"negotiate in good faith with Buyer (to the extent Buyer wishes "
        f"to negotiate) regarding any revisions to the terms of this "
        f"Agreement proposed by Buyer. Each material modification to such "
        f"Acquisition Proposal that would result in a meaningful "
        f"improvement in the financial terms thereof shall require a new "
        f"notice and a new "
        f"{ProjectTriton.match_rights_business_days}-Business-Day match "
        f"period.",
        align="justify",
    )
    paragraph(
        doc,
        "(e) Existing Discussions. The Company represents and warrants "
        "that, as of the date hereof, no discussions or negotiations are "
        "ongoing with any third party with respect to any Acquisition "
        "Proposal. The Company shall, immediately upon the execution of "
        "this Agreement, terminate any existing discussions with any "
        "third party regarding any actual or potential Acquisition "
        "Proposal and shall request the prompt return or destruction of "
        "any non-public information previously furnished to such third "
        "parties.",
        align="justify",
    )

    page_break(doc)

    # Article VII — Conditions
    article_heading(doc, "VII", "Conditions Precedent")

    section(doc, "7.01", "Conditions to Each Party's Obligations",
            "The respective obligations of each Party to consummate the "
            "transactions contemplated by this Agreement are subject to "
            "the satisfaction or waiver at or prior to the Closing of: "
            "(a) expiration or early termination of all applicable "
            "waiting periods under the HSR Act; (b) absence of any Order "
            "of any Governmental Authority that prohibits or makes "
            "illegal the consummation of the transactions; and (c) "
            "delivery of the Required Stockholder Approval (consents "
            "from holders of not less than 75% of the outstanding "
            "Shares).")

    section(doc, "7.02", "Conditions to Buyer's Obligations",
            "The obligations of Buyer to consummate the transactions are "
            "additionally subject to: (a) accuracy of the Company's and "
            "Stockholders' representations and warranties (subject to "
            "customary materiality qualifiers and a Material Adverse "
            "Effect bring-down standard for non-Fundamental "
            "Representations); (b) compliance by the Company and "
            "Stockholders with their pre-closing covenants in all "
            "material respects; (c) delivery of an officer's certificate "
            "of the Company certifying compliance with the foregoing; "
            "(d) absence of any Company Material Adverse Effect since "
            "the Reference Date; and (e) delivery of the items listed in "
            "Section 2.04(a).")

    section(doc, "7.03", "Conditions to the Stockholders' Obligations",
            "The obligations of the Stockholders to consummate the "
            "transactions are additionally subject to: (a) accuracy of "
            "Buyer's representations and warranties; (b) compliance by "
            "Buyer with its pre-closing covenants in all material "
            "respects; (c) delivery of an officer's certificate of Buyer "
            "certifying compliance with the foregoing; and (d) delivery "
            "of the items listed in Section 2.04(b).")

    page_break(doc)

    # Article VIII — Termination
    article_heading(doc, "VIII", "Termination")

    section(doc, "8.01", "Termination Events",
            f"This Agreement may be terminated and the transactions "
            f"contemplated hereby abandoned at any time prior to the "
            f"Closing: (a) by mutual written consent of Buyer and the "
            f"Company; (b) by either Buyer or the Company if any "
            f"Governmental Authority has issued a final, non-appealable "
            f"Order prohibiting the transactions; (c) by either Buyer or "
            f"the Company if the Closing has not occurred on or before "
            f"the date that is one hundred fifty (150) days after the "
            f"date hereof (the \"Outside Date\"), provided that the right "
            f"to terminate under this Section 8.01(c) shall not be "
            f"available to any Party whose breach has been the primary "
            f"cause of the failure of the Closing to occur; (d) by Buyer "
            f"if the Company or any Stockholder has materially breached "
            f"this Agreement and such breach has not been cured within "
            f"thirty (30) days of written notice; (e) by the Company if "
            f"Buyer has materially breached this Agreement and such "
            f"breach has not been cured within thirty (30) days of "
            f"written notice; and (f) by the Company if, prior to "
            f"obtaining the Required Stockholder Approval, the Company's "
            f"board of directors authorizes the Company to enter into a "
            f"definitive agreement with respect to a Superior Proposal in "
            f"accordance with Section 6.04(d).")

    section(doc, "8.02", "Termination Fee",
            f"(a) Termination Fee. If this Agreement is terminated by the "
            f"Company pursuant to Section 8.01(f), the Company shall pay "
            f"or cause to be paid to Buyer a termination fee of "
            f"{usd(ProjectTriton.termination_fee)} (the \"Termination "
            f"Fee\"), representing approximately "
            f"{ProjectTriton.termination_fee_pct}% of the Equity Value, "
            f"by wire transfer of immediately available funds within two "
            f"(2) Business Days following such termination. (b) Reverse "
            f"Termination Fee. If this Agreement is terminated by the "
            f"Company pursuant to Section 8.01(e) due to Buyer's breach of "
            f"its obligation to consummate the Closing when all "
            f"conditions in its favor are satisfied, Buyer shall pay to "
            f"the Stockholders a reverse termination fee of "
            f"{usd(ProjectTriton.reverse_termination_fee)} (the \"Reverse "
            f"Termination Fee\") within two (2) Business Days following "
            f"such termination.")

    section(doc, "8.03", "Effect of Termination",
            "Termination of this Agreement pursuant to Section 8.01 "
            "shall be effective upon delivery of written notice of "
            "termination to the other Parties and shall result in this "
            "Agreement becoming void and of no further effect, except "
            "that Sections 8.02 (Termination Fees), 8.03 (Effect of "
            "Termination), 11.01 (Notices), 11.06 (Governing Law), and "
            "11.07 (Jurisdiction; Venue) shall survive termination, and "
            "no Party shall be relieved from liability for any willful "
            "breach of this Agreement that occurred prior to "
            "termination.")

    page_break(doc)

    # Article IX — Indemnification
    article_heading(doc, "IX", "Indemnification")

    section(doc, "9.01", "Survival",
            f"The representations and warranties set forth in Article III "
            f"and Article IV (other than the Fundamental Representations) "
            f"shall survive the Closing for a period of "
            f"{ProjectTriton.general_rep_survival_months} months. The "
            f"Fundamental Representations shall survive for "
            f"{ProjectTriton.fundamental_rep_survival_years} years "
            f"following the Closing. Covenants shall survive in "
            f"accordance with their terms.")

    section(doc, "9.02", "Indemnification by the Stockholders",
            "Subject to the limitations set forth in this Article IX, "
            "from and after the Closing, the Stockholders shall, "
            "severally and not jointly in proportion to their pro rata "
            "shares set forth on Schedule A, indemnify, defend, and hold "
            "harmless Buyer and its Affiliates (the \"Buyer Indemnified "
            "Parties\") from and against any and all Losses incurred by "
            "any Buyer Indemnified Party arising out of or resulting "
            "from: (a) any breach of any representation or warranty of "
            "the Company or any Stockholder set forth in Article III; "
            "(b) any breach of any covenant or agreement of the Company "
            "or any Stockholder set forth in this Agreement; or (c) any "
            "Specified Indemnification Matter.")

    section(doc, "9.03", "Limitations on Indemnification",
            "(a) Basket. The Stockholders shall not be liable under "
            "Section 9.02(a) (other than with respect to breaches of "
            "Fundamental Representations or fraud) until the aggregate "
            "amount of indemnifiable Losses exceeds $1,500,000 (the "
            "\"Basket\"), at which point the Stockholders shall be "
            "responsible for all Losses from the first dollar (i.e., the "
            "Basket is a tipping basket). (b) Cap. The aggregate "
            "indemnification obligations of the Stockholders under "
            "Section 9.02(a) (other than with respect to Fundamental "
            "Representations and fraud) shall not exceed the Escrow "
            "Amount. The aggregate indemnification obligations for "
            "breaches of Fundamental Representations and Specified "
            "Indemnification Matters shall not exceed the Equity Value. "
            "(c) Sole and Exclusive Remedy. From and after the Closing, "
            "the indemnification provisions of this Article IX shall be "
            "the sole and exclusive remedy of the Buyer Indemnified "
            "Parties for any Losses arising out of breaches of "
            "representations or warranties, except in the case of fraud, "
            "willful misconduct, or claims for specific performance.")

    section(doc, "9.04", "Procedures",
            "The Buyer Indemnified Party shall give prompt written "
            "notice of any Claim to the Stockholder Representative "
            "(failure to give prompt notice shall not relieve the "
            "indemnifying party of obligations except to the extent "
            "actually prejudiced). The Stockholder Representative shall "
            "have the right to assume the defense of any third-party "
            "Claim with counsel reasonably acceptable to Buyer, subject "
            "to customary procedures and Buyer's right to participate at "
            "its own expense. No settlement of any third-party Claim "
            "shall be effected without the consent of Buyer (not to be "
            "unreasonably withheld, conditioned, or delayed) if such "
            "settlement involves any non-monetary relief or admission "
            "of wrongdoing.")

    page_break(doc)

    # Article X — Tax matters (brief)
    article_heading(doc, "X", "Tax Matters")

    section(doc, "10.01", "Tax Returns",
            "The Stockholder Representative shall prepare and file all "
            "Tax Returns of the Company for taxable periods ending on or "
            "before the Closing Date. Buyer shall prepare and file all "
            "other Tax Returns. Each Party shall provide reasonable "
            "cooperation in connection with Tax matters.")

    section(doc, "10.02", "Section 338(h)(10) Election",
            "If permitted under applicable Law and elected by Buyer, the "
            "Parties shall make a joint election under Section 338(h)(10) "
            "of the Code with respect to the purchase of the Shares. "
            "Allocation of the purchase price for Tax purposes shall be "
            "determined in accordance with Schedule 10.02.")

    page_break(doc)

    # Article XI — Misc
    article_heading(doc, "XI", "Miscellaneous")

    section(doc, "11.01", "Notices",
            "All notices required or permitted hereunder shall be in "
            "writing and shall be deemed given when delivered personally, "
            "by reputable overnight courier, or by email (with confirmed "
            "receipt and contemporaneous delivery by overnight courier), "
            "in each case to the address or email address set forth on "
            "Schedule 11.01.")
    section(doc, "11.02", "Entire Agreement",
            "This Agreement, together with the Disclosure Schedules and "
            "the other documents delivered pursuant hereto, constitutes "
            "the entire agreement of the Parties with respect to the "
            "subject matter hereof and supersedes all prior agreements, "
            "understandings, and communications, whether written or "
            "oral.")
    section(doc, "11.03", "Amendment; Waiver",
            "This Agreement may be amended only by a written instrument "
            "signed by Buyer, the Company, and the Stockholder "
            "Representative. Any waiver of any provision shall be "
            "effective only if in writing and signed by the Party "
            "granting the waiver.")
    section(doc, "11.04", "Assignment",
            "No Party may assign its rights or delegate its obligations "
            "under this Agreement without the prior written consent of "
            "the other Parties, except that Buyer may assign its rights "
            "(but not its obligations) to any wholly-owned subsidiary or "
            "post-closing successor in interest.")
    section(doc, "11.05", "Severability",
            "If any provision of this Agreement is determined by a court "
            "of competent jurisdiction to be invalid or unenforceable, "
            "the remaining provisions shall continue in full force and "
            "effect, and the Parties shall negotiate in good faith to "
            "replace the invalid provision with a valid provision "
            "achieving the same economic effect.")
    section(doc, "11.06", "Governing Law",
            "This Agreement shall be governed by, and construed in "
            "accordance with, the laws of the State of Delaware, without "
            "regard to its conflict-of-laws principles.")
    section(doc, "11.07", "Jurisdiction; Venue",
            "Each Party submits to the exclusive jurisdiction of the "
            "Court of Chancery of the State of Delaware (and, if such "
            "court declines to exercise jurisdiction, the federal courts "
            "of the United States of America located in the District of "
            "Delaware) in any action or proceeding arising out of this "
            "Agreement, and waives any objection to venue therein.")
    section(doc, "11.08", "Counterparts; Electronic Execution",
            "This Agreement may be executed in counterparts and by "
            "electronic signature (including PDF, DocuSign, or similar), "
            "each of which shall be deemed an original and all of which "
            "together shall constitute one instrument.")

    paragraph(
        doc,
        "\nIN WITNESS WHEREOF, the Parties have executed this Stock "
        "Purchase Agreement as of the date first written above.",
        indent=0,
    )

    signature_block(doc, Aurora.legal_name, Aurora.ceo_name, "Chief Executive Officer")
    signature_block(doc, ProjectTriton.target_legal_name, ProjectTriton.target_ceo_name, "Chief Executive Officer")
    signature_block(
        doc, "STOCKHOLDER REPRESENTATIVE",
        ProjectTriton.target_general_counsel,
        "Solely in his capacity as Stockholder Representative",
    )

    doc.save(str(output_path))


def _defined(doc: docx.Document, term: str, definition: str) -> None:
    """Render a defined-term entry — bold term followed by italic definition."""
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = docx.shared.Inches(0.5)
    p.paragraph_format.space_after = docx.shared.Pt(6)

    quote_run = p.add_run("“")
    quote_run.font.name = "Times New Roman"
    quote_run.font.size = docx.shared.Pt(11)

    term_run = p.add_run(term)
    term_run.font.name = "Times New Roman"
    term_run.font.size = docx.shared.Pt(11)
    term_run.font.bold = True

    end_quote_run = p.add_run("”")
    end_quote_run.font.name = "Times New Roman"
    end_quote_run.font.size = docx.shared.Pt(11)

    body_run = p.add_run(f" means {definition}")
    body_run.font.name = "Times New Roman"
    body_run.font.size = docx.shared.Pt(11)
