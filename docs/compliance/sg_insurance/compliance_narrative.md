# Cyrenza — Compliance Narrative for Singapore Insurance Firms

**Status:** DRAFT — to be reviewed by a Singapore insurance lawyer
with Insurance Act 1966 / MAS Notices / RBC2 / cybersecurity
practice prior to client distribution
**Last updated:** May 2026
**Scope:** Cyrenza-platform compliance for Singapore-licensed
insurance entities supervised by the Monetary Authority of
Singapore (MAS) — direct insurers (life and general / composite),
reinsurers, captive insurers, Lloyd's Asia syndicates, registered
insurance brokers, financial advisers in respect of insurance
business, and licensed insurance intermediaries
**Audience:** CISO / Data Protection Officer / Board / Chief Risk
Officer / Head of Compliance of the client undertaking; in-house
counsel evaluating AI solutions; external auditors; MAS inspectors

---

## 1. Executive Summary

This document narrates Cyrenza's compliance posture for Singapore
insurance entities operating under MAS prudential and conduct
supervision.

Cyrenza is a SaaS generative-AI platform with vertical
specialisation across 8 industries — Legal, Finance, Insurance,
Commercial Real Estate, Residential Real Estate, Consulting,
Marketing, Business Operations — delivering 80 industry agents plus
9 system-level reviewers including `system-reviewer-insurance`
which carries an SG INSURANCE CHECKLIST that activates when the
tenant jurisdiction is set to `SG`.

**Regulatory and professional reference frameworks:**

1. **Insurance Act 1966** — primary insurance legislation
   (extensively amended; the consolidated 2002 revision and
   subsequent amendments form the operative framework)
2. **Insurance (Amendment) Act 2024** — recent updates to MAS
   supervisory toolkit
3. **Insurance Distribution Act framework** — MAS Notices on
   Insurance Distribution and Conduct of Business including:
   * **MAS Notice 117** — Sales Practices for Life Policies
   * **MAS Notice 211** — Conduct of Insurance Business
   * **MAS Notice 314** — Sales Practices and Recommendations on
     Investment-Linked Policies
4. **Risk-Based Capital 2 (RBC2) framework** — Singapore's
   Solvency II equivalent (in force from 2020)
5. **MAS Technology Risk Management Guidelines (TRMG, 2021)** —
   technology-risk baseline for financial institutions
6. **Cybersecurity Act 2018** — Critical Information
   Infrastructure (CII) regime; MAS designations include certain
   insurance systems
7. **Personal Data Protection Act 2012 (PDPA)** — see SG Legal
   compliance pack
8. **MAS Outsourcing Guidelines (revised 2018)** — directly
   relevant to Cyrenza adoption
9. **MAS Guidelines on Cyber Hygiene (2019, updated)** — baseline
   cyber controls
10. **Singapore Standard SS 584:2020 — Multi-Tier Cloud Security
    (MTCS)** — government-recognised cloud security baseline
11. **Insurance Industry Dispute Resolution Centre (IDRC)** —
    statutory ADR for retail insurance disputes
12. **Singapore Convention on Mediation 2019** (Singapore-hosted) —
    relevant for cross-border commercial insurance disputes

---

## 2. Insurance Regulatory Framework (MAS + RBC2 + Conduct)

### 2.1 MAS — integrated financial-services supervisor

The **Monetary Authority of Singapore (MAS)** is the single
integrated financial-services regulator. Its Insurance Department
handles:

* Authorisation and licensing under the Insurance Act 1966
* Prudential supervision (capital, governance, ORSA)
* Conduct supervision (sales, suitability, claims handling)
* Cyber and operational resilience supervision (under MAS TRMG)
* Recovery + resolution planning
* Outsourcing reviews under MAS Outsourcing Guidelines

MAS publishes **Information Papers** and **Circulars** that
Cyrenza tracks for AI / cloud / cyber expectations.

### 2.2 RBC2 — Risk-Based Capital 2

Singapore migrated from RBC1 to **RBC2** in 2020. RBC2 is
materially aligned with Solvency II structurally, with three
pillars:

* **Pillar 1 — Quantitative requirements** — Total Risk
  Requirement (TRR) calibrated at 99.5% Value-at-Risk over a
  one-year horizon; Minimum Capital Requirement (MCR) at lower
  confidence; financial resources tiering
* **Pillar 2 — Governance + ORSA** — risk management framework;
  Own Risk and Solvency Assessment; key persons accountable
* **Pillar 3 — Disclosure** — public disclosures + MAS returns
  (NB-1 / NB-2 / Form 1 / Form 4 series)

