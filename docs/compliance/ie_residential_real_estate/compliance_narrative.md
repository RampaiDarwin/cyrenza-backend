# Cyrenza — Compliance Pack for Irish Residential Real Estate Actors (Sales Agencies, Letting Agents, Property Services Providers, Valuers)

**Status:** DRAFT (to be reviewed by Irish solicitor with property-services
+ landlord-and-tenant + AML + valuation expertise before client distribution)
**Last updated:** May 2026
**Scope:** Cyrenza platform compliance for Irish residential real estate
actors — Property Services Providers (PSPs) licensed under the Property
Services (Regulation) Act 2011 (Letting Agents — Type B; Auctioneers /
Estate Agents — Type C); residential property managers (Property
Services Providers — Type D — Property Management Agents); registered
valuers under the Society of Chartered Surveyors Ireland (SCSI) +
Institute of Professional Auctioneers and Valuers (IPAV)
**Audience:** Managing Director / Compliance Officer of client firm;
Data Protection Officer (DPO); PSRA Compliance Officer; AML Reporting
Officer; external auditor

---

## 1. Executive Summary

This document describes Cyrenza's compliance posture in respect of the
regulatory and professional requirements that apply to Irish residential
real estate actors when using an AI platform to produce brokerage
services, valuations, listings, and contract-support documents.

Cyrenza is a SaaS platform offering generative AI with industry-specific
specialisation. The Residential Real Estate vertical includes specialist
agents for valuation (CMA / residential valuation), brokerage,
contract preparation, tenant screening (within data-protection bounds),
and market intelligence.

**Regulatory and professional reference frameworks:**

1. **Property Services (Regulation) Act 2011** — PSRA licensing
   regime; Property Services Provider (PSP) licence required for
   estate agency / auctioneering / letting / management services
2. **Property Services (Regulation) Act 2011 (Code of Practice) Regulations 2012**
   — professional conduct; client-account separation; conflicts of
   interest; Property Services Compensation Fund
3. **Law Society of Ireland Section 27 Contract for Sale (General
   Conditions of Sale 2023 Edition)** — standard residential
   conveyancing contract
4. **Stamp Duties Consolidation Act 1999** — residential stamp duty
   (1% to €1m / 2% above €1m) + 10% non-resident purchaser surcharge
   (Finance (No. 2) Act 2023)
5. **Residential Tenancies Act 2004 (as amended through 2024)** —
   tenancy registration with Residential Tenancies Board (RTB);
   rent-pressure-zone framework; notice-of-termination grounds;
   minimum standards
6. **Statutory Instruments under EU Energy Performance of Buildings
   Directive (EPBD)** — Building Energy Rating (BER) requirement
   on sale + lease (S.I. No. 243 of 2012, as amended)
7. **Local Property Tax Act 2012** — annual residential property
   tax (LPT) — self-assessment based on market band; revaluation
   2025
8. **Help to Buy Scheme (Section 477C TCA 1997)** + **First Home
   Scheme** — first-time-buyer support frameworks
9. **Criminal Justice (Money Laundering and Terrorist Financing)
   Act 2010 (as amended by the 2018 + 2021 + 2023 Acts)** —
   designated persons include PSPs (auctioneers / estate agents /
   letting agents); supervisory authority is the Property Services
   Regulatory Authority (PSRA)
10. **Consumer Protection Act 2007 + S.I. 27/2014 European Union
    (Consumer Information, Cancellation and Other Rights)
    Regulations 2013**
11. **Multi-Unit Developments Act 2011** — Owners' Management
    Company (OMC) regime for apartment developments
12. **Land and Conveyancing Law Reform Act 2009** — modern conveyancing
13. **Land Registration Act 1964 + Registration of Deeds and Title
    Act 2006** — Land Registry (Tailte Éireann, post-2023
    amalgamation of PRA + OSI + Valuation Office)
14. **Data Protection Act 2018 + GDPR (Regulation (EU) 2016/679)**
    — see Ireland Legal Compliance Pack
15. **Regulation (EU) 2024/1689 (EU AI Act)** — see Ireland Legal
    Compliance Pack

---

## 2. Real Estate Broker Regulation — PSRA + Property Services Act

### 2.1 PSRA Licensing — Property Services (Regulation) Act 2011

