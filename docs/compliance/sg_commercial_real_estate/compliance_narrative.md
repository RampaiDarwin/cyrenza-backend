> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# Cyrenza — Compliance Narrative for Singapore Commercial Real Estate Actors (Investors, Asset Managers, Agents, Property Managers, S-REITs)

**Status:** DRAFT (to be reviewed by Singapore solicitor specialised
in property + tax + financial-services regulation + data-protection
before client distribution)
**As of:** May 2026
**Scope:** Cyrenza-platform compliance for Singapore commercial real
estate actors — institutional investors (S-REITs under the Code on
Collective Investment Schemes; private REITs; Variable Capital
Companies (VCCs)); asset and investment managers (Capital Markets
Services licensees regulated by MAS); commercial real-estate agents
(CEA-licensed under the Estate Agents Act 2010); property managers;
developers; long-term holders
**Audience:** CISO / Data Protection Officer (DPO) / Managing
Director / Compliance Officer / Money Laundering Reporting Officer
(MLRO) of the client firm; in-house counsel evaluating AI tooling;
external auditor; MAS-regulated firm officer; CEA-licensed agent
key executive officer

---

## 1. Executive Summary

This document records Cyrenza's compliance posture relative to the
regulatory, tax, and professional obligations that apply to
Singapore commercial real estate actors when using an AI platform
to produce investment memoranda, underwriting models, lease
analyses, due-diligence reports, and other work product.

Cyrenza is a SaaS platform for generative AI with industry-specific
specialisation — the commercial real estate vertical is covered by
ten specialist agents (CRE Acquisition, CRE Underwriting, CRE Asset
Management, Investment Memorandum, Lease Abstraction, Tenant Credit
Analysis, Property Valuation, Market Analysis, Capital Markets
Advisory, Portfolio Strategy) under the supervision of the
CRE professional-output review service `cre-professional-output-review`.

**Regulatory and professional reference framework:**

1. **Land Titles Act 1993** — Torrens system; Singapore Land
   Authority (SLA) maintains the register; state-guaranteed title
2. **Conveyancing and Law of Property Act 1886** — common-law
   foundation for property dealings
