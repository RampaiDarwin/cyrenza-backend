# Cyrenza — Compliance Narrative for Australian Insurance Firms

**Status:** DRAFT — to be reviewed by an Australian insurance lawyer
with Insurance Contracts Act 1984 (Cth) / APRA prudential / ASIC
conduct / Privacy Act practice prior to client distribution
**Last updated:** May 2026
**Scope:** Cyrenza-platform compliance for Australian-licensed
insurance entities supervised by the Australian Prudential
Regulation Authority (APRA) and the Australian Securities and
Investments Commission (ASIC) — general insurers (P&C / commercial /
specialty), life insurers, private health insurers, reinsurers,
Lloyd's-Australia underwriting, captive insurers, brokers and
authorised representatives
**Audience:** CISO / Privacy Officer / Board / Chief Risk Officer /
Head of Compliance of the client undertaking; in-house counsel
evaluating AI solutions; external auditors; APRA + ASIC supervisors

---

## 1. Executive Summary

This document narrates Cyrenza's compliance posture for Australian
insurance entities operating under APRA prudential supervision,
ASIC conduct supervision and (for private health insurance) the
Private Health Insurance Act 2007 framework administered by APRA
and the Department of Health.

Cyrenza is a SaaS generative-AI platform with vertical
specialisation across 8 industries delivering 80 industry agents
plus 9 system-level reviewers including `system-reviewer-insurance`
which carries an AU INSURANCE CHECKLIST that activates when the
tenant jurisdiction is set to `AU`.

**Regulatory and professional reference frameworks:**

1. **Insurance Contracts Act 1984 (Cth) (ICA 1984)** — primary
   substantive contract law for direct insurance contracts (life
   + general); Section 13 utmost good faith; Sections 21A-22
   disclosure framework; Section 54 + 55 relief framework
2. **Insurance Act 1973 (Cth)** — prudential regulation of general
   insurers (administered by APRA)
3. **Life Insurance Act 1995 (Cth)** — prudential + structural
   regulation of life insurers (administered by APRA)
4. **Private Health Insurance Act 2007 (Cth)** — prudential +
   community-rating framework for private health insurers
5. **APRA Prudential Standards**:
   * **GPS 110 / GPS 112 / GPS 113 / GPS 114** — General Insurance
     capital adequacy + concentration + asset risk
   * **LPS 110 / LPS 112 / LPS 114** — Life Insurance capital
     adequacy
   * **CPS 220 / CPS 230 / CPS 234** — Cross-industry: Risk
     Management, Operational Risk Management, Information
     Security
   * **CPS 230 Operational Risk Management** — in force from
     **1 July 2025** (significant uplift on operational
     resilience + service-provider management)
6. **General Insurance Code of Practice** (industry-set; ASIC-
   approved) — owned by the Insurance Council of Australia (ICA)
7. **Life Insurance Code of Practice** (industry-set; ASIC-
   approved) — owned by the Council of Australian Life Insurers
   (CALI)
8. **ASIC Regulatory Guides**:
   * **RG 271** — Internal Dispute Resolution
   * **RG 78** — Breach reporting
9. **Corporations Act 2001 (Cth)** — Chapter 7 (financial
   services) including AFS Licensing for insurance distribution
10. **Australian Financial Complaints Authority (AFCA)** — single
    statutory ADR scheme; binding decisions up to **$1.085M for
    retail / $5.42M for non-retail (2024 limits)**
11. **Privacy Act 1988 (Cth) + Australian Privacy Principles
    (APPs) + Notifiable Data Breaches Scheme** — see AU Legal
    compliance pack
12. **EU AI Act (Regulation (EU) 2024/1689)** — extraterritorial
    application for AU insurers serving EU residents

---

## 2. Insurance Regulatory Framework (Twin Peaks: APRA + ASIC)

### 2.1 The Australian "Twin Peaks" model

Australia operates a **twin-peaks regulatory model**:

* **APRA (Australian Prudential Regulation Authority)** —
  prudential supervision of insurers (capital, governance,
  operational risk, recovery + resolution)
* **ASIC (Australian Securities and Investments Commission)** —
  conduct supervision (sales, claims handling, distribution,
  AFCA, design and distribution obligations)
