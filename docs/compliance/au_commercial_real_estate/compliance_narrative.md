> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# Cyrenza — Compliance Narrative for Australian Commercial Real Estate Actors (Investors, Asset Managers, Agents, Property Managers, A-REITs)

**Status:** DRAFT (to be reviewed by Australian solicitor specialised
in property + tax + financial-services regulation + data-protection
before client distribution; state-by-state validation required)
**As of:** May 2026
**Scope:** Cyrenza-platform compliance for Australian commercial
real estate actors — institutional investors (A-REITs listed on
ASX; managed investment schemes (MIS) under Chapter 5C Corporations
Act 2001; wholesale and retail unit trusts); asset and investment
managers (AFSL holders regulated by ASIC); commercial real-estate
agents (state-licensed under state Real Estate and Business Agents
Acts); property managers; developers; long-term holders
**Audience:** CISO / Privacy Officer / Managing Director / Compliance
Officer / AML/CTF Compliance Officer of the client firm; in-house
solicitor evaluating AI tooling; external auditor; ASIC inspector
(for AFSL-regulated entities); state Fair Trading / Real Estate
authority inspector

---

## 1. Executive Summary

This document records Cyrenza's compliance posture relative to the
regulatory, tax, and professional obligations that apply to
Australian commercial real estate actors when using an AI platform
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

1. **State Real Property Acts (Torrens system)** — NSW Real Property
   Act 1900; Victoria Transfer of Land Act 1958; Queensland Land
   Title Act 1994 + Land Act 1994; WA Transfer of Land Act 1893;
   SA Real Property Act 1886; Tas Land Titles Act 1980; NT Land
   Title Act 2000; ACT Land Titles Act 1925
2. **State Stamp Duty Acts** — NSW Duties Act 1997; Vic Duties Act
   2000; Qld Duties Act 2001; WA Duties Act 2008; SA Stamp Duties
   Act 1923 (and equivalents)
3. **State Retail Leases Acts** — NSW Retail Leases Act 1994; Vic
   Retail Leases Act 2003; Qld Retail Shop Leases Act 1994; WA
   Commercial Tenancy (Retail Shops) Agreements Act 1985 (and
   equivalents)
4. **Foreign Acquisitions and Takeovers Act 1975 (Cth) (FATA) +
   FIRB framework** — federal foreign-investment screening
5. **Personal Property Securities Act 2009 (Cth) (PPSA)** —
   security interest registration
6. **Corporations Act 2001 (Cth) Chapter 5C** — managed investment
   schemes; AFSL framework
7. **Income Tax Assessment Acts 1936 + 1997** — Division 6C
   (public unit trusts); MIT (Managed Investment Trust) regime;
   AMIT (Attribution Managed Investment Trust) regime
8. **A New Tax System (Goods and Services Tax) Act 1999** — GST
9. **Anti-Money Laundering and Counter-Terrorism Financing Act 2006
   (AML/CTF Act)** — AUSTRAC framework + 2026 Tranche 2 reform
   extending to real estate agents, lawyers, and accountants
10. **Privacy Act 1988 (Cth) + Australian Privacy Principles
    (APPs)** — see AU Legal Compliance Pack
11. **Voluntary AI Ethics Principles + AI Safety Standard
    (in development)** — see AU Legal Compliance Pack

---

## 2. State-Based Title Registration (Torrens System)

### 2.1 Torrens Across All Jurisdictions

All Australian states and territories operate **Torrens-system**
registered title under their respective Real Property / Transfer
of Land / Land Title Acts:

| Jurisdiction | Statute |
|---|---|
| NSW | Real Property Act 1900 |
| Victoria | Transfer of Land Act 1958 |
| Queensland | Land Title Act 1994 + Land Act 1994 |
| Western Australia | Transfer of Land Act 1893 |
| South Australia | Real Property Act 1886 |
| Tasmania | Land Titles Act 1980 |
| Northern Territory | Land Title Act 2000 |
| ACT | Land Titles Act 1925 |

**State guarantee of title** — registered owner's title is
indefeasible against all but the original fraudster (with
state-specific fraud exceptions and assurance funds).

**Title insurance** is **not customary** for Australian commercial
real estate — the Torrens guarantee functionally substitutes.

### 2.2 Title Investigation

