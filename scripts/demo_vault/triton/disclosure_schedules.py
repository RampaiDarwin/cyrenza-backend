"""Disclosure Schedules — exceptions to the seller's reps + warranties."""

from __future__ import annotations

from pathlib import Path

import docx

from ..facts import Aurora, ProjectTriton, date_long, usd, usd_in_millions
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
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "DISCLOSURE SCHEDULES", size=18)
    subtitle(doc, f"to the Stock Purchase Agreement dated as of {date_long(ProjectTriton.target_signing_date)}")
    subtitle(doc, "")
    subtitle(doc, "by and among")
    subtitle(doc, f"{Aurora.legal_name}, {ProjectTriton.target_legal_name},")
    subtitle(doc, "the Stockholders, and the Stockholder Representative")
    subtitle(doc, "")
    subtitle(doc, "[CONFIDENTIAL]")

    paragraph(
        doc,
        "These Disclosure Schedules (these \"Schedules\") are delivered by "
        f"{ProjectTriton.target_legal_name} (the \"Company\") to "
        f"{Aurora.legal_name} (\"Buyer\") in connection with the Stock "
        f"Purchase Agreement dated as of "
        f"{date_long(ProjectTriton.target_signing_date)} (the "
        f"\"Agreement\"). Capitalized terms used but not defined herein "
        f"have the meanings set forth in the Agreement.",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "Disclosure of any item in any Schedule is deemed to be disclosure "
        "for purposes of any other Schedule to the extent the relevance "
        "of such disclosure to such other Schedule is reasonably apparent "
        "on its face. The inclusion of any matter in these Schedules "
        "shall not be construed as an admission of materiality, an "
        "admission of liability, or a representation or admission that "
        "such matter is required to be disclosed.",
        align="justify", indent=0,
    )

    page_break(doc)
    memo_heading(doc, "Schedule 3.05(c) — Required Governmental Consents and Filings")
    paragraph(doc, "1. Pre-merger notification under the Hart-Scott-Rodino Antitrust Improvements Act of 1976, as amended (15 U.S.C. § 18a).", indent=0)
    paragraph(doc, "2. Notification under the Mexican Federal Economic Competition Law (Ley Federal de Competencia Económica), in connection with the Company's manufacturing operations in Monterrey, Nuevo León, Mexico.", indent=0)
    paragraph(doc, "3. Notification to the Texas Commission on Environmental Quality (TCEQ) regarding the change-of-control of TCEQ Permits Nos. ENV-2018-04412 (Houston Plant — Air Quality) and ENV-2021-00892 (Houston Plant — Industrial Wastewater).", indent=0)
    paragraph(doc, "4. Notification to the New Jersey Department of Environmental Protection regarding the transfer of ISRA approval associated with the Edison, NJ distribution center.", indent=0)
    paragraph(doc, "5. Filing of an updated Certificate of Status with the Secretary of State of Texas following Closing.", indent=0)

    page_break(doc)
    memo_heading(doc, "Schedule 3.05(d) — Material Contracts Requiring Counterparty Consent")
    paragraph(doc, "1. Master Supply Agreement, dated September 1, 2022, by and between the Company and Calpine Petrochemicals, Inc. (the \"Calpine MSA\"). Section 17.3 (Change of Control) requires written consent of Calpine Petrochemicals.", indent=0)
    paragraph(doc, "2. Manufacturing Lease Agreement, dated June 30, 2018, by and between the Company and Houston Industrial Properties, LP, with respect to the Memorial Drive facility. Section 22.04 requires landlord consent for any change of control resulting in a transfer of more than 50% of the Company's voting equity.", indent=0)
    paragraph(doc, "3. Senior Secured Credit Agreement, dated March 15, 2024, by and between the Company and Wells Fargo Bank, N.A., as Administrative Agent. To be repaid in full at Closing pursuant to a payoff letter (delivery contemplated by Section 2.04(a)(vi)).", indent=0)
    paragraph(doc, "4. Distribution Agreement, dated January 1, 2023, by and between the Company and Pacific Western Distributors, Inc. Section 14 requires consent for assignment, though the parties have not historically enforced this provision against the Company in change-of-control contexts.", indent=0)
    paragraph(doc, "5. Joint Development Agreement, dated November 12, 2024, by and between the Company and Stellartech Polymers Co. (Korea). Section 9.1 requires written consent of Stellartech for any change of control.", indent=0)

    page_break(doc)
    memo_heading(doc, "Schedule 3.07 — Absence of Changes (Exceptions Since Reference Date)")
    paragraph(doc, "1. On February 14, 2026, the Company entered into a one-year renewal of its Master Supply Agreement with Calpine Petrochemicals, Inc. on substantially the same economic terms as the prior agreement.", indent=0)
    paragraph(doc, "2. On March 7, 2026, the Company terminated its lease for the Atlanta, Georgia distribution facility (lease originally dated August 1, 2017) and entered into a new lease at 4250 International Boulevard, Atlanta, GA, dated March 12, 2026.", indent=0)
    paragraph(doc, "3. On March 25, 2026, the Company adopted a new equity-incentive plan covering 250,000 shares of restricted stock, of which 187,500 have been granted to senior management. These RSUs will be cancelled at Closing in accordance with Section 6.07 of the Agreement.", indent=0)
    paragraph(doc, "4. On April 2, 2026, the Company received a notice of contemplated audit from the Texas Comptroller of Public Accounts with respect to sales-and-use Tax for periods 2022–2024. The audit has not commenced as of the date of these Schedules.", indent=0)
    paragraph(doc, "5. The Company recognized $1.4 million of bad-debt expense in March 2026 in connection with the bankruptcy filing of its customer Northgate Building Products, LLC. The Company maintains directors-and-officers and trade-credit insurance with respect to such matters; coverage analysis is in process.", indent=0)

    page_break(doc)
    memo_heading(doc, "Schedule 3.08 — Material Contracts")
    paragraph(doc, "Customer Agreements (Top 10 by FY 2025 revenue):", indent=0, bold=True)
    for entry in [
        "1. Master Supply Agreement with Calpine Petrochemicals, Inc., dated 09/01/2022 — FY 2025 revenue $42.6M",
        "2. Master Purchase Agreement with Northgate Building Products, LLC, dated 04/15/2021 — FY 2025 revenue $24.1M (NOTE: counterparty filed Chapter 11 March 2026; see Schedule 3.07)",
        "3. Supply Agreement with Western Industrial Coatings, Inc., dated 06/01/2023 — FY 2025 revenue $19.8M",
        "4. Distribution Agreement with Pacific Western Distributors, Inc., dated 01/01/2023 — FY 2025 revenue $17.2M",
        "5. Master Service Agreement with Bridgemark Manufacturing Co., dated 11/01/2024 — FY 2025 revenue $15.4M",
        "6. Customer Agreement with Concordia Industrial Group, dated 02/14/2023 — FY 2025 revenue $12.9M",
        "7. Supply Agreement with Henley Marine Coatings, Inc., dated 03/01/2024 — FY 2025 revenue $11.7M",
        "8. Master Purchase Agreement with Apex Aerospace Manufacturing, LLC, dated 07/15/2022 — FY 2025 revenue $10.4M",
        "9. Distribution Agreement with Texas Coatings Distributors, dated 09/01/2021 — FY 2025 revenue $9.8M",
        "10. Supply Agreement with Northeastern Building Products Co-op, dated 12/01/2023 — FY 2025 revenue $9.1M",
    ]:
        paragraph(doc, entry, indent=0.25)

    paragraph(doc, "\nSupplier Agreements (Top 10 by FY 2025 spend):", indent=0, bold=True)
    for entry in [
        "1. Olin Corporation — Epoxy resin supply contract dated 04/01/2022 — FY 2025 spend $28.4M",
        "2. Dow Chemical Company — Polymer feedstock supply contract dated 06/15/2022 — FY 2025 spend $19.7M",
        "3. BASF Corporation — Pigment + additive supply contract dated 03/01/2023 — FY 2025 spend $14.2M",
        "4. ExxonMobil Chemical Company — Solvent supply contract dated 11/15/2021 — FY 2025 spend $11.6M",
        "5. Honeywell International, Inc. — Specialty additive contract dated 01/15/2024 — FY 2025 spend $9.8M",
        "6. Centerpoint Energy — Natural-gas supply (Houston Plant) — FY 2025 spend $8.4M",
        "7. CFE Suministrador (Mexico) — Electricity supply (Monterrey Plant) — FY 2025 spend $6.9M",
        "8. R.E. Carroll, Inc. — Specialty chemicals distribution — FY 2025 spend $5.7M",
        "9. Praxair, Inc. — Industrial gases (Houston + Monterrey) — FY 2025 spend $4.8M",
        "10. KION North America, Corp. — Forklift fleet lease + service — FY 2025 spend $3.2M",
    ]:
        paragraph(doc, entry, indent=0.25)

    page_break(doc)
    memo_heading(doc, "Schedule 3.09(a) — Owned Real Property")
    paragraph(doc, "1. 5500 Memorial Drive, Houston, Texas 77007 — corporate headquarters and primary manufacturing facility (98,400 sq. ft. on 12.4 acres). Acquired April 2010. Subject to Deed of Trust dated March 15, 2024 in favor of Wells Fargo Bank, N.A. (to be released at Closing pursuant to the payoff letter referenced in Schedule 3.05(d)).", indent=0)
    paragraph(doc, "2. 8400 Highway 90 West, Sealy, Texas 77474 — undeveloped land (62.5 acres), held for potential plant expansion. Acquired January 2019. No financing encumbrances.", indent=0)

    memo_heading(doc, "Schedule 3.09(b) — Leased Real Property")
    paragraph(doc, "1. Carretera Monterrey-Saltillo Km 14, Santa Catarina, Nuevo León 66351, Mexico — manufacturing facility (76,000 sq. ft.) leased from Inmobiliaria Industrial Santa Catarina S.A. de C.V. Lease dated August 1, 2018; current term expires July 31, 2028 with two five-year renewal options.", indent=0)
    paragraph(doc, "2. 285 Edison Boulevard, Edison, New Jersey 08837 — distribution center (38,500 sq. ft.) leased from Edison Industrial Park, LLC. Lease dated June 1, 2020; current term expires May 31, 2030.", indent=0)
    paragraph(doc, "3. 5400 Goodman Avenue, Riverside, California 92504 — distribution center (29,200 sq. ft.) leased from Coastal Industrial Properties, LP. Lease dated October 15, 2022; current term expires October 14, 2027.", indent=0)
    paragraph(doc, "4. 4250 International Boulevard, Atlanta, Georgia 30354 — distribution center (24,800 sq. ft.) leased from Atlanta Industrial Centers, LLC. Lease dated March 12, 2026 (replacement of prior Atlanta facility — see Schedule 3.07); term expires March 11, 2031.", indent=0)
    paragraph(doc, "5. 12 East 49th Street, 18th Floor, New York, New York 10017 — corporate-development satellite office (3,800 sq. ft.) leased from 49th Street Properties, LLC. Lease dated September 1, 2023; term expires August 31, 2026.", indent=0)

    page_break(doc)
    memo_heading(doc, "Schedule 3.11 — Pending and Threatened Litigation")
    paragraph(
        doc,
        "1. Cabrera v. Polaris Materials, Inc. — Cause No. 2025-CI-08147, "
        "295th Judicial District Court of Harris County, Texas. Wage-and-"
        "hour collective action filed October 14, 2025 by 14 named "
        "plaintiffs alleging unpaid overtime under the Fair Labor "
        "Standards Act. The Company has answered and discovery is "
        "in process. Estimated exposure: $1.4M-$2.2M including "
        "attorneys' fees if certified as a collective action; under "
        "$500K if disposed at the individual level.",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "2. Northgate Building Products, LLC v. Polaris Materials, Inc. "
        "— Adv. Proc. No. 26-50112, U.S. Bankruptcy Court for the "
        "Northern District of Texas. Avoidance action filed March 28, "
        "2026 by the Northgate Chapter 11 trustee seeking to recover "
        "approximately $980,000 in alleged preference payments made by "
        "Northgate to the Company in the 90 days preceding Northgate's "
        "April 14, 2026 bankruptcy filing. The Company believes it has "
        "complete defenses (ordinary course of business, contemporaneous "
        "exchange) and is preparing a motion to dismiss.",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "3. Estate of Marcelina Vega v. Polaris Materials de México, "
        "S.A. de C.V. — Junta Local de Conciliación y Arbitraje, Nuevo "
        "León, Expediente 245/2025. Wrongful-death claim arising from a "
        "March 2025 forklift accident at the Monterrey facility. The "
        "Company's commercial general liability insurer (Liberty Mutual, "
        "policy LM-NC-4471892) has accepted coverage and is defending. "
        "Estimated exposure within policy limits ($5M).",
        align="justify", indent=0,
    )

    page_break(doc)
    memo_heading(doc, "Schedule 3.13 — Environmental Matters")
    paragraph(
        doc,
        "1. ISRA Compliance — Edison, NJ. The Edison distribution "
        "center is subject to the New Jersey Industrial Site Recovery "
        "Act (ISRA) at the time of any change of control. The Company "
        "has retained Geosyntec Consultants, Inc. to prepare a "
        "Preliminary Assessment Report and Site Investigation Report; "
        "preliminary work indicates no remediation is required, but "
        "final filings remain pending.",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "2. Houston Plant Air Permit Renewal. TCEQ Air Permit No. "
        "ENV-2018-04412 expires July 31, 2026. The Company submitted "
        "a renewal application on January 15, 2026; the renewal is "
        "expected to be granted on existing terms but had not issued as "
        "of the date of these Schedules.",
        align="justify", indent=0,
    )
    paragraph(
        doc,
        "3. Historical Solvent Release — Houston Plant. A 2014 "
        "Phase II environmental site assessment identified subsurface "
        "soil and groundwater impacts from historical solvent use. The "
        "Company entered into a Voluntary Cleanup Agreement with TCEQ "
        "(VCP No. 2014-1147) and completed remediation in 2018. TCEQ "
        "issued a Certificate of Completion on November 8, 2018; the "
        "Company is not aware of any subsequent matters relating to this "
        "release.",
        align="justify", indent=0,
    )

    page_break(doc)
    memo_heading(doc, "Schedule 3.18 — Top Customers and Suppliers (Cross-reference)")
    paragraph(doc, "Top customers and suppliers are listed on Schedule 3.08 (Material Contracts). For each, the Company has had no material disputes during the past 24 months and no notice of intent to terminate or materially reduce the relationship, except as disclosed in Schedule 3.07 (Northgate bankruptcy).", indent=0)

    page_break(doc)
    memo_heading(doc, "Schedule 5.01 — Permitted Pre-Closing Actions")
    paragraph(doc, "Notwithstanding the conduct-of-business covenant in Section 5.01, the Company is permitted to take the following actions without Buyer's prior consent:", indent=0)
    paragraph(doc, "1. Make ordinary-course capital expenditures consistent with the FY 2026 capital budget previously delivered to Buyer (Schedule 5.01(b), aggregate $4.2M for the year).", indent=0)
    paragraph(doc, "2. Renew or extend customer and supplier contracts on substantially the same terms upon their scheduled expiration.", indent=0)
    paragraph(doc, "3. Pay ordinary-course bonuses earned through Closing in accordance with existing compensation programs.", indent=0)
    paragraph(doc, "4. Settle the Cabrera v. Polaris Materials litigation referenced in Schedule 3.11 for an aggregate amount not exceeding $750,000, after consultation with Buyer.", indent=0)

    doc.save(str(output_path))
