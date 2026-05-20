# Cyrenza — Compliance Pack for Singapore Residential Real Estate Actors (Estate Agents, Salespersons, Property Managers, Valuers)

**Status:** DRAFT (to be reviewed by Singapore counsel with property-
agency + landlord-and-tenant + AML + valuation expertise before client
distribution)
**Last updated:** May 2026
**Scope:** Cyrenza platform compliance for Singapore residential real
estate actors — Estate Agents (Estate Agent Licensee — EAL) and
Salespersons (RES) registered with the Council for Estate Agencies
(CEA) under the Estate Agents Act 2010; Managing Agents under the
Building Maintenance and Strata Management Act (BMSMA); registered
valuers and members of the Singapore Institute of Surveyors and
Valuers (SISV)
**Audience:** Key Executive Officer (KEO) / Compliance Officer of
client firm; Data Protection Officer (DPO); CEA Registration Officer;
AML Compliance Officer; external auditor

---

## 1. Executive Summary

This document describes Cyrenza's compliance posture in respect of
the regulatory and professional requirements that apply to Singapore
residential real estate actors when using an AI platform to produce
brokerage services, valuations, listings, and contract-support
documents.

Cyrenza is a SaaS platform offering generative AI with industry-
specific specialisation. The Residential Real Estate vertical
includes specialist agents for valuation (CMA / residential
valuation), brokerage, contract preparation, tenant screening
(within data-protection bounds), and market intelligence.

**Regulatory and professional reference frameworks:**

1. **Estate Agents Act 2010 + Estate Agents (Estate Agency Work)
   Regulations 2010** — CEA registration regime; Estate Agent
   licence (EAL) + Salesperson registration (RES); Continuing
   Professional Development (CPD) requirement
2. **CEA Practice Circulars + Code of Ethics and Professional
   Client Care** — professional conduct
3. **Stamp Duties Act 1929 (as amended)** — Buyer's Stamp Duty
   (BSD) + Additional Buyer's Stamp Duty (ABSD) + Seller's Stamp
   Duty (SSD) cooling-measure framework
4. **Conveyancing and Law of Property Act 1886 + Land Titles Act
   1993** — Singapore Land Authority (SLA) Torrens-style register;
   Option to Purchase (OTP) / Sale and Purchase Agreement (S&P)
   chain
5. **Housing and Development Act + Housing and Development Board
   (HDB) Resale framework** — HDB eligibility + Minimum Occupation
   Period (MOP) + ethnic integration policy + citizenship
   restrictions
6. **Residential Property Act 1976** — restrictions on foreign
   ownership of landed residential property
7. **Building Maintenance and Strata Management Act 2004 (BMSMA)**
   — strata management; Managing Agent registration; AGM + sinking
   fund obligations; Strata Titles Boards
8. **Property Tax Act 1960** — annual residential property tax
9. **Goods and Services Tax Act 1993** — GST framework (residential
   transactions GST-exempt; agency services GST-applicable)
10. **Corruption, Drug Trafficking and Other Serious Crimes
    (Confiscation of Benefits) Act 1992 (CDSA)** — proceeds of
    crime regime + suspicious transaction reporting
11. **Terrorism (Suppression of Financing) Act 2002** — terrorism-
    financing
12. **CEA AML Practice Guidelines (most recent edition)** + EAA
    Section 32 — CEA-specific AML supervisory regime for property
    transactions
13. **Personal Data Protection Act 2012 (PDPA)** + **Do Not Call
    (DNC) Registry** — see Singapore Legal Compliance Pack
14. **Model AI Governance Framework (PDPC) + AI Verify Foundation
    (IMDA)** — non-statutory AI governance
15. **EU AI Act extraterritoriality** — limited; see Singapore
    Legal Compliance Pack

---

## 2. Real Estate Broker Regulation — CEA + Estate Agents Act

### 2.1 CEA Registration — Estate Agents Act 2010

