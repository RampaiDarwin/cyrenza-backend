# Cyrenza — Compliance Pack for Australian Residential Real Estate Actors (Real Estate Agents, Property Managers, Valuers)

**Status:** DRAFT (to be reviewed by Australian property + AML +
valuation counsel before client distribution; state-by-state review
recommended)
**Last updated:** May 2026
**Scope:** Cyrenza platform compliance for Australian residential real
estate actors — licensed real estate agents under state licensing
regimes (NSW Property and Stock Agents Act 2002; Victoria Estate
Agents Act 1980; Queensland Property Occupations Act 2014; Western
Australia Real Estate and Business Agents Act 1978; etc.); residential
property managers; Certified Practising Valuers (CPV) members of the
Australian Property Institute (API) and RICS-registered valuers
**Audience:** Licensee / Director-In-Charge of client firm; Privacy
Officer; AML/CTF Compliance Officer (post-Tranche 2); Trust Account
Auditor; external auditor

---

## 1. Executive Summary

This document describes Cyrenza's compliance posture in respect of
the regulatory and professional requirements that apply to
Australian residential real estate actors when using an AI platform
to produce brokerage services, valuations, listings, and contract-
support documents.

Cyrenza is a SaaS platform offering generative AI with industry-
specific specialisation. The Residential Real Estate vertical
includes specialist agents for valuation (CMA / residential
valuation), brokerage, contract preparation, tenant screening
(within data-protection bounds), and market intelligence.

**Key Australian feature:** real estate is **state-regulated** —
licensing, conveyancing, residential tenancies, stamp duty, and
foreign-buyer surcharges all vary by state/territory.

**Regulatory and professional reference frameworks:**

1. **State Real Estate Licensing Acts:**
   * **NSW** — Property and Stock Agents Act 2002 + Regulation
     2014 (NSW Fair Trading)
   * **Victoria** — Estate Agents Act 1980 + Estate Agents (Professional
     Conduct) Regulations 2018 (Consumer Affairs Victoria)
   * **Queensland** — Property Occupations Act 2014 + Regulation 2014
     (Office of Fair Trading QLD)
   * **Western Australia** — Real Estate and Business Agents Act 1978
     + Regulations 1979 (Department of Mines, Industry Regulation and
     Safety)
   * **South Australia** — Land Agents Act 1994
   * **Tasmania** — Property Agents and Land Transactions Act 2016
   * **ACT** — Agents Act 2003
   * **Northern Territory** — Agents Licensing Act 1979
2. **State Stamp / Transfer Duty Acts** + **Foreign Investor
   Surcharges** (NSW Duties Act 1997 — surcharge 8%; Vic Duties
   Act 2000 — surcharge 8% post-1 July 2024; Qld Duties Act 2001
   — surcharge 7%; WA Duties Act 2008 — surcharge 7%)
3. **Foreign Acquisitions and Takeovers Act 1975 (FATA) + Foreign
   Acquisitions and Takeovers Regulation 2015** — Foreign
   Investment Review Board (FIRB) approval framework
4. **State Real Property / Torrens Acts** — Real Property Act 1900
   (NSW); Transfer of Land Act 1958 (VIC); Land Title Act 1994
   (QLD); Transfer of Land Act 1893 (WA); etc.
5. **Australian Property Institute (API) Standards + International
   Valuation Standards (IVS) + RICS Red Book Global Standards**
6. **State Residential Tenancies Acts** — Residential Tenancies Act
   2010 (NSW); Residential Tenancies Act 1997 (VIC); Residential
   Tenancies and Rooming Accommodation Act 2008 (QLD); etc.
7. **Building Energy Efficiency Disclosure Act 2010 + state
   minimum-rental-standards regulations** — energy efficiency
8. **Anti-Money Laundering and Counter-Terrorism Financing Act
   2006 (AML/CTF Act) + Tranche 2 Reform 2026** — extending to
   real estate agents (effective from 31 March 2026 with phased
   commencement July 2026)
9. **Privacy Act 1988 + Australian Privacy Principles (APPs) +
   Notifiable Data Breaches (NDB) Scheme**
10. **Australian Consumer Law (ACL) — Schedule 2 Competition and
    Consumer Act 2010**