Each state operates an electronic land registry (PEXA — Property
Exchange Australia — handles e-conveyancing nationally with state-
specific overlays). Title search returns:

* Folio identifier (Volume / Folio for older title, or Lot /
  Plan for current)
* Registered proprietor
* Mortgages, charges, easements, restrictive covenants
* Caveats (state-specific protective registrations)
* Registered leases

### 2.3 Plans of Subdivision + Strata Plans

* **Plan of Subdivision** — for green-field subdivision; state
  Planning approval + survey + registration
* **Strata Plan** (or Community Title Plan) — for vertical
  subdivision (apartments, commercial strata); state Strata Schemes
  Act / Community Land Acts apply

### 2.4 Cyrenza Contribution to Title Due Diligence

Cyrenza agents support:
* PEXA / state-registry title-search structuring
* Caveat / charge / easement enumeration
* Strata-plan parsing for unit-title commercial assets
* Cross-state acquisition-by-acquisition variance flagging

**IMPORTANT:** Cyrenza does not replace the conveyancing solicitor's
title investigation. State-specific conveyancing rules and
practices vary materially.

---

## 3. State Stamp Duty + Foreign-Investor Surcharges

### 3.1 Stamp Duty Rates (Approximate, May 2026)

State stamp duty is one of the largest transaction-cost lines
and varies materially state-by-state:

| State | Top marginal rate | Foreign-investor surcharge |
|---|---|---|
| NSW | 7.0 % (commercial threshold scale) | 9 % (post-2025 increase from 8 %) |
| Victoria | 6.5 % | 8 % |
| Queensland | 5.75 % | 7 % |
| Western Australia | 5.15 % | 7 % |
| South Australia | 5.5 % | 7 % |
| Tasmania | 4.5 % | 8 % |
| ACT | 4.5 % (declining schedule) | 4 % |
| Northern Territory | 5.95 % | nil (currently) |

**Reviewer mandatory check:** Investment memos must state which
state's duty applies + surcharge if applicable. Memos using wrong
state's stamp duty are flagged as **blocking issues**.

### 3.2 Landholder Duty (Indirect Acquisitions)

Each state has a **landholder duty** regime taxing acquisitions of
significant interests (typically 50 %+) in entities with
land-holdings above thresholds:

* **NSW** — Duties Act 1997 Chapter 4 — landholder threshold AUD
  2m
* **Victoria** — Duties Act 2000 Part 2 Chapter 3
* **Queensland** — Duties Act 2001 Chapter 3 Part 1
* **WA** — Duties Act 2008 Chapter 3
* **SA** — Stamp Duties Act 1923 Part 4

**Reviewer mandatory check:** Share-deal acquisitions of property-
rich entities must address landholder-duty exposure in the
relevant state — silence is a **blocking issue**.

### 3.3 Foreign Buyer Surcharge

Each state imposes additional duty on **foreign buyers** of
residential property (and in some states commercial). Critical
for foreign-investor structuring.

### 3.4 GST Treatment

* **10 % GST** on commercial property sales (with input tax credit
  recoverable for GST-registered buyers)
* **Going-concern exemption** (Section 38-325 GST Act) for
  tenanted property where buyer continues the leasing enterprise
  and is GST-registered
* **Margin scheme** election for development land
* Stamp-duty calculation typically GST-inclusive (state-specific
  rules)

---

## 4. Commercial Lease Framework (State Retail Leases Acts)

### 4.1 State Retail Leases Acts — Tenant Protection

Each state has a **Retail Leases Act** with mandatory tenant-
protection provisions. Office and industrial leases are
**generally outside** retail-leases scope and operate under
common-law contract.

| State | Retail Leases Act |
|---|---|
| NSW | Retail Leases Act 1994 |
| Victoria | Retail Leases Act 2003 |
| Queensland | Retail Shop Leases Act 1994 |
| Western Australia | Commercial Tenancy (Retail Shops) Agreements Act 1985 |
| South Australia | Retail and Commercial Leases Act 1995 |
| Tasmania | Fair Trading (Code of Practice for Retail Tenancies) Regulations 1998 |
| ACT | Leases (Commercial and Retail) Act 2001 |
| Northern Territory | Business Tenancies (Fair Dealings) Act 2003 |

**Common features (varying by state):**
* **Disclosure statement** — landlord must provide before lease
  signing; failure = tenant termination right