The **Council for Estate Agencies (CEA)** is the statutory regulator
established under the Estate Agents Act 2010 (commenced 22 October
2010), administered by the Ministry of National Development.

**Two licence types:**

* **Estate Agent (EA)** — licensed estate agency firm (EAL —
  Estate Agent Licence)
  * Key Executive Officer (KEO) requirement (s.10) — KEO must
    have at least 3 years of property agency work experience +
    pass examination
  * Professional indemnity insurance — minimum SGD 500,000 per
    claim / SGD 1 million aggregate
  * Annual licence renewal
* **Salesperson (RES — Real Estate Salesperson)** — individual
  agent
  * Pass Real Estate Salesperson (RES) examination
  * Be sponsored by a licensed Estate Agent
  * Annual registration renewal
  * Mandatory CPD: 6 credit hours per year (4 professional + 2
    generic)

**Public register:** CEA maintains a public register of all licensed
EAs + registered RES at cea.gov.sg.

### 2.2 Code of Ethics and Professional Client Care

The **CEA Code of Ethics and Professional Client Care** (under
EAA s.6) prescribes:

* **Service agreement** — written, signed before commencement;
  prescribed estate agency agreement form
* **Commission disclosure** — written disclosure to all parties;
  no double-commission without explicit consent
* **Conflict of interest** — written disclosure; CEA's "Cooling-
  Measures" specific rules
* **Advertising standards** — accurate property + agent
  identification; CEA Practice Guidelines on advertising
* **Transaction handling** — OTP exercise within prescribed
  windows; client-money handling
* **Continuing Professional Development (CPD)** — mandatory

### 2.3 Estate Agency Agreement Forms

Four CEA prescribed forms (as of 2024):

* **Form 1 — Exclusive Estate Agency Agreement (Sale)** by Vendor
* **Form 2 — Exclusive Estate Agency Agreement (Purchase)** by
  Buyer
* **Form 3 — Estate Agency Agreement (Lease)** by Landlord
* **Form 4 — Estate Agency Agreement (Tenancy)** by Tenant

The forms are mandatory; bespoke variations require CEA approval.

### 2.4 Cyrenza Support — CEA + Estate Agents

* `residential-listing-agent` agent generates marketing material
  including CEA EAL / RES registration number placeholder
* `residential-buyer-agent` agent supports buyer-side OTP review
* Reviewer specialist `system-reviewer-residential-re` with
  SG-CHECKLIST flags as blocking:
  * Marketing without CEA EAL / RES registration numbers
  * Estate agency agreement omitting prescribed-form language
  * Commission arrangements suggesting double-dipping without
    written consent

---

## 3. Acquisition + Transfer Mechanics

### 3.1 Singapore Land Authority + Land Titles Act

Singapore operates a unified **Torrens-style register** under the
**Land Titles Act 1993**:

* **Singapore Land Authority (SLA)** — registry administrator
* **Title** — indefeasible upon registration (statutory
  guarantee)
* **Caveat** — buyer caveats lodged at OTP exercise to protect
  interest pending completion
* **Memorial of Transfer** — registered to effect ownership
  transfer

### 3.2 Option to Purchase (OTP) → Sale and Purchase

The Singapore conveyancing sequence has a distinctive 3-stage
contract structure:

1. **Option to Purchase (OTP)** — issued by vendor to buyer; **1%
   option fee** (residential) typically paid; **2-week (14
   calendar days) exercise window** for resale residential / **3
   weeks** for new launch (developer-issued OTPs)
2. **Exercise of Option** — buyer pays **4% balance of deposit**
   (5% total deposit including option fee) within exercise window
3. **Sale and Purchase Agreement (S&P)** — completed within 8-12
   weeks; balance of purchase price paid; transfer registered

### 3.3 HDB Resale Specifics

For HDB resale flats (~75% of Singapore residential stock):

* **HDB Eligibility** — citizenship / PR status + family nucleus
  + income ceiling + ethnic-quota (Ethnic Integration Policy /
  EIP) + Singapore Permanent Resident Quota