* **Council of Financial Regulators (CFR)** — coordination forum

For private health insurance, APRA is supplemented by the
Department of Health and the Private Health Insurance Ombudsman
(now part of the Commonwealth Ombudsman).

### 2.2 APRA Prudential Standards — Solvency II-analogous

While Australia did not adopt Solvency II directly, APRA's
Prudential Standards reflect Solvency II principles:

* **Pillar 1 quantitative** — Prescribed Capital Amount (PCA);
  Insurance Risk Charge / Insurance Concentration Risk Charge /
  Asset Risk Charge / Asset Concentration Risk Charge /
  Operational Risk Charge / Aggregation Benefit
* **Pillar 2 governance + ICAAP** — Internal Capital Adequacy
  Assessment Process (analogue to ORSA)
* **Pillar 3 reporting** — APRA Reporting Standards (GRS / LRS /
  HRS series)

**Internal Model approval:** subject to APRA sign-off; rare for
general insurers.

### 2.3 CPS 230 Operational Risk — In Force July 2025

**APRA Prudential Standard CPS 230** is the most significant
recent regulatory change affecting Cyrenza adoption. CPS 230
came into force **1 July 2025** and:

* Replaces and consolidates CPS 231 (Outsourcing) + CPS 232
  (Business Continuity) + parts of CPS 220 (Risk Management)
* Mandates **Critical Operations** identification + tolerances +
  testing
* Requires **Service Provider Management** for material
  service providers — written agreement, due diligence,
  monitoring, scenario testing
* Requires **Operational Risk Management Framework** with
  Board-attested annual compliance

Cyrenza is positioned as a **material service provider** under
CPS 230 for many customer use cases, with standard contractual
provisions, operational-resilience disclosures and scenario-
testing support.

### 2.4 CPS 234 Information Security

APRA CPS 234 (in force since July 2019) mandates information-
security controls + APRA breach notification within 72 hours of
material incidents. Cyrenza-side controls + breach-notification
SLAs are documented in the MSA + DPA.

### 2.5 Implications for Cyrenza deployment

1. **CPS 230 service-provider management** — Cyrenza standard
   enterprise terms include:
   * Written agreement with required content
   * Due-diligence pack
   * Audit rights (annual + ad-hoc)
   * APRA step-in / right-of-access
   * Sub-contractor notification
   * Exit + transition support
2. **CPS 234 information-security obligations** — Cyrenza posture
   documented (encryption, IR SLAs, certifications)
3. **Confidentiality** — common-law confidentiality of insurance
   information; insurer-as-data-controller duties under
   Privacy Act 1988
4. **Royal Commission legacy (2018-2019)** — Hayne Royal
   Commission reform-era enforcement focus on conduct + claims
   handling continues

### 2.6 APRA + ASIC expectations on AI in insurance

* **APRA Information Paper on AI / ML governance (in
  development)** — indicative expectations on model risk
  management, governance, transparency
* **ASIC Information Sheet 247 (AI in financial services)** —
  ASIC's evolving guidance on AI use in retail financial
  services including insurance
* **AHRC Human Rights and Technology Final Report (2021)** —
  influential on Australian AI policy

Cyrenza supports:

* **Model risk management** — provenance markers, reviewer
  agents, audit logs
* **Explainability** — every numeric claim ties to a citation
  marker
* **Human oversight** — agent outputs are decision-support;
  underwriting / pricing / claims decisions remain with the
  appointed actuary / underwriter / claims officer
* **Bias monitoring** — supports firm-side and Cyrenza-side
  bias-testing where deployed

---

## 3. Insurance Contracts Act 1984 — Reformed Regime

### 3.1 Key reforms relevant to AI outputs

ICA 1984 substantively reformed pre-1984 common-law insurance
contract doctrine. Cyrenza's `system-reviewer-insurance` AU
checklist enforces the reformed regime:

* **Section 13 ICA 1984 — duty of utmost good faith** —
  statutory codification; bilateral (insurer and insured); applies
  throughout the contract including claims handling
* **Sections 21-22 ICA 1984 — duty of disclosure** — modified
  by 2013 amendments (Eligible Contracts of Insurance regime); the
  Insurer's pre-contract specific-question framework is mandated
  for prescribed contracts (motor, home, personal sickness +
  accident, etc.)