* **Minimum lease term** — typically 5 years (some states require
  6 months notice rather than minimum term)
* **Outgoings cap** — restrictions on what can be passed through
* **Market-rent review** — ratchet mechanisms (no upward-only
  ratchets without express agreement; varies)
* **Renewal rights** — typically tenant statutory option

### 4.2 Office + Industrial Lease Practice

* Common-law contract foundation
* Typical office leases: 3-7 year terms with options
* Typical industrial leases: 5-10 year terms with CPI escalations
* Less statutory tenant protection — driven by negotiated terms
* Service-charge / outgoings recovery negotiated freely

### 4.3 Cyrenza Reviewer Check

For retail-classified leases, every lease abstraction explicitly
addresses:
* State Retail Leases Act applicability and which state
* Disclosure statement compliance
* Minimum lease term + renewal rights
* Outgoings cap + market-rent review constraints

For office/industrial leases:
* Term + renewal options + termination triggers
* Rent review mechanism (CPI / fixed / market)
* Service charge cap + opex recovery scope

---

## 5. FATA / FIRB — Foreign Investment Screening

### 5.1 FIRB Approval Regime

The **Foreign Acquisitions and Takeovers Act 1975 (Cth)** + FATR
(Foreign Acquisitions and Takeovers Regulation 2015) administer
foreign-investment screening through the **Foreign Investment
Review Board (FIRB)**.

* **Mandatory notification** for foreign-person acquisitions of
  land, businesses, and shares above thresholds
* **No-action letter** vs **exemption certificate** vs **conditional
  approval** outcomes
* **National security review** — post-2020 Foreign Investment
  Reform — strengthened "national security business" review
  even below normal thresholds

### 5.2 Thresholds (May 2026, indicative)

Thresholds vary by investor nationality and asset type:
* **Residential land** — generally any value
* **Vacant non-residential land** — generally any value
* **Developed commercial land** — AUD 339m (Australian non-FTA
  partners) / AUD 1.473b (FTA-partner business investors —
  Chile, China, Japan, Korea, NZ, Singapore, US)
* **Critical infrastructure / sensitive sectors** — lower
  thresholds (often AUD 0)

### 5.3 Application Fees

FIRB fees range from **AUD 9,600 to AUD 1.045m** depending on
transaction value (post-2024 reform). Fees are not refundable on
unsuccessful applications.

### 5.4 Cyrenza Contribution

* FIRB-applicability flag in investment memos for foreign acquirers
* Threshold reconciliation by investor nationality + asset type
* Conditional-approval likelihood assessment for sensitive sectors

---

## 6. Tax Framework — Ongoing Operations

### 6.1 Corporate Income Tax

* **30 % Corporate Tax Rate** (base rate); 25 % reduced rate for
  base-rate entities
* **Imputation system** — fully franked dividends carry tax credit
* **Thin capitalisation rules** — Division 820 ITAA 1997; recent
  reform (2023-2024) tightened earnings-based (fixed ratio)
  approach

### 6.2 Land Tax (State-Based)

Annual land tax imposed by each state on aggregate land holdings:

| State | Top rate (above threshold) |
|---|---|
| NSW | 1.6 % + premium 2.0 % above premium threshold |
| Victoria | 2.55 % + Vacant Residential Land Tax overlay |
| Queensland | 2.75 % |
| WA | 2.67 % |
| SA | 2.4 % |

Land tax is a meaningful holding-cost line — often 1-2 % of asset
value annually.

### 6.3 GST on Property

* **10 % GST** on commercial property sale + lease
* **Going-concern exemption** for tenanted property
* **Margin scheme** for development land

### 6.4 A-REIT + MIT Regime

* **MIT (Managed Investment Trust)** — Income Tax Assessment Act
  1936 Division 6B — concessional withholding rates for foreign
  investors (15 % on rental and capital gains for non-resident
  beneficiaries from listed MIT)
* **AMIT (Attribution Managed Investment Trust)** — Income Tax
  Assessment Act 1997 Division 276 — attribution-based taxation
  enabling more flexible distribution allocation
* **A-REIT** — listed on ASX; tax-flow-through via MIT/AMIT
  election
* **Stapled securities** — common A-REIT structure (passive trust
  + active management company stapled together)

