# Cyrenza — Compliance Pack for Hong Kong Residential Real Estate Actors (Estate Agents, Salespersons, Property Managers, Surveyors)

**Status:** DRAFT (to be reviewed by Hong Kong solicitor with estate-
agency + landlord-and-tenant + AML + valuation expertise before client
distribution)
**Last updated:** May 2026
**Scope:** Cyrenza platform compliance for Hong Kong residential real
estate actors — Estate Agents (Estate Agent Licence — Individual /
Company / Salesperson) registered with the Estate Agents Authority
(EAA) under the Estate Agents Ordinance (Cap. 511); residential
property managers regulated under the Property Management Services
Ordinance (Cap. 626); registered surveyors and members of the Hong
Kong Institute of Surveyors (HKIS)
**Audience:** Director / Compliance Officer of client firm; Personal
Data Privacy Officer; AML Compliance Officer; EAA Inspector liaison;
external auditor

---

## 1. Executive Summary

This document describes Cyrenza's compliance posture in respect of
the regulatory and professional requirements that apply to Hong Kong
residential real estate actors when using an AI platform to produce
brokerage services, valuations, listings, and contract-support
documents.

Cyrenza is a SaaS platform offering generative AI with industry-
specific specialisation. The Residential Real Estate vertical
includes specialist agents for valuation (CMA / residential
valuation), brokerage, contract preparation, tenant screening
(within data-protection bounds), and market intelligence.

**Key Hong Kong feature:** all land in HK is **leasehold**
(government leasehold under Crown / HKSAR-Government title);
freehold does not exist in HK except for the unique St. John's
Cathedral site. Lease terms are typically 50, 75, or 99 years from
grant; many central-area sites have 2047 expiry tied to Basic Law
considerations (post-handover review).

**Regulatory and professional reference frameworks:**

1. **Estate Agents Ordinance (Cap. 511) + Estate Agents (General
   Duties and Hong Kong Residential Properties) Regulation +
   Estate Agents Practice (General Duties and Hong Kong
   Residential Properties) Regulation** — EAA licensing regime
2. **Code of Ethics (EAA) + Practice Circulars** — professional
   conduct
3. **Stamp Duty Ordinance (Cap. 117)** — Ad Valorem Stamp Duty
   (AVD) + Buyer's Stamp Duty (BSD) + Special Stamp Duty (SSD)
   cooling-measure framework (substantially moderated since 2024)
4. **Conveyancing and Property Ordinance (Cap. 219) + Land
   Registration Ordinance (Cap. 128)** — conveyancing + land
   registration framework
5. **Building Management Ordinance (Cap. 344)** + **Property
   Management Services Ordinance (Cap. 626)** — Owners'
   Incorporations + property management licensing
6. **Landlord and Tenant (Consolidation) Ordinance (Cap. 7)** —
   security of tenure (limited residential application post-2004
   amendments which removed Part IV protections; Part V regulates
   pre-1999 tenancies and certain controlled premises)
7. **Residential Properties (First-hand Sales) Ordinance (Cap.
   621)** — first-hand residential sales disclosure regime; Sales
   of First-hand Residential Properties Authority (SRPA)
8. **Rates Ordinance (Cap. 116) + Government Rent Ordinance (Cap.
   515)** — rates + government rent on residential property
9. **Anti-Money Laundering and Counter-Terrorist Financing
   Ordinance (Cap. 615) (AMLO)** — extended to estate agents +
   property service providers from 2018; supervised by EAA
10. **Customs and Excise Department / Joint Financial Intelligence
    Unit (JFIU)** — STR regime
11. **Personal Data (Privacy) Ordinance (PDPO) (Cap. 486)** —
    privacy framework; 2021 anti-doxxing reforms (Section 64
    + 64A-64C) substantially expanded
12. **Code of Practice on Property Management (Property Management
    Services Authority — PMSA)** — under PMSO Cap. 626
13. **Hong Kong Institute of Surveyors (HKIS) Standards on
    Property Valuations + RICS Red Book Global Standards**
14. **Personal Data Privacy Ordinance Code of Practice on
    Property Management Practices (PCPD)**

---

## 2. Real Estate Broker Regulation — EAA + Estate Agents Ordinance

### 2.1 EAA Licensing — Estate Agents Ordinance (Cap. 511)

The **Estate Agents Authority (EAA)** is a statutory body
established by the Estate Agents Ordinance (Cap. 511, in force
from 1 January 1998). EAA administers a tiered licensing regime:

* **Estate Agent's Licence (Company)** — for licensed estate
  agency companies
* **Estate Agent's Licence (Individual)** — for individuals
  conducting estate agency work
* **Salesperson's Licence** — for individuals working under
  supervision of a licensed estate agent

**Educational + experience requirements:**
* **Salesperson examination** (entry-level)
* **Estate Agent examination** (advanced; required for licensee /
  responsible officer)
* **Continuing Professional Development (CPD)** — 12 CPD points
  per 3-year licensing cycle

### 2.2 Code of Ethics

The EAA **Code of Ethics** prescribes conduct rules:

* **Honesty + integrity + professionalism** (general clause)
* **Avoidance of conflict of interest** — written disclosure
* **Estate agency agreement** (Form 1 / Form 3 / Form 5 / Form 6 /
  Form 7) — prescribed forms must be used
* **Land search + property information form** — agent must obtain
  land search before entering listings; provide a Property
  Information Form (PIF) to client
* **Handling of client funds** — separate client account
* **Advertising rules** — accurate description; agent + licence
  number disclosure on all advertisements

### 2.3 Prescribed Estate Agency Agreement Forms

The EAA prescribes forms for residential transactions:

* **Form 1** — Estate Agency Agreement — Sale (Vendor)
* **Form 2** — Estate Agency Agreement — Purchase (Purchaser)
* **Form 3** — Estate Agency Agreement — Lease (Landlord)
* **Form 4** — Estate Agency Agreement — Tenancy (Tenant)
* **Form 5** — Provisional Agreement for Sale and Purchase
  (Residential Property)
* **Form 6** — Tenancy Agreement — Residential Property

Use of EAA-prescribed forms is mandatory for all licensed estate
agency residential transactions.

### 2.4 Cyrenza Support — EAA + Estate Agents

* `residential-listing-agent` agent generates marketing material
  including EAA licence number placeholder
* `residential-buyer-agent` agent supports buyer-side review of
  Provisional Agreement for Sale and Purchase (PASP)
* Reviewer specialist `system-reviewer-residential-re` with
  HK-CHECKLIST flags as blocking:
  * Marketing without EAA licence number
  * Estate agency agreement omitting EAA-prescribed-form language
  * PASP drafts deviating materially from Form 5

---

## 3. Acquisition + Transfer Mechanics

### 3.1 Government Leasehold Framework

All land in Hong Kong is **leasehold** held from the Government:

* **Term** — typically 50 / 75 / 99 years from grant
* **Government Lease (Crown Lease before 1 July 1997)** — the
  underlying instrument
* **Renewal** — at expiry, renewal is at Government discretion;
  many leases now expire **30 June 2047** (post-handover review
  per Sino-British Joint Declaration + Basic Law)
* **Government Rent** — annual rent under Government Lease
  (typically 3% of rateable value for leases granted post-1985 +
  certain renewed leases)

### 3.2 Land Registration — Land Registry Ordinance

* **Land Registry** under the Land Registration Ordinance (Cap.
  128) — deeds-registration system (NOT Torrens title)
* **Memorial of Deed** — registered to give priority
* **Title Insurance** — common practice given deeds-registration
* **Land Search** — mandatory before contract; obtainable from
  Land Registry online

The Land Titles Ordinance (Cap. 585) — passed in 2004 to introduce
a Torrens title system — has not yet commenced (chronic delay).

### 3.3 PASP → ASP → Assignment Sequence

Hong Kong residential conveyancing follows a distinctive 3-stage
contract structure:

1. **Provisional Agreement for Sale and Purchase (PASP / Form 5)**
   — typically signed at the EAA agency office; **3-5%
   provisional deposit** paid; binding (subject to standard
   conditions); sets material terms
2. **Formal Agreement for Sale and Purchase (ASP)** — within 14
   working days of PASP (default per PASP Form 5); solicitors
   prepare; **balance of 10% deposit** paid; usually signed at
   solicitor's office
3. **Assignment** — at completion (typically 8-12 weeks after PASP);
   balance of purchase price paid; Assignment registered with
   Land Registry; stamping completed

### 3.4 First-Hand Sales — RPRO Cap. 621

For **first-hand residential properties** (developer sales of new
units), the **Residential Properties (First-hand Sales) Ordinance
(Cap. 621)** imposes additional disclosure:

* **Sales Brochure** — prescribed format + content
* **Price List** — public; updated; must include all transaction
  prices
* **Register of Transactions** — public + maintained for 18
  months