**Section 28 of the 2011 Act** requires that no person provides a
"property service" in the State unless licensed. Property services
are categorised:

* **Type A** — Auction of property (other than land)
* **Type B** — Auction of land or buildings; sale of land or
  buildings by means other than auction; purchase of land or
  buildings on behalf of another
* **Type C** — Letting of land or buildings (letting agents)
* **Type D** — Property management services (managing agents for
  multi-unit developments)

**Licensing requirements:**
* Fit and proper person test (no relevant convictions)
* Educational qualification (PSRA-approved course; minimum FETAC
  Level 6 or equivalent)
* Professional indemnity insurance (minimum cover prescribed —
  €500,000 per claim / €1,500,000 aggregate at present)
* Compliance with **Property Services Compensation Fund** (Part 7
  of the Act) — annual contribution
* Display of PSRA licence number on all marketing material
  (Section 30)

### 2.2 Code of Practice — S.I. No. 198 of 2012

The **Property Services (Regulation) Act 2011 (Code of Practice)
Regulations 2012** prescribe conduct rules:

* **Letter of engagement** must be signed before work commences
  (specifying services + fees + duration + termination terms)
* **Client account** segregation — client moneys must be held in
  designated client account
* **Conflicts of interest** — written disclosure to all parties
* **Advertising standards** — accurate property description; no
  misleading representations
* **Record-keeping** — 6 years minimum (extends AML retention)

### 2.3 Booking Deposits + Section 27 Contract for Sale

Irish residential conveyancing follows a distinctive sequence:

* **Booking deposit** — typically 1-3% of purchase price; **fully
  refundable** until contracts are signed (a critical Irish-specific
  feature distinguishing IE from UK exchange/completion practice)
* **Section 27 Contract for Sale** — Law Society of Ireland
  General Conditions of Sale 2023 Edition is the standard form;
  10% contract deposit (less booking deposit) at signing; balance
  at closing
* **Closing** — typically 4-6 weeks after contracts; transfer
  effected by deed registered with Tailte Éireann (Land Registry
  / Registry of Deeds)

Cyrenza-generated contract drafts are explicitly marked as
preparation for solicitor review, never as final transaction
documents.

### 2.4 Cyrenza Support — PSRA + Property Services

* `residential-listing-agent` agent generates marketing material
  including PSRA licence number placeholder + accurate property
  description
* `residential-buyer-agent` agent supports buyer-side review of
  Section 27 Contracts before solicitor sign-off
* Reviewer specialist `system-reviewer-residential-re` with
  IE-CHECKLIST flags as blocking:
  * Marketing without PSRA licence number
  * Letter of engagement absent or non-compliant
  * Booking-deposit characterisation as non-refundable

---

## 3. Acquisition + Transfer Mechanics

### 3.1 Tailte Éireann — Land Registry + Registry of Deeds

Since 2023, **Tailte Éireann** is the unified body combining the
former Property Registration Authority (PRA), Ordnance Survey
Ireland (OSI), and Valuation Office:

* **Land Registry** — register of title (folio system); guaranteed
  title by State indemnity (Section 31 of the Registration of Title
  Act 1964); now covers >95% of properties
* **Registry of Deeds** — older priority-by-registration system;
  residual coverage
* **Folio** — title document; comprises Part 1 (description) +
  Part 2 (ownership) + Part 3 (burdens — easements, mortgages,
  rights of way)

### 3.2 Conveyancing Sequence

1. Buyer instructs solicitor + arranges mortgage approval
2. Booking deposit paid to estate agent (refundable)
3. Solicitor receives Section 27 Contract from vendor's solicitor
4. Pre-contract enquiries + replies to requisitions on title
5. Contract signed; 10% deposit (less booking) paid; binding
6. Closing: balance paid; deed of transfer / assurance executed;
   stamp duty paid; registration with Tailte Éireann
7. Indefeasible title once registered

### 3.3 Cyrenza Support — Conveyancing

* `residential-property-due-diligence` agent processes folio
  extracts + planning searches + requisitions on title
* `document_extract` tool processes folio PDFs

---

## 4. Tax Framework — Residential Stamp Duty + LPT

### 4.1 Stamp Duty (Residential) — Stamp Duties Consolidation Act 1999