* **Section 28 ICA 1984 — remedies for misrepresentation +
  non-disclosure** — proportionate; replaces common-law avoidance
* **Section 54 ICA 1984 — relief from late notification of
  claims** — ground-breaking provision: insurer cannot rely on
  insured's act / omission causing prejudice unless a causal
  connection to the claim is established
* **Section 55 ICA 1984 — relief from breach of warranty +
  forfeiture** — modifies common-law strict-warranty doctrine

### 3.2 Industry Codes of Practice

* **General Insurance Code of Practice** (current version 2020,
  applicable from 1 July 2021) — claims-handling standards,
  vulnerable customer support, complaints, sanctions for breach
* **Life Insurance Code of Practice** (current version, owned by
  CALI) — claims handling, mental health, sales practices

Both Codes are ASIC-approved, contractually binding on Code
subscribers, and enforced via Code Governance Committees + AFCA
when invoked.

---

## 4. Conduct + Claims Framework

### 4.1 ASIC RG 271 — Internal Dispute Resolution

* IDR acknowledgement + final response timeframes
* Maximum 30-calendar-day final response (45 days for complex)
* IDR data reporting to ASIC (Reportable Data)
* Record-keeping minimum 7 years

### 4.2 AFCA — single ADR scheme

* External Dispute Resolution scheme established by the *Treasury
  Laws Amendment (Putting Consumers First — Establishment of the
  Australian Financial Complaints Authority) Act 2018* (Cth)
* Replaces Financial Ombudsman Service / Credit & Investments
  Ombudsman / Superannuation Complaints Tribunal
* Decisions binding on financial firm up to:
  * **$1.085M for retail / small-business non-retail (2024)**
  * **$5.42M for primary production small-business non-retail
    (2024)**
  * Limits indexed regularly
* Insurance-specific monetary limits also apply for general
  insurance disputes

### 4.3 Section 912A Corporations Act 2001 — general AFS Licensee
   conduct obligations

* Efficient, honest and fair
* Adequate resources + risk management
* Training + supervision

### 4.4 Design and Distribution Obligations (DDO) — Corporations
   Act Part 7.8A (in force from October 2021)

* Target Market Determinations (TMDs) for insurance products
* Distribution conduct obligations
* Reportable significant dealings

### 4.5 No US-style bad-faith damages

Australia does not have a US-style statutory bad-faith damages
regime. Remedies for late or improper claims handling include:

* Damages for breach of contract + Section 13 ICA 1984
* Code of Practice sanctions
* AFCA determinations
* ASIC enforcement (penalties under Section 1041H and DDO
  Sections 994E-994G)
* Royal Commission-era post-2019 enforcement intensity

---

## 5. AML for Australian Insurance

### 5.1 Scope

The **Anti-Money Laundering and Counter-Terrorism Financing Act
2006 (Cth) (AML/CTF Act)** + **AML/CTF Rules** apply to
"designated services" provided by reporting entities. Insurance
in scope includes:

* **Life insurance** with cash-value / investment elements
  (Designated Service Item 33)
* **Investment-linked life policies**
* General insurance is generally **out of scope** unless specific
  high-risk indicators

### 5.2 CDD + Reporting

* Customer Due Diligence under AML/CTF Rules Part 4
* Risk-Based Approach
* Enhanced Due Diligence for PEPs and high-risk countries
* Threshold Transaction Reports (TTRs) over AUD 10,000
* Suspicious Matter Reports (SMRs) to **AUSTRAC**
* International Funds Transfer Instructions (IFTIs)

### 5.3 AUSTRAC + reform

The Government's **AML/CTF Amendment Act 2024** ("Tranche 2"
reforms) extends the regime to additional sectors and adopts FATF-
aligned uplifts; insurer entities should track applicability.

### 5.4 Cyrenza contribution

Cyrenza supports insurer KYC + sanctions screening + EDD via
structured agents; SMR / TTR escalation remains the firm's MLRO
decision.

### 5.5 Retention

7-year retention of CDD + transaction records under AML/CTF Rules.

---

## 6. AI Governance — Australian Framework + EU AI Act
   Extraterritoriality

### 6.1 Australian AI policy landscape