* **Cooling-off period** — 5 working days (cancellation forfeits
  5% of purchase price)
* **Sales of First-hand Residential Properties Authority (SRPA)**
  — enforcement

### 3.5 Cyrenza Support — Conveyancing

* `residential-property-due-diligence` agent processes Land
  Registry searches + Government Lease information + 2047
  expiry tracking
* `document_extract` tool processes Land Registry Memorial PDFs

---

## 4. Tax Framework — AVD + BSD + SSD + Rates

### 4.1 Stamp Duty — Cooling Measures (Substantially Moderated 2024)

Hong Kong implemented an aggressive cooling-measure regime from
2010-2017 that has been **substantially moderated from 28 February
2024** ("withdrawal of demand-side management measures"):

#### Ad Valorem Stamp Duty (AVD) — Scale 1 vs Scale 2

* **Scale 2 (lower)** — for HK Permanent Residents acquiring their
  only residential property; progressive 1.5%-8.5% (post-2024
  rationalisation)
  * Up to HKD 3m: 1.5% (lowest band)
  * Over HKD 21.7m: 4.25% (highest non-Scale-1 band)
* **Scale 1 was previously 15% flat for second-home / non-PR
  buyers** — withdrawn 28 February 2024; only Scale 2 now applies
* Buyers of more than one residential property previously subject
  to enhanced rates; now harmonised

#### Buyer's Stamp Duty (BSD)

* **15% flat** on residential property acquired by **non-HKPR**
  individuals + companies — **WITHDRAWN 28 February 2024**
* Replaced with: **non-HKPR purchasers pay AVD at applicable
  Scale 2 rate** (not BSD additional layer)

#### Special Stamp Duty (SSD)

* **SSD** on disposal within 24 months of acquisition (was 36
  months pre-2024)
* **20% within 6 months / 15% within 6-12 months / 10% within
  12-24 months** — **WITHDRAWN 28 February 2024**

**Net effect of February 2024 measures:** transactional friction
substantially reduced; primarily AVD remains, applied at Scale 2
rates.

### 4.2 Verification of Current Rates Critical

Given the recent + substantial moderation, **verification of
current rates at time of advice is essential**:
* Inland Revenue Department (IRD) website maintains current rates
* Hong Kong Government Stamp Office for transactional advice

### 4.3 Rates + Government Rent

* **Rates** — quarterly; based on rateable value (Rates Ordinance
  Cap. 116); 5% of rateable value (general); concessionary
  schemes for owner-occupied
* **Government Rent** — annual; under Government Lease + Government
  Rent Ordinance Cap. 515; 3% of rateable value for post-1985
  leases + certain renewed leases

### 4.4 Cyrenza Support — Tax

* `residential-property-valuation` agent surfaces relevant AVD
  scenarios in valuation reports — with prominent note that
  rates are subject to review and verification
* Reviewer flags as blocking: outdated AVD / BSD / SSD references

---

## 5. Tenant Protection + Lease Law

### 5.1 Limited Statutory Tenant Protection

Hong Kong residential tenancy law has **substantially less
statutory protection** than EU jurisdictions or even other
common-law systems:

* **Landlord and Tenant (Consolidation) Ordinance (Cap. 7) Part
  IV** — security of tenure for residential tenancies — **REPEALED
  in 2004**
* **Part V** — controlled tenancies (pre-1999 + certain old-rent
  domestic premises) — narrow ongoing application
* **General contract law** governs current residential tenancies

### 5.2 Tenancy Agreement Practice

* **Form 6 (EAA prescribed)** standard residential tenancy
  agreement
* **Stamp duty** on tenancy agreements (0.25%-1% of rent depending
  on term)
* **Deposit** — typically 2 months rent (industry standard); not
  statutorily capped
* **Rent** — freely negotiated; no rent control on post-2004
  tenancies

### 5.3 Tenant Eviction Procedure

* Landlord must follow contract terms + Conveyancing and Property
  Ordinance procedures
* Court order required for forcible eviction
* No-fault termination at end of fixed term permitted (subject
  to contract)

### 5.4 Subdivided Units (劏房) — Tenancy Regulation

A relatively recent (2022) reform addresses subdivided units:

* **Landlord and Tenant (Consolidation) (Amendment) Ordinance
  2021** — Part IIA tenancy controls for **subdivided units**
* **2-year fixed term** with mandatory option to renew for
  another 2 years
* **Rent increases** — capped by reference to a published rental
  index for designated period
* **Mandatory written agreement** + **standard terms**