11. **AI Ethics Principles (Department of Industry, Science and
    Resources, 2019) + Voluntary AI Safety Standard (DISR, 2024)**
    — non-statutory AI guidance
12. **EU AI Act** — extraterritorial reach (limited; for AU firms
    serving EU residents)

---

## 2. Real Estate Broker Regulation — State Licensing

### 2.1 State Licensing Regimes

Australian real estate licensing is **state-regulated**:

| State | Statute | Regulator |
|---|---|---|
| NSW | Property and Stock Agents Act 2002 | NSW Fair Trading |
| VIC | Estate Agents Act 1980 | Consumer Affairs Victoria |
| QLD | Property Occupations Act 2014 | Office of Fair Trading QLD |
| WA | Real Estate and Business Agents Act 1978 | DMIRS |
| SA | Land Agents Act 1994 | Consumer and Business Services |
| TAS | Property Agents and Land Transactions Act 2016 | CBOS |
| ACT | Agents Act 2003 | Access Canberra |
| NT | Agents Licensing Act 1979 | NT Consumer Affairs |

Common licensing tiers:
* **Real Estate Licence (Class 1 / Principal)** — full licensee +
  director-in-charge of agency
* **Real Estate Salesperson / Class 2 Agent** — sales / leasing
  representative under licensee supervision
* **Trust Account Authorisation** — required for handling client
  monies

**Educational + experience requirements** vary by state (typically
Certificate of Registration entry-level + Diploma of Property
Services Class 1 / Principal level + 2-year experience).

### 2.2 Continuing Professional Development (CPD)

* **NSW** — 4 CPD hours per year for Class 2 / 6 hours for Class 1
  (post-2020 reform)
* **Victoria** — mandatory CPD via Agents' Representatives Course
* **Queensland** — annual CPD requirement
* **Western Australia** — biennial CPD requirement
* All states publish CPD topic specifications annually

### 2.3 Trust Account Obligations

Common across states:
* **Client money** must be held in a separate trust account at an
  approved Australian financial institution
* **Trust account audits** — annual external audit (in most
  states)
* **Trust account records** — 7-year minimum retention
* **Defalcation insurance / fidelity fund** — state-administered
  fund covers loss from agent defalcation

### 2.4 Cyrenza Support — Licensing

* `residential-listing-agent` agent generates marketing material
  including state licence number placeholder
* Reviewer specialist `system-reviewer-residential-re` with
  AU-CHECKLIST flags as blocking:
  * Marketing without state licence number
  * Cooling-off-period notices misstated for state
  * State-specific contract-of-sale form variations

---

## 3. Acquisition + Transfer Mechanics

### 3.1 Torrens Title — Indefeasible Registration

Australia operates on a **Torrens title** system (state-administered):

* **State land titles registries** — NSW Land Registry Services;
  Land Use Victoria; Titles Queensland; Landgate WA; Land Services
  SA; Land Titles Office Tasmania; ACT Land Titles Office; NT Land
  Titles Office
* **Indefeasibility** — registration confers paramount title (subject
  to fraud + statutory exceptions)
* **Caveat** — protects unregistered interest pending settlement
* **Settlement** — usually 4-6 weeks after exchange (varies by
  state contract); now executed electronically via PEXA in most
  states

### 3.2 Cooling-Off Periods (State-Specific)

A **distinctive Australian feature** is state-specific cooling-off
periods on residential sale:

| State | Cooling-off period | Notes |
|---|---|---|
| NSW | 5 business days | Auctions exempt; can be waived with s.66W Conveyancing Act certificate |
| VIC | 3 business days | Auctions exempt; cannot be waived for residential |
| QLD | 5 business days | Auctions exempt; reduced penalty if buyer terminates |
| SA | 2 business days | Auctions exempt |
| WA | None (no statutory cooling-off) | Waiver-style clauses common |
| TAS | None (no statutory cooling-off) | Same |
| ACT | 5 business days | Auctions exempt |
| NT | None (no statutory cooling-off) | Same |

Buyer who terminates within cooling-off forfeits a penalty (typically
0.20-0.25% of purchase price).

### 3.3 Contract for Sale — State Forms

Each state has standard contract forms:
* **NSW** — Law Society of NSW + Real Estate Institute of NSW
  Contract for the Sale and Purchase of Land 2022 Edition