* **Minimum Occupation Period (MOP)** — 5 years from key
  collection before resale
* **HDB Resale Portal** — mandatory transaction route since 2018;
  HDB processes the transaction (no Conveyancing Lawyer required
  in standard cases)
* **HDB Resale Price Index (RPI)** — quarterly published by HDB
* **Valuation** — HDB Valuation Report required for buyers
  obtaining HDB loan; Cash Over Valuation (COV) tracking

### 3.4 Foreign Ownership — Residential Property Act 1976

* **Landed residential property** (bungalows, semi-detached,
  terraces) — foreign nationals require **Land Dealings (Approval)
  Unit (LDAU) approval** under the Residential Property Act
* **Non-restricted residential property** (apartments,
  condominiums, executive condominiums after MOP) — foreign
  nationals can purchase without restriction (subject to ABSD)
* **Sentosa Cove** — special exemption regime
* **Public housing (HDB)** — citizenship-based restrictions
  (citizens + PRs subject to eligibility conditions)

### 3.5 Cyrenza Support — Conveyancing

* `residential-property-due-diligence` agent processes title
  searches + caveats + lease tenure information
* `document_extract` tool processes OTP / S&P PDFs for the
  buyer-side review

---

## 4. Tax Framework — BSD + ABSD + SSD + Property Tax

### 4.1 Buyer's Stamp Duty (BSD) — Stamp Duties Act 1929

| Consideration band | Rate |
|---|---|
| First SGD 180,000 | 1% |
| Next SGD 180,000 | 2% |
| Next SGD 640,000 | 3% |
| Next SGD 500,000 | 4% |
| Next SGD 1,500,000 | 5% |
| Above SGD 3,000,000 | 6% |

Higher tier (5% and 6%) introduced in February 2023 budget.

### 4.2 Additional Buyer's Stamp Duty (ABSD) — Cooling Measures

ABSD rates applied **on top of BSD**, by buyer profile + property
count (post-26 April 2023 rates):

| Buyer profile | 1st residential property | 2nd residential property | 3rd+ residential property |
|---|---|---|---|
| Singapore Citizen (SC) | 0% | 20% | 30% |
| Singapore Permanent Resident (SPR) | 5% | 30% | 35% |
| Foreigner (non-SC/SPR) | 60% | 60% | 60% |
| Entity | 65% | 65% | 65% |
| Trustee | 65% | 65% | 65% |
| Housing Developer | 35% (+5% non-remittable) | (same) | (same) |

* **Spousal exception** — first property purchased by SC + non-
  SC spouse jointly: 0% ABSD if SC owns no other Singapore
  residential property
* **ABSD Remission** — second-property remission for SC married
  couples upgrading from HDB → private (within 6 months of disposing
  HDB)
* **Free Trade Agreement (FTA) reliefs** — US, Iceland, Liechtenstein,
  Norway, Switzerland nationals + PRs treated as SC for ABSD

### 4.3 Seller's Stamp Duty (SSD)

SSD on residential disposal **within 3 years** of acquisition
(post-March 2017 rates):

| Holding period | SSD rate |
|---|---|
| Up to 1 year | 12% |
| 1 – 2 years | 8% |
| 2 – 3 years | 4% |
| Beyond 3 years | 0% |

(Industrial property has separate SSD regime; residential SSD was
introduced in 2010 then progressively recalibrated.)

### 4.4 Annual Property Tax — Property Tax Act 1960

**Annual Value (AV)**-based:

* **Owner-occupied residential** — progressive 0% (first SGD
  12,000 AV) up to 32% (above SGD 100,000 AV) — rates increased
  from 2023 budget
* **Non-owner-occupied residential** — progressive 12% to 36% —
  steeper than owner-occupied
* **AV** — IRAS estimated annual rental value; reviewed regularly

### 4.5 Cyrenza Support — Tax

* `residential-property-valuation` agent surfaces relevant BSD +
  ABSD bands in valuation reports
