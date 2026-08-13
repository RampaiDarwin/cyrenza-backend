> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# Cyrenza — Compliance Narrative for Irish Commercial Real Estate Actors (Investors, Asset Managers, Agents, Property Managers, Fund Vehicles)

**Status:** DRAFT (to be reviewed by Irish solicitor specialised in
property + tax + data-protection + financial-services regulation
before client distribution)
**As of:** May 2026
**Scope:** Cyrenza-platform compliance for Irish commercial real
estate actors — institutional investors (Irish REITs under Finance
Act 2013; QIAIFs and ICAVs under the AIFMD framework; Section 110
SPVs); asset and investment managers (AIFMs authorised by the
Central Bank of Ireland); commercial real-estate agents (PSRA-
licensed under the Property Services (Regulation) Act 2011); property
managers; developers; long-term holders
**Audience:** CISO / Data Protection Officer (DPO) / Managing
Director / Compliance Officer / Money Laundering Reporting Officer
(MLRO) of the client firm; in-house solicitor evaluating AI tooling;
external auditor; Central Bank of Ireland inspector (for AIFMD-
regulated vehicles); Property Services Regulatory Authority (PSRA)
inspector

---

## 1. Executive Summary

This document records Cyrenza's compliance posture relative to the
regulatory, tax, and professional obligations that apply to Irish
commercial real estate actors when using an AI platform to produce
investment memoranda, underwriting models, lease analyses, due-
diligence reports, and other work product.

Cyrenza is a SaaS platform for generative AI with industry-specific
specialisation — the commercial real estate vertical is covered by
ten specialist agents (CRE Acquisition, CRE Underwriting, CRE Asset
Management, Investment Memorandum, Lease Abstraction, Tenant Credit
Analysis, Property Valuation, Market Analysis, Capital Markets
Advisory, Portfolio Strategy) under the supervision of the
CRE professional-output review service `cre-professional-output-review`.

**Regulatory and professional reference framework:**

1. **Land and Conveyancing Law Reform Act 2009 (LCLRA)** —
   comprehensive reform replacing 18th-19th century legislation;
   Section 88 doctrine-of-merger, Section 132 prohibition on
   upward-only rent reviews for post-28 February 2010 leases
2. **Property Registration Authority of Ireland (PRAI)** —
   Land Registry (registered title) + Registry of Deeds
   (unregistered title); Section 31 Registration of Title Act 1964
   state guarantee
3. **Stamp Duties Consolidation Act 1999 (SDCA)** — commercial
   property 7.5% (recently increased from 6%); Section 31C anti-
   avoidance for share-deals of property-rich entities
4. **Landlord and Tenant (Amendment) Acts 1980-2008** — statutory
   right of renewal for business tenancies; significantly restricted
   by 1994 + 2008 reforms
5. **Planning and Development Act 2000 (as amended)** — base
   planning law; the most-amended Act in modern Irish statute book
6. **Building Energy Rating (BER) — S.I. 243/2012** — mandatory on
   sale and new lease
7. **Finance Act 2013 (Sections 705A-705R TCA 1997)** — Irish REIT
   regime
8. **Section 110 TCA 1997** — qualifying SPV regime for
   securitisation and structured finance
9. **ICAV Act 2015** — Irish Collective Asset-management Vehicle
10. **Criminal Justice (Money Laundering and Terrorist Financing)
    Act 2010 (as amended)** — implementing 5MLD and 6MLD; PSRA-
    licensed agents are designated persons
11. **Property Services (Regulation) Act 2011 + PSRA Rules** —
    licensing regime for property-services providers
12. **Screening of Third Country Transactions Act 2023 (in force
    January 2025)** — Irish FDI screening regime
13. **GDPR + Data Protection Act 2018** — see IE Legal Compliance
    Pack
14. **Regulation (EU) 2024/1689 (AI Act)** — see IE Legal Compliance
    Pack

---

## 2. Land Registration + Title Due Diligence

### 2.1 PRAI Dual Register System

Irish title is administered by the **Property Registration Authority
of Ireland (PRAI)**, which operates two registers:

* **Land Registry** — registered title; folio system; Section 31
  Registration of Title Act 1964 state guarantee of title (subject
  to burdens noted on folio)
* **Registry of Deeds** — older unregistered-title system; deeds and
  acts registered for priority but title not state-guaranteed

Compulsory first registration of unregistered title commenced
nationwide post-2010 — every dealing in unregistered land triggers
compulsory registration in the Land Registry. The Registry of Deeds
is therefore in long-term wind-down.

