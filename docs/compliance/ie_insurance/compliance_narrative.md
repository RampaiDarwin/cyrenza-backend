# Cyrenza — Compliance Narrative for Irish Insurance Firms

**Status:** DRAFT — to be reviewed by an Irish insurance lawyer with
Insurance Acts 1909-2018 / Consumer Insurance Contracts Act 2019 /
Solvency II / Central Bank of Ireland practice prior to client
distribution
**Last updated:** May 2026
**Scope:** Cyrenza-platform compliance for Irish insurance undertakings
supervised by the Central Bank of Ireland (CBI) — non-life insurers
(P&C / composite / specialty), life assurance undertakings, health
insurers, reinsurers (the Dublin reinsurance hub), captive insurers,
intermediaries (brokers, tied agents) and ILS / Section 110 SPV
issuers
**Audience:** CISO / Data Protection Officer (DPO) / Board / Chief
Risk Officer / Head of Compliance of the client undertaking; in-house
counsel evaluating AI solutions; external auditors; CBI inspectors

---

## 1. Executive Summary

This document narrates Cyrenza's compliance posture for Irish
insurance undertakings operating under Central Bank of Ireland
prudential and conduct supervision, and where applicable, EIOPA-
convergent supervision through the European single-supervisor
network.

Cyrenza is a SaaS generative-AI platform with vertical
specialisation (Legal, Finance, Insurance, Commercial Real Estate,
Residential Real Estate, Consulting, Marketing, Business Operations)
delivering 80 industry agents plus 9 system-level reviewers — one of
which (`system-reviewer-insurance`) carries an IE INSURANCE CHECKLIST
that activates automatically when the tenant jurisdiction is set to
`IE`.

**Regulatory and professional reference frameworks:**

1. **Insurance Acts 1909-2018** — primary insurance legislation
   (consolidating successive Acts; see in particular the Insurance
   Act 1936, Insurance Act 1989, Insurance (Amendment) Act 2018)
2. **Consumer Insurance Contracts Act 2019 (CICA 2019)** — landmark
   reform of consumer insurance; abolished the consumer's common-law
   spontaneous duty of disclosure and replaced it with a duty to
   answer specific insurer questions honestly and with reasonable
   care (analogous to the UK's Consumer Insurance (Disclosure and
   Representations) Act 2012, often called CIDRA)
3. **European Union (Insurance and Reinsurance) Regulations 2015
   (S.I. 485/2015)** — Irish transposition of Solvency II Directive
   2009/138/EC + Solvency II Delegated Regulation (EU) 2015/35
   (directly applicable)
4. **CBI Consumer Protection Code 2012** (CPC) — core conduct rules
   for regulated entities dealing with consumers, including
   insurance undertakings and intermediaries
5. **CBI Code of Conduct on Mortgage Arrears (CCMA)** — relevant
   for life-cover linked to mortgage protection
6. **Minimum Competency Code 2017 (MCC)** — competency requirements
   for insurance distribution
7. **European Union (Insurance Distribution) Regulations 2018 (S.I.
   229/2018)** — IDD transposition
8. **Data Protection Act 2018 + GDPR (Regulation (EU) 2016/679)** —
   see IE Legal compliance pack
9. **Regulation (EU) 2024/1689 (EU AI Act)** — Annex III §5(c)
   classifies risk assessment and pricing in life and health
   insurance as HIGH RISK
10. **DORA (Regulation (EU) 2022/2554)** — applicable since
    17 January 2025 for in-scope insurers and intermediaries
11. **Financial Services and Pensions Ombudsman Act 2017** —
    statutory ADR for consumer insurance disputes; FSPO directions
    binding up to **€250,000 single sum** (or **€26,000 per annum**
    for periodic / annuity-style sums)

---

## 2. Insurance Regulatory Framework (CBI + Solvency II + Conduct)

### 2.1 Central Bank of Ireland — integrated supervisor

Ireland operates a **single integrated supervisor** model: the
**Central Bank of Ireland (CBI)** is responsible for both prudential
and conduct supervision of insurance undertakings, intermediaries
and ancillary insurance service providers — there is no separate
prudential / conduct split as in the UK PRA / FCA model.

Within the CBI, the Insurance Directorate handles:

* Authorisation under Section 14 Insurance Act 1989 (life) /
  Section 18 Insurance Act 1989 (non-life) (now via S.I. 485/2015)
