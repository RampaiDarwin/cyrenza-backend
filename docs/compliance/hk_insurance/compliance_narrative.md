# Cyrenza — Compliance Narrative for Hong Kong Insurance Firms

**Status:** DRAFT — to be reviewed by a Hong Kong insurance lawyer
with Insurance Ordinance (Cap. 41) / IA Code of Conduct / HK RBC /
PDPO practice prior to client distribution
**Last updated:** May 2026
**Scope:** Cyrenza-platform compliance for Hong Kong-licensed
insurance entities supervised by the Insurance Authority (IA) —
authorised insurers (long-term / general / composite),
reinsurers, captives, Lloyd's HK syndicates, registered
insurance intermediaries (broker firms + agencies), responsible
officers and technical representatives
**Audience:** CISO / Privacy Officer / Board / Chief Risk Officer /
Head of Compliance of the client undertaking; in-house counsel
evaluating AI solutions; external auditors; IA inspectors

---

## 1. Executive Summary

This document narrates Cyrenza's compliance posture for Hong Kong
insurance entities operating under Insurance Authority (IA)
prudential and conduct supervision. Hong Kong operates under the
**One Country Two Systems** framework — Hong Kong's common-law
legal system and financial regulatory architecture remain distinct
from those of Mainland China.

Cyrenza is a SaaS generative-AI platform with vertical
specialisation across 8 industries delivering 80 industry agents
plus 9 system-level reviewers including `system-reviewer-insurance`
which carries an HK INSURANCE CHECKLIST that activates when the
tenant jurisdiction is set to `HK`.

**Regulatory and professional reference frameworks:**

1. **Insurance Ordinance (Cap. 41)** — primary insurance
   legislation; substantially reformed by the **Insurance
   Companies (Amendment) Ordinance 2015** which established the
   **Insurance Authority (IA)** as an independent regulator
   replacing the Office of the Commissioner of Insurance (OCI)
   from **26 June 2017**
2. **Insurance Authority (IA)** — independent statutory
   regulator since 2017 reform; assumed full regulatory
   responsibility for intermediaries from 23 September 2019
3. **Insurance (Authorization and Requirements for Insurance
   Intermediaries) Regulation** — licensing framework for
   licensed insurance broker companies, agencies, individual
   agents, technical representatives
4. **IA Code of Conduct for Insurance Intermediaries** —
   statutory code under Insurance Ordinance Section 95
5. **HK RBC (Risk-Based Capital) framework** — Solvency II-
   inspired prudential capital regime; **phased implementation**
   with Pillar 1 in force; Pillar 2 + 3 elements rolling
6. **Personal Data (Privacy) Ordinance (Cap. 486) (PDPO)** —
   see HK Legal compliance pack
7. **Anti-Money Laundering and Counter-Terrorist Financing
   Ordinance (Cap. 615) (AMLO)** — applies to authorised
   insurers and licensed insurance brokers
8. **Insurance Complaints Bureau (ICB)** — voluntary ADR scheme
   for retail policyholder disputes
9. **Greater Bay Area (GBA) Insurance Connect framework** —
   cross-border services with Mainland China (developing)
10. **EU AI Act (Regulation (EU) 2024/1689)** — extraterritorial
    application for HK insurers serving EU residents
11. **Insurance Companies (Authorization and Requirements for
    Subsidiaries) Regulation** — group-supervision elements

---

## 2. Insurance Regulatory Framework (IA + HK RBC + Conduct)

### 2.1 Insurance Authority — independent regulator since 2017

The **Insurance Authority (IA)** assumed regulatory functions in
multiple phases:

* **26 June 2017** — IA replaced OCI as the prudential and
  conduct regulator of authorised insurers
* **23 September 2019** — IA took over direct regulation of
  insurance intermediaries from the three Self-Regulatory
  Organisations (HKFI, PIBA, CIB)
* **Independent of Government** — funded by levy on insurance
  premiums; reports to the Legislative Council

IA's regulatory philosophy has been progressive on:

* Risk-based capital (HK RBC)
* Conduct supervision and enforcement
* Cross-border (GBA) insurance arrangements
* InsurTech sandbox + InsurTech Facilitation Team