* **VIC** — Contract of Sale of Real Estate (LIV / REIV)
* **QLD** — REIQ standard contract (residential) + REIQ standard
  contract (residential lots in a community titles scheme)
* **WA** — Contract for Sale of Land or Strata Title by Offer and
  Acceptance (REIWA + Law Society of WA joint form)

### 3.4 Cyrenza Support — Conveyancing

* `residential-property-due-diligence` agent processes title
  searches + planning certificates + zoning data
* `document_extract` tool processes title-search PDFs
* Reviewer specialist flags state-specific cooling-off omissions

---

## 4. Tax Framework — Stamp Duty + Foreign Surcharge

### 4.1 State Transfer / Stamp Duty (Residential)

Each state has its own progressive duty schedule. Indicative 2026
rates on a ~AUD 1.5m residential purchase:

| State | Approximate duty | Top marginal rate |
|---|---|---|
| NSW | ~AUD 67,000 | 7% (above AUD 3.131m) |
| VIC | ~AUD 82,500 | 6.5% (above AUD 2m); plus separate "premium duty" tier |
| QLD | ~AUD 47,000 | 5.75% (above AUD 1m) |
| WA | ~AUD 65,000 | 5.15% (above AUD 725k for established) |
| SA | ~AUD 70,000 | 5.5% (above AUD 500k) |

(Indicative only — confirm exact bands at time of transaction; ACT
operates a "barrier-free" system with annual land-tax replacement
underway.)

### 4.2 Foreign Investor Stamp Duty Surcharge

Surcharge applies to foreign-resident purchasers **on top of base
stamp duty**:

| State | Surcharge | Notes |
|---|---|---|
| NSW | 8% | Plus annual 4% land tax surcharge |
| VIC | 8% (post-1 July 2024 rise from 7%) | Plus annual 4% land tax surcharge |
| QLD | 8% (post-1 July 2024 rise from 7%) | Plus 3% additional foreign acquirer duty |
| WA | 7% | Plus 4% annual land tax surcharge |
| SA | 7% | |
| TAS | 8% | |
| ACT | No general surcharge (annual land-tax different model) | |

### 4.3 FIRB Approval — Foreign Acquisitions and Takeovers Act 1975

The **Foreign Investment Review Board (FIRB)** screens foreign
investment in Australian residential property:

* **Established dwellings** — generally NOT permitted to be
  acquired by foreign persons (since 2015 reforms; 2-year ban on
  established-dwelling purchases for foreign investors enacted 2025
  for 2025-2027)
* **New dwellings + vacant land for development** — permitted
  with FIRB approval + application fee (tiered by purchase price,
  starting from ~AUD 14,000)
* **Penalty** — civil penalty up to 25% of property value;
  forced divestment
* **Section 67 FATA** — Vacancy Fee Annual return required if
  property unoccupied > 6 months / year (since 2017; tripled
  effective 2024-2025)

### 4.4 Annual Land Tax (State)

Annual recurring tax on residential property holdings (varies
materially by state):
* **Owner-occupied (principal place of residence)** — generally
  exempt from land tax
* **Investment properties** — subject to state land tax + foreign-
  owner surcharge
* **NSW** — premium threshold approach
* **VIC** — Vacant Residential Land Tax (1% of CIV) on residential
  property in metro Melbourne unoccupied > 6 months / year
* **QLD** — land tax with multiple-property aggregation rules

### 4.5 Cyrenza Support — Tax

* `residential-property-valuation` agent surfaces relevant state
  stamp duty + foreign surcharge scenarios in valuation reports
* Reviewer flags as blocking: foreign-buyer transactions without
  FIRB confirmation; established-dwelling purchases by foreign
  buyers (subject to 2025-2027 ban)

---

## 5. Tenant Protection + Lease Law

### 5.1 State Residential Tenancies Acts

Residential tenancy law is **state-regulated**:

| State | Statute | Regulator |
|---|---|---|
| NSW | Residential Tenancies Act 2010 | NSW Civil and Administrative Tribunal (NCAT) |
| VIC | Residential Tenancies Act 1997 | Victorian Civil and Administrative Tribunal (VCAT) |
| QLD | Residential Tenancies and Rooming Accommodation Act 2008 | Queensland Civil and Administrative Tribunal (QCAT) |
| WA | Residential Tenancies Act 1987 | Magistrates Court WA |
| SA | Residential Tenancies Act 1995 | South Australian Civil and Administrative Tribunal (SACAT) |
| TAS | Residential Tenancy Act 1997 | Magistrates Court TAS |
| ACT | Residential Tenancies Act 1997 | ACT Civil and Administrative Tribunal (ACAT) |
| NT | Residential Tenancies Act 1999 | Civil and Administrative Tribunal (NTCAT) |

### 5.2 Common Themes Across State Legislation

* **Bond** — typically 4 weeks rent maximum; lodged with state-
  administered Bond Authority (NSW Rental Bond Board; VIC RTBA;
  etc.)
* **Standard rental form** — most states prescribe a standard
  residential tenancy agreement
* **Repairs + maintenance** — landlord obligations for fitness +
  habitability
* **Notice to vacate / notice of termination** — state-specific
  grounds; reasons-based (since 2024 reforms in NSW + VIC)
* **No-grounds termination** — abolished in VIC (2021), QLD
  (2024), NSW (2025); WA + others retain limited form
* **Rent increases** — capped frequency (annual maximum in most
  states); may face state cap (VIC has reasonability test;
  QLD has 12-month minimum gap)

### 5.3 Recent Tenancy Reform (2024-2025)

* **NSW** — Residential Tenancies Amendment Bill 2024 ending no-
  grounds terminations; mandatory pet provisions
* **Victoria** — long-tail reforms continuing post-2021 Reform
  Act; portable bond pilot
* **Queensland** — 2-stage reforms (2022 Stage 1 + 2024 Stage 2)
  ending no-grounds terminations; framing for rent caps under
  consultation

### 5.4 Minimum Standards / Energy Efficiency

* **VIC** — Residential Tenancies Regulations 2021 — Minimum
  Standards (heating, cooling, ventilation, vermin proofing,
  smoke alarms, etc.) effective from 2021 (rolling implementation)
* **NSW** — Healthy Homes consultation; minimum-standards bill
  pending
* **QLD** — Minimum Housing Standards from 1 September 2023 (new
  tenancies) / 1 September 2024 (existing)

### 5.5 Cyrenza Support — Tenant Law

* `residential-leasing-agent` agent generates compliant lease
  drafts using state-prescribed forms
* Reviewer flags as blocking:
  * Lease drafts violating state bond ceiling (4 weeks)
  * Notice of termination citing no-grounds where prohibited
  * Marketing missing required state disclosures (smoke alarm
    compliance, pool register, etc.)

---

## 6. Energy Efficiency + Sustainability

### 6.1 No National EPC Equivalent (Yet) — But Building Provisions

Australia does not yet have a residential-EPC-equivalent national
mandatory disclosure framework, but:

* **Building Energy Efficiency Disclosure Act 2010** —
  Commercial Building Disclosure (CBD) Program for commercial
  office space ≥ 1,000sqm; residential is NOT covered
* **National Construction Code (NCC) 2022** — minimum 7-star NatHERS
  rating for new dwellings (effective from 1 May 2024 in most
  states)
* **NatHERS (Nationwide House Energy Rating Scheme)** — 0-10
  star rating system; new builds require NatHERS certificate

### 6.2 ACT — Mandatory Energy Efficiency Rating Disclosure

* **ACT** — only jurisdiction with mandatory **EER (Energy
  Efficiency Rating) disclosure** at sale + lease (Civil Law
  (Sale of Residential Property) Act 2003); 6-star EER
  certificate required for marketing

### 6.3 State Minimum Rental Standards (Energy)

Trend toward minimum energy efficiency for rentals:
* **VIC** — minimum standards regulations include heater /
  insulation requirements (rolling phase-in)
* **ACT** — energy-efficiency standards for rentals from 1 April
  2026 (ceiling insulation requirement)

### 6.4 Trajectory of National Reform

* **Trajectory for Low Energy Buildings 2019** — federal-state
  framework for residential energy efficiency
* **Mandatory disclosure of residential energy efficiency at
  sale + lease** under ongoing federal-state COAG consultation

### 6.5 Cyrenza Support — Sustainability