**Major A-REITs:** Stockland, GPT Group, Mirvac Group, Lendlease
(Limited stapled), Goodman Group, Charter Hall, Dexus, Cromwell
Property Group, BWP Trust.

**Reviewer mandatory check:** Memos addressing A-REIT acquisition
must address MIT/AMIT election status + 15 % concessional
withholding eligibility — silence is a **major issue**.

### 6.5 Capital Gains Tax (CGT)

* **CGT** — 50 % discount for individuals + trusts holding asset
  > 12 months
* **Foreign Resident Capital Gains Withholding (FRCGW)** — 15 %
  withholding on disposals by non-residents above AUD 750k
  (post-2024 increase)

---

## 7. Planning + Environmental Framework (State-Based)

### 7.1 State Planning Frameworks

Each state has its own planning framework — significant variation:

* **NSW** — Environmental Planning and Assessment Act 1979 +
  State Environmental Planning Policies (SEPPs)
* **Victoria** — Planning and Environment Act 1987 + Victoria
  Planning Provisions
* **Queensland** — Planning Act 2016 + State Planning Policy
* **Western Australia** — Planning and Development Act 2005
* **South Australia** — Planning, Development and Infrastructure
  Act 2016
* **Tasmania** — Land Use Planning and Approvals Act 1993
* **ACT** — Planning Act 2023
* **Northern Territory** — Planning Act 1999

### 7.2 Development Approvals + Council Planning

* **Local Council** — primary development consent authority for
  most projects
* **State assessment** — for significant projects
* **Heritage** — state Heritage Acts + Council heritage overlays

### 7.3 Environmental Framework

* **Environment Protection and Biodiversity Conservation Act 1999
  (Cth)** — federal environmental approval for matters of
  national significance
* **State Environment Protection Acts** — state EPA-led licensing
* **Contaminated land** — state-based regimes (NSW Contaminated
  Land Management Act 1997; Vic Environment Protection Act 2017
  general environmental duty; etc.)
* **NABERS Energy Rating** — disclosure obligation for office
  buildings ≥ 1,000 sqm under Commercial Buildings Disclosure
  Program (Building Energy Efficiency Disclosure Act 2010)

### 7.4 Cyrenza Contribution

Every CRE investment memo flags:
* State + Council planning framework + zoning
* NABERS rating + disclosure status (office assets)
* Contaminated-land risk (state-specific)
* EPBC Act exposure (federal MNES — Matters of National
  Environmental Significance)

---

## 8. AML/CTF for Real Estate (AML/CTF Act + 2026 Tranche 2 Reform)

### 8.1 Reporting Entities — Current Position

Under the **Anti-Money Laundering and Counter-Terrorism Financing
Act 2006 (Cth)** (as amended), CRE-relevant reporting entities
include:

* **Financial-sector AFSL holders** — banks, fund managers, trust
  companies; AUSTRAC-regulated
* **Designated digital currency exchange providers**
* **Real estate agents, conveyancers, lawyers, accountants** —
  **historically NOT reporting entities** but **scheduled to come
  in scope under Tranche 2 reform from 2026**

### 8.2 Tranche 2 Reform — Critical 2026 Change

The **Tranche 2 reform** (long delayed; now legislated) extends
AML/CTF Act reporting-entity obligations to:

* **Real estate agents** — when carrying out designated services
  (purchase, sale, leasing transactions)
* **Lawyers + conveyancers** — when carrying out designated
  property-services transactions
* **Accountants** — when carrying out designated transactions
* **Trust and Company Service Providers (TCSPs)**

**Effective date** — staged rollout from 2026, with full effect
from a date to be determined by regulation (current expectation:
mid-to-late 2026).

**Reviewer mandatory check:** Investment memos to Australian CRE
acquisitions completed post-Tranche-2-effective-date must address
agent / lawyer / conveyancer AML/CTF obligations — silence is a
**major issue**.

### 8.3 CDD Obligations (Once In Scope)

* **Customer Due Diligence (CDD)** — identification + verification
  of customer + beneficial owner (FATF-aligned)
* **Risk-based approach**
* **Enhanced CDD (ECDD)** — for PEPs, high-risk jurisdictions,
  complex transactions
* **Suspicious Matter Reports (SMRs)** to **AUSTRAC**
* **Threshold Transaction Reports (TTRs)** for AUD 10k+ cash
  transactions