### 2.2 Folio Investigation

For registered title, the **folio extract** is the primary title
document. It records:

* Part 1 — Property description (with Land Registry map reference)
* Part 2 — Ownership (registered owner)
* Part 3 — Burdens (mortgages, charges, easements, restrictive
  covenants, leases)

For unregistered title, the conveyancing solicitor must build a
**chain of title** through the Registry of Deeds and the deed
documents themselves — typically a 20- to 40-year root-of-title
investigation, with statutory declarations covering pre-root
issues.

### 2.3 Cyrenza Contribution to Title Due Diligence

Cyrenza agents support:

* **Folio extract structuring** — automated parsing of Parts 1-3
  and burden classification
* **Chain-of-title assembly** — for unregistered land, structured
  reading of Registry of Deeds memorials
* **Burden analysis** — easement, restrictive covenant, lease, and
  charge implications for valuation
* **Compulsory registration trigger** — flagging dealings that
  trigger PRAI first-registration obligations

**IMPORTANT:** Cyrenza does not replace the conveyancing solicitor's
title investigation. Title risk assessment remains with the
mandated solicitor. Title insurance is available in Ireland (Stewart
Title, First Title) and is increasingly common for CRE transactions
where chain-of-title risk is material.

---

## 3. Stamp Duty + Share-Deal Anti-Avoidance

### 3.1 Stamp Duty Rates (SDCA 1999)

| Asset class | Rate |
|---|---|
| Commercial property | 7.5 % (post-2017 reform; previously 6 %) |
| Residential property (up to EUR 1m) | 1 % |
| Residential property (excess over EUR 1m) | 2 % |
| Bulk acquisition (10+ residential units) | 10 % (post-2021) |
| Mixed-use property | apportionment between commercial / residential bands |

Stamp duty is typically the largest single transaction-cost line
item after legal fees. The 2017 increase from 2 % to 6 % (then
further to 7.5 %) materially shifted the economics of Irish CRE
acquisition.

### 3.2 Section 31C SDCA — Share-Deal Anti-Avoidance

**Section 31C SDCA 1999** (introduced post-2017 reform): 7.5 %
Stamp Duty applies on the share-deal of a company where at least
50 % of its assets are commercial property in the State. This
closes the historical share-deal stamp-duty arbitrage and aligns
share-deal cost with asset-deal cost for property-rich entities.

**Reviewer mandatory check:** Any investment memo addressing
Irish CRE acquisition via share-deal MUST explicitly address
Section 31C SDCA — silence is a **blocking issue**.

### 3.3 VAT on Commercial Property

* **23 % VAT** typically applies to commercial-property sales
* **Transfer of Going Concern (TOGC)** exemption available for
  tenanted property where the buyer continues the rental business
  and is VAT-registered
* **CG50A clearance** required for non-resident sellers above
  EUR 500 k value
* Capital Goods Scheme (CGS) over 20-year holding periods —
  capital-improvement adjustments

### 3.4 Cyrenza Reviewer Practice

Every CRE investment memo for Irish property addresses:
* Asset-deal vs share-deal SDLT analysis (incl. Section 31C)
* VAT treatment + TOGC eligibility
* CG50A clearance requirement (for non-resident sellers)

---

## 4. Commercial Lease Framework (Landlord and Tenant Acts)

### 4.1 Statutory Right to Renewal — Part II Landlord and Tenant
(Amendment) Act 1980

Tenants of business tenancies of 5+ years (or with predecessors
making up 5+ years) may have a **statutory right to a new
tenancy** under Part II Landlord and Tenant (Amendment) Act 1980.

The 1994 and 2008 reforms significantly **restricted** this
right — most modern Irish commercial leases are **contracted
out** by execution of a **deed of renunciation** before lease
commencement, which the tenant signs after independent legal
advice.

### 4.2 Section 30 Grounds of Opposition

A landlord may oppose grant of a new tenancy on Section 30 grounds:
* Good ground (e.g. rent arrears, breach of covenant)
* Demolition or substantial reconstruction
* Redevelopment for own use
* Other statutory grounds

These grounds are analogous to UK LTA 1954 s.30 grounds but
restricted to fewer categories.

### 4.3 Section 132 LCLRA — Upward-Only Rent Review Prohibition

**Critical valuation distinction:** Section 132 Land and Conveyancing
Law Reform Act 2009 **prohibits upward-only rent review clauses**
in commercial leases entered into on or after **28 February 2010**.