* `residential-listing-agent` agent surfaces NatHERS / EER ratings
  where available
* Reviewer flags ACT marketing without EER certificate

---

## 7. AML for Real Estate Brokers — Tranche 2 Reform

### 7.1 Pre-Tranche 2 Position

Until 2026, real estate agents were **NOT regulated entities**
under the AML/CTF Act 2006 — a long-standing gap relative to FATF
recommendations.

### 7.2 Tranche 2 Reform — Effective 2026

The **AML/CTF Amendment Act 2024 (Tranche 2 Reform)** was passed
in late 2024 to bring Designated Non-Financial Businesses and
Professions (DNFBPs) into AML/CTF regulation:

* **Real estate professionals** — sale + lease + buyer's agency
  + property management — covered from 1 July 2026 (with
  phased transition during March 2026 enrolment + 1 July 2026
  full obligations)
* **Lawyers + conveyancers** — covered (separate compliance pack)
* **Accountants + trust providers** — covered
* **Dealers in precious metals + stones** — covered

### 7.3 Real Estate Tranche 2 Obligations

From 1 July 2026:
* **AUSTRAC enrolment** — all reporting entities
* **AML/CTF Program** — Part A (compliance plan) + Part B (CDD
  procedures)
* **Customer Due Diligence (CDD)** — at outset of business
  relationship + on enhanced events
* **Beneficial Ownership** — natural-person beneficial owner
  identification (≥ 25% threshold)
* **PEP screening + EDD**
* **Suspicious Matter Report (SMR)** — within prescribed time;
  to AUSTRAC
* **International Funds Transfer Instruction (IFTI)** — reporting
  threshold
* **Threshold Transaction Report (TTR)** — AUD 10,000+ cash
* **Record retention** — 7 years

### 7.4 AUSTRAC Supervisory Approach

* **AUSTRAC** — AML/CTF national regulator; will supervise real
  estate sector with phased approach
* **Industry guidance** — sector-specific AUSTRAC guidance
  expected through Q1-Q2 2026
* **Enforcement** — civil penalty + criminal penalty available;
  AUSTRAC published several major fines in financial sector
  (e.g., Westpac AUD 1.3 billion, 2020)

### 7.5 Cyrenza Support — AML

* **AUSTRAC enrolment** — Cyrenza does not enrol on behalf of
  client; firm completes
* **CDD** — `residential-buyer-onboarding` and `residential-seller-
  onboarding` agents structure CDD records
* **Beneficial ownership** — corporate purchaser BO mapping
* **PEP screening** — integration with PEP databases
* **Risk classification** — low / standard / high
* **Retention** — automatic 7-year retention configured (Tranche 2
  alignment); lock against premature deletion
* **Sanctions screening** — DFAT consolidated list + UN list +
  OFAC where US-nexus
* **Threshold report templates** — TTR + SMR templates

**IMPORTANT:** Cyrenza does not replace the AML/CTF Compliance
Officer's judgement. SMR + TTR + IFTI filings remain firm
decisions.

---

## 8. Consumer Protection — Residential-Specific

### 8.1 Australian Consumer Law (ACL)

* **Schedule 2 Competition and Consumer Act 2010** — applies to
  consumer transactions including residential property services
* **Section 18** — prohibition on misleading or deceptive conduct
  (cornerstone provision in property marketing)
* **Sections 29 + 30** — false or misleading representations
* **Section 33** — misleading conduct as to nature etc. of goods
* **Australian Competition and Consumer Commission (ACCC) +
  state Fair Trading offices** — joint enforcement

### 8.2 Vendor Disclosure

State-specific:
* **NSW** — Conveyancing Act 1919 — vendor must include
  prescribed contract documents (s.149 certificate + planning
  certificate + sewerage diagram)
* **VIC** — Sale of Land Act 1962 — Section 32 vendor statement
  (a/k/a "Section 32") with extensive prescribed disclosures
* **QLD** — Property Occupations Act + Land Title Act + relevant
  statutes
* **Penalty for non-disclosure** — buyer can rescind contract
  (state-specific time limits)

### 8.3 Underquoting Laws

State-specific anti-underquoting laws:
* **NSW** — Property and Stock Agents Act s.72-74 + Real Estate
  Institute of NSW guidelines — agent must not advertise property
  at price below their estimated selling price