* Solvency II compliance + ORSA review + Internal Model approval
* Conduct supervision (Consumer Protection Code, IDR, distribution
  rules)
* Recovery + resolution planning
* Outsourcing notifications under Article 274 Delegated Regulation
  (EU) 2015/35

The CBI publishes Insurance Supervision Letters and Industry Letters
that Cyrenza tracks for conduct expectations affecting AI use.

### 2.2 Solvency II implementation — S.I. 485/2015

Solvency II has been in force in Ireland since **1 January 2016**,
implemented via the European Union (Insurance and Reinsurance)
Regulations 2015 (S.I. 485/2015). The standard 3-pillar structure
applies:

* **Pillar 1 — Quantitative requirements** — Solvency Capital
  Requirement (SCR) + Minimum Capital Requirement (MCR);
  Best-Estimate Liabilities (BEL) + Risk Margin (RM); Tier 1 / 2 / 3
  Own Funds classification
* **Pillar 2 — Governance + ORSA** — Own Risk and Solvency
  Assessment; Risk Management, Compliance, Internal Audit and
  Actuarial key functions; Pre-Approval Controlled Functions (PCFs)
  under the CBI Fitness and Probity Regime
* **Pillar 3 — Reporting** — SFCR, RSR, QRTs filed with CBI; EIOPA
  convergence

**Internal Model approval:** subject to CBI sign-off under Article
112 Solvency II Directive; high-cost path normally limited to
larger groups but available.

**2026/2027 Solvency II Reform:** anticipated transposition of the
Solvency II Review (2025 EU adoption) — Risk Margin reduction,
Volatility Adjustment / Matching Adjustment changes, proportionality
strengthening for small-and-medium undertakings, plus introduction
of an Insurance Recovery and Resolution Directive (IRRD).

### 2.3 Implications for Cyrenza deployment

Cyrenza is positioned as an AI platform that supports — without
displacing — the regulatory and professional responsibility of the
client undertaking. Key supervisory considerations:

1. **Outsourcing within the meaning of Article 274 of the Solvency
   II Delegated Regulation (EU) 2015/35** — Cyrenza usage may
   constitute outsourcing of a critical or important function. The
   **EIOPA Guidelines on Outsourcing to Cloud Service Providers
   (EIOPA-BoS-20-002)** apply directly. Where critical / important:
   * CBI pre-notification under Article 49 Solvency II Directive
   * Written outsourcing agreement with audit + step-in + exit
     rights
   * Sub-outsourcing transparency
   * Data location specified
2. **CBI Cross-Industry Guidance on Outsourcing (December 2021)** —
   the CBI's consolidated outsourcing expectations across regulated
   sectors; Cyrenza standard DPA aligns
3. **DORA — applicable from 17 January 2025** — Cyrenza-side ICT
   third-party-provider obligations under Article 28-30 DORA;
   register-of-information templates, sub-contracting notification,
   exit strategy, contractual termination rights all standard in
   Cyrenza enterprise terms
4. **CBI Cross-Industry Guidance on Operational Resilience
   (December 2021)** — Important Business Service mapping; impact
   tolerances; severe-but-plausible scenario testing
5. **Confidentiality + insurance secrecy** — Section 33AK Central
   Bank Act 1942 + common-law / contractual confidentiality between
   insurer and policyholder

### 2.4 CBI expectations on AI in insurance

* **CBI Cross-Industry Guidance on Information Technology and
  Cybersecurity Risks (September 2016, refreshed)** — IT-governance
  baseline applicable to AI deployments
* **EIOPA Discussion on AI Governance + Operational Resilience in
  the Insurance Sector** — convergent expectations ongoing
* **CBI Climate Risk Guidance (2021)** — applies to AI-driven
  scenario analysis and climate modelling

Cyrenza supports:

* **Model risk management** — provenance markers (PROV),
  industry-specialised reviewer agents, confidence indicators,
  full audit logs
* **Explainability** — every numeric claim ties to a citation
  marker `[PROV:...]` / `[WEB:...]` / `[FACT:...]` /
  `[CONSULT:...]` — material for consumer-fairness and
  IDD product oversight
* **Human oversight** — agent outputs are decision-support; no
  fully automated underwriting, pricing or claims decisions on life
  / health absent actuarial validation by the client

---

