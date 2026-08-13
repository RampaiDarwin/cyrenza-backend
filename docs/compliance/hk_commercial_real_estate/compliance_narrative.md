> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# Cyrenza — Compliance Narrative for Hong Kong Commercial Real Estate Actors (Investors, Asset Managers, Estate Agents, Property Managers, HK REITs)

**Status:** DRAFT (to be reviewed by Hong Kong solicitor specialised
in conveyancing + tax + financial-services regulation + data-
protection before client distribution)
**As of:** May 2026
**Scope:** Cyrenza-platform compliance for Hong Kong commercial
real estate actors — institutional investors (HK REITs listed on
HKEX under the SFC REIT Code; Open-Ended Fund Companies (OFCs);
Limited Partnership Funds (LPFs)); asset and investment managers
(SFC Type 1/4/9 licensees); commercial real-estate agents (EAA-
licensed under the Estate Agents Ordinance Cap. 511); property
managers (PMSA-licensed under the Property Management Services
Ordinance Cap. 626); developers; long-term holders
**Audience:** CISO / Personal Data Privacy Officer / Managing
Director / Compliance Officer / Money Laundering Reporting Officer
(MLRO) of the client firm; in-house counsel evaluating AI tooling;
external auditor; SFC-licensed entity Manager-in-Charge; EAA-
licensed agent's responsible officer

---

## 1. Executive Summary

This document records Cyrenza's compliance posture relative to the
regulatory, tax, and professional obligations that apply to Hong
Kong commercial real estate actors when using an AI platform to
produce investment memoranda, underwriting models, lease analyses,
due-diligence reports, and other work product.

Cyrenza is a SaaS platform for generative AI with industry-specific
specialisation — the commercial real estate vertical is covered by
ten specialist agents (CRE Acquisition, CRE Underwriting, CRE Asset
Management, Investment Memorandum, Lease Abstraction, Tenant Credit
Analysis, Property Valuation, Market Analysis, Capital Markets
Advisory, Portfolio Strategy) under the supervision of the
CRE professional-output review service `cre-professional-output-review`.

**Regulatory and professional reference framework:**

1. **Government Leases — Hong Kong leasehold system** — all land
   owned by Government (HKSAR); private parties hold leases (50,
   75, or 99-year). 2047 implications addressed by Sino-British
   Joint Declaration and Basic Law guarantees.
2. **Conveyancing and Property Ordinance (Cap. 219)** — common-law
   conveyancing framework
3. **Land Registration Ordinance (Cap. 128)** — Government Land
   Registry