* **VIC** — Estate Agents (Underquoting) Amendment Act 2016 —
  similar regime
* **QLD** — Property Occupations Act provisions
* **Penalties** — fines up to AUD 22,000+ per breach in some states

### 8.4 Cyrenza Support — Consumer Protection

* `residential-listing-agent` agent reviews marketing for ACL
  s.18 misleading-conduct risks
* Reviewer flags as blocking:
  * Listings without state-prescribed disclosure references
  * Pricing language risking underquoting allegations

---

## 9. AI Governance for Proptech

### 9.1 Australian AI Approach — Soft Law, Reform in Train

* **AI Ethics Principles 2019** — voluntary 8 principles
* **Voluntary AI Safety Standard 2024** — DISR voluntary code for
  high-risk AI (mandatory regime under consultation)
* **Mandatory Guardrails for AI in High-Risk Settings** — under
  development; expected legislation 2026
* **Sectoral approach** — APRA Information Paper on AI in
  Financial Services 2024 (financial-sector specific); ASIC
  guidance on AI use in regulated services

### 9.2 Anti-Discrimination Acts

* **Federal — Sex Discrimination Act 1984; Racial Discrimination
  Act 1975; Age Discrimination Act 2004; Disability
  Discrimination Act 1992; Australian Human Rights Commission
  Act 1986**
* **State — Anti-Discrimination Acts (NSW, VIC, QLD, WA, SA, TAS,
  ACT, NT)** with state-specific protected attributes
* **Tenant-screening algorithms** — must NOT use protected
  characteristics (race, sex, age, disability, family status,
  religion, sexual orientation, etc.)

### 9.3 Privacy Act + APP — AI Specific

* **APP 1** — open and transparent management
* **APP 6** — use and disclosure for primary purpose only
* **APP 11** — security of personal information
* **2022 Privacy Act amendments** — penalties increased to ~AUD
  50m / 30% of turnover; OAIC enforcement powers expanded
* **Privacy Act Review Report 2022** — 116 proposals; Australian
  Privacy Principle changes including children's privacy + targeting
  pending

### 9.4 EU AI Act Extraterritoriality

For Australian firms operating in EU markets:
* Tenant credit-scoring could be Annex III §5(b) high-risk if EU
  residents in scope
* Cyrenza GPAI integrator status (Article 25) noted

---

## 10. Data Residency + Hosting

### 10.1 Available Regions for Australian Residential RE Tenants

* **Sydney** — `ap-southeast-2` (default for Australian tenants)
* **Melbourne** — `ap-southeast-4` (option, post-2023 expansion)
* **Singapore** — `ap-southeast-1` (option)
* **Sydney + back-up region** — high-availability option

### 10.2 Cross-Border Data Transfer

* **Privacy Act APP 8** — disclosure of personal information to
  overseas recipient requires reasonable steps to ensure recipient
  complies with APPs (or obtained consent)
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
* **IRAP (Information Security Registered Assessors Program)** —
  PROTECTED-level alignment in progress; target Q4 2026
* **Privacy Act compliance** documented (OAIC)
* **AML/CTF Tranche 2 retention compliance** — 7-year audit-log
  retention by default
* **API standards + RICS Red Book Global Standards** — compatibility
  verified for valuation workflows
* **Trust account audit alignment** — supports state trust account
  audit requirements

---

## 12. Contractual Provisions

In the Master Service Agreement (MSA) for Australian residential
RE clients:

1. **Data Processing Agreement (DPA) under Privacy Act / APP** —
   strict standard
2. **Audit rights** — annual by client + ad hoc on reasonable
   grounds
3. **Data localisation** — Sydney (`ap-southeast-2`) default;
   contractually binding
4. **AML/CTF Tranche 2 retention compliance** — 7-year retention
   default; lock against premature deletion