Australia does not yet have a comprehensive statutory AI Act.
Key instruments include:

* **Voluntary AI Safety Standard (DISR, 2024)** — non-binding
  guidance with 10 guardrails
* **Proposed mandatory AI guardrails for high-risk AI** —
  Government 2024-2025 consultation, draft legislation 2025-2026
* **AHRC Human Rights and Technology Final Report (2021)**
* **ASIC Information Sheet 247 (AI in financial services)**

### 6.2 EU AI Act extraterritoriality

For Australian insurers serving EU residents or with EU branches /
subsidiaries, EU AI Act Regulation (EU) 2024/1689 may apply
extraterritorially:

* **Annex III §5(c)** — risk assessment + pricing in life and
  health insurance — HIGH RISK
* Article 25 (provider obligations)

### 6.3 Cyrenza posture

* **Cyrenza is a GP-AI integrator (Article 25 EU AI Act)** — no
  inherent high-risk classification
* **Deployers** of Cyrenza for life / health risk assessment +
  pricing meet high-risk obligations
* Voluntary AI Safety Standard alignment documented

### 6.4 Privacy Act + APP framework

* **APP 1 + APP 11** — open and transparent management +
  security of personal information
* **APP 6 + APP 8** — use + disclosure + cross-border transfer
* **NDB Scheme** — Notifiable Data Breach Scheme; 30-day
  assessment + notification to OAIC + affected individuals where
  serious harm likely
* **2022-2024 Privacy Act reforms** — increased penalties (up to
  greater of $50M / 30% adjusted turnover); ongoing reform agenda

---

## 7. Data Residency + Hosting

### 7.1 Available regions for Australian insurers

* **Sydney** — `ap-southeast-2` (default for Australian tenants;
  primary hub)
* **Melbourne** — `ap-southeast-4` (alternative / DR)
* **Singapore** — `ap-southeast-1` (alternative; subject to
  client cross-border consent)

### 7.2 Cross-border transfers

By default, no transfer outside the chosen region. APP 8
(cross-border) governance applies; Cyrenza supports contractual
+ technical safeguards. For US-model-provider inference, tenant
opt-in with privacy assessment.

### 7.3 Insurance-specific data categories

Privacy Act 1988 designates **sensitive information** including:

* Health information (life, health, income protection, critical
  illness, motor injury claims)
* Genetic information (rare)
* Criminal-record information (motor, professional liability)

APP 3 collection rules + APP 6 use + disclosure rules apply with
heightened controls.

---

## 8. Certifications + Audits

* **SOC 2 Type II** — annual independent audit; report under NDA
* **ISO/IEC 27001:2022** — current
* **ISO/IEC 27018:2019** — current (PII in cloud)
* **ISO/IEC 27017:2015** — cloud-services controls
* **ISO 22301:2019** — Business Continuity Management
* **APRA CPS 234 alignment** — documented attestation
* **APRA CPS 230 service-provider readiness package** — available
* **IRAP (Information Security Registered Assessors Program)** —
  PROTECTED level target Q4 2026 (relevant for Government /
  defence-adjacent insurers)
* **Australian Government Cyber Security Centre Essential 8** —
  Maturity Level 2 baseline; Maturity Level 3 target 2027

---

## 9. Contractual Provisions

In the Master Service Agreement and DPA for Australian insurers:

1. **CPS 230-compliant service-provider agreement** — written
   agreement covering required CPS 230 content:
   * APRA step-in + right-of-access
   * Sub-contractor notification (30-day)
   * Exit + transition support (12 months minimum)
   * Operational-resilience disclosures
   * Scenario-testing cooperation
2. **CPS 234 information-security alignment** — Annex with
   cyber controls + IR SLAs
3. **Audit rights** — annual + ad-hoc on reasonable cause; APRA
   right of access mirrored
4. **Data localisation** — default `ap-southeast-2` (Sydney);
   contract commits to chosen region
5. **NDB Scheme cooperation** — Cyrenza supports client's NDB
   notification within 30-day assessment window
6. **Privacy Act 1988 + APP framework** — cross-border (APP 8) +
   security (APP 11) safeguards
7. **Termination + portability + handover** — 30-day return /
   deletion window