**Confusing US RBC with Singapore RBC2 is a blocking error in
agent outputs.** US RBC is NAIC-defined and operates differently
(C0-C4 components, factor-based, no ORSA equivalent at the
federal layer). Cyrenza's reviewer treats US-RBC ↔ SG-RBC2
conflation as a major issue under the SG INSURANCE CHECKLIST.

**Internal Model approval:** MAS Notice 122 / RBC2 framework
permits internal models subject to MAS sign-off.

### 2.3 Implications for Cyrenza deployment

1. **MAS Outsourcing Guidelines (revised 2018)** — Cyrenza usage
   may be classified as outsourcing of a material function. MAS
   expectations:
   * Risk assessment + due diligence on the service provider
   * Written outsourcing agreement with audit rights
   * MAS access to data + premises
   * Sub-outsourcing transparency
   * Material outsourcing notification (no general pre-approval,
     but MAS may require notification in specific cases)
2. **MAS TRMG (2021)** — technology-risk requirements include
   cyber resilience, IT outsourcing controls, third-party risk,
   IT recovery + resilience
3. **Cybersecurity Act 2018** — insurers designated as CII (or
   serving CII operators) are subject to additional cybersecurity
   obligations including incident reporting to CSA
4. **Singapore Standard SS 584:2020 (MTCS Level 3)** — preferred
   cloud-security baseline for financial-sector cloud adoption;
   Cyrenza targets Level 3 attestation
5. **Confidentiality** — Section 47 Banking Act applies to bank
   customers, but parallel insurance-customer confidentiality
   arises from contract + common-law duties of confidence

### 2.4 MAS expectations on AI in insurance

* **MAS FEAT Principles (Fairness, Ethics, Accountability,
  Transparency) — 2018 + Veritas Initiative** — AI-governance
  framework for the financial sector; Cyrenza alignment
  documented
* **MAS Information Paper on AI Model Risk Management (2024)** —
  emerging guidance applicable to insurer AI use
* **MAS Circular: Use of AI/ML in Financial Services** — ongoing
  consultations

Cyrenza supports:

* **Model risk management** — provenance markers (PROV),
  industry-specialised reviewer agents, confidence indicators,
  full audit logs
* **Explainability** — every numeric claim ties to a citation
  marker; supports MAS FEAT transparency
* **Human oversight** — agent outputs are decision-support;
  underwriting / pricing / claims decisions remain with the
  appointed actuary / underwriter / claims officer

---

## 3. Insurance Contract Law (Singapore)

### 3.1 Common-law foundation + statutory overlay

Singapore is a common-law jurisdiction. Insurance contract law is
predominantly common law (English-derived) supplemented by:

* **Insurance Act 1966** — limited statutory overrides
* **Marine Insurance Act 1906** (English-derived; in force in
  Singapore) — for marine business
* **Application of English Law Act 1993** — defines the corpus of
  English law applicable in Singapore

### 3.2 Key contract-law concepts

* **Utmost good faith (uberrima fides)** — applies pre-contract;
  recent Singapore case law refines but retains the doctrine
* **Material misrepresentation + non-disclosure** — common-law
  remedies (avoidance) modified by statute in specific contexts
* **Insurable interest** — required for life and indemnity policies
* **Subrogation + contribution + double-insurance** — common-law
  doctrines
* **Singapore has no consumer-insurance statute analogous to UK
  CIDRA 2012 / Irish CICA 2019** — for retail consumers, MAS
  conduct rules (Notice 117 + 211) substitute via licensing
  conditions

### 3.3 Implications for Cyrenza outputs

The `system-reviewer-insurance` SG checklist requires:

* Citation of Singapore High Court / Court of Appeal authorities
  where contractual analysis is offered
* Distinction between common-law and statutory regimes
* Recognition that Insurance Act 1966 is operationally focused
  (licensing + capital) rather than substantive contract law

---

## 4. Conduct + Claims Framework

### 4.1 MAS Notice 117 — Sales Practices for Life Policies

* Pre-sale needs analysis (Financial Needs Analysis / FNA)
* Disclosure of product features, risks, fees
* Suitability assessment + reasonable basis for recommendation
* Documentation + record-keeping (5 years minimum)
* Free-look period (14 days standard)

### 4.2 MAS Notice 211 — Conduct of Insurance Business

* Fair treatment of customers
* Complaints handling — internal dispute resolution
* Claims handling — fair, prompt, with reasons for decline
* Conflict-of-interest management

### 4.3 IDRC — Insurance Industry Dispute Resolution Centre

* Statutory ADR for retail policyholders
* Free to consumers
* Decisions binding on insurer up to specified limits;
  consumer remains free to litigate
* Mediation + adjudication tracks

### 4.4 No bad-faith damages

Singapore does not have a US-style statutory bad-faith damages
framework. Remedies for late or improper claims handling include:

* Damages for breach of contract
* Interest on delayed payment under Civil Law Act 1909 and contract
* MAS administrative actions / fines / licence consequences for
  systemic conduct breach

### 4.5 Singapore Convention on Mediation 2019

For commercial insurance disputes with international elements,
the Singapore Convention provides direct enforcement of
mediated settlement agreements across signatory states.

---

## 5. AML for Singapore Insurance

### 5.1 Scope

Insurers are financial institutions under the **Corruption,
Drug Trafficking and Other Serious Crimes (Confiscation of
Benefits) Act 1992 (CDSA)** and the **Terrorism (Suppression of
Financing) Act 2002**, regulated under:

* **MAS Notice 314** — Prevention of Money Laundering and
  Countering the Financing of Terrorism — Direct Life Insurers
* **MAS Notice 626 / 1014 / equivalents** — sector-specific AML
  notices

In-scope activities:

* **Life insurance** with savings / investment elements
* **Investment-linked policies (ILPs)**
* **Annuities + endowment policies** with cash value
* General insurance is generally **out of scope** for AML except
  trade-credit and certain bond / surety lines

### 5.2 CDD + EDD

* Customer Due Diligence under MAS Notice 314 § 6-8
* Risk-Based Approach
* Enhanced Due Diligence for PEPs and high-risk countries
* Suspicious Transaction Reports to **STRO (Suspicious
  Transaction Reporting Office, Commercial Affairs Department)**

### 5.3 Cyrenza contribution

Cyrenza supports insurer KYC + sanctions screening + EDD via
structured agents; STR escalation remains the firm's MLRO
decision.

### 5.4 Retention

5-year retention of CDD records under MAS Notice 314.

---

## 6. EU AI Act Extraterritoriality + MAS AI Governance for
   Insurance

### 6.1 EU AI Act extraterritoriality

For Singapore insurers serving EU residents or with EU branches /
subsidiaries, EU AI Act Regulation (EU) 2024/1689 may apply:

* **Annex III §5(c)** — risk assessment + pricing in life and
  health insurance — HIGH RISK
* **Article 25 — providers established in third countries** —
  obligations apply where output is used in the EU

### 6.2 MAS FEAT Principles

The MAS Veritas FEAT framework (Fairness, Ethics, Accountability,
Transparency) is the principal Singapore AI-governance baseline for
financial services. While not legally binding in the same sense as
the EU AI Act, MAS publicly expects financial institutions to apply
FEAT in AI use; supervision increasingly tests adherence.

### 6.3 Cyrenza posture

* **Cyrenza is a GP-AI integrator (Article 25 EU AI Act)** — no
  inherent high-risk classification
* **Deployers** of Cyrenza for life / health risk assessment +
  pricing meet additional duties:
  * FRIA where EU AI Act applies extraterritorially
  * Human oversight
  * Logging + record-keeping
  * Actuarial validation
* MAS FEAT alignment documented in Cyrenza compliance package

---

## 7. Data Residency + Hosting

### 7.1 Available regions for Singapore insurers

* **Singapore** — `ap-southeast-1` (default for Singapore tenants;
  primary hub)
* **Tokyo** — `ap-northeast-1` (DR / alternative)
* **Sydney** — `ap-southeast-2` (DR / alternative)

### 7.2 Cross-border transfers

By default, no transfer outside the chosen region. PDPA Section
26 governs cross-border transfers; Cyrenza supports binding
corporate rules + contractual safeguards. For US-model-provider
inference, tenant opt-in with TIA + supplementary measures.

### 7.3 Insurance-specific data categories

PDPA does not have a separate "special category" tier (unlike
GDPR Article 9), but health, financial, and other sensitive data
attract enhanced controls under MAS guidelines and PDPA's
"reasonable security" standard.

---

## 8. Certifications + Audits

* **SOC 2 Type II** — annual independent audit; report under NDA
* **ISO/IEC 27001:2022** — current
* **ISO/IEC 27018:2019** — current (PII in cloud)
* **ISO/IEC 27017:2015** — cloud-services controls
* **ISO 22301:2019** — Business Continuity Management
* **MTCS SS 584:2020 Level 3** — Singapore Multi-Tier Cloud
  Security Standard, Level 3 attestation (financial-sector
  baseline) — target Q4 2026
* **MAS TRMG alignment** — documented attestation
* **MAS Outsourcing Guidelines (2018) alignment** — documented
* **OSPAR (Outsourced Service Provider Audit Report)** — bank-
  facing assurance, applicable to insurer outsourcing — target
  2027

---

## 9. Contractual Provisions

In the Master Service Agreement and DPA for Singapore insurance
firms:

1. **Outsourcing agreement** — MAS Outsourcing Guidelines (2018)
   compliant:
   * MAS step-in + audit rights
   * Sub-outsourcing notification (30-day)
   * Exit + transition support
   * Material-outsourcing notification template