5. **State licensing audit-trail support** — structured records
   of estate agency activity, commission, conflicts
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
| 1 | Accuracy of state real estate licensing references (NSW PSA Act + VIC EAA + QLD POA + WA REBA) | To review |
| 2 | Consistency with state CPD + trust account audit requirements | To review |
| 3 | Accuracy of cooling-off periods (NSW 5BD, VIC 3BD, SA 2BD, QLD 5BD, WA/TAS/NT none) | To review |
| 4 | Accuracy of state stamp duty + foreign-investor surcharge rates (NSW 8%, VIC 8%, QLD 8% post-2024, WA 7%) | To review |
| 5 | Consistency with FATA + FIRB residential framework (incl. 2025-2027 established-dwelling ban) | To review |
| 6 | Consistency with state Residential Tenancies Acts + 2024-2025 reforms (no-grounds abolition, minimum standards) | To review |
| 7 | Accuracy of state bond ceiling (4 weeks) + Bond Authority lodgement | To review |
| 8 | Accuracy of NatHERS + ACT EER disclosure references | To review |
| 9 | Accuracy of AML/CTF Tranche 2 Reform timeline (March 2026 enrolment, 1 July 2026 obligations) | To review |
| 10 | Consistency with AUSTRAC sectoral guidance + 7-year retention | To review |
| 11 | Adequacy of EU AI Act extraterritoriality treatment | To review |
| 12 | Consistency with state anti-discrimination acts + APPs in tenant screening | To review |
| 13 | Consistency with state vendor disclosure regimes (NSW s.149, VIC s.32, QLD POA) | To review |
| 14 | Accuracy of state underquoting prohibitions (NSW PSA s.72-74, VIC EAA reform) | To review |
| 15 | Validation of MSA contractual provisions (liability cap, insurance, data localisation) | To review |

---

## 14. Annexes

### Annex A — Glossary

* **ACAT** — ACT Civil and Administrative Tribunal
* **ACL** — Australian Consumer Law (Schedule 2 CCA 2010)
* **ACCC** — Australian Competition and Consumer Commission
* **AML/CTF Act** — Anti-Money Laundering and Counter-Terrorism
  Financing Act 2006
* **API** — Australian Property Institute
* **APP** — Australian Privacy Principle
* **AUSTRAC** — Australian Transaction Reports and Analysis Centre
* **BD** — Business Days (cooling-off context)
* **CBD** — Commercial Building Disclosure (BEED Act 2010)
* **CIV** — Capital Improved Value (VIC land tax)
* **CPD** — Continuing Professional Development
* **CPV** — Certified Practising Valuer (API)
* **DFAT** — Department of Foreign Affairs and Trade
* **DMIRS** — Department of Mines, Industry Regulation and Safety
  (WA)
* **EAA** — Estate Agents Act 1980 (VIC)
* **EER** — Energy Efficiency Rating (ACT mandatory disclosure)
* **FATA** — Foreign Acquisitions and Takeovers Act 1975
* **FIRB** — Foreign Investment Review Board
* **IFTI** — International Funds Transfer Instruction
* **IRAP** — Information Security Registered Assessors Program
* **NatHERS** — Nationwide House Energy Rating Scheme
* **NCAT** — NSW Civil and Administrative Tribunal
* **NDB** — Notifiable Data Breaches Scheme
* **OAIC** — Office of the Australian Information Commissioner
* **PEP** — Politically Exposed Person
* **PEXA** — Property Exchange Australia (electronic settlement)
* **POA** — Property Occupations Act 2014 (QLD)
* **PSA Act** — Property and Stock Agents Act 2002 (NSW)
* **QCAT** — Queensland Civil and Administrative Tribunal
* **REBA** — Real Estate and Business Agents Act 1978 (WA)
* **REIQ / REIV / REINSW / REIWA** — Real Estate Institute of QLD /
  VIC / NSW / WA
* **SACAT** — South Australian Civil and Administrative Tribunal
* **SMR** — Suspicious Matter Report (AML/CTF)
* **TTR** — Threshold Transaction Report
* **VCAT** — Victorian Civil and Administrative Tribunal

### Annex B — Contacts

* **Cyrenza DPO** — communicated in DPA
* **Cyrenza security team** — communicated in MSA
* **Emergency procedures (security incident)** — 24/7 hotline in
  DPA
* **residential-diligence@cyrenza.com** — Residential RE vertical
  compliance
* **privacy@cyrenza.com** — Privacy Act / APP questions

---

**Status:** DRAFT — outside Australian property-law counsel review
pending. State-by-state review recommended given regulatory
fragmentation. Verification checklist (15 items) provided in
section 13.

**Date:** May 2026