* **International Funds Transfer Instructions (IFTIs)** for
  cross-border transfers

### 8.4 Retention Period

AML/CTF Act requires retention of CDD records for **7 years** from
transaction completion or end of business relationship.

Cyrenza configures Australian CRE clients with **7-year retention**
for KYC dossiers + CDD documents + SMR / TTR / IFTI filings.

### 8.5 Cyrenza AML Contribution

* CRE agents structure CDD dossiers compliant with AML/CTF Rules
* PEP screening + sanctions filtering (DFAT consolidated list, UN,
  OFAC)
* Beneficial-owner reconciliation
* Risk classification of counterparty
* Full audit trail
* SMR / TTR / IFTI lodgement preparation (for AUSTRAC submission
  by client)

**IMPORTANT:** Cyrenza does not replace the AML/CTF Compliance
Officer's judgment on whether a situation qualifies as suspicious.

---

## 9. AI Governance for Proptech + CRE AI Tooling

### 9.1 Australian AI Framework (Voluntary)

Australia does not have a binding AI Act. Key framework instruments:

* **AI Ethics Principles (8 principles, 2019, DISER)** — voluntary
  best-practice
* **AI Safety Standard (Voluntary, 2024 — DISR)** — operational
  safety guidance
* **National AI Centre + AI Adopt Centres** — capability support
* **Mandatory guardrails for high-risk AI** — proposed legislation
  (in development as at May 2026)
* **CDR (Consumer Data Right)** — banking + energy data sharing
  framework

### 9.2 Cyrenza Position

* AI Ethics Principles alignment documented
* AI Safety Standard self-assessment completed for Cyrenza
  platform
* PROV / WEB / FACT / CONSULT marker provenance supports
  transparency principle
* Professional-output review service supports human-oversight principle

### 9.3 Sector-Specific Considerations

* **AI valuation tools (AVMs)** — Australian Property Institute
  (API) standards apply; AVM output is supportive of (not
  substitutive of) registered valuer work
* **AI tenant-screening** — Privacy Act + APP 11 (security) +
  state anti-discrimination Acts; sensitive personal info concerns

---

## 10. Data Residency + Hosting

### 10.1 Available Regions

* **Sydney** — `ap-southeast-2` (default for Australian tenants)
* **Melbourne** — `australia-southeast2` (option)
* **Singapore** — `ap-southeast-1` (regional disaster recovery
  option)

### 10.2 Cross-Border Transfers

Privacy Act APP 8 governs cross-border transfer:
* **Reasonable steps** to ensure recipient handles data per
  Australian Privacy Principles, OR
* **Customer consent** (express)

Cyrenza default is in-region (Sydney) hosting; cross-border
optional via tenant `cross_border_inference_consent` opt-in with
TIA documentation.

### 10.3 ASIC Outsourcing Expectations

ASIC Regulatory Guide 104 (Licensing) + ASIC Information Sheet 215
(IT outsourcing) — AFSL-holders' IT outsourcing requires:
* Risk assessment + due diligence on service provider
* Service-level agreement
* Audit rights (regulator + AFSL holder)
* Business continuity + exit strategy

**APRA CPS 230 (Operational Risk Management)** — applies to
APRA-regulated entities (banks, insurers, super funds); from
1 July 2025 — operational resilience + critical operations +
material service providers framework.

Cyrenza DPA includes standard clauses for ASIC RG 104 / APRA
CPS 230 compliance.

---

## 11. Certifications + Audits

* **SOC 2 Type II** — annual audit; report available under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **IRAP (Information Security Registered Assessors Program)
  PROTECTED level** — assessment in progress; target Q4 2026
* **Essential Eight (ASD ACSC)** maturity Level 2 — maintained
* **APRA CPS 230 alignment** for APRA-regulated mandates

---

## 12. Contractual Provisions

In the Master Service Agreement (MSA) for Australian CRE actors:

1. **Privacy Schedule** under Privacy Act 1988 + APPs
2. **AML/CTF cooperation** — for Cyrenza-produced KYC dossiers
   (post-Tranche-2): client availability + audit rights + 7-year
   retention
3. **APRA CPS 230 / ASIC RG 104-aligned outsourcing-contract
   clauses** — for AFSL / APRA-regulated mandates