* Pre-28 February 2010 leases — upward-only rent review still valid
  (legacy stock); rent never falls
* Post-28 February 2010 leases — rent review must be open-market
  basis (can fall as well as rise)

This is a **fundamental valuation driver** — a portfolio with high
proportion of pre-2010 upward-only stock has materially different
risk profile than a post-2010 portfolio.

**Cyrenza reviewer mandatory check:** Lease memos for Irish
commercial property silent on (i) contracted-out status under
L&T 1980 Part II OR (ii) pre/post-2010 status for rent-review
mechanism are flagged as **blocking issues**.

### 4.4 Service Charge + Outgoings

* No equivalent of a UK RICS Service Charges Code — service charge
  framework is **contractual** (with SCSI / RICS best-practice
  guidelines)
* Typical commercial lease includes service charge for common-area
  maintenance, insurance recharge, and management fees
* Office leases — typical 15-25 year terms with 5-yearly rent
  reviews; retail commonly 20-35 year terms

---

## 5. Tax Framework — Ongoing Operations

### 5.1 Corporation Tax + Trading Income

* **12.5 % Corporation Tax** on trading income (one of the lowest
  EU rates — major attractor for Irish-domiciled REIT and fund
  structures)
* **25 % Corporation Tax** on passive (rental) income — but Irish
  REIT regime distributes pre-tax (see below)
* **Close Company Surcharge** (s.440 TCA 1997) — 20 % surcharge on
  undistributed investment income for closely-held companies

### 5.2 Local Property Tax (LPT) + Commercial Rates

* **LPT** — annual residential property tax; commercial property
  is **outside LPT scope**
* **Commercial Rates** — annual local-authority charge on
  commercial property; based on Net Annual Value (NAV); revaluation
  cycle in progress (Valuation Office)

### 5.3 Capital Gains Tax (CGT) + Capital Acquisitions Tax (CAT)

* **CGT** — 33 % on disposal gains
* **Section 980 TCA 1997** — withholding obligation on purchaser
  for non-resident sellers (above EUR 500 k); CG50A clearance
  certificate exempts withholding
* **CAT** — 33 % on inheritance / lifetime gifts above thresholds

### 5.4 Irish REIT Regime (Finance Act 2013 — Sections 705A-705R TCA)

* **Irish-resident company OR group with Irish-resident parent**
* **Listed on EU/EEA stock exchange** (typically Euronext Dublin)
* **75 %+ assets** + **75 %+ income** from rental business
* **85 % rental-profit distribution** + **75 % capital-gains
  distribution** within 12 months of year-end
* **5+1 controlling-shareholder rule** — no shareholder ≥ 50 %;
  top 5 shareholders cannot collectively hold ≥ 50 %
* **Tax-transparent at REIT level**; investors taxed on
  distributions

**Major Irish REITs (history):** Hibernia REIT (acquired by
Brookfield 2022 — left market), I-RES REIT (residential focus),
Yew Grove REIT, Greencoat Renewables (related-sector).

### 5.5 ICAV + QIAIF + Section 110 SPV

Ireland is a major hub for international CRE-fund and securitisation
activity:

* **ICAV (Irish Collective Asset-management Vehicle, Act 2015)** —
  popular CRE-fund corporate vehicle; check-the-box election available
* **QIAIF (Qualifying Investor Alternative Investment Fund)** —
  flexible AIF regulated by Central Bank of Ireland
* **Section 110 TCA 1997** — qualifying SPV regime; widely used
  for securitisation and structured CRE finance; post-2016 reforms
  restricted Irish-property-loan use cases

**Reviewer mandatory check:** Investment memos to Irish ICAV /
QIAIF / Section 110 vehicles must address regulatory framework
(AIFMD authorisation status; Central Bank conditions) — silence
is a **major issue**.

---

## 6. Planning + Environmental Framework

### 6.1 Planning and Development Act 2000

* Most-amended Act in modern Irish statute book (annual amendment
  cycle)
* **Planning permission** — granted by Local Authority; appeals
  to **An Bord Pleanála** (national planning appeal board)
* **Local Authority Development Plan** — county / city plans
  (typically 6-year cycles) — primary statutory zoning instrument
* **Permitted development** — Schedule 2 Planning and Development
  Regulations 2001 (development not requiring permission)
* **Strategic Infrastructure Development (SID)** — direct
  application to An Bord Pleanála for major projects