### 5.5 Cyrenza Support — Tenant Law

* `residential-leasing-agent` agent generates compliant lease
  drafts using Form 6
* Reviewer flags as blocking:
  * Subdivided unit lease drafts violating Part IIA controls
  * Lease drafts omitting stamp duty references
  * Marketing missing Tenant Protection (subdivided unit) Code
    requirements

---

## 6. Energy Efficiency + Sustainability

### 6.1 Hong Kong's Approach — Building Code-Driven

Hong Kong does not currently mandate residential EPC-style
disclosure. The framework is **building-code-led**:

* **Buildings Energy Efficiency Ordinance (Cap. 610)** — Building
  Energy Code (BEC) for commercial buildings; also applies to
  central building services in residential common areas
* **Hong Kong Green Building Council (HKGBC)** — administers
  BEAM Plus voluntary certification (Provisional / Bronze / Silver
  / Gold / Platinum); applies to new + existing buildings
* **Construction Industry Council Carbon Assessment Tool (CIC-CAT)**
  — voluntary

### 6.2 Mandatory Disclosure Limited

* **Energy Audit** requirement for buildings ≥ certain age (10
  years) — required to be performed; result is NOT publicly
  disclosed at sale or lease (departure from EU EPBD model)
* **Sustainability disclosure** — primarily voluntary;
  HKEX-listed REITs subject to ESG reporting

### 6.3 Direction of Travel

* **Climate Action Plan 2050** — net-zero 2050 commitment
* **Future tightening expected** — Government has indicated
  phased introduction of mandatory residential energy disclosure
  remains under study

### 6.4 Cyrenza Support — Sustainability

* `residential-listing-agent` agent surfaces BEAM Plus rating
  where available
* Reviewer flags claims of "green" or "low-carbon" without
  certification support

---

## 7. AML for Real Estate Brokers

### 7.1 AMLO Coverage of Estate Agents — From 2018

Hong Kong extended AML/CFT coverage to estate agents from **1
March 2018**:

* **Anti-Money Laundering and Counter-Terrorist Financing
  Ordinance (Cap. 615) Schedule 2** — Real Estate Brokers
  added as **"Designated Non-Financial Businesses and Professions"
  (DNFBPs)** for regulated activities
* **EAA** — supervisory authority for licensed estate agents
* **Licensed estate agents must implement AML/CFT systems** for
  all sale + purchase + tenancy transactions

### 7.2 EAA AML Practice Circulars + Guidelines

The EAA has issued comprehensive AML guidance:

* **Practice Circulars** — periodic AML guidance updates
* **AML/CFT Guidelines for Estate Agents** — implementing AMLO
  Schedule 2 obligations
* **Risk-based approach** is required

### 7.3 Estate Agent AML Obligations

* **Customer Due Diligence (CDD)** — both vendor + purchaser +
  landlord + tenant
  * Identification + verification — HKID, Passport, BR Certificate
    (Hong Kong companies)
  * Beneficial ownership — Companies Ordinance Section 654A
    "significant controllers register" alignment (≥ 25%)
  * Politically Exposed Person (PEP) screening
* **Enhanced Due Diligence (EDD)** — high-risk:
  * PEPs + close associates
  * High-risk jurisdictions (FATF list)
  * Complex / unusual ownership structures
* **Suspicious Transaction Report (STR)** — to **Joint Financial
  Intelligence Unit (JFIU)** — joint Customs + Police unit
* **Record Retention** — 5 years (AMLO)

### 7.4 Sanctions Framework

* **United Nations Sanctions Ordinance (Cap. 537)** — UN-mandated
  sanctions
* **United Nations (Anti-Terrorism Measures) Ordinance (Cap.
  575)** — terrorist-financing sanctions
* **HK Customs and Excise / Commerce and Economic Development
  Bureau** — administer sanctions
* **OFAC + EU sanctions** — limited domestic effect but Cyrenza
  applies for cross-border tenants

### 7.5 Cyrenza Support — AML

* **KYC / Identification** — `residential-buyer-onboarding` and
  `residential-seller-onboarding` agents structure CDD records
* **Beneficial ownership** — corporate purchaser BO mapping with
  Companies Registry Significant Controllers Register integration
* **PEP screening** — integration with PEP databases
* **Risk classification** — low / standard / high
* **Retention** — automatic 5-year retention configured (AMLO
  alignment); lock against premature deletion
* **Sanctions screening** — UN consolidated list + HK Customs +
  OFAC where US-nexus