## 3. Consumer Insurance Contracts Act 2019 (CICA 2019)

### 3.1 The CICA 2019 reform

CICA 2019 fundamentally re-engineered Irish consumer insurance
contract law. Pre-2019 case law on spontaneous disclosure is
**no longer applicable** to consumer insurance.

* **Section 8 CICA 2019 — Pre-contractual duty (consumer)** — the
  consumer must answer the insurer's specific questions honestly
  and with reasonable care; there is no spontaneous duty to
  volunteer information
* **Section 9 CICA 2019 — Insurer's questions** — must be specific
  and clear; ambiguity is interpreted against the insurer
* **Section 14 CICA 2019 — Remedies framework** — proportionate
  remedies depending on whether the consumer's conduct was
  innocent, careless, or deliberate / reckless (modelled on UK
  CIDRA 2012)
* **Section 18 CICA 2019 — Claims handling duties** — duty to
  handle claims promptly + fairly; duty to communicate
* **Section 20 CICA 2019 — Repudiation only on grounds reserved
  by contract** — material restriction on insurer's avoidance
  rights
* **Common-law continues to apply for B2B (commercial) insurance**

### 3.2 Implications for Cyrenza outputs

Cyrenza's `system-reviewer-insurance` IE checklist enforces:

* Pre-contract documentation tests CICA 2019 Section 8/9
  compliance
* Decline / repudiation letters cite Section 14 / 20 CICA 2019 and
  substantively address proportionate-remedies analysis
* Templates for consumer customer correspondence reflect CICA 2019
  defaults
* Distinction between consumer and B2B regimes is preserved

---

## 4. Conduct + Claims Framework

### 4.1 Consumer Protection Code 2012 (CPC)

The CBI's CPC is the principal conduct framework for consumer
business and applies to insurance undertakings, brokers, multi-
agency intermediaries and tied agents:

* **General Principles** — act honestly, fairly and professionally
  in the consumer's best interests; suitability; transparency
* **Provision of Information** — pre-contract, mid-contract,
  renewal, claims-stage information requirements
* **Suitability** — assessment of consumer needs and recommendation
  of suitable products
* **Errors + Complaints Resolution** — IDR within prescribed time
  windows (2-week acknowledgement, 40-business-day resolution)
* **Claims Handling** — fair treatment, written reasons for
  decline, escalation rights

### 4.2 Common-law duties + utmost good faith

For commercial insurance, the common-law obligation of *uberrima
fides* (utmost good faith) continues to apply. CICA 2019 modifies
but does not abolish the duty for B2B contracts to the extent
expressly negotiated.

### 4.3 No bad-faith damages framework

Ireland does not have a US-style statutory bad-faith damages
regime. Remedies for late or improper claims handling include:

* CPC + IDR sanctions (including CBI administrative sanctions)
* FSPO directions (binding up to **€250,000 single sum / €26,000
  annual installment**) under the Financial Services and Pensions
  Ombudsman Act 2017
* Damages for breach of contract / delay
* Consumer Protection Code 2012 enforcement (administrative fines)

### 4.4 Personal injury — PIAB and Personal Injury Guidelines

* **Personal Injuries Assessment Board (PIAB)** — pre-action
  requirement; the Personal Injuries Resolution Board Act 2022
  expanded mediation
* **Personal Injury Guidelines (2021)** issued by the Judicial
  Council have **materially reduced general damages awards**
  affecting motor + EL + PL claims reserving
* Cyrenza claims-analytics agents incorporate the Guidelines in
  reserve-recommendation outputs

---

## 5. AML for Irish Insurance

### 5.1 Scope

Insurance firms are designated persons under the **Criminal
Justice (Money Laundering and Terrorist Financing) Act 2010 (as
amended by 2018 + 2021 Acts)** for:

* **Life assurance** undertakings
* Insurance investment-linked products (PRSAs, ARFs, AVCs)
* Pension undertakings (where in scope)

Non-life / general insurance is generally **out of scope** unless
specific high-risk indicators (e.g., trade-credit insurance with
PEP exposure).

### 5.2 Customer Due Diligence

* Customer Due Diligence under Section 33-37 CJMLTFA 2010
* Risk-Based Approach
* Enhanced Due Diligence (EDD) for high-risk situations including
  PEPs and high-risk third countries
* Suspicious Transaction Reports to An Garda Síochána (Garda
  National Economic Crime Bureau) and the Revenue Commissioners