* **Large-Scale Residential Development (LRD) regime** — replaced
  Strategic Housing Development (SHD) regime in 2022

### 6.2 Development Levies

* **Section 47 / 48 / 49 contributions** — Local Authority
  development levies payable on grant of permission
* **Vacant Site Levy** — annual levy on vacant sites in residential /
  regeneration areas
* **Residential Zoned Land Tax (RZLT)** — annual tax on land zoned
  for residential use that remains undeveloped (introduced 2022;
  effective from 2025)

### 6.3 Environmental Framework

* **Environmental Impact Assessment (EIA)** — Schedule 5 Planning
  and Development Regulations; mandatory for major projects
* **Appropriate Assessment (AA)** — under Habitats Directive
  91/43/EEC; for Natura 2000 site impact assessment
* **EPA licence** — for emissions-relevant activities
* **Building Energy Rating (BER) — S.I. 243/2012** — mandatory
  energy-performance certificate on sale, new lease, and substantial
  renovation; A1 (best) to G (worst); displayed in property
  marketing

### 6.4 Cyrenza Contribution

Every CRE investment memo flags:
* Local Authority Development Plan zoning + use class
* BER rating + retrofit obligations
* Section 47/48/49 contribution exposure
* RZLT exposure (for development land)

---

## 7. Foreign Investment Screening — Screening of Third Country Transactions Act 2023

### 7.1 Regime Overview

The **Screening of Third Country Transactions Act 2023** (in force
**January 2025**) introduces an Irish FDI screening regime,
implementing EU Regulation 2019/452.

* **Screening authority** — Minister for Enterprise, Trade and
  Employment
* **Mandatory notification** — for transactions involving third-
  country (non-EU/EEA) investors above thresholds
* **Reviewable sectors** — critical infrastructure, critical
  technologies, supply of critical inputs, sensitive personal
  data, media

### 7.2 CRE Touchpoints

Pure real-estate acquisitions are generally **outside scope**.
But:
* Acquisition of an Irish AIFM / fund manager subject to scrutiny
* CRE with critical infrastructure (data centres, energy assets,
  telecommunications, ports, airports)
* Real estate hosting sensitive technology / dual-use facilities

**Cyrenza contribution:** FDI risk flag in any investment memo
involving non-EU/EEA acquirers of Irish CRE; recommendation of
voluntary engagement with the Department where borderline.

---

## 8. AML for Real Estate (CJA 2010 + PSRA Framework)

### 8.1 Designated Persons

Under the **Criminal Justice (Money Laundering and Terrorist
Financing) Act 2010** (implementing 5MLD and 6MLD), CRE designated
persons include:

* **Property-services providers** — PSRA-licensed agents (auctioneers,
  estate agents, letting agents, property management agents)
* **Solicitors** (when carrying out specified property transactions)
* **Tax advisors** (when carrying out specified transactions)
* **Trust or Company Service Providers (TCSPs)** — including
  fiduciary services around CRE-holding entities

### 8.2 CDD Obligations

* **Customer Due Diligence (CDD)** — identification + verification
  of customer + beneficial owner
* **Risk-based approach** — three-level risk assessment
* **Enhanced Due Diligence (EDD)** — for PEPs, high-risk third
  countries, complex / unusual transactions
* **Simplified Due Diligence (SDD)** — for low-risk customers
* **Suspicious Transaction Reports (STRs)** to **An Garda Síochána
  + Revenue Commissioners** (Financial Intelligence Unit)
* **Beneficial ownership register** — Central Register of Beneficial
  Ownership of Companies (CRBOC); mandatory filing

### 8.3 Retention Period

CJA 2010 requires retention of CDD records for **5 years** from
* end of the customer relationship, OR
* completion of the occasional transaction

Cyrenza configures Irish CRE clients with **5-year retention** for
KYC dossiers + CDD documents + STR filings, with hold-against-
deletion until period expires.

### 8.4 Supervisory Authorities

* **Central Bank of Ireland** — financial-sector designated persons
  (banks, AIFMs, life insurers)
* **Property Services Regulatory Authority (PSRA)** — for property-
  services providers
* **Law Society of Ireland** — for solicitors
* **Department of Justice (Anti-Money Laundering Compliance Unit
  — AMLCU)** — for non-financial sector designated persons
* **Financial Intelligence Unit (FIU Ireland)** — STR receiving
  authority

### 8.5 Cyrenza AML Contribution

* `cre-acquisition` and `cre-tenant-credit` agents structure CDD
  dossiers for buyers / sellers / tenants