* Reviewer flags as blocking: foreign buyer transaction without
  ABSD 60% confirmation; HDB resale within MOP

---

## 5. Tenant Protection + Lease Law

### 5.1 No Statutory Rent Control

Unlike Germany (Mietpreisbremse) or Ireland (RPZ), Singapore has
**no statutory rent cap** for the private residential market.
Residential leases are governed by:

* **Common law contract principles** (Singapore inherited English
  common law, Application of English Law Act 1993)
* **Tenancy agreements** typically drafted under SISV / industry
  standard templates
* **Landlords and Tenants Act 1953** — narrow application, mainly
  pre-1959 tenancies

### 5.2 HDB-Specific Letting Rules

For HDB flats:
* **Minimum letting period** — 6 months (as at 2024)
* **Maximum tenants** — 6 persons (4-room and larger; 4 persons
  for 3-room and smaller)
* **Approval required** — owner must seek HDB approval before
  letting (online via HDB website)
* **Tenant eligibility** — non-Malaysians subject to limit per
  flat

### 5.3 Stamp Duty on Lease (Tenancy Agreement)

* Lease ≤ 4 years: 0.4% of total rent
* Lease > 4 years: 0.4% of 4 × average annual rent
* Payable within 14 days of execution

### 5.4 PMT — Public Sector Property Management

For HDB common areas + executive condominium common areas, the
Town Council manages public-area maintenance; private estates
have Managing Agents under BMSMA.

### 5.5 Cyrenza Support — Tenant Law

* `residential-leasing-agent` agent generates compliant lease
  drafts per industry standard
* Reviewer flags as blocking:
  * HDB letting drafts violating MOP / minimum-letting / approval
    requirements
  * Lease-stamp-duty omissions

---

## 6. Energy Efficiency + Sustainability

### 6.1 Building Control Regulations + BCA Green Mark

Singapore's energy-efficiency regime is **building-design-led**
rather than EPC-led:

* **Building Control Act 1989 + Building Control (Environmental
  Sustainability) Regulations 2008** — minimum environmental
  sustainability standards for new buildings + major retrofits
* **BCA Green Mark Scheme** — voluntary certification (Certified /
  Gold / Gold-Plus / Platinum); mandatory for public-sector
  developments + tenders since 2008
* **Super Low Energy (SLE) Building** — voluntary higher tier

### 6.2 No EPC-Style Mandatory Disclosure (Yet)

Unlike EU member states (EPBD-driven Building Energy Rating /
Energieausweis / EPC), Singapore does not yet require energy
performance certificates on residential sale or lease.

* **BCA Green Mark Certification (Existing Buildings)** —
  voluntary; some larger residential developments hold it
* **Sustainability Reporting** — listed REITs and developers
  subject to SGX-regulated sustainability disclosure (TCFD-aligned)

### 6.3 Singapore Green Plan 2030 + Direction of Travel

* **80-80-80 Goal** — 80% buildings green by 2030; 80% new
  buildings SLE by 2030; 80% improvement in energy efficiency
* **Mandatory Energy Improvement Regime** in development for
  large existing buildings (under consultation)

### 6.4 Cyrenza Support — Sustainability

* `residential-listing-agent` agent surfaces BCA Green Mark
  certification level when available
* Reviewer flags claims of "green" or "energy efficient" where
  no certification supports the claim

---

## 7. AML for Real Estate Brokers

### 7.1 CDSA + TSOFA + CEA AML Supervisory Regime

Estate agency firms + salespersons are subject to the **Corruption,
Drug Trafficking and Other Serious Crimes (Confiscation of
Benefits) Act 1992 (CDSA)** + **Terrorism (Suppression of Financing)
Act 2002 (TSOFA)** as **regulated dealers** for AML purposes.

The **CEA AML Practice Guidelines** (issued under EAA s.6) are
the operational AML rulebook for estate agency firms.

### 7.2 Estate Agency AML Obligations