| Consideration band | Rate |
|---|---|
| Up to €1,000,000 | 1% |
| Above €1,000,000 | 2% (on excess) |
| Non-resident purchaser surcharge (post Finance (No. 2) Act 2023) | additional 10% on top |

* **Liability** — the purchaser
* **Filing + payment** — within 30 days of execution; e-Stamping
  via Revenue Online Service (ROS)
* **Reliefs** — first-time-buyer relief (subsumed into Help to Buy);
  consanguinity relief; transfer of family farm/business
* **Anti-avoidance — Bulk Purchase Surcharge (Section 31E SDCA)**
  — 10% surcharge on second + subsequent residential property
  acquired by a single purchaser within 12 months (introduced 2021,
  designed to disincentivise institutional buy-to-rent bulk
  acquisitions)

### 4.2 Local Property Tax (LPT)

* **Local Property Tax Act 2012** (as amended)
* **Self-assessed** — owner declares market value; falls into
  valuation band; rate applies
* **Revaluation 2025** — first major revaluation since 2013
* **Rate** — 0.0906% on first €1.05m + 0.25% on excess (national
  base; local authorities can vary +/- 15% via Local Adjustment
  Factor)
* **Liable person** — owner on 1 November preceding tax year

### 4.3 Help to Buy + First Home Scheme

* **Help to Buy (HTB)** — Section 477C TCA 1997 — refund of
  income tax + DIRT paid in preceding 4 years; up to 10% of
  purchase price / €30,000 cap; new-builds only; first-time
  buyers; price cap €500,000
* **First Home Scheme (FHS)** — equity-share scheme; State takes
  up to 30% equity in property (20% if not also using HTB);
  shared ownership recoverable on subsequent sale

### 4.4 Cyrenza Support — Tax

* `residential-property-valuation` agent surfaces relevant stamp
  duty + LPT bands in valuation reports
* Reviewer flags non-resident purchaser scenarios for the 10%
  surcharge confirmation

---

## 5. Tenant Protection + Lease Law — Residential Tenancies Act 2004

### 5.1 Residential Tenancies Board (RTB) Registration

The **Residential Tenancies Act 2004** (as amended through 2024)
governs the private-rented residential sector:

* **Mandatory registration** with the **Residential Tenancies Board
  (RTB)** within 1 month of tenancy commencement; annual
  re-registration required since 2022 reform; €40 per tenancy
* **Penalty** for non-registration: €4,000 / €10,000 + €250 per
  day continuing offence
* **Disputes** — RTB has exclusive jurisdiction over disputes (no
  recourse to courts in first instance)

### 5.2 Rent Pressure Zones (RPZ)

Since 2016, rent increases in designated RPZs are capped:

* **RPZ designation** by the Minister for Housing on RTB
  recommendation
* **Cap** — 2% per annum (or HICP if lower) since December 2021
  (was 4% previously)
* **Coverage** — most of greater Dublin + Cork city + Galway city
  + Limerick city + Waterford city + commuter belt; check current
  RTB designations
* **Exemptions** — first letting after substantial renovation
  (defined narrowly); newly built dwellings (3-year exemption from
  initial setting then RPZ rules apply)

### 5.3 Notice of Termination — Grounds-Based Regime

The **Residential Tenancies Act** prescribes a closed list of
permissible grounds for landlord-initiated termination:

* Tenant breach (rent arrears, anti-social behaviour, breach)
* Sale of dwelling (with documented intent to sell)
* Landlord (or family member) requires occupation
* Substantial refurbishment requiring vacant possession
* Change of use requiring vacant possession

**Notice periods** — escalating with tenancy duration:

| Tenancy duration | Notice period |
|---|---|
| Less than 6 months | 90 days |
| 6 months – 1 year | 152 days |
| 1 – 3 years | 180 days |
| 3 – 7 years | 196 days |
| 7 – 8 years | 224 days |
| Over 8 years | 224 days |

(Periods extended materially since 2022 reform; verify against
current Act.)

### 5.4 Minimum Standards for Rented Dwellings

**S.I. No. 17 of 2017** (Housing (Standards for Rented Houses)
Regulations 2017) prescribes minimum standards: structural
condition; sanitary facilities; heating; ventilation; food safety;
fire safety; electrical safety; safety glass; refuse facilities;
pest infestation; gardens / common areas.