3. **Stamp Duties Act 1929** — BSD (Buyer's Stamp Duty), ABSD
   (Additional Buyer's Stamp Duty), SSD (Seller's Stamp Duty) —
   the cooling-measure framework
4. **Property Tax Act 1960** — annual property tax based on
   Annual Value (AV)
5. **Planning Act 1998** — URA Master Plan zoning + plot ratio +
   use class
6. **Building Control Act 1989** — Building Plan approval +
   Temporary Occupation Permit (TOP) + Certificate of Statutory
   Completion (CSC)
7. **Securities and Futures Act 2001 + Code on Collective Investment
   Schemes** — S-REIT regime (MAS-administered)
8. **Estate Agents Act 2010** — Council for Estate Agencies (CEA)
   licensing of property agents
9. **Variable Capital Companies Act 2018** — VCC corporate fund
   vehicle (alternative to ICAVs / RAIFs in EU)
10. **Corruption, Drug Trafficking and Other Serious Crimes
    (Confiscation of Benefits) Act 1992 (CDSA)** — money laundering
    framework
11. **Terrorism (Suppression of Financing) Act 2002** — TF
    framework
12. **MAS Notice SFA04-N02** — AML/CFT obligations for fund-management
    licensees
13. **Significant Investments Review Act 2024** — Singapore FDI
    screening
14. **PDPA + AI Act analogue (Model AI Governance Framework
    + IMDA AI Verify)** — see SG Legal Compliance Pack

---

## 2. Land Title Registration (Torrens System)

### 2.1 Land Titles Act 1993

Singapore migrated to the **Torrens system** in 1993 — title is
**registered** rather than rooted in unregistered deed
investigation. The **Singapore Land Authority (SLA)** maintains
the register through the Land Titles Office.

* **State-guaranteed title** — subject to fraud and omitted-
  notification exceptions
* **Caveat system (Section 116 LTA)** — protects equitable interests
  pending registration
* **Survey + title plan** — compulsory for registered land
* **Indefeasibility of title** (Section 46 LTA) — registered owner's
  title is indefeasible against all but the original fraudster

### 2.2 Title Investigation

For registered land, the **title search** at SLA Integrated Land
Information System (INLIS) is the primary investigation, returning:

* Lot details + plan reference
* Registered owner
* Charges, mortgages, caveats, leases
* State leases / freehold designation

For the small residual unregistered title (predominantly older
freehold), Conveyancing and Law of Property Act 1886 governs and
deed-investigation continues.

### 2.3 State Lease vs Freehold

* **999-year leasehold** — economically equivalent to freehold for
  most practical purposes
* **99-year leasehold** — typical commercial / industrial tenure;
  remaining tenure is a key valuation driver (lease decay)
* **30-year leasehold** — common for industrial JTC sites
  (extendable subject to JTC approval)
* **Freehold** — older land grants; rare in commercial; commands
  premium

### 2.4 Cyrenza Contribution to Title Due Diligence

Cyrenza agents support:
* INLIS title-search structuring
* Tenure analysis + lease-decay impact on valuation
* Caveat + charge enumeration
* JTC-related lease-extension analysis (industrial)

**IMPORTANT:** Cyrenza does not replace the Singapore conveyancing
solicitor's title investigation. Title insurance is increasingly
common for cross-border CRE transactions but is not market-standard
for domestic Torrens-registered title.

---

## 3. Stamp Duty — Cooling-Measure Framework

### 3.1 BSD / ABSD / SSD Structure (Stamp Duties Act 1929)

Singapore deploys aggressive stamp-duty cooling measures:

| Component | Residential | Non-Residential / Commercial |
|---|---|---|
| Buyer's Stamp Duty (BSD) | 1-6 % graduated | 1-5 % graduated |
| Additional Buyer's Stamp Duty (ABSD) — citizens | 0-15 % by # properties | Generally not applicable |
| Additional Buyer's Stamp Duty (ABSD) — PRs | 5-25 % by # properties | Generally not applicable |
| Additional Buyer's Stamp Duty (ABSD) — foreigners | 60 % (post-April 2023) | Generally not applicable |
| Additional Buyer's Stamp Duty (ABSD) — entity buyers | 65 % | Industrial 1-3 %; commercial typically nil |
| Seller's Stamp Duty (SSD) — residential | 4-12 % if sold within 3 years | Generally not applicable |
| Seller's Stamp Duty (SSD) — industrial | 5-15 % if sold within 3 years | Industrial-specific scale |

**Critical for CRE:** **Pure commercial property is generally
outside the ABSD/SSD cooling-measure scope** — BSD applies but
the ABSD/SSD overlay is residential-focused. Industrial property
has its own 5-15 % SSD scale (3-year holding period).

### 3.2 Trust Transfers + ABSD on Trust

ABSD applies to **transfers into trust** with separate computation
rules. Trust structuring around residential property has been
significantly tightened post-2022 reforms.

**Reviewer mandatory check:** Investment memos to Singapore CRE
acquisition involving residential or industrial property MUST
explicitly address BSD + ABSD + SSD analysis. Memos silent on
cooling measures are flagged as **blocking issues**.

### 3.3 Stamp Duty on Lease

* **Lease stamp duty** — 0.4 % of total rent for tenure (Stamp
  Duties Act 1929)
* Payable by tenant within 14 days of execution
* Material for long-tenor commercial leases

---

## 4. URA Master Plan + Development Control

### 4.1 URA Master Plan

The **URA Master Plan** is the statutory zoning instrument under
the Planning Act 1998:

* **Use class designation** — residential, commercial, mixed-use,
  industrial (B1 / B2), business park, hotel, etc.
* **Plot ratio (GFA cap)** — gross floor area per land area
* **Building height controls** — by plot, by area
* **Conservation guidelines** — URA Conservation Manual

### 4.2 Permission Regime

* **Outline Permission (OP)** — preliminary feasibility check
* **Provisional Permission (PP)** — formal approval subject to
  conditions
* **Permission (P)** — full development permission
* **Development Charge** — payable for plot-ratio uplift / use-
  class change
* **Differential Premium (DP)** — payable on State land for
  enhanced use rights

### 4.3 Building Control Act 1989

* **Building Plan approval** — Building & Construction Authority
  (BCA)
* **Temporary Occupation Permit (TOP)** — interim approval for
  occupation pending CSC
* **Certificate of Statutory Completion (CSC)** — final occupation
  certificate

### 4.4 Cyrenza Contribution

Every CRE investment memo flags:
* URA Master Plan zoning + plot ratio + remaining unused GFA
* TOP / CSC status
* Differential Premium / Development Charge exposure on use-change

---

## 5. Commercial Lease Framework

### 5.1 Common-Law Foundation

Singapore commercial leases are governed by **common-law contract**
with relatively **light statutory tenant protection** compared to
Australia, UK, or Germany — there is no equivalent of UK LTA 1954
Part II security of tenure.

* **Office leases** — typically 3+3+3 or 5+5 year structures
* **Retail leases** — typically 3-5 year terms with short renewal
  options
* **Industrial leases** — typically aligned with JTC head-lease
  conditions

### 5.2 Service Charge + Outgoings

* Service-charge regime is contractual; URA / Real Estate Developers
  Association of Singapore (REDAS) best-practice frameworks
* Common-area maintenance + insurance + management-fee recharge
* GST-exclusive recovery commonly negotiated

### 5.3 Rent Review

* Most leases include **fixed-rate escalation** (typically 3 %
  annually) or **CPI-linked escalation**
* Open-market rent review at lease-renewal is common for office
  and retail
* Break-option clauses negotiated freely (often tenant-favourable
  in office; landlord-favourable in retail)

### 5.4 Cyrenza Lease Memo Coverage

Every lease abstraction for Singapore property addresses:
* Tenure remaining + extension rights
* Rent review mechanism (fixed / CPI / market)
* Break clauses + termination triggers
* Service charge cap + opex recovery scope
* Stamp duty payment status

---

## 6. Tax Framework — Ongoing Operations

### 6.1 Corporate Income Tax

* **17 % Corporate Income Tax** (one of the lowest globally —
  competitive vs Hong Kong 16.5 %, Ireland 12.5 % trading)
* **Partial tax exemption** + **Start-up Tax Exemption** schemes
* **Foreign-sourced income** — generally exempt under
  territorial system (subject to remittance + foreign tax)

### 6.2 Property Tax Act 1960

* **Annual Property Tax** — based on **Annual Value (AV)** as
  determined by IRAS Comptroller of Property Tax
* **Commercial property** — 10 % flat rate (post-2024 reform)
* **Residential property (owner-occupied)** — graduated 0-32 %
* **Residential property (non-owner-occupied)** — graduated 12-36 %
  (post-2024 reform)
* AV reviewed annually; revaluation cycle continuous

### 6.3 GST on Property

* **9 % GST** (current rate post-2024) on commercial property sale
  + commercial lease
* **Residential property** — generally GST-exempt
* **Industrial property** — GST applies
* GST registration threshold: SGD 1m turnover

### 6.4 S-REIT Regime

Singapore is a major REIT hub — the largest in Asia ex-Japan:

* **MAS regulatory framework** — Code on Collective Investment
  Schemes; REIT Manager licensing under SFA
* **Listed on SGX Mainboard**
* **75 %+ income** from real estate
* **90 %+ taxable-income distribution**
* **45 % gearing limit** (loan-to-value of asset value)
* **Tax-transparent** at REIT level — investors taxed on
  distributions
* **Foreign withholding tax** — 10 % on distribution to non-
  resident individuals (vs 17 % for non-resident corporates)

**Major S-REITs:** CapitaLand Integrated Commercial Trust, CapitaLand
Ascendas REIT, Mapletree Pan Asia Commercial Trust, Frasers Centrepoint
Trust, Frasers Logistics & Commercial Trust, Mapletree Industrial
Trust, Mapletree Logistics Trust, Keppel REIT.

**Reviewer mandatory check:** Memos on S-REIT acquisitions must
address gearing-limit headroom + distribution-yield sustainability —
silence on these is a **major issue**.

### 6.5 VCC (Variable Capital Companies)

* **Variable Capital Companies Act 2018** — VCC corporate fund
  vehicle for both retail and qualifying-investor funds
* **Tax incentives** — Section 13O / 13U enhanced-tier exemption
  + 13D offshore fund exemption
* Increasingly used for CRE-fund structuring

---

## 7. Foreign Investment Screening — Significant Investments Review Act 2024

### 7.1 Regime Overview

The **Significant Investments Review Act 2024** (SIRA 2024)
introduces a Singapore FDI screening regime.

* **Designated entities** — entities designated as critical to
  national security
* **Mandatory notification** — for ownership thresholds (5 %, 12 %,
  25 %) of designated entities
* **Reviewable acquisitions** — beyond designated entities, on
  national-interest grounds

### 7.2 CRE Touchpoints

Pure real-estate acquisitions are generally **outside SIRA scope**.
But:
* Acquisition of a Singapore CMS-licensed manager (REIT manager,
  fund manager) potentially within scope
* CRE with critical infrastructure (data centres, energy assets,
  PSA-controlled port hinterland)
* Sensitive locations — JTC industrial estates with strategic
  industries

**Cyrenza contribution:** SIRA risk flag in any investment memo
involving foreign acquirers of Singapore CRE platforms.

---

## 8. AML for Real Estate (CDSA + CEA Framework)

### 8.1 Reporting Entities

Under the **Corruption, Drug Trafficking and Other Serious Crimes
(Confiscation of Benefits) Act 1992 (CDSA)** and the **Terrorism
(Suppression of Financing) Act 2002**, CRE-relevant reporting
entities include:

* **Estate agents (CEA-licensed)** under the Estate Agents Act 2010
  + CEA Practice Circulars on AML/CFT
* **Solicitors** (when carrying out specified property transactions)
  — Law Society of Singapore AML/CFT Practice Direction
* **MAS-licensed financial entities** — banks, fund managers,
  trust companies; MAS Notice SFA04-N02

### 8.2 CDD Obligations

* **Customer Due Diligence (CDD)** — identification + verification
  of customer + beneficial owner (FATF-aligned)
* **Risk-based approach**
* **Enhanced CDD (ECDD)** — for PEPs, high-risk jurisdictions,
  complex transactions
* **Suspicious Transaction Reports (STRs)** to **Suspicious
  Transaction Reporting Office (STRO)** — Singapore's FIU within
  the Commercial Affairs Department of the Police
* **Beneficial ownership** — register obligations for entity
  customers

### 8.3 Retention Period

CDSA + MAS / CEA frameworks require retention of CDD records for
**5 years** from end of business relationship or completion of
transaction.

Cyrenza configures Singapore CRE clients with **5-year retention**
for KYC dossiers + CDD documents + STR filings.

### 8.4 Supervisory Authorities

* **Monetary Authority of Singapore (MAS)** — financial-sector
  reporting entities
* **Council for Estate Agencies (CEA)** — for property agents
* **Law Society of Singapore** — for solicitors
* **Suspicious Transaction Reporting Office (STRO)** — STR
  receiving authority

### 8.5 Cyrenza AML Contribution

* CRE agents structure CDD dossiers
* PEP screening + sanctions filtering (UN, EU, OFAC, MAS targeted
  financial sanctions list)
* Beneficial-owner reconciliation
* Risk classification of counterparty
* Full audit trail

**IMPORTANT:** Cyrenza does not replace MLRO judgment on whether a
situation qualifies as suspicious.

---

## 9. AI Governance for Proptech + CRE AI Tooling

### 9.1 Singapore AI Framework

Singapore does not have a binding AI Act analogous to EU 2024/1689.
Key framework instruments:

* **Model AI Governance Framework (Second Edition, 2020 — IMDA +
  PDPC)** — voluntary best-practice
* **Model AI Governance Framework for Generative AI (2024)** —
  GenAI-specific guidance
* **AI Verify** — IMDA AI testing toolkit (open-source)
* **MAS FEAT Principles** (Fairness, Ethics, Accountability,
  Transparency) — financial-sector AI guidance
* **PDPC Guide on AI + Personal Data** — PDPA-compliant AI
  deployment

### 9.2 Cyrenza Position

* Cyrenza-deployed AI is documented under MAS FEAT-aligned
  governance for MAS-regulated tenants
* PROV / WEB / FACT / CONSULT marker provenance supports
  transparency requirement
* Professional-output review service supports human-oversight expectation

### 9.3 Sector-Specific Considerations

* **AI valuation tools (AVMs)** — Singapore Institute of Surveyors
  and Valuers (SISV) standards apply; AVM output is supportive,
  not substitutive of registered valuer report
* **AI tenant-screening** — PDPA consent obligations + risk-based
  fairness testing
* **MAS-regulated entities** — Technology Risk Management
  Guidelines (2021) apply to AI deployment

---

## 10. Data Residency + Hosting

### 10.1 Available Regions

* **Singapore** — `ap-southeast-1` (default for Singapore tenants)
* **Tokyo** — `ap-northeast-1` (option for regional disaster
  recovery)
* **Sydney** — `ap-southeast-2` (option)

### 10.2 Cross-Border Transfers

Singapore PDPA permits cross-border transfer subject to:
* **Comparable protection** in the recipient jurisdiction, OR
* **Binding contractual obligations** (e.g. ASEAN MCCs)

Cyrenza default is in-region (Singapore) hosting; cross-border
optional via tenant `cross_border_inference_consent` opt-in with
TIA documentation.

### 10.3 MAS Outsourcing Guidelines

**MAS Guidelines on Outsourcing (2018, as amended)** apply to
MAS-regulated entities — IT outsourcing requires:
* Risk assessment + due diligence on service provider
* Service-level agreement
* Audit rights (regulator + financial institution)
* Business continuity + exit strategy
* Sub-outsourcing notification

**MAS Notice on Technology Risk Management (TRM, 2021)** —
operational + cyber resilience for MAS-regulated firms.

Cyrenza DPA includes standard clauses for MAS Outsourcing
Guidelines + TRM compliance.

---

## 11. Certifications + Audits

* **SOC 2 Type II** — annual audit; report available under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **MTCS (Multi-Tier Cloud Security) SS 584** — Singapore-specific
  cloud-security standard; Level 3 target Q4 2026
* **Cyber Essentials Mark + Cyber Trust Mark (CSA Singapore)** —
  cybersecurity certification scheme
* **MAS Outsourcing Guidelines compliance** for MAS-regulated
  mandates

---

## 12. Contractual Provisions

In the Master Service Agreement (MSA) for Singapore CRE actors:

1. **Data Processing Addendum (DPA)** under Singapore PDPA Section
   13A
2. **AML cooperation** — for Cyrenza-produced KYC dossiers:
   client availability + audit rights + 5-year retention
3. **MAS Outsourcing-Guidelines-aligned outsourcing-contract
   clauses** — for MAS-regulated mandates (notification, audit
   rights, sub-processor notification, exit strategy)
4. **MAS TRM-aligned** technology-risk clauses
5. **Data localisation** — default Singapore; contractually binding
6. **CEA-licensed-agent cooperation** — for CRE-agent mandates
   (CDD dossier audit support; CEA inspection support)
7. **Audit rights** — annual by client + ad-hoc on reasonable cause
8. **Termination rights** + **data portability** + **handover**
9. **Insurance** — professional indemnity + cyber + data breach

---

## 13. Verification Checklist for External Solicitor

| # | Verification point | Status |
|---|---|---|
| 1 | Land Titles Act 1993 (Torrens) reference accuracy + INLIS investigation | To verify |
| 2 | BSD + ABSD + SSD rate accuracy (residential, commercial, industrial) | To verify |
| 3 | Foreign-acquirer ABSD 60 % treatment correctly applied | To verify |
| 4 | URA Master Plan zoning + plot ratio framework accurate | To verify |
| 5 | Building Control Act TOP / CSC framework | To verify |
| 6 | S-REIT regime conditions (75/90/45 % thresholds) | To verify |
| 7 | VCC Section 13O / 13U / 13D incentive treatment | To verify |
| 8 | Property Tax Act 1960 commercial 10 % flat + AV mechanism | To verify |
| 9 | GST 9 % treatment on commercial sale + lease | To verify |
| 10 | SIRA 2024 thresholds + designated-entity framework | To verify |
| 11 | CDSA + CEA AML/CFT framework correctly described | To verify |
| 12 | 5-year CDD retention correctly configured | To verify |
| 13 | MAS Outsourcing Guidelines + TRM contract clauses | To verify |
| 14 | MAS FEAT Principles alignment (for MAS-regulated tenants) | To verify |
| 15 | Cross-border transfer protection (PDPA Section 26) | To verify |

---

## 14. Annexes

### Annex A — Glossary

* **ABSD** — Additional Buyer's Stamp Duty
* **AV** — Annual Value (Property Tax assessment)
* **AVM** — Automated Valuation Model
* **BCA** — Building & Construction Authority
* **BSD** — Buyer's Stamp Duty
* **CDD** — Customer Due Diligence
* **CDSA** — Corruption, Drug Trafficking and Other Serious Crimes
  (Confiscation of Benefits) Act 1992
* **CEA** — Council for Estate Agencies
* **CMS** — Capital Markets Services (MAS licence)
* **CSC** — Certificate of Statutory Completion
* **DP** — Differential Premium
* **DPA** — Data Processing Addendum
* **DPO** — Data Protection Officer
* **ECDD** — Enhanced Customer Due Diligence
* **FATF** — Financial Action Task Force
* **FEAT** — Fairness, Ethics, Accountability, Transparency
* **GFA** — Gross Floor Area
* **GST** — Goods and Services Tax
* **IMDA** — Infocomm Media Development Authority
* **INLIS** — Integrated Land Information System (SLA)
* **IRAS** — Inland Revenue Authority of Singapore
* **JTC** — JTC Corporation (industrial estate manager)
* **MAS** — Monetary Authority of Singapore
* **MLRO** — Money Laundering Reporting Officer
* **MTCS** — Multi-Tier Cloud Security (SS 584)
* **OP** — Outline Permission
* **PDPA / PDPC** — Personal Data Protection Act / Commission
* **PEP** — Politically Exposed Person
* **PP** — Provisional Permission
* **PROV** — Provenance marker (Cyrenza source-tracking)
* **PSA** — Port of Singapore Authority
* **REDAS** — Real Estate Developers Association of Singapore
* **SFA** — Securities and Futures Act 2001
* **SIRA** — Significant Investments Review Act 2024
* **SISV** — Singapore Institute of Surveyors and Valuers
* **SLA** — Singapore Land Authority
* **S-REIT** — Singapore Real Estate Investment Trust
* **SSD** — Seller's Stamp Duty
* **STR** — Suspicious Transaction Report
* **STRO** — Suspicious Transaction Reporting Office (Singapore FIU)
* **TIA** — Transfer Impact Assessment
* **TOP** — Temporary Occupation Permit
* **TRM** — Technology Risk Management (MAS)
* **URA** — Urban Redevelopment Authority
* **VCC** — Variable Capital Company

### Annex B — Contacts

* **Cyrenza DPO** — notified in DPA
* **Cyrenza Security Team** — notified in master agreement
* **Incident hotline (security incident)** — 24/7 hotline notified
  in DPA

---

**Status:** DRAFT — pending review by Singapore solicitor specialised
in property + tax + financial-services regulation + AML +
data-protection. Verification checklist (15 items) provided in
section 13.

**Date:** May 2026