**IMPORTANT:** Cyrenza does not replace the AML Compliance
Officer's judgement. STR filing remains the firm's decision via
direct submission to JFIU.

---

## 8. Consumer Protection — Property-Specific

### 8.1 Trade Descriptions Ordinance (Cap. 362)

* **TDO Section 7** — false trade description offence (criminal)
* **Customs and Excise Department** enforcement
* **Penalty** — fine + imprisonment available

### 8.2 Misrepresentation Ordinance (Cap. 284)

* Common law + statutory misrepresentation framework
* Buyer remedies — rescission + damages

### 8.3 First-Hand Sales — Cap. 621

* See section 3.4 — Cap. 621 imposes substantial first-hand
  sales disclosure rules including 5-day cooling-off period
  (with 5% forfeit on cancellation)

### 8.4 EAA Consumer Protection

* **EAA Code of Ethics** — requires accurate description + no
  misleading representation
* **EAA disciplinary action** — fine, suspension, revocation of
  licence available
* **EAA Mediation Service** — consumer dispute resolution

### 8.5 Cyrenza Support — Consumer Protection

* `residential-listing-agent` agent reviews marketing for TDO
  + Misrepresentation Ordinance risks
* Reviewer flags as blocking:
  * First-hand sales marketing without Cap. 621 disclosures
  * Marketing claims without substantiation

---

## 9. AI Governance for Proptech

### 9.1 Hong Kong AI Approach — Soft Law + Sectoral

Hong Kong does not have a horizontal AI statute equivalent to
EU AI Act:

* **PCPD (Privacy Commissioner for Personal Data) — Guidance on
  Ethical Development of Artificial Intelligence (2021)** —
  voluntary; principles-based
* **Cyberport / Hong Kong Science and Technology Parks** support
  for AI development; not regulatory
* **Sectoral approach** — HKMA + SFC AI guidance for financial
  services; PCPD AI guidance

### 9.2 PDPO + AI

* **PDPO** does not have a specific Article-22-equivalent
  automated-decision provision; however, **Data Protection
  Principle (DPP) 4** (security) + DPP 5 (transparency) inform AI
  governance
* **2021 anti-doxxing reforms (Cap. 486 Section 64 + 64A-64C)**
  — substantially expanded with potential AI implications for
  surveillance / scraping use cases

### 9.3 Anti-Discrimination

* **Sex Discrimination Ordinance (Cap. 480) + Disability
  Discrimination Ordinance (Cap. 487) + Family Status
  Discrimination Ordinance (Cap. 527) + Race Discrimination
  Ordinance (Cap. 602)** — anti-discrimination framework
* **Tenant-screening algorithms** — must NOT use protected
  characteristics under these Ordinances; reviewer agent inspects
  for bias

### 9.4 EU AI Act Extraterritoriality

For Hong Kong firms operating in EU markets:
* Tenant credit-scoring could be Annex III §5(b) high-risk if EU
  residents in scope
* Cyrenza GPAI integrator status (Article 25) noted

---

## 10. Data Residency + Hosting

### 10.1 Available Regions for Hong Kong Residential RE Tenants

* **Hong Kong** — `ap-east-1` (default for HK tenants)
* **Singapore** — `ap-southeast-1` (option)
* **Tokyo** — `ap-northeast-1` (option)
* **Hong Kong + back-up region** — high-availability option

### 10.2 Cross-Border Data Transfer

* **PDPO Section 33** — cross-border data transfer restriction
  provision — **NOT YET IN FORCE** (long-standing delay since
  1995); restriction operates voluntarily through PCPD guidance
* PCPD has issued Cross-border Data Transfer Guidance (2014; 2022
  updates)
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
* **PCPD Privacy Management Programme (PMP) alignment** —
  documented
* **AMLO retention compliance** — 5-year audit-log retention by
  default
* **HKIS standards + RICS Red Book Global Standards** —
  compatibility verified for valuation workflows
* **Cyber Risk Information Sharing Platform (CRISP)** — alignment
  for incident notification

---

## 12. Contractual Provisions

In the Master Service Agreement (MSA) for Hong Kong residential
RE clients:

1. **Data Processing Agreement (DPA) under PDPO** — strict
   standard
2. **Audit rights** — annual by client + ad hoc on reasonable
   grounds
3. **Data localisation** — Hong Kong (`ap-east-1`) default;
   contractually binding
4. **AML retention compliance** — 5-year retention default
   (AMLO); lock against premature deletion
5. **EAA Code of Ethics retention** — structured records of
   estate agency activity (engagement, commission, conflicts)