### 2.2 HK RBC — Risk-Based Capital framework

HK RBC is **Solvency II-inspired** but uses a phased, modular
approach:

* **Pillar 1 (Quantitative)** — in force; Total Capital
  Requirement (TCR) calibrated at 99.5% Value-at-Risk over
  one-year horizon; Minimum Capital Requirement (MCR) at lower
  confidence; tiering of own funds
* **Pillar 2 (Governance + ORSA)** — rolling implementation;
  Own Risk and Solvency Assessment expected
* **Pillar 3 (Disclosure)** — phased

**Internal Model approval:** IA framework permits internal
models subject to approval; rare for general insurers.

### 2.3 Implications for Cyrenza deployment

1. **IA Cloud Outsourcing Guidance — GL14 (Guideline on the
   Corporate Governance of Authorized Insurers) + GL10
   (Guideline on Outsourcing)** — Cyrenza usage may be
   classified as outsourcing of a critical or important
   function. IA expectations:
   * Risk assessment + due diligence on the service provider
   * Written outsourcing agreement with audit rights
   * IA right-of-access to data + premises
   * Sub-outsourcing transparency
   * Notification for material outsourcing
2. **HKMA-IA-SFC tripartite framework on cyber resilience** —
   cross-regulator coordination on cyber risk for financial
   institutions
3. **Confidentiality** — common-law confidentiality of insurance
   information + PDPO Data Protection Principles
4. **GL20 (Guideline on Cybersecurity)** + **GL21 (Guideline on
   Enterprise Risk Management)** — cyber + ERM expectations
5. **Capital requirements + group supervision** — HK RBC group
   supervision under Insurance (Group Capital) Rules

### 2.4 IA expectations on AI in insurance

* **IA Circular on use of AI / Big Data / Algorithmic
  Underwriting** — ongoing engagement
* **GL10 (Outsourcing)** + **GL14 (Corporate Governance)** apply
  to AI vendors as service providers
* **InsurTech sandbox + InsurTech Corner** — IA innovation
  channel for AI / digital insurance products
* **HKFI (Hong Kong Federation of Insurers) AI guidance** —
  industry-self-regulation overlay

Cyrenza supports:

* **Model risk management** — provenance markers (PROV),
  industry-specialised reviewer agents, audit logs
* **Explainability** — every numeric claim ties to a citation
  marker
* **Human oversight** — agent outputs are decision-support;
  underwriting / pricing / claims decisions remain with the
  appointed actuary / underwriter / claims officer

---

## 3. Insurance Contract Law (Hong Kong)

### 3.1 Common-law foundation

Hong Kong is a common-law jurisdiction. Insurance contract law
is predominantly common law (English-derived, retaining
applicability of pre-1997 English authorities under Article 8
of the Basic Law) supplemented by:

* **Insurance Ordinance (Cap. 41)** — limited substantive
  contract overrides
* **Marine Insurance Ordinance (Cap. 329)** — substantively
  modelled on English Marine Insurance Act 1906
* **Conveyancing and Property Ordinance (Cap. 219)** —
  insurance-related provisions for property

### 3.2 Key contract-law concepts

* **Utmost good faith (uberrima fides)** — applies pre-contract
  and continuingly
* **Material misrepresentation + non-disclosure** — common-law
  remedies (avoidance) — **Hong Kong has not enacted a
  consumer-insurance disclosure statute analogous to UK CIDRA
  2012 / Irish CICA 2019**
* **Insurable interest** — required for life and indemnity
  policies
* **Subrogation + contribution + double-insurance** — common-law
  doctrines
* **For retail consumers**, IA conduct rules (Code of Conduct
  for Insurance Intermediaries) + GL25 (Guideline on Offering
  of Gifts) substitute via licensing conditions for some
  consumer-protection objectives

### 3.3 Implications for Cyrenza outputs

The `system-reviewer-insurance` HK checklist requires:

* Citation of Hong Kong Court of Final Appeal / Court of
  Appeal / Court of First Instance authorities where contract
  analysis is offered