* **Customer Due Diligence (CDD)** — every property transaction
  * Identification + verification of seller + buyer + tenant +
    landlord
  * Beneficial ownership identification (≥ 25% control)
  * Politically Exposed Person (PEP) screening
* **Enhanced Due Diligence (EDD)** — high-risk:
  * PEPs + close associates
  * High-risk jurisdictions
  * Large cash transactions (CDSA threshold)
  * Complex / unusual ownership structures
* **Suspicious Transaction Report (STR)** — Section 39 CDSA — to
  Suspicious Transaction Reporting Office (STRO) at the
  Commercial Affairs Department (CAD)
* **Record Retention** — 5 years (CDSA) — extending to 6 years
  under CEA Practice Guidelines

### 7.3 CEA Practice Circulars on AML

* Periodic CEA Practice Circulars update specific AML obligations
  (e.g., 2018 circular on shell-company red flags; 2022 circular
  on virtual asset payment red flags)
* Estate agency firm must designate an AML Compliance Officer

### 7.4 MAS + STRO Coordination

* **Monetary Authority of Singapore (MAS)** — AML/CFT regulator
  for financial institutions; not direct regulator of estate
  agencies but coordinates with CEA
* **STRO** — central STR receiver
* **Sanctions screening** — UN consolidated list (Singapore is UN
  member); MAS sanctions list; OFAC where US-nexus

### 7.5 Cyrenza Support — AML

* **KYC / Identification** — `residential-buyer-onboarding` and
  `residential-seller-onboarding` agents structure CDD records
* **Beneficial ownership** — corporate purchaser BO mapping
* **PEP screening** — integration with PEP databases
* **Risk classification** — low / standard / high
* **Retention** — automatic 6-year retention configured (CEA
  alignment); lock against premature deletion
* **Sanctions screening** — UN / MAS / OFAC consolidated list
  integration

**IMPORTANT:** Cyrenza does not replace the AML Compliance
Officer's judgement. STR filing remains the firm's decision via
direct submission to STRO.

---

## 8. Consumer Protection

### 8.1 Consumer Protection (Fair Trading) Act 2003 (CPFTA)

* **Section 4** — prohibits unfair practices (false claims,
  misleading representations, taking advantage)
* **Singapore Tribunal for Consumer Claims (STCC)** for low-
  value claims (≤ SGD 30,000)
* **Lemon Law** — applies to consumer goods, residential property
  fixtures (where supplied with property) potentially in scope

### 8.2 CEA Consumer Guides + Mediation

* **CEA Consumer Guide** — published guidance on rights + agent
  duties
* **CEA Dispute Resolution Scheme (DRS)** — mediation between
  consumer + agent
* **Small Claims Tribunals** — SGD 20,000 limit (extendable to
  SGD 30,000 by consent) for consumer-agent disputes

### 8.3 Caveat Emptor

Singapore residential property follows **caveat emptor**:
* Buyer responsible for due diligence + structural surveys
* Vendor obligation limited to no fraudulent concealment
* "Sold with vacant possession" the most common warranty

### 8.4 BMSMA + Multi-Unit Developments

For strata-titled developments (condominiums, executive
condominiums, apartments):
* **Management Corporation Strata Title (MCST)** must be
  established within 1 year of strata title issuance
* **Annual General Meeting (AGM)** + budget + sinking fund
  obligations
* **Managing Agent** registration with BCA (for condos > 200
  units)
* **Strata Titles Boards** — disputes adjudication

### 8.5 Cyrenza Support — Consumer Protection

* `residential-listing-agent` agent reviews marketing for CPFTA
  unfair-practice risks
* Reviewer flags as blocking: marketing claims without
  substantiation; missing CEA-prescribed disclosures

---

## 9. AI Governance for Proptech

### 9.1 Singapore AI Regulatory Approach — Soft Law

Unlike the EU (binding AI Act), Singapore favours **soft-law
governance**:

* **Model AI Governance Framework (PDPC, 2nd edition 2020 +
  Generative AI extension 2024)** — voluntary; principles-based