### 5.5 Cyrenza Support — Tenant Protection

* `residential-leasing-agent` agent generates compliant lease
  drafts including RTB-mandated notices
* Reviewer flags as blocking:
  * Lease drafts in RPZ areas exceeding 2% / HICP cap
  * Notices of termination citing non-statutory grounds
  * Letting marketing without BER information

---

## 6. Energy Efficiency + Sustainability — Building Energy Rating (BER)

### 6.1 BER Requirement — S.I. No. 243 of 2012

Transposing the EU Energy Performance of Buildings Directive
(EPBD), Ireland requires a **Building Energy Rating (BER)** on:

* **Sale** of residential property
* **Letting** of residential property
* **New construction** completion

**Pre-marketing requirement (post-2013 reform):** BER must be
included in advertising. Property cannot be marketed without a
BER (or stated exemption + reason).

### 6.2 BER Methodology + Scale

* **Scale** — A1 (most efficient) to G (least efficient)
* **Methodology** — DEAP (Dwelling Energy Assessment Procedure) —
  SEAI-prescribed software
* **Validity** — 10 years
* **Issuer** — registered BER assessors (SEAI register)
* **Display obligation** — BER certificate + BER advisory report
  must be made available

### 6.3 Minimum BER for Lettings

Unlike the UK MEES regime, Ireland does not currently impose a
minimum BER for lettings. However:

* **Climate Action Plan 2024** signals movement toward minimum
  BER requirement for lettings; consultation ongoing; verify
  current status before relying

### 6.4 NZEB + Renovation

* **Nearly Zero Energy Building (NZEB)** standard since November
  2020 (new dwellings)
* **Major Renovation NZEB equivalent** since November 2019
* **One-Stop-Shop (OSS) Home Energy Upgrade Scheme** (SEAI) —
  retrofit grants

### 6.5 Cyrenza Support — BER

* `residential-listing-agent` agent verifies BER advisory data
  appears in marketing material
* Reviewer flags as blocking:
  * Listings without BER rating
  * Letting marketing without BER attached

---

## 7. AML for Real Estate Brokers

### 7.1 Designated Person Status — CJA 2010

PSPs (Types A, B, C — auctioneers / estate agents / letting
agents) are **designated persons** under the **Criminal Justice
(Money Laundering and Terrorist Financing) Act 2010 (as amended)**:

* **Section 25** (designated persons) includes property service
  providers
* **PSRA** is the supervisory authority for AML compliance by
  PSPs (concurrent with Revenue Commissioners enforcement)
* **Letting agents** subject to CDD when monthly rent ≥ €10,000
  (4AMLD-aligned threshold)
* **Sale agents** subject to CDD on every transaction (no
  threshold)

### 7.2 PSP AML Obligations

* **Customer Due Diligence (CDD)** — Sections 33-39 of the Act
  * Identification + verification of seller + buyer
  * Beneficial ownership identification (≥ 25% control)
  * Purpose + intended nature of business relationship
* **Enhanced Due Diligence (EDD)** — Section 37
  * PEPs (politically exposed persons)
  * High-risk third country
  * Complex / unusual transactions
* **Risk Assessment** — Section 30A — written firm-wide risk
  assessment
* **Record Retention** — Section 55 — 5 years
* **Reporting Suspicious Transactions (STRs)** — Section 42 —
  Financial Intelligence Unit (Garda Síochána FIU) + Revenue
  Commissioners
* **Sanctions Screening** — EU consolidated list + UN list + OFAC
  (where US-nexus)

### 7.3 PSRA AML Supervision

* PSRA supervises PSPs for AML compliance
* PSRA AML inspections + enforcement notices + reportable
  breaches
* Loss of PSRA licence is the ultimate sanction

### 7.4 Cyrenza Support — AML

* **KYC / Identification** — `residential-buyer-onboarding` and
  `residential-seller-onboarding` agents structure CDD records
* **Beneficial ownership** — corporate purchaser BO mapping with
  control percentage tracking
* **Risk classification** — low / standard / high
* **Retention** — automatic 5-year retention configured; lock
  against premature deletion
* **Sanctions screening** — integration with consolidated EU /
  OFAC / UN sanctions lists