* English authorities citable as persuasive (post-1997) or
  binding (pre-1997 still applicable subject to Basic Law
  Article 8 + 19)
* Recognition that Insurance Ordinance is operationally focused
  (licensing + capital + conduct) rather than substantive
  contract law

---

## 4. Conduct + Claims Framework

### 4.1 IA Code of Conduct for Insurance Intermediaries

The Code is a **statutory code** issued under Section 95
Insurance Ordinance:

* **General Principles** — honesty + integrity + diligence;
  conflicts of interest; client's best interests
* **Suitability** — Financial Needs Analysis + Risk Profile
  Questionnaire for long-term insurance with savings element
* **Disclosure + transparency** — fees, commissions, product
  features
* **Complaints handling**

Breach of the Code is a ground for IA disciplinary action
(reprimand, fine, suspension, revocation).

### 4.2 ICB — Insurance Complaints Bureau

* Voluntary ADR scheme; member insurers comprise the substantial
  majority of HK insurance market
* Two tracks:
  * **Insurance Claims Complaints Panel** — claims-related
    disputes for personal lines + retail
  * **Insurance Agents Disciplinary Adjudication Panel** —
    historical (pre-2019); now subsumed by IA direct regulation
* Decisions binding on insurer up to HKD 1.2M (claims)
* Consumer remains free to litigate

### 4.3 No US-style bad-faith damages

Hong Kong does not have a US-style statutory bad-faith damages
regime. Remedies for late or improper claims handling include:

* Damages for breach of contract
* Common-law breach of utmost good faith (limited remedies)
* IA administrative enforcement under Code of Conduct
* ICB determinations (where insurer is member)

### 4.4 IA Guidelines on conduct

* **GL15 (Guideline on Underwriting Long-Term Insurance Business
  including Class C Business)** — investment-linked +
  unit-linked product underwriting
* **GL25 (Guideline on Offering of Gifts)** — sales conduct
* **GL26 (Guideline on the "Cooling-off" Period)** — 21-day
  cooling-off for long-term policies

---

## 5. AML for Hong Kong Insurance

### 5.1 Scope

The **Anti-Money Laundering and Counter-Terrorist Financing
Ordinance (Cap. 615)** applies to:

* **Authorised insurers** carrying on long-term business
* **Licensed insurance broker companies + agencies** dealing
  with long-term business
* General insurance is generally **out of scope** under AMLO
  Schedule 1, but firm-wide controls may extend coverage

### 5.2 CDD + EDD

* Customer Due Diligence under AMLO Section 19 + Schedule 2
* Risk-Based Approach
* Enhanced Due Diligence for PEPs and high-risk countries
* Suspicious Transaction Reports to **Joint Financial
  Intelligence Unit (JFIU)**

### 5.3 IA Guideline on AML/CTF — GL3

* **GL3 (Guideline on Anti-Money Laundering and Counter-
  Terrorist Financing)** — IA interpretation of AMLO
  obligations for authorised insurers + brokers

### 5.4 Cyrenza contribution

Cyrenza supports insurer KYC + sanctions screening + EDD via
structured agents; STR escalation remains the firm's MLRO
decision.

### 5.5 Retention

5-year retention of CDD + transaction records under AMLO.

---

## 6. AI Governance — HK Framework + EU AI Act
   Extraterritoriality

### 6.1 Hong Kong AI policy landscape

Hong Kong does not yet have a comprehensive statutory AI Act.
Key instruments include:

* **PCPD Guidance on Ethical Development and Use of Artificial
  Intelligence (2021, refreshed 2024)** — privacy-focused AI
  governance
* **Innovation, Technology and Industry Bureau policy
  statement on AI (2024)** — Government direction
* **HKMA Generative AI Genie Whitepaper (2024)** — applicable
  by analogy to insurer AI use
* **IA InsurTech sandbox + Facilitation Team** — controlled
  environment for innovation

### 6.2 EU AI Act extraterritoriality

For Hong Kong insurers serving EU residents or with EU branches
/ subsidiaries, EU AI Act Regulation (EU) 2024/1689 may apply:

* **Annex III §5(c)** — risk assessment + pricing in life and
  health insurance — HIGH RISK
* Article 25 (provider obligations)

### 6.3 Cyrenza posture

* **Cyrenza is a GP-AI integrator (Article 25 EU AI Act)** — no
  inherent high-risk classification
* **Deployers** of Cyrenza for life / health risk assessment +
  pricing meet additional duties
* PCPD Ethical AI Guidance alignment documented

### 6.4 PDPO + sensitive data

* **Data Protection Principles (DPP) 1-6** — broad applicability
* **DPP 4 (Security)** — appropriate measures including for
  health, financial information
* **PDPO Section 64 (offence: doxxing)** — relevance for claims
  handlers handling personal data
* **Cross-border transfer (Section 33 PDPO)** — provision
  exists but **never gazetted into operation**; cross-border
  flows currently governed by general DPP framework + client
  contracts

---

## 7. Data Residency + Hosting

### 7.1 Available regions for Hong Kong insurers

* **Hong Kong** — `ap-east-1` (default for HK tenants;
  primary hub)
* **Tokyo** — `ap-northeast-1` (alternative / DR)
* **Singapore** — `ap-southeast-1` (alternative; subject to
  client cross-border consent)

### 7.2 Cross-border transfers

By default, no transfer outside the chosen region. PDPO does
not currently gazette cross-border transfer restrictions but
contractual safeguards are recommended. For US-model-provider
inference, tenant opt-in with privacy assessment.

**Mainland China data flows** — **substantively distinct**
regulatory regime. Hong Kong tenants providing services to
Mainland Chinese policyholders trigger PRC PIPL / DSL / CSL
considerations and the GBA Insurance Connect framework where
applicable. Cyrenza does NOT host data in Mainland China by
default; cross-border to Mainland requires separate analysis.

### 7.3 Insurance-specific data categories

PDPO does not have a separate "special category" tier (unlike
GDPR Article 9), but health, financial, and other sensitive data
attract enhanced controls under DPP 4 and IA conduct
expectations.

---

## 8. Certifications + Audits

* **SOC 2 Type II** — annual independent audit; report under NDA
* **ISO/IEC 27001:2022** — current
* **ISO/IEC 27018:2019** — current (PII in cloud)
* **ISO/IEC 27017:2015** — cloud-services controls
* **ISO 22301:2019** — Business Continuity Management
* **IA GL20 Cybersecurity alignment** — documented attestation
* **IA GL10 Outsourcing alignment** — documented
* **HKMA-IA-SFC tripartite cyber framework alignment** —
  documented
* **TVRA (Threat and Vulnerability Risk Assessment)** — annual
  external + internal
* **PCI-DSS** — for payment-card processing scope (relevant for
  online insurance distribution)

---

## 9. Contractual Provisions

In the Master Service Agreement and DPA for Hong Kong insurers:

1. **Outsourcing agreement compliant with IA GL10 +
   GL14 + IO Section 64ZP** (where applicable):
   * IA right-of-access mirrored
   * Sub-outsourcing notification (30-day)
   * Exit + transition support
   * Material-outsourcing notification template
2. **GL20 cyber-control alignment** — Annex with cyber controls
   + IR SLAs
3. **Audit rights** — annual + ad-hoc on reasonable cause; IA
   right of access mirrored
4. **Data localisation** — default `ap-east-1` (Hong Kong);
   contract commits to chosen region
5. **PDPO DPP 1-6 cooperation** — Cyrenza supports client's
   data-subject rights handling
6. **Termination + portability + handover** — 30-day return /
   deletion window
7. **Insurance** — professional indemnity + cyber + data-breach
   cover at market levels
8. **Liability** — capped at 12 months of fees; uncapped for
   insurance secrecy + personal data breach + wilful misconduct
9. **Cross-border (Mainland China) flows** — addendum required
   if applicable
10. **One Country Two Systems** — explicit designation of Hong
    Kong law as governing law and Hong Kong courts (or HKIAC
    arbitration) as forum

---

## 10. Verification Checklist for Outside Insurance Counsel