4. **Stamp Duty Ordinance (Cap. 117)** — AVD (Ad Valorem Stamp
   Duty), BSD (Buyer's Stamp Duty), SSD (Special Stamp Duty)
5. **Town Planning Ordinance (Cap. 131)** — Outline Zoning Plans
   (OZPs)
6. **Buildings Ordinance (Cap. 123)** — Buildings Authority
   oversight
7. **Landlord and Tenant (Consolidation) Ordinance (Cap. 7)** —
   commercial-tenancy framework
8. **Securities and Futures Ordinance (Cap. 571) + REIT Code** —
   SFC REIT regulatory framework
9. **Estate Agents Ordinance (Cap. 511)** — EAA licensing
10. **Property Management Services Ordinance (Cap. 626)** — PMSA
    licensing
11. **Anti-Money Laundering and Counter-Terrorist Financing
    Ordinance (Cap. 615) (AMLO)** — AML/CFT framework
12. **Drug Trafficking (Recovery of Proceeds) Ordinance (Cap. 405)
    + Organized and Serious Crimes Ordinance (Cap. 455) + United
    Nations (Anti-Terrorism Measures) Ordinance (Cap. 575)** —
    proceeds-of-crime + sanctions
13. **PDPO (Personal Data (Privacy) Ordinance Cap. 486)** — see
    HK Legal Compliance Pack
14. **No comprehensive AI Act — guidance instruments instead** — see
    HK Legal Compliance Pack

---

## 2. Government Leasehold System + 2047

### 2.1 All Land Held on Government Lease

A defining feature of Hong Kong CRE: **all land is owned by the
HKSAR Government**; private parties hold **Government leases**
(historically Crown Leases pre-1997).

* **New Territories leases** — many originally 75 years from 1898
  (expiry 1997 absorbed into 99-year framework via 1997 Special
  Provisions) — modern grants 50 years from 1985
* **Hong Kong Island + Kowloon leases** — historically 75-year +
  75-year renewable; modern grants 50 years from 1985
* **Pre-1997 expiring leases** — most extended to 30 June 2047
  under New Territories Leases (Extension) Ordinance Cap. 150
  (1988)
* **Post-1985 grants** — typically 50 years (with renewal subject
  to Government discretion at expiry)

### 2.2 2047 Implications

* **Sino-British Joint Declaration (1984) + Basic Law (1997)** —
  guarantees the leasehold framework continues "for 50 years"
  from 1997 (i.e., to 2047)
* **Post-2047 framework** — not yet announced; political
  uncertainty is a recognised valuation factor for long-tenor
  Hong Kong CRE
* Modern lease renewals at premium have proceeded normally
  (Government has consistently renewed expiring leases on payment
  of Government rent / premium)

### 2.3 Government Rent + Conditions of Grant

* **Government Rent** — typically 3 % of rateable value annually
  (post-1985 New Territories grants)
* **Conditions of Grant / Conditions of Sale** — bind every
  Government lease; include user restrictions, GFA limits, building
  covenants, design approval requirements
* **Lease modification + Land Premium** — payable to Government for
  variations of Conditions (use change, GFA increase, etc.) —
  significant transaction-cost factor for redevelopment plays

**Reviewer mandatory check:** Investment memos for HK CRE must
explicitly address (i) lease tenure remaining + 2047 risk for
long-tenor and (ii) Conditions of Grant restrictions + Land Premium
exposure for redevelopment plays. Silence on these is a **blocking
issue**.

### 2.4 Cyrenza Contribution to Title Due Diligence

Cyrenza agents support:
* Government Lease tenure analysis
* Conditions of Grant / Conditions of Sale restriction extraction
* Land Premium scenario modelling for redevelopment
* OZP overlay reconciliation

**IMPORTANT:** Cyrenza does not replace the conveyancing solicitor's
title investigation. Title investigation under HK common-law
conveyancing requires the chain-of-title chronological deed
investigation — a deeper exercise than Torrens-system jurisdictions.

---

## 3. Stamp Duty — Cooling-Measure Framework

### 3.1 Stamp Duty Components (Cap. 117)

Hong Kong has historically deployed aggressive cooling-measure
stamp duty, with significant 2024 moderation for residential:

* **Ad Valorem Stamp Duty (AVD)** — Scale 1 + Scale 2
  - Residential — 1.5 % to 4.25 % (Scale 2 — post-2024
    moderation; previously up to 8.5 % under Scale 1 New)
  - Non-residential / commercial — 1.5 % to 4.25 % (Scale 2)
* **Buyer's Stamp Duty (BSD)** — historically 7.5 % on non-permanent
  HK residents (PRC nationals + foreigners) — **abolished
  February 2024** for residential
* **Special Stamp Duty (SSD)** — 5-20 % if disposed within 24
  months — **abolished February 2024** for residential
* **Lease Stamp Duty** — 0.25-1 % depending on lease term

### 3.2 2024 Cooling-Measure Reform

The **February 2024 Hong Kong Budget** announced full removal of
BSD + SSD + the 7.5 % Scale 1 New AVD on residential property —
restoring residential stamp-duty rates to Scale 2. This represents
the most significant cooling-measure reversal in over a decade.

**For commercial property, BSD + SSD have not historically applied
— commercial stamp duty was always Scale 2 AVD.** The 2024 reform
therefore primarily affected residential pricing economics; pure
commercial CRE stamp duty is unchanged.

### 3.3 Reviewer Mandatory Checks

* HK CRE acquisition memos must apply correct AVD scale (Scale 2
  Commercial)
* For residential or mixed-use, must apply post-February 2024
  scale (not legacy Scale 1 New)
* Lease memos must compute Lease Stamp Duty correctly

---

## 4. Town Planning + Buildings Framework

### 4.1 Town Planning Ordinance (Cap. 131) + OZPs

* **Outline Zoning Plans (OZPs)** — statutory zoning instruments
  approved by the Town Planning Board
* **Use class designation** — residential, commercial, industrial,
  G/IC (Government, Institution, Community), open space, etc.
* **Permitted use / Conditional use** — Column 1 (always permitted)
  + Column 2 (subject to Town Planning Board permission)
* **OZP amendments** — applications under Section 12A; gazette
  + objection period + hearing

### 4.2 Buildings Ordinance (Cap. 123)

* **Buildings Department** — Buildings Authority oversight
* **Approved Building Plans** — required before construction
* **Consent to Commence Works**
* **Occupation Permit** — final certificate on completion
* **Compliance Certificate** — for substantial alterations

### 4.3 Lands Department + Lease Modification

* **Lands Department** — administers Government leases
* **Lease modification** for Conditions changes — payable Land
  Premium reflecting enhanced use rights
* **Special Waiver** for temporary deviation from Conditions

### 4.4 Cyrenza Contribution

Every CRE investment memo flags:
* OZP zoning + Column 1 / Column 2 use classification
* Lease Modification + Land Premium exposure (for redevelopment)
* Buildings Department status (Occupation Permit + Compliance
  Certificate)
* Heritage / monument status (Antiquities and Monuments Ordinance
  Cap. 53)

---

## 5. Commercial Lease Framework

### 5.1 Landlord and Tenant (Consolidation) Ordinance (Cap. 7)

The Landlord and Tenant (Consolidation) Ordinance (Cap. 7) provides
the statutory framework for tenancies in Hong Kong:

* **Part I (Repealed)** — historical pre-1979 rent control on
  pre-war tenements
* **Part II** — limited residential security of tenure
* **Part IV** — commercial / non-domestic tenancies — **largely
  contractual**; statutory protection limited

**Commercial leases are predominantly contractual** — significantly
less statutory tenant protection than UK LTA 1954, Australian
Retail Leases Acts, German Schriftform, or Japanese Shakuchi-
Shakuya-hou.

### 5.2 Standard Commercial Lease Practice

* **Office leases** — typically 3+3 or 6 years for premium offices;
  shorter terms for secondary
* **Retail leases** — typically 3 years with extension options
  (highly competitive market with frequent rotation in prime
  locations)
* **Industrial leases** — typically 3-5 years
* **Rent-free fitting-out periods** — typical 1-3 months
* **Rent review** — typically open-market basis at renewal; some
  fixed escalation in newer leases
* **Service charge + management fee** — separately payable;
  significant component of total occupancy cost in premium
  buildings

### 5.3 Lease Stamp Duty

* **Lease term ≤ 1 year** — 0.25 %
* **Lease term 1-3 years** — 0.5 %
* **Lease term > 3 years** — 1.0 %
* Calculated on average annual rent
* Payable within 30 days of execution

### 5.4 Cyrenza Lease Memo Coverage

Every lease abstraction for HK property addresses:
* Term + extension options + termination triggers
* Rent review mechanism (fixed / market)
* Service charge / management fee allocation
* Stamp duty payment status
* Sub-letting / assignment restrictions

---

## 6. Tax Framework — Ongoing Operations

### 6.1 Profits Tax

* **16.5 % Profits Tax** for corporations (one of the lowest
  globally, alongside Singapore 17 %)
* **Two-tiered rate** — 8.25 % on first HKD 2m of profits, 16.5 %
  thereafter
* **Territorial system** — only Hong Kong-sourced income taxable;
  offshore-sourced exempt (subject to anti-avoidance)
* **No capital gains tax** — capital nature gains not taxable
  (subject to badges-of-trade analysis)

### 6.2 Property Tax

* **Property Tax** at **15 %** on net assessable value (rental
  income less allowable deductions) — applies to letting of
  property
* **Corporations** — taxed under Profits Tax (rental income subject
  to Profits Tax not Property Tax) — Property Tax credit available

### 6.3 Rates + Government Rent

* **Rates** — local property tax, ~5 % of rateable value annually
* **Government Rent** — separate annual charge ~3 % of rateable
  value (for post-1985 leases)
* Combined rates + Government Rent ~8 % of rateable value annually

### 6.4 Stamp Duty (Acquisition) — see Section 3

### 6.5 HK REIT Regime (SFC REIT Code)

* **Securities and Futures Commission (SFC) REIT Code** — the
  regulatory framework
* **HKEX-listed**
* **At least 75 %** of NAV must be invested in income-generating
  real estate
* **At least 90 %** of audited annual net income after tax must be
  distributed
* **Gearing ratio limit** — 50 % of total asset value (post-2020
  reform from 45 %)
* **Tax** — REIT itself is tax-transparent (rental flows through);
  unitholders subject to no withholding (HK has no dividend
  withholding tax)
* **Mainland China REIT exposure** — typical for HK REITs (Link
  REIT, Champion REIT, Yuexiu REIT have substantial PRC-property
  exposure)

**Major HK REITs:** Link REIT (largest by market cap; retail-
focused), Champion REIT (commercial), Yuexiu REIT (PRC commercial
+ retail), Sunlight REIT, Fortune REIT.

**Reviewer mandatory check:** Memos on HK REIT acquisition or
analysis must address PRC-property exposure + regulatory
restrictions + cross-border distribution mechanics — silence is a
**major issue** for any REIT with material PRC exposure.

### 6.6 OFC + LPF Vehicles

* **Open-Ended Fund Company (OFC)** — corporate fund vehicle
  (since 2018); SFC-regulated; popular for fund-management
  structuring
* **Limited Partnership Fund (LPF)** — LPF Ordinance 2020;
  popular alternative to Cayman LPs for HK-domiciled funds

---

## 7. Foreign Investment + Cross-Border

### 7.1 No Comprehensive FDI Screening Regime

Unlike Singapore (SIRA 2024) or Australia (FATA), Hong Kong does
**not** operate a comprehensive FDI screening regime. Hong Kong's
historical position has been one of capital-mobility openness.

**Sector-specific approval frameworks** apply in:
* Telecommunications (OFCA — Office of the Communications Authority)
* Broadcasting
* Banking + insurance (HKMA / IA — sectoral fitness-and-propriety)
* SFC-licensed corporations (significant shareholder approval)

### 7.2 PRC + Cross-Border Considerations

* **Mainland Chinese acquirers** of HK CRE — historically
  significant capital flow; subject to PRC outbound-investment
  controls (NDRC + SAFE) on the PRC side
* **CEPA + GBA** — closer-economic-partnership framework with
  Mainland China; Greater Bay Area integration

---

## 8. AML/CFT for Real Estate (AMLO + EAA Framework)

### 8.1 Designated Non-Financial Businesses and Professions (DNFBPs)

Under the **Anti-Money Laundering and Counter-Terrorist Financing
Ordinance (Cap. 615) (AMLO)**, CRE-relevant designated entities
include:

* **Estate agents (EAA-licensed)** — under Estate Agents Ordinance
  Cap. 511 + EAA AML/CFT guidelines
* **Solicitors** (when carrying out specified property transactions)
  — Law Society Practice Direction P
* **TCSPs (Trust or Company Service Providers)** — TCSP licensing
  regime since 2018

### 8.2 CDD Obligations

* **Customer Due Diligence (CDD)** — identification + verification
  of customer + beneficial owner (FATF-aligned)
* **Risk-based approach**
* **Enhanced CDD (ECDD)** — for PEPs, high-risk jurisdictions,
  complex transactions
* **Suspicious Transaction Reports (STRs)** to **Joint Financial
  Intelligence Unit (JFIU)** — Hong Kong's FIU under HK Police
* **Beneficial ownership** — register obligations

### 8.3 Retention Period

AMLO requires retention of CDD records for **5 years** from end of
business relationship or completion of occasional transaction.

Cyrenza configures HK CRE clients with **5-year retention** for
KYC dossiers + CDD documents + STR filings.

### 8.4 Supervisory Authorities

* **Hong Kong Monetary Authority (HKMA)** — banking + stored value
* **Securities and Futures Commission (SFC)** — SFC-licensed
  corporations
* **Insurance Authority (IA)** — insurance sector
* **Estate Agents Authority (EAA)** — for property agents
* **Companies Registry** — for TCSPs
* **Customs and Excise Department** — for money-service operators
  + DPMS (dealers in precious metals + stones)
* **Joint Financial Intelligence Unit (JFIU)** — STR receiving
  authority

### 8.5 Cyrenza AML Contribution

* CRE agents structure CDD dossiers compliant with AMLO + EAA
  guidelines
* PEP screening + sanctions filtering (UN, OFAC, HKMA targeted
  financial sanctions list)
* Beneficial-owner reconciliation
* Risk classification of counterparty
* Full audit trail

**IMPORTANT:** Cyrenza does not replace MLRO judgment on whether a
situation qualifies as suspicious.

---

## 9. AI Governance for Proptech + CRE AI Tooling

### 9.1 Hong Kong AI Framework

Hong Kong does not have a binding AI Act. Key framework instruments:

* **PCPD AI Personal Data Protection Framework (2021)** — guidance
  for AI deployment under PDPO
* **HKMA — Generative AI Use in Banking (2023)** — financial-sector
  AI guidance
* **SFC — AI Guidelines for Investment Management (2024 consultative)**
  — investment-sector AI oversight
* **Hong Kong Code of Practice on AI Use in Education + Healthcare**
  — sector-specific

### 9.2 Cyrenza Position

* PCPD AI Framework alignment documented
* HKMA / SFC sector guidance reviewed for financial-sector tenants
* PROV / WEB / FACT / CONSULT marker provenance supports
  transparency expectation
* Professional-output review service supports human-oversight expectation

### 9.3 Sector-Specific Considerations

* **AI valuation tools (AVMs)** — HKIS (Hong Kong Institute of
  Surveyors) standards apply; AVM output supportive of registered
  surveyor work
* **AI tenant-screening** — PDPO consent obligations + risk-based
  fairness testing

---

## 10. Data Residency + Hosting

### 10.1 Available Regions

* **Hong Kong** — `ap-east-1` (default for HK tenants)
* **Singapore** — `ap-southeast-1` (regional disaster recovery
  option)
* **Tokyo** — `ap-northeast-1` (option)

### 10.2 Cross-Border Transfers

PDPO Section 33 (cross-border transfer restriction) is **not yet
in force** (notably, the only major PDPO provision still inactive
since enactment). Current cross-border practice:
* Voluntary alignment with PDPO Section 33 readiness
* PCPD Recommended Model Contractual Clauses for cross-border
  transfer

Cyrenza default is in-region (Hong Kong) hosting; cross-border
optional via tenant `cross_border_inference_consent` opt-in.

### 10.3 SFC Outsourcing Expectations

**SFC Code on Outsourcing** + **SFC Licensed Corporations
Outsourcing Circular (April 2019)** — SFC-licensed corporations'
IT outsourcing requires:
* Risk assessment + due diligence on service provider
* Service-level agreement
* Audit rights (SFC + licensed corporation)
* Business continuity + exit strategy
* Cloud-services-specific notification obligations

**HKMA Outsourcing Module SA-2** — for HKMA-supervised banks +
DTC + RAI institutions.

Cyrenza DPA includes standard clauses for SFC + HKMA outsourcing
compliance.

---

## 11. Certifications + Audits

* **SOC 2 Type II** — annual audit; report available under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **HKQAA Cybersecurity Mark** — Bronze tier maintained; Gold
  target Q4 2026
* **PCPD Privacy Management Programme** — alignment confirmed
* **SFC outsourcing-readiness assessment** — completed for SFC-
  licensed mandates

---

## 12. Contractual Provisions

In the Master Service Agreement (MSA) for Hong Kong CRE actors:

1. **Data Processing Schedule** under PDPO + DPP 4
2. **AML cooperation** — for Cyrenza-produced KYC dossiers:
   client availability + audit rights + 5-year retention
3. **SFC + HKMA Outsourcing-aligned outsourcing-contract clauses**
   — for SFC / HKMA-regulated mandates
4. **Data localisation** — default Hong Kong; contractually binding
5. **EAA-licensed-agent cooperation** — for CRE-agent mandates
   (CDD dossier audit support; EAA inspection support)
6. **Audit rights** — annual by client + ad-hoc on reasonable
   cause + SFC / HKMA regulator access
7. **Termination rights** + **data portability** + **handover**
8. **Insurance** — professional indemnity + cyber + data breach

---

## 13. Verification Checklist for External Solicitor

| # | Verification point | Status |
|---|---|---|
| 1 | Government Lease tenure framework + 2047 implications correctly described | To verify |
| 2 | Conditions of Grant + Land Premium framework for redevelopment | To verify |
| 3 | Stamp Duty Ordinance Cap. 117 — post-Feb 2024 cooling-measure reversal correctly applied | To verify |
| 4 | AVD Scale 2 commercial rate accuracy | To verify |
| 5 | Town Planning Ordinance Cap. 131 + OZP framework | To verify |
| 6 | Buildings Ordinance Cap. 123 framework + Occupation Permit accuracy | To verify |
| 7 | LTC(O) Cap. 7 commercial-tenancy treatment correctness | To verify |
| 8 | Lease Stamp Duty rate accuracy | To verify |
| 9 | Profits Tax 8.25 / 16.5 % two-tiered + territorial system + capital gains exemption | To verify |
| 10 | HK REIT Code conditions (75/90/50 % thresholds) | To verify |
| 11 | AMLO Cap. 615 designated-person scope (EAA agents, solicitors, TCSPs) | To verify |
| 12 | 5-year CDD retention correctly configured | To verify |
| 13 | SFC + HKMA Outsourcing contract clauses | To verify |
| 14 | PDPO + cross-border transfer (Section 33 not in force) treatment | To verify |
| 15 | PRC-property cross-border distribution mechanics for HK REITs | To verify |

---

## 14. Annexes

### Annex A — Glossary

* **AMLO** — Anti-Money Laundering and Counter-Terrorist Financing
  Ordinance (Cap. 615)
* **AVD** — Ad Valorem Stamp Duty
* **AVM** — Automated Valuation Model
* **BSD** — Buyer's Stamp Duty (now abolished for residential)
* **Cap.** — Chapter (Hong Kong Ordinance numbering)
* **CDD** — Customer Due Diligence
* **CEPA** — Closer Economic Partnership Arrangement (HK-Mainland)
* **DNFBP** — Designated Non-Financial Business and Profession
* **DPP** — Data Protection Principle (PDPO Schedule 1)
* **EAA** — Estate Agents Authority
* **ECDD** — Enhanced Customer Due Diligence
* **FATF** — Financial Action Task Force
* **GBA** — Greater Bay Area
* **GFA** — Gross Floor Area
* **G/IC** — Government, Institution, Community (zoning)
* **HKEX** — Hong Kong Exchanges and Clearing Limited
* **HKIS** — Hong Kong Institute of Surveyors
* **HKMA** — Hong Kong Monetary Authority
* **HKQAA** — Hong Kong Quality Assurance Agency
* **HKSAR** — Hong Kong Special Administrative Region
* **IA** — Insurance Authority
* **JFIU** — Joint Financial Intelligence Unit (HK FIU)
* **LPF** — Limited Partnership Fund
* **LTC(O)** — Landlord and Tenant (Consolidation) Ordinance
  (Cap. 7)
* **MLRO** — Money Laundering Reporting Officer
* **NDRC** — National Development and Reform Commission (PRC)
* **OFC** — Open-Ended Fund Company
* **OFCA** — Office of the Communications Authority
* **OZP** — Outline Zoning Plan
* **PCPD** — Privacy Commissioner for Personal Data (Hong Kong)
* **PDPO** — Personal Data (Privacy) Ordinance (Cap. 486)
* **PEP** — Politically Exposed Person
* **PMSA** — Property Management Services Authority
* **PROV** — Provenance marker (Cyrenza source-tracking)
* **SAFE** — State Administration of Foreign Exchange (PRC)
* **SFC** — Securities and Futures Commission
* **SFO** — Securities and Futures Ordinance (Cap. 571)
* **SSD** — Special Stamp Duty (now abolished for residential)
* **STR** — Suspicious Transaction Report
* **TCSP** — Trust or Company Service Provider
* **TIA** — Transfer Impact Assessment

### Annex B — Contacts

* **Cyrenza Personal Data Privacy Officer** — notified in DPA
* **Cyrenza Security Team** — notified in master agreement
* **Incident hotline (security incident)** — 24/7 hotline notified
  in DPA

---

**Status:** DRAFT — pending review by Hong Kong solicitor specialised
in conveyancing + tax + financial-services regulation + AML +
PDPO compliance. Verification checklist (15 items) provided in
section 13.

**Date:** May 2026