* **AI Verify Foundation (IMDA, 2023)** — open-source AI
  governance testing toolkit
* **Generative AI Evaluation Sandbox (IMDA, 2023)**
* **Sectoral approach** — MAS FEAT Principles (Finance) + MOH
  AI in Healthcare Guidelines (Healthcare) + (forthcoming) IMDA
  high-risk AI guidance

### 9.2 PDPA Section 17 — Automated Decisions

PDPA does NOT have an Article-22-equivalent automated-decision
prohibition (unlike GDPR), but:
* **PDPC Advisory Guidelines on Use of Personal Data in AI
  Recommendation and Decision Systems** (2024) — soft guidance
* **DNC + Marketing Consent** rules apply to property leads

### 9.3 EU AI Act Extraterritoriality

For Singapore firms operating in EU markets or serving EU residents
with high-risk AI:
* **Tenant credit scoring** could be Annex III §5(b) high-risk
  if EU touchpoint exists
* Cyrenza GPAI integrator status (Article 25) noted

### 9.4 Anti-Discrimination

Singapore has no comprehensive anti-discrimination statute
equivalent to EU Equal Treatment Directives; however:
* **Constitution Article 12** — equal protection; limited
  horizontal effect
* **Tripartite Guidelines on Fair Employment Practices (TAFEP)**
  — workplace; not directly applicable to property
* **Cyrenza policy** — tenant-screening features avoid
  protected characteristics as a general best practice
  (international consistency); reviewer agent inspects for
  ethnicity / religion / nationality bias

---

## 10. Data Residency + Hosting

### 10.1 Available Regions for Singapore Residential RE Tenants

* **Singapore** — `ap-southeast-1` (default for Singapore
  tenants — natural fit given AWS APAC primary region)
* **Tokyo** — `ap-northeast-1` (option)
* **Sydney** — `ap-southeast-2` (option)
* **Singapore + back-up region** — high-availability option

### 10.2 Cross-Border Data Transfer

* **PDPA Section 26** — data transfer outside Singapore requires
  recipient to be subject to legally enforceable obligation
* **PDPA Transfer Limitation Obligation** — accountability-based
* Cross-border AI inference subject to tenant `cross_border_inference_consent`

### 10.3 Tenant Data Isolation

* **Multi-tenant isolation** at platform level (PostgreSQL Row-
  Level Security + Weaviate tenant isolation + tenant-specific
  encryption)
* **Listing- + transaction-level scoping** within the same tenant
* **Audit log access** — immutable retention

---

## 11. Certifications + Audits

* **SOC 2 Type II** — annual audit; report under NDA
* **ISO 27001:2022** — valid
* **ISO 27018:2019** — valid
* **CSA STAR** (Cyber Security Agency Singapore Cloud Outage
  Incident Response) — alignment confirmed
* **MTCS SS 584** (Multi-Tier Cloud Security Singapore Standard)
  — Tier 3 alignment in progress; target Q3 2026
* **PDPA compliance** documented (Singapore PDPC)
* **CEA Practice Guidelines retention** alignment — 6-year audit-
  log retention
* **SISV professional standards** — compatibility verified for
  valuation workflows

---

## 12. Contractual Provisions

In the Master Service Agreement (MSA) for Singapore residential
RE clients:

1. **Data Processing Agreement (DPA) under PDPA** — strict
   standard
2. **Audit rights** — annual by client + ad hoc on reasonable
   grounds
3. **Data localisation** — Singapore (`ap-southeast-1`) default;
   contractually binding
4. **AML retention compliance** — 6-year retention default; lock
   against premature deletion
5. **CEA Code of Ethics compliance** — structured audit trails of
   estate agency activity (engagement, commission, conflicts)
6. **Termination rights** + **data portability** + **handover** in
   standard formats (JSON, CSV, DOCX, XLSX)
7. **Insurance** — professional indemnity + cyber + data-breach
   coverage at market levels