### 5.3 Cyrenza contribution

Cyrenza supports insurer KYC + sanctions screening + EDD workflows
through structured agents; STR escalation remains the firm's
MLRO decision.

### 5.4 Retention

5-year retention of CDD records under Section 55 CJMLTFA 2010.

---

## 6. EU AI Act — Insurance-Specific Application

### 6.1 Application to insurance undertakings

EU AI Act Regulation (EU) 2024/1689 (entry into force 1 August
2024; staggered application):

* **High-risk classification under Annex III §5(c)** — AI systems
  used for **risk assessment and pricing in life and health
  insurance** are HIGH RISK
* P&C / general lines (motor, household, commercial) are not
  generally classified as high-risk unless they reach into health
  insurance pricing

For Cyrenza deployment in Irish insurance:

* **Cyrenza is a GP-AI integrator (Article 25)** — no inherent
  high-risk classification
* **Deployers** of Cyrenza for life / health risk assessment +
  pricing meet the high-risk classification — additional duties:
  * Fundamental Rights Impact Assessment (FRIA, Article 27)
  * Human oversight (Article 14)
  * Logging + record-keeping (Article 12)
  * Serious-incident reporting (Article 73)
  * Actuarial / clinical validation of models

### 6.2 CBI as competent national authority

Ireland is in the process of designating competent authorities
under the AI Act. The expectation is that the CBI will be
designated as the sectoral competent authority for financial
services AI, working with the Data Protection Commission (DPC)
and the AI Office at EU level.

### 6.3 Article 50 transparency

For consumer-facing chatbots and AI-generated insurance content,
Article 50 disclosures apply.

---

## 7. Data Residency + Hosting

### 7.1 Available regions for Irish insurers

* **Dublin** — `eu-west-1` (default for Irish tenants — closest to
  CBI supervisory perimeter; primary hub)
* **Frankfurt** — `eu-central-1` (alternative)
* **Paris** — `eu-west-3` (alternative)

### 7.2 Cross-border transfers

By default, no transfer outside the EEA. Tenant opt-in available
for AI inference at international model providers; full Schrems II
compliance via SCC + Transfer Impact Assessment + supplementary
measures (encryption-in-transit + at-rest + pseudonymisation
where feasible).

### 7.3 Insurance-specific data categories

Insurers process **special category personal data** within the
meaning of Article 9 GDPR:

* Health data (life, health, income protection, critical illness)
* Genetic / biometric data (rare in mainstream Irish products)
* Criminal-conviction data (motor, professional indemnity)

Article 9(2)(g) "substantial public interest" + DPA 2018 Schedule
1 lawful-bases analysis remains the client's responsibility;
Cyrenza supports through DPIA tooling and access controls.

---

## 8. Certifications + Audits

* **SOC 2 Type II** — annual independent audit; report under NDA
* **ISO/IEC 27001:2022** — current
* **ISO/IEC 27018:2019** — current (PII in cloud)
* **ISO/IEC 27017:2015** — cloud-services controls
* **ISO 22301:2019** — Business Continuity Management; certified
* **DORA conformity** — Regulation (EU) 2022/2554, applicable from
  January 2025; Cyrenza enterprise DPAs include Article 30 DORA
  contractual elements
* **EIOPA Cloud Outsourcing Guidelines** — alignment documented in
  Cyrenza compliance package
* **TISAX** target 2027 (limited application — relevant for
  Irish insurers writing Industrial Lines / motor manufacturer
  business)

---

## 9. Contractual Provisions

In the Master Service Agreement and DPA for Irish insurance
undertakings:

1. **Outsourcing agreement** — Article 274 Solvency II Delegated
   Regulation + EIOPA Cloud Outsourcing Guidelines + CBI Cross-
   Industry Outsourcing Guidance (December 2021):
   * Pre-notification template for CBI
   * CBI step-in + audit rights
   * Sub-outsourcing notification (30-day)
   * Exit + transition support
2. **Audit rights** — annual + ad-hoc on reasonable cause; CBI
   right of access mirrored
3. **Data localisation** — default `eu-west-1` (Dublin); contract
   commits to chosen region; no cross-border transfer outside EEA
   absent client opt-in
4. **DORA Article 28-30 contractual provisions** — sub-contracting
   register, exit strategy, termination triggers, ICT-incident
   notification SLA