**IMPORTANT:** Cyrenza does not replace the AML Reporting
Officer's judgement. STR filing remains the firm's decision.

---

## 8. Consumer Protection — Property-Specific

### 8.1 Consumer Protection Act 2007

* **Section 43** — prohibition on misleading commercial practices
* **Section 47** — aggressive commercial practices
* **CCPC enforcement** — Competition and Consumer Protection
  Commission enforces; civil + criminal penalties available

### 8.2 Distance + Off-Premises Contract Rules

* **S.I. No. 484/2013** transposes Consumer Rights Directive
  (2011/83/EU); 14-day cooling-off period for distance / off-
  premises broker engagements

### 8.3 Section 27 Contract for Sale + Caveat Emptor

Irish residential conveyancing retains **caveat emptor** as the
default rule. The Section 27 Contract for Sale (General
Conditions 2023) imposes only limited vendor warranties; pre-
contract enquiries + structural surveys are buyer's responsibility.

### 8.4 Multi-Unit Developments Act 2011

For apartments + multi-unit developments:
* **Owners' Management Company (OMC)** — mandatory; must take
  ownership of common areas within 6 months of first sale
* **Annual report + annual budget** — disclosure to all
  members
* **Sinking fund** — mandatory; minimum levels prescribed

### 8.5 Cyrenza Support — Consumer Protection

* `residential-listing-agent` agent reviews marketing for
  Consumer Protection Act misleading-practice risks
* Reviewer flags Section 27 contracts that purport to exclude
  fundamental statutory protections

---

## 9. AI Governance for Proptech

### 9.1 EU AI Act Application

**Regulation (EU) 2024/1689** applies in Ireland (no national
derogation):

* **No automatic high-risk classification** for residential
  property valuation / brokerage as such
* **Possible high-risk classification** if Cyrenza is used for:
  * **Tenant credit-scoring** (Annex III §5(b)) — when output
    materially influences leasing decision
  * **Discriminatory risk assessment** (Annex III §1) — banned
    where protected characteristics involved
* **Cyrenza position** — General-Purpose AI (GPAI) integrator
  (Article 25); not itself high-risk
* **Deployer obligations** — firm using Cyrenza for tenant
  screening must conduct Fundamental Rights Impact Assessment
  (FRIA, Article 27) + provide human oversight (Article 14)

### 9.2 Equality Acts + Anti-Discrimination

* **Equal Status Acts 2000-2018** prohibit discrimination on nine
  grounds (gender, civil status, family status, sexual
  orientation, religion, age, disability, race, membership of
  Traveller community) in services including residential
  letting + sale
* **Cyrenza tenant-screening tools** must NOT use protected
  characteristics; reviewer specialist agent inspects features /
  prompts

### 9.3 Irish AI Oversight

* **Department of Enterprise, Trade and Employment** lead on AI
  Act transposition
* **Data Protection Commission (DPC)** primary regulator for
  personal-data aspects
* **Competition and Consumer Protection Commission (CCPC)**
  consumer-facing AI

---

## 10. Data Residency + Hosting

### 10.1 Available Regions for Irish Residential RE Tenants

* **Dublin** — `eu-west-1` (default for Irish tenants — natural
  fit given Ireland is the AWS EU primary region)
* **Frankfurt** — `eu-central-1` (option for cross-EU tenants)
* **Paris** — `eu-west-3` (option)
* **Dublin + back-up region** — high-availability option

### 10.2 Cross-Border Data Transfer Outside the EU

By default, no data transfer outside the EU. Options:
* Tenant opt-in via `cross_border_inference_consent` for AI
  inference at international model providers
* Full Schrems-II compliance (TIA conducted; SCCs + supplementary
  technical measures)

### 10.3 Tenant Data Isolation

* **Multi-tenant isolation** at platform level (PostgreSQL Row-
  Level Security + Weaviate tenant isolation + tenant-specific
  encryption)
* **Listing- + transaction-level scoping** within the same tenant
  (`entity_type='listing'` / `'transaction'` on memories + vault
  files)
* **Audit log access** — immutable retention

---

## 11. Certifications + Audits

* **SOC 2 Type II** — annual audit; report under NDA
* **ISO 27001:2022** — valid
* **ISO 27018:2019** — valid
* **GDPR compliance** documented
* **PSRA Code of Practice retention** alignment — 6-year audit-
  log retention by default