8. **No re-training** — explicit clause: no use of client data to
   train underlying foundation models (including OpenAI /
   Anthropic / Google)

---

## 13. Verification Checklist for Outside Counsel

| # | Check | Status |
|---|---|---|
| 1 | Accuracy of Estate Agents Act 2010 + CEA registration references (KEO + RES) | To review |
| 2 | Consistency with CEA Code of Ethics + 4 prescribed estate agency agreement forms | To review |
| 3 | Accuracy of OTP / S&P sequence (1% option fee + 14-day exercise) | To review |
| 4 | Accuracy of BSD bands (incl. 5% / 6% upper tiers post-Feb 2023) | To review |
| 5 | Accuracy of ABSD post-26 April 2023 rates (foreigner 60%, entity 65%) | To review |
| 6 | Accuracy of SSD bands (3-year holding) | To review |
| 7 | Consistency with Property Tax Act 1960 + 2023 budget rate increases | To review |
| 8 | Accuracy of HDB MOP + Ethnic Integration Policy + foreign ownership references | To review |
| 9 | Consistency with Residential Property Act 1976 (foreign ownership of landed property) | To review |
| 10 | Consistency with BMSMA strata management framework | To review |
| 11 | Accuracy of CDSA + TSOFA AML obligations + STR to STRO | To review |
| 12 | Consistency with CEA AML Practice Guidelines + 6-year retention | To review |
| 13 | Adequacy of EU AI Act extraterritoriality treatment | To review |
| 14 | Consistency with PDPA + DNC framework references | To review |
| 15 | Validation of MSA contractual provisions (liability cap, insurance, data localisation) | To review |

---

## 14. Annexes

### Annex A — Glossary

* **ABSD** — Additional Buyer's Stamp Duty
* **AML / CFT** — Anti-Money Laundering / Counter-Financing of
  Terrorism
* **AV** — Annual Value (Property Tax basis)
* **BCA** — Building and Construction Authority
* **BMSMA** — Building Maintenance and Strata Management Act 2004
* **BSD** — Buyer's Stamp Duty
* **CAD** — Commercial Affairs Department (Singapore Police Force)
* **CEA** — Council for Estate Agencies
* **CDD / EDD** — Customer Due Diligence / Enhanced Due Diligence
* **CDSA** — Corruption, Drug Trafficking and Other Serious Crimes
  (Confiscation of Benefits) Act 1992
* **COV** — Cash Over Valuation
* **CPFTA** — Consumer Protection (Fair Trading) Act 2003
* **DNC** — Do Not Call Registry
* **EAA** — Estate Agents Act 2010
* **EAL** — Estate Agent Licence
* **EIP** — Ethnic Integration Policy
* **HDB** — Housing and Development Board
* **IMDA** — Infocomm Media Development Authority
* **KEO** — Key Executive Officer
* **MAS** — Monetary Authority of Singapore
* **MCST** — Management Corporation Strata Title
* **MOP** — Minimum Occupation Period (HDB)
* **PDPA / PDPC** — Personal Data Protection Act 2012 / Personal
  Data Protection Commission
* **PEP** — Politically Exposed Person
* **RES** — Real Estate Salesperson
* **SISV** — Singapore Institute of Surveyors and Valuers
* **SLA** — Singapore Land Authority
* **SPR** — Singapore Permanent Resident
* **SSD** — Seller's Stamp Duty
* **STR / STRO** — Suspicious Transaction Report / Reporting
  Office
* **TSOFA** — Terrorism (Suppression of Financing) Act 2002

### Annex B — Contacts

* **Cyrenza DPO** — communicated in DPA
* **Cyrenza security team** — communicated in MSA
* **Emergency procedures (security incident)** — 24/7 hotline in
  DPA
* **residential-diligence@cyrenza.com** — Residential RE vertical
  compliance
* **privacy@cyrenza.com** — PDPA questions

---

**Status:** DRAFT — outside Singapore property-law counsel review
pending. Verification checklist (15 items) provided in section 13.

**Date:** May 2026