6. **Termination rights** + **data portability** + **handover**
   in standard formats (JSON, CSV, DOCX, XLSX)
7. **Insurance** — professional indemnity + cyber + data-breach
   coverage at market levels
8. **No re-training** — explicit clause: no use of client data to
   train underlying foundation models (including OpenAI /
   Anthropic / Google)

---

## 13. Verification Checklist for Outside Counsel

| # | Check | Status |
|---|---|---|
| 1 | Accuracy of Estate Agents Ordinance Cap. 511 + EAA licensing tier references | To review |
| 2 | Consistency with EAA Code of Ethics + prescribed forms (Form 1-7) | To review |
| 3 | Accuracy of PASP / ASP / Assignment sequence (3-5% provisional + 14 working days) | To review |
| 4 | Accuracy of Government Leasehold framework + 2047 expiry context | To review |
| 5 | Consistency with Cap. 621 first-hand sales (5-day cooling-off + 5% forfeit) | To review |
| 6 | Accuracy of post-28 February 2024 stamp duty regime (BSD + SSD withdrawal; Scale 2 AVD) | To review |
| 7 | Consistency with Rates Ordinance + Government Rent Ordinance | To review |
| 8 | Accuracy of LTCO Cap. 7 Part IV repeal (2004) + Part IV ongoing application | To review |
| 9 | Consistency with Subdivided Units (劏房) Part IIA reform (2022) | To review |
| 10 | Accuracy of AMLO Cap. 615 estate agent extension (2018) + EAA supervisory role | To review |
| 11 | Consistency with JFIU STR submission + 5-year retention | To review |
| 12 | Adequacy of EU AI Act extraterritoriality treatment | To review |
| 13 | Consistency with PDPO 2021 anti-doxxing reforms + DPP framework | To review |
| 14 | Consistency with anti-discrimination ordinances in tenant screening | To review |
| 15 | Validation of MSA contractual provisions (liability cap, insurance, data localisation) | To review |

---

## 14. Annexes

### Annex A — Glossary

* **AMLO** — Anti-Money Laundering and Counter-Terrorist Financing
  Ordinance (Cap. 615)
* **AVD** — Ad Valorem Stamp Duty
* **ASP** — (Formal) Agreement for Sale and Purchase
* **BEAM Plus** — Building Environmental Assessment Method (HKGBC)
* **BSD** — Buyer's Stamp Duty
* **CDD / EDD** — Customer Due Diligence / Enhanced Due Diligence
* **DNFBP** — Designated Non-Financial Business or Profession
* **DPP** — Data Protection Principle (PDPO Schedule 1)
* **EAA** — Estate Agents Authority
* **HKEX** — Hong Kong Exchanges and Clearing Limited
* **HKGBC** — Hong Kong Green Building Council
* **HKIS** — Hong Kong Institute of Surveyors
* **HKMA** — Hong Kong Monetary Authority
* **HKPR** — Hong Kong Permanent Resident
* **JFIU** — Joint Financial Intelligence Unit (Customs + Police)
* **LRO** — Land Registration Ordinance (Cap. 128)
* **LTCO** — Landlord and Tenant (Consolidation) Ordinance (Cap. 7)
* **PASP** — Provisional Agreement for Sale and Purchase
* **PCPD** — Office of the Privacy Commissioner for Personal Data
* **PDPO** — Personal Data (Privacy) Ordinance (Cap. 486)
* **PEP** — Politically Exposed Person
* **PMSA** — Property Management Services Authority
* **PMSO** — Property Management Services Ordinance (Cap. 626)
* **PIF** — Property Information Form (EAA)
* **RPRO** — Residential Properties (First-hand Sales) Ordinance
  (Cap. 621)
* **SFC** — Securities and Futures Commission
* **SRPA** — Sales of First-hand Residential Properties Authority
* **SSD** — Special Stamp Duty
* **STR** — Suspicious Transaction Report
* **TDO** — Trade Descriptions Ordinance (Cap. 362)

### Annex B — Contacts

* **Cyrenza DPO** — communicated in DPA
* **Cyrenza security team** — communicated in MSA
* **Emergency procedures (security incident)** — 24/7 hotline in
  DPA
* **residential-diligence@cyrenza.com** — Residential RE vertical
  compliance
* **privacy@cyrenza.com** — PDPO questions

---

**Status:** DRAFT — outside Hong Kong property-law counsel review
pending. Verification checklist (15 items) provided in section 13.

**Date:** May 2026