5. **Termination + portability + handover** — 30-day return /
   deletion window
6. **Insurance** — professional indemnity + cyber + data-breach
   cover at market levels
7. **Liability** — capped at 12 months of fees; uncapped for
   breach of insurance secrecy + personal data breach + wilful
   misconduct
8. **GDPR Article 28 controller-processor terms** (DPA)
9. **Insurance secrecy + Section 33AK Central Bank Act 1942**
   confidentiality

---

## 10. Verification Checklist for Outside Insurance Counsel

| # | Verification Item | Status |
|---|---|---|
| 1 | Accuracy of Insurance Acts 1909-2018 references | To verify |
| 2 | CICA 2019 (Sections 8, 9, 14, 18, 20) framing accurate | To verify |
| 3 | S.I. 485/2015 (Solvency II) transposition references | To verify |
| 4 | CBI Consumer Protection Code 2012 conduct framing | To verify |
| 5 | EIOPA Cloud Outsourcing Guidelines alignment | To verify |
| 6 | CBI Cross-Industry Outsourcing Guidance (Dec 2021) alignment | To verify |
| 7 | Article 274 Solvency II Delegated Regulation outsourcing classification | To verify |
| 8 | DORA Article 28-30 contractual elements completeness | To verify |
| 9 | EU AI Act Annex III §5(c) high-risk handling for life/health | To verify |
| 10 | Article 27 FRIA template appropriateness for deployers | To verify |
| 11 | CJMLTFA 2010 (as amended) AML scope for life/investment products | To verify |
| 12 | FSPO binding-decision threshold (€250k / €26k) cited correctly | To verify |
| 13 | Personal Injury Guidelines (2021) impact on reserving outputs | To verify |
| 14 | Article 9 GDPR + DPA 2018 Schedule 1 special-category data lawful basis | To verify |
| 15 | Section 110 SPV / ILS market-structure references accurate | To verify |

---

## 11. Annexes

### Annex A — Glossary

* **CBI** — Central Bank of Ireland (integrated supervisor)
* **CICA 2019** — Consumer Insurance Contracts Act 2019
* **CPC** — CBI Consumer Protection Code 2012
* **CCMA** — CBI Code of Conduct on Mortgage Arrears
* **MCC** — Minimum Competency Code 2017
* **FSPO** — Financial Services and Pensions Ombudsman
* **PIAB** — Personal Injuries Assessment Board (now PIRB —
  Personal Injuries Resolution Board)
* **EIOPA** — European Insurance and Occupational Pensions
  Authority
* **DORA** — Digital Operational Resilience Act (Regulation (EU)
  2022/2554)
* **DPC** — Data Protection Commission (Irish DPA)
* **CJMLTFA** — Criminal Justice (Money Laundering and Terrorist
  Financing) Act 2010
* **SFCR / RSR / QRTs** — Solvency and Financial Condition
  Report / Regular Supervisory Report / Quantitative Reporting
  Templates
* **Section 110 Company** — Irish corporate vehicle widely used
  for ILS, securitisation and CDO structures
* **PCF** — Pre-Approval Controlled Function (CBI Fitness and
  Probity Regime)

### Annex B — Distinctive Irish Features

* **Major reinsurance + captive insurance hub** — post-Brexit
  Dublin gained additional reinsurance and captive business from
  London; XL Catlin, Munich Re Ireland, Hannover Re Ireland,
  Zurich Re Ireland are significant
* **Section 110 SPV + ILS market** — Ireland is a leading
  domicile for Insurance-Linked Securities and catastrophe-bond
  structures
* **EIOPA convergence + Brexit migration** — substantial volume
  of insurance business migrated from London to Dublin post-
  Brexit; CBI capacity expanded accordingly
* **Personal Injury Guidelines (2021)** — Irish judicial reform
  significantly reduced general damages awards (motor / EL / PL)

### Annex C — Contacts

* **Cyrenza DPO** — disclosed in DPA
* **Cyrenza Security Team** — disclosed in MSA
* **Incident Hotline** — 24/7 contact in DPA
* **Insurance Diligence** — `insurance-diligence@cyrenza.com`
* **Privacy** — `privacy@cyrenza.com`

---

**Status:** DRAFT — outside Irish insurance-law counsel review
pending. Verification checklist (15 items) provided in Section 10.

**Date:** May 2026