* PEP screening + sanctions filtering (EU + OFAC + UN)
* Beneficial-owner identification flow (CRBOC reconciliation)
* Risk classification of counterparty
* Full audit trail of every CDD step

**IMPORTANT:** Cyrenza does not replace MLRO judgment on whether a
situation qualifies as suspicious.

---

## 9. AI Act for Proptech + CRE AI Tooling

### 9.1 Application to CRE Actors

EU AI Act 2024/1689 — risk classification relevant to CRE:

* **PropTech AI with automated rent-pricing** — potentially
  algorithmic price-setting with GDPR overlay
* **AI valuation tools (AVMs — Automated Valuation Models)** —
  appraisal AI; not per se high-risk, but Central Bank of Ireland
  model-risk expectations apply for AIFM-regulated vehicles
* **AI tenant-screening** — when targeting tenant creditworthiness,
  potentially **high-risk under Annex III §5(b)** (creditworthiness)
  — see reviewer guidance

### 9.2 Cyrenza Position

* **Cyrenza is a GPAI integrator (Article 25)** — no own high-risk
  classification
* **The deployer** of the Cyrenza platform for tenant-screening /
  rent-pricing may itself trigger high-risk classification — then
  additional duties apply:
  * Fundamental Rights Impact Assessment (FRIA, Article 27)
  * Human oversight (Article 14)
  * Serious-incident documentation (Article 73)

### 9.3 Cyrenza Mitigations

* Explicit documentation of model use cases
* Output-marker provenance (PROV / WEB / FACT / CONSULT) for every
  numeric claim — supports human review
* Tenant audit logs of every AI-assisted decision
* Professional-output review service (`cre-professional-output-review`) provides
  systematic oversight of CRE artifacts before they ship

---

## 10. Data Residency + Hosting

### 10.1 Available Regions

* **Dublin** — `eu-west-1` (default for Irish tenants)
* **Frankfurt** — `eu-central-1` (option)
* **Paris** — `eu-west-3` (option)
* **Dublin + Frankfurt** — high-availability dual-region option

### 10.2 Cross-Border Transfers

By default, no data transfer outside the EU/EEA. Options (with
tenant opt-in via `cross_border_inference_consent`):
* US-FedRAMP-certified providers for AI inference
* Schrems-II compliance (TIA + SCCs + supplementary technical
  measures)

### 10.3 Central Bank of Ireland Outsourcing Requirements

**AIFM-regulated** vehicles (QIAIFs, ICAVs structured as AIFs,
Irish REIT manager structures) are subject to **Central Bank
Outsourcing Guidelines** (2021) — IT outsourcing requires:
* Risk assessment and ongoing monitoring
* Central Bank notification for material outsourcing
* Audit rights for the AIFM and Central Bank
* Exit strategy

Cyrenza DPA includes standard clauses for Central Bank Outsourcing
Guidelines compliance.

### 10.4 DORA Application

**Regulation (EU) 2022/2554 (DORA)** applies to AIFMs and other
financial entities from **17 January 2025**. Cyrenza is positioned
as an **ICT third-party service provider** under DORA; contract
terms include the mandatory Article 30 clauses.

---

## 11. Certifications + Audits

* **SOC 2 Type II** — annual audit; report available under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **EU Cloud Code of Conduct** — adherence Level 2 target Q3 2026
* **DORA compliance** for AIFM-regulated mandates (Regulation (EU)
  2022/2554, applicable from January 2025)
* **Central Bank of Ireland Outsourcing Guidelines** alignment for
  AIFM mandates

---

## 12. Contractual Provisions

In the Master Service Agreement (MSA) for Irish CRE actors:

1. **Data Processing Agreement (DPA)** under Article 28 GDPR +
   Section 80 Data Protection Act 2018
2. **AML cooperation** — for Cyrenza-produced KYC dossiers:
   client availability + audit rights + 5-year retention
3. **Central Bank Outsourcing-aligned outsourcing-contract clauses**
   — for AIFM-regulated mandates (notification, audit rights,
   sub-processor notification, exit strategy)
4. **Data localisation** — default Dublin; contractually binding
5. **DORA Article 30 contractual elements** — for AIFM-regulated
   mandates from January 2025
6. **PSRA-licensed-agent cooperation** — for CRE-agent mandates
   (CDD dossier audit support; AMLCU / PSRA inspection support)
7. **Audit rights** — annual by client + ad-hoc on reasonable cause
8. **Termination rights** + **data portability** + **handover**
9. **Insurance** — professional indemnity + cyber + data breach