| # | Verification Item | Status |
|---|---|---|
| 1 | Accuracy of Insurance Ordinance (Cap. 41) references | To verify |
| 2 | 2017 reform / IA establishment framing accurate | To verify |
| 3 | 2019 intermediary regulation transition framing | To verify |
| 4 | HK RBC Pillar-1-in-force / Pillar-2-3-rolling description | To verify |
| 5 | IA Code of Conduct for Insurance Intermediaries (Section 95 IO) | To verify |
| 6 | IA GL10 (Outsourcing) + GL14 (Corporate Governance) alignment | To verify |
| 7 | IA GL20 (Cybersecurity) + GL21 (ERM) alignment | To verify |
| 8 | AMLO (Cap. 615) scope (long-term + intermediaries) accurate | To verify |
| 9 | IA GL3 (AML/CTF) alignment | To verify |
| 10 | ICB Insurance Claims Complaints Panel HKD 1.2M limit currency | To verify |
| 11 | EU AI Act extraterritoriality framing for HK insurers | To verify |
| 12 | PCPD Ethical AI Guidance (2021/2024 refresh) alignment | To verify |
| 13 | PDPO Section 33 cross-border non-gazetting framing accurate | To verify |
| 14 | GBA Insurance Connect framework currency | To verify |
| 15 | Mainland China cross-border flows addendum framing accurate | To verify |

---

## 11. Annexes

### Annex A — Glossary

* **IA** — Insurance Authority (independent regulator since
  26 June 2017)
* **OCI** — Office of the Commissioner of Insurance (predecessor;
  pre-2017)
* **IO** — Insurance Ordinance (Cap. 41)
* **HK RBC** — Hong Kong Risk-Based Capital framework
* **GL3 / GL10 / GL14 / GL15 / GL20 / GL21 / GL25 / GL26** — IA
  Guidelines (numbered)
* **HKFI** — Hong Kong Federation of Insurers (industry body)
* **PIBA / CIB** — Professional Insurance Brokers Association /
  Confederation of Insurance Brokers (pre-2019 SROs; subsumed
  by IA direct regulation)
* **ICB** — Insurance Complaints Bureau (voluntary ADR)
* **AMLO** — Anti-Money Laundering and Counter-Terrorist
  Financing Ordinance (Cap. 615)
* **JFIU** — Joint Financial Intelligence Unit (HK FIU)
* **PDPO** — Personal Data (Privacy) Ordinance (Cap. 486)
* **PCPD** — Privacy Commissioner for Personal Data
* **DPP** — Data Protection Principle
* **GBA** — Greater Bay Area
* **CBIRC** — China Banking and Insurance Regulatory Commission
  (Mainland; succeeded by NFRA in 2023 reorganisation)
* **NFRA** — National Financial Regulatory Administration
  (Mainland; succeeded CBIRC + part of PBOC in 2023)

### Annex B — Distinctive Hong Kong Features

* **One Country Two Systems** — Hong Kong's legal + financial
  regulatory architecture is distinct from Mainland China; pre-
  1997 English law remains a source of authority under Basic Law
  Article 8 + 19
* **2017 IA reform** — independent regulator replacing OCI;
  most significant insurance regulatory reform in decades
* **Reinsurance + international centre** — significant
  reinsurance market presence; Lloyd's HK + major reinsurer
  Asia-Pacific HQs
* **Cross-border with Mainland China** — GBA Insurance Connect
  framework (developing); IA + NFRA cooperation framework
* **InsurTech sandbox + Facilitation Team** — IA innovation
  channel
* **PDPO Section 33 non-gazetting** — distinctive HK feature
  for cross-border data flows; subject to evolving policy

### Annex C — Contacts

* **Cyrenza Privacy Officer** — disclosed in DPA
* **Cyrenza Security Team** — disclosed in MSA
* **Incident Hotline** — 24/7 contact in DPA
* **Insurance Diligence** — `insurance-diligence@cyrenza.com`
* **Privacy** — `privacy@cyrenza.com`

---

**Status:** DRAFT — outside Hong Kong insurance-law counsel review
pending. Verification checklist (15 items) provided in Section 10.

**Date:** May 2026