4. **Data localisation** — default Sydney; contractually binding
5. **State-licensed-agent cooperation** — for CRE-agent mandates
   (CDD dossier audit support; state Fair Trading / Real Estate
   authority inspection support)
6. **Audit rights** — annual by client + ad-hoc on reasonable
   cause + APRA / ASIC regulator access
7. **Termination rights** + **data portability** + **handover**
8. **Insurance** — professional indemnity + cyber + data breach

---

## 13. Verification Checklist for External Solicitor

| # | Verification point | Status |
|---|---|---|
| 1 | State Real Property Acts (Torrens) reference accuracy by jurisdiction | To verify |
| 2 | State stamp duty rate accuracy (NSW 7 %, Vic 6.5 %, Qld 5.75 %, etc.) | To verify |
| 3 | Foreign-investor surcharge accuracy by state (NSW 9 %, Vic 8 %, etc.) | To verify |
| 4 | State landholder duty thresholds + share-deal anti-avoidance | To verify |
| 5 | State Retail Leases Acts coverage + tenant protection accurately described | To verify |
| 6 | FIRB threshold + fee schedule accuracy (May 2026 figures) | To verify |
| 7 | National security business review framework (Foreign Investment Reform 2020) | To verify |
| 8 | MIT / AMIT regime conditions + 15 % concessional withholding | To verify |
| 9 | Land tax rate accuracy by state | To verify |
| 10 | NABERS disclosure obligation for offices ≥ 1,000 sqm | To verify |
| 11 | EPBC Act exposure framework | To verify |
| 12 | AML/CTF Tranche 2 reform 2026 effective date + designated services scope | To verify |
| 13 | 7-year CDD retention correctly configured | To verify |
| 14 | APRA CPS 230 / ASIC RG 104 contract clauses | To verify |
| 15 | Cross-border transfer protection (APP 8) | To verify |

---

## 14. Annexes

### Annex A — Glossary

* **AFSL** — Australian Financial Services Licence
* **AMIT** — Attribution Managed Investment Trust
* **AML/CTF** — Anti-Money Laundering and Counter-Terrorism
  Financing
* **APP** — Australian Privacy Principle
* **APRA** — Australian Prudential Regulation Authority
* **A-REIT** — Australian Real Estate Investment Trust
* **ASIC** — Australian Securities and Investments Commission
* **ASX** — Australian Securities Exchange
* **AUSTRAC** — Australian Transaction Reports and Analysis Centre
  (AML FIU)
* **AVM** — Automated Valuation Model
* **CDD** — Customer Due Diligence
* **CDR** — Consumer Data Right
* **CGT** — Capital Gains Tax
* **CPS 230** — APRA Prudential Standard on Operational Risk
  Management
* **DFAT** — Department of Foreign Affairs and Trade (sanctions)
* **EPBC Act** — Environment Protection and Biodiversity
  Conservation Act 1999
* **FATA / FATR** — Foreign Acquisitions and Takeovers Act 1975 /
  Regulation 2015
* **FIRB** — Foreign Investment Review Board
* **FRCGW** — Foreign Resident Capital Gains Withholding
* **GST** — Goods and Services Tax
* **IFTI** — International Funds Transfer Instruction
* **IRAP** — Information Security Registered Assessors Program
* **MIS** — Managed Investment Scheme (Corporations Act Chapter 5C)
* **MIT** — Managed Investment Trust
* **NABERS** — National Australian Built Environment Rating System
* **PEP** — Politically Exposed Person
* **PEXA** — Property Exchange Australia (e-conveyancing)
* **PPSA** — Personal Property Securities Act 2009
* **PROV** — Provenance marker (Cyrenza source-tracking)
* **SEPP** — State Environmental Planning Policy (NSW)
* **SMR** — Suspicious Matter Report
* **TCSP** — Trust or Company Service Provider
* **TIA** — Transfer Impact Assessment
* **TTR** — Threshold Transaction Report

### Annex B — Contacts

* **Cyrenza Privacy Officer** — notified in master agreement
* **Cyrenza Security Team** — notified in master agreement
* **Incident hotline (security incident)** — 24/7 hotline notified
  in master agreement

---

**Status:** DRAFT — pending review by Australian solicitor specialised
in property + tax + financial-services regulation + AML +
data-protection (with state-by-state validation). Verification
checklist (15 items) provided in section 13.

**Date:** May 2026