2. **Audit rights** — annual + ad-hoc on reasonable cause; MAS
   right of access mirrored
3. **Data localisation** — default `ap-southeast-1` (Singapore);
   contract commits to chosen region
4. **MAS TRMG-aligned cyber controls** — Annex specifying
   incident-response SLAs, encryption-at-rest / in-transit,
   key-management, penetration-testing cadence
5. **Cybersecurity Act 2018 cooperation** — Cyrenza supports
   client's CII obligations where applicable
6. **PDPA Section 24-26** — protection + transfer obligations
7. **Termination + portability + handover** — 30-day return /
   deletion window
8. **Insurance** — professional indemnity + cyber + data-breach
   cover at market levels
9. **Liability** — capped at 12 months of fees; uncapped for
   insurance secrecy + personal data breach + wilful misconduct
10. **Singapore Convention on Mediation 2019** — Singapore-seated
    mediation as preferred dispute mechanism for commercial
    disputes between Cyrenza and the client

---

## 10. Verification Checklist for Outside Insurance Counsel

| # | Verification Item | Status |
|---|---|---|
| 1 | Accuracy of Insurance Act 1966 references | To verify |
| 2 | Insurance (Amendment) Act 2024 currency | To verify |
| 3 | RBC2 framework citations + 3-pillar accuracy | To verify |
| 4 | US-RBC vs SG-RBC2 distinction in agent outputs | To verify |
| 5 | MAS Notice 117 / 211 / 314 framing accurate | To verify |
| 6 | MAS Outsourcing Guidelines (2018) alignment | To verify |
| 7 | MAS TRMG (2021) alignment | To verify |
| 8 | Cybersecurity Act 2018 CII handling appropriate | To verify |
| 9 | MTCS SS 584:2020 Level 3 target appropriate | To verify |
| 10 | EU AI Act extraterritoriality framing for SG insurers serving EU | To verify |
| 11 | MAS FEAT principles alignment | To verify |
| 12 | CDSA / TSOFA / MAS Notice 314 AML scope (life + ILP) | To verify |
| 13 | PDPA Section 24-26 cross-border transfer framing | To verify |
| 14 | IDRC retail-dispute framework reference accuracy | To verify |
| 15 | Singapore Convention on Mediation 2019 enforcement framing | To verify |

---

## 11. Annexes

### Annex A — Glossary

* **MAS** — Monetary Authority of Singapore
* **RBC2** — Risk-Based Capital 2 framework (Singapore)
* **TRMG** — MAS Technology Risk Management Guidelines (2021)
* **CII** — Critical Information Infrastructure (Cybersecurity
  Act 2018)
* **MTCS** — Multi-Tier Cloud Security Standard (SS 584:2020)
* **IDRC** — Insurance Industry Dispute Resolution Centre
* **STRO** — Suspicious Transaction Reporting Office (CAD)
* **CDSA** — Corruption, Drug Trafficking and Other Serious
  Crimes (Confiscation of Benefits) Act 1992
* **TSOFA** — Terrorism (Suppression of Financing) Act 2002
* **PDPA** — Personal Data Protection Act 2012
* **FEAT** — Fairness, Ethics, Accountability, Transparency
  (MAS principles)
* **FNA** — Financial Needs Analysis (MAS Notice 117)
* **ILP** — Investment-Linked Policy
* **OSPAR** — Outsourced Service Provider Audit Report
* **CSA** — Cyber Security Agency of Singapore

### Annex B — Distinctive Singapore Features

* **Marine + trade-credit insurance hub** — Singapore is the
  Asian regional hub; Marine Insurance Act 1906 (English-derived)
  applies; Lloyd's Asia operates a syndicate platform
* **Reinsurance hub** — major reinsurer Asian HQs (Munich Re,
  Swiss Re, Hannover Re) with regional regulatory passporting
* **Cross-border insurance with regional jurisdictions** —
  Singapore is a regional gateway; cross-border data transfer
  governance under PDPA + MAS Outsourcing Guidelines
* **Cyber insurance — critical focus** — Cybersecurity Act 2018
  CII regime drives cyber-insurance growth; MAS TRMG cyber
  expectations exceed many regional baselines

### Annex C — Contacts

* **Cyrenza DPO** — disclosed in DPA
* **Cyrenza Security Team** — disclosed in MSA
* **Incident Hotline** — 24/7 contact in DPA
* **Insurance Diligence** — `insurance-diligence@cyrenza.com`
* **Privacy** — `privacy@cyrenza.com`

---

**Status:** DRAFT — outside Singapore insurance-law counsel review
pending. Verification checklist (15 items) provided in Section 10.

**Date:** May 2026