8. **Insurance** — professional indemnity + cyber + data-breach
   cover at market levels (post-Optus / Medibank capacity)
9. **Liability** — capped at 12 months of fees; uncapped for
   insurance secrecy + personal information breach + wilful
   misconduct
10. **Code of Practice cooperation** — Cyrenza supports General
    Insurance / Life Insurance Code subscribers

---

## 10. Verification Checklist for Outside Insurance Counsel

| # | Verification Item | Status |
|---|---|---|
| 1 | Accuracy of ICA 1984 references (Sections 13 / 21A-22 / 28 / 54 / 55) | To verify |
| 2 | Insurance Act 1973 + Life Insurance Act 1995 framing | To verify |
| 3 | APRA GPS / LPS / CPS standards currency + alignment | To verify |
| 4 | CPS 230 (Operational Risk, July 2025) service-provider package | To verify |
| 5 | CPS 234 (Information Security) compliance posture | To verify |
| 6 | General + Life Insurance Code of Practice references | To verify |
| 7 | ASIC RG 271 IDR framework alignment | To verify |
| 8 | AFCA monetary jurisdiction limits ($1.085M / $5.42M, 2024) | To verify |
| 9 | DDO (Corporations Act Part 7.8A) framing where applicable | To verify |
| 10 | AML/CTF Act 2006 + Tranche 2 (2024 reforms) currency | To verify |
| 11 | EU AI Act extraterritoriality framing for AU insurers | To verify |
| 12 | Voluntary AI Safety Standard (DISR 2024) alignment | To verify |
| 13 | Privacy Act 1988 + APP framework + NDB Scheme handling | To verify |
| 14 | 2022-2024 Privacy Act reform penalty references current | To verify |
| 15 | Royal Commission legacy enforcement environment framing | To verify |

---

## 11. Annexes

### Annex A — Glossary

* **APRA** — Australian Prudential Regulation Authority
* **ASIC** — Australian Securities and Investments Commission
* **AFCA** — Australian Financial Complaints Authority
* **AUSTRAC** — Australian Transaction Reports and Analysis
  Centre (AML/CTF regulator + FIU)
* **OAIC** — Office of the Australian Information Commissioner
* **ICA 1984** — Insurance Contracts Act 1984 (Cth)
* **GPS / LPS / CPS** — APRA General Prudential Standards / Life
  Prudential Standards / Cross-industry Prudential Standards
* **CPS 230** — Operational Risk Management (in force 1 July
  2025)
* **CPS 234** — Information Security
* **ICAAP** — Internal Capital Adequacy Assessment Process
* **DDO** — Design and Distribution Obligations (Corporations
  Act Part 7.8A)
* **TMD** — Target Market Determination
* **APP** — Australian Privacy Principle
* **NDB** — Notifiable Data Breach
* **IRAP** — Information Security Registered Assessors Program
* **ICA** — Insurance Council of Australia (industry body)
* **CALI** — Council of Australian Life Insurers

### Annex B — Distinctive Australian Features

* **Twin Peaks model** — APRA prudential + ASIC conduct
  separation; distinct from single-supervisor models
* **CPS 230 (July 2025)** — most significant operational-
  resilience reform in over a decade; consolidates outsourcing +
  business continuity + risk management
* **AFCA single-ADR scheme** — replaced three predecessor
  bodies; high monetary jurisdiction limits
* **Royal Commission legacy** — enforcement intensity post-Hayne
  Royal Commission (2018-2019) remains elevated, particularly
  for claims handling and product design
* **Privacy Act 2022-2024 reforms** — penalty uplifts to
  $50M / 30% turnover; ongoing comprehensive review
* **Optus + Medibank breach experience** — drove cyber-insurance
  capacity expansion + APRA / ASIC breach-reporting expectations

### Annex C — Contacts

* **Cyrenza Privacy Officer** — disclosed in DPA
* **Cyrenza Security Team** — disclosed in MSA
* **Incident Hotline** — 24/7 contact in DPA
* **Insurance Diligence** — `insurance-diligence@cyrenza.com`
* **Privacy** — `privacy@cyrenza.com`

---

**Status:** DRAFT — outside Australian insurance-law counsel review
pending. Verification checklist (15 items) provided in Section 10.

**Date:** May 2026