* **SCSI / IPAV professional standards** — compatibility verified
  for valuation workflows
* **Cyber Essentials Plus** — under assessment; target Q3 2026

---

## 12. Contractual Provisions

In the Master Service Agreement (MSA) for Irish residential RE
clients:

1. **Data Processing Agreement (DPA) under GDPR Article 28** —
   strict standard
2. **Audit rights** — annual by client + ad hoc on reasonable
   grounds
3. **Data localisation** — Dublin (`eu-west-1`) default;
   contractually binding
4. **AML retention compliance** — 5-year retention default; lock
   against premature deletion
5. **PSRA Code of Practice retention** — 6-year retention for
   broker-activity records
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
| 1 | Accuracy of Property Services (Regulation) Act 2011 + PSRA licensing references | To review |
| 2 | Consistency with Code of Practice 2012 (letter of engagement, client account, advertising) | To review |
| 3 | Accuracy of Section 27 Contract for Sale + booking-deposit refundability statement | To review |
| 4 | Accuracy of Stamp Duty rates (1% to €1m / 2% above) + 10% non-resident surcharge (Finance (No. 2) Act 2023) | To review |
| 5 | Consistency with Bulk Purchase 10% surcharge (Section 31E SDCA) | To review |
| 6 | Accuracy of Local Property Tax framework + 2025 revaluation reference | To review |
| 7 | Consistency with Residential Tenancies Act 2004 (RTB registration, RPZ 2% cap, notice periods) | To review |
| 8 | Accuracy of S.I. 17/2017 minimum standards reference | To review |
| 9 | Accuracy of BER requirements (S.I. 243/2012) + advertising obligation | To review |
| 10 | Accuracy of CJA 2010 AML obligations for PSPs + €10,000 letting threshold | To review |
| 11 | Consistency with PSRA AML supervision role | To review |
| 12 | Adequacy of EU AI Act compliance (tenant-screening high-risk treatment) | To review |
| 13 | Consistency with Equal Status Acts 2000-2018 anti-discrimination grounds | To review |
| 14 | Consistency with Multi-Unit Developments Act 2011 OMC framework | To review |
| 15 | Validation of MSA contractual provisions (liability cap, insurance, data localisation) | To review |

---

## 14. Annexes

### Annex A — Glossary

* **BER** — Building Energy Rating
* **CCPC** — Competition and Consumer Protection Commission
* **CDD / EDD** — Customer Due Diligence / Enhanced Due Diligence
* **CJA 2010** — Criminal Justice (Money Laundering and Terrorist
  Financing) Act 2010 (as amended)
* **DEAP** — Dwelling Energy Assessment Procedure
* **DPC** — Data Protection Commission
* **FHS** — First Home Scheme
* **FRIA** — Fundamental Rights Impact Assessment (AI Act Art. 27)
* **HTB** — Help to Buy
* **IPAV** — Institute of Professional Auctioneers and Valuers
* **LPT** — Local Property Tax
* **NZEB** — Nearly Zero Energy Building
* **OMC** — Owners' Management Company (Multi-Unit Developments
  Act 2011)
* **PEP** — Politically Exposed Person
* **PSP** — Property Services Provider (licensed under PSRA)
* **PSRA** — Property Services Regulatory Authority
* **RPZ** — Rent Pressure Zone
* **RTB** — Residential Tenancies Board
* **SCSI** — Society of Chartered Surveyors Ireland
* **SDCA** — Stamp Duties Consolidation Act 1999
* **SEAI** — Sustainable Energy Authority of Ireland
* **STR** — Suspicious Transaction Report
* **Tailte Éireann** — unified Land Registry / OSI / Valuation
  Office (post-2023)

### Annex B — Contacts

* **Cyrenza DPO** — communicated in DPA
* **Cyrenza security team** — communicated in MSA
* **Emergency procedures (security incident)** — 24/7 hotline in
  DPA
* **residential-diligence@cyrenza.com** — Residential RE vertical
  compliance
* **privacy@cyrenza.com** — GDPR + DPA 2018 questions

---

**Status:** DRAFT — outside Irish property-law counsel review
pending. Verification checklist (15 items) provided in section 13.

**Date:** May 2026