---

## 13. Verification Checklist for External Solicitor

| # | Verification point | Status |
|---|---|---|
| 1 | LCLRA 2009 reference accuracy (Section 88, Section 132 upward-only rent review prohibition) | To verify |
| 2 | Stamp Duty rate accuracy (commercial 7.5 %; residential bands) | To verify |
| 3 | Section 31C SDCA 1999 share-deal anti-avoidance treatment | To verify |
| 4 | Landlord and Tenant Acts 1980-2008 contracted-out / deed of renunciation framework | To verify |
| 5 | Pre / post-28 February 2010 rent-review distinction correctly applied | To verify |
| 6 | Planning and Development Act 2000 framework + LRD regime accuracy | To verify |
| 7 | Section 47/48/49 contributions + Vacant Site Levy + RZLT treatment | To verify |
| 8 | BER (S.I. 243/2012) requirement on sale + new lease | To verify |
| 9 | Irish REIT regime (Finance Act 2013) qualifying conditions | To verify |
| 10 | ICAV + QIAIF + Section 110 SPV regulatory positioning | To verify |
| 11 | Screening of Third Country Transactions Act 2023 thresholds | To verify |
| 12 | CJA 2010 designated-person scope (PSRA agents, solicitors, TCSPs) | To verify |
| 13 | 5-year retention (CJA 2010) correctly configured | To verify |
| 14 | DORA Article 30 contract clauses for AIFM-regulated tenants | To verify |
| 15 | Central Bank of Ireland Outsourcing Guidelines alignment | To verify |

---

## 14. Annexes

### Annex A — Glossary

* **AA** — Appropriate Assessment (Habitats Directive)
* **AIFM / AIFMD** — Alternative Investment Fund Manager / Directive
* **AMLCU** — Anti-Money Laundering Compliance Unit (Department of
  Justice)
* **An Bord Pleanála** — National planning appeal board
* **AVM** — Automated Valuation Model
* **BER** — Building Energy Rating
* **CAT** — Capital Acquisitions Tax
* **CBI** — Central Bank of Ireland
* **CDD** — Customer Due Diligence
* **CGS** — Capital Goods Scheme
* **CGT** — Capital Gains Tax
* **CJA 2010** — Criminal Justice (Money Laundering and Terrorist
  Financing) Act 2010
* **CRBOC** — Central Register of Beneficial Ownership of Companies
* **DORA** — Digital Operational Resilience Act
* **DPA** — Data Processing Agreement
* **DPC** — Data Protection Commission (Ireland)
* **EDD** — Enhanced Due Diligence
* **EIA** — Environmental Impact Assessment
* **FIU** — Financial Intelligence Unit (Ireland — within Garda)
* **GDPR** — General Data Protection Regulation
* **ICAV** — Irish Collective Asset-management Vehicle
* **LCLRA** — Land and Conveyancing Law Reform Act 2009
* **LPT** — Local Property Tax
* **LRD** — Large-Scale Residential Development regime
* **MLRO** — Money Laundering Reporting Officer
* **PEP** — Politically Exposed Person
* **PRAI** — Property Registration Authority of Ireland
* **PROV** — Provenance marker (Cyrenza source-tracking)
* **PSRA** — Property Services Regulatory Authority
* **QIAIF** — Qualifying Investor Alternative Investment Fund
* **RETT** — Real Estate Transfer Tax (Stamp Duty)
* **RZLT** — Residential Zoned Land Tax
* **SCSI** — Society of Chartered Surveyors Ireland
* **SDCA** — Stamp Duties Consolidation Act 1999
* **SDD** — Simplified Due Diligence
* **SHD** — Strategic Housing Development regime (now LRD)
* **SID** — Strategic Infrastructure Development
* **STR** — Suspicious Transaction Report
* **TCA 1997** — Taxes Consolidation Act 1997
* **TCSP** — Trust or Company Service Provider
* **TIA** — Transfer Impact Assessment
* **TOGC** — Transfer of Going Concern (VAT)
* **VAT** — Value Added Tax

### Annex B — Contacts

* **Cyrenza DPO** — notified in DPA
* **Cyrenza Security Team** — notified in master agreement
* **Incident hotline (security incident)** — 24/7 hotline notified
  in DPA

---

**Status:** DRAFT — pending review by Irish solicitor specialised
in property + tax + AML + data-protection. Verification checklist
(15 items) provided in section 13.

**Date:** May 2026
