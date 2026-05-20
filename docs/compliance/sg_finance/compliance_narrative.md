# Singapore Finance — Compliance Narrative

**Status:** DRAFT — to be reviewed by Singapore-qualified financial-services
counsel (MAS-regulated firm preferred; banking + securities + AML
practice) prior to client distribution.
**Last updated:** May 2026
**Scope:** Cyrenza-platform compliance for Singapore-incorporated or
Singapore-licensed financial-services firms supervised by the Monetary
Authority of Singapore (MAS) — capital-markets-services (CMS) licence
holders; banks (Banking Act licensees); merchant banks; finance
companies; insurers (Insurance Act licensees); fund-management
companies (LFMC + RFMC); REITs and managers; SGX-listed corporates and
their corporate-finance advisers; M&A boutiques; ECM/DCM houses.
**Audience:** Chief Compliance Officer / Money-Laundering Reporting
Officer (MLRO) / Data Protection Officer (DPO) / Chief Risk Officer /
in-house counsel evaluating an AI vendor; external auditor; MAS
supervisor reviewing third-party-risk-management arrangements.

---

## 1. Executive summary

This document narrates Cyrenza's compliance posture for Singapore
financial-services firms operating under MAS supervision. It is the
primary document a firm's CCO / MLRO / SMF-equivalent officer / DPO
uses to assess whether Cyrenza's controls support MAS, SFA, FAA,
Banking Act, Insurance Act, CDSA, PDPA, and TRM-Guidelines obligations.

Cyrenza is a SaaS generative-AI platform with vertical specialisation
across legal, finance, insurance, commercial real estate, residential
real estate, consulting, marketing, and business operations, with 187+
specialist agents.

**Singapore frameworks of reference:**

1. **Securities and Futures Act 2001 (SFA, Cap. 289)** — primary
   securities + capital-markets statute (prospectuses, market conduct,
   licensing, takeovers reference framework)
2. **Companies Act 1967 (Cap. 50)** — corporate law overlay (debt
   prospectuses; schemes of arrangement under Part VII; share buy-back)
3. **Banking Act 1970 (Cap. 19)** + **Banking (Amendment) Act 2020** —
   banking-secrecy regime; Section 47 customer-information duty
4. **Financial Advisers Act 2001 (FAA, Cap. 110)** — financial-advice
   licensing + conduct
5. **Insurance Act 1966 (Cap. 142)** — insurance licensing + conduct
6. **Trust Companies Act 2005 (Cap. 336)** — trust-services regulation
7. **Variable Capital Companies Act 2018** — VCC fund-vehicle framework
8. **Singapore Code on Take-overs and Mergers** — administered by the
   Securities Industry Council (SIC of MAS); modelled on UK City Code
9. **Corruption, Drug Trafficking and Other Serious Crimes
   (Confiscation of Benefits) Act 1992 (CDSA)** — AML framework
10. **Terrorism (Suppression of Financing) Act 2002 (TSFA)** — CTF
    framework
11. **MAS Notice 626** (banks) / **Notice 1014** (merchant banks) /
    **Notice SFA04-N02** (CMS) — AML/CFT requirements
12. **Suspicious Transaction Reporting Office (STRO)** — financial
    intelligence unit; STR submission via STRONG-Hub
13. **Significant Investments Review Act 2024 (SIRA 2024)** — FDI
    screening for designated entities (separate from M&A regime)
14. **Personal Data Protection Act 2012 (PDPA)** + **PDPC Advisory
    Guidelines on Use of Personal Data in AI Systems (March 2024)**
15. **MAS Technology Risk Management Guidelines (TRM 2021, with 2023
    updates)** — technology and cyber-resilience expectations
16. **MAS Guidelines on Outsourcing (revised 2018, updated 2024)** —
    third-party-risk-management framework
17. **MAS Guidelines on Cyber Hygiene (2019, updated 2023)**
18. **Singapore Model AI Governance Framework (2nd ed. 2020) +
    Veritas Toolkit + AI Verify (2023, with Generative-AI Companion
    2024)** — voluntary AI-governance framework jointly issued by
    IMDA + MAS + PDPC
19. **Multi-Tier Cloud Security Standard (MTCS SS 584:2020)** — IMDA
    cloud-certification scheme

---

## 2. Regulatory framework (MAS + sectoral statutes)

### 2.1 MAS as integrated regulator

The **Monetary Authority of Singapore (MAS)** is the integrated
financial-services regulator, combining central-bank, prudential, and
conduct mandates across all financial sectors:

* Banking + merchant banking + finance companies (Banking Act,
  Finance Companies Act)
* Capital markets — securities, futures, fund management, custodial
  services (SFA Part IV CMS-licence regime)
* Insurance (Insurance Act)
* Financial advisers + insurance intermediaries (FAA)
* Payment services (Payment Services Act 2019)
* Trust companies (Trust Companies Act)
* AML/CFT supervision across all licensees

There is no separate prudential regulator (no PRA-equivalent split).
SGX RegCo is front-line listing regulator with MAS oversight.

### 2.2 Cyrenza's regulatory posture

Cyrenza is **not** a CMS-licensee, bank, merchant bank, finance company,
insurer, or financial adviser under any Singapore statute. The
regulated entity remains the firm-customer.

**MAS Outsourcing Guidelines — third-party-risk-management
implications:**

1. **Outsourcing classification** — firm-side assessment is required
   to determine whether Cyrenza usage constitutes "material
   outsourcing" under the MAS Guidelines on Outsourcing. Material
   outsourcing triggers enhanced due-diligence + ongoing monitoring +
   board approval + MAS notification of material outsourcing
   arrangements.
2. **Outsourcing register** — institutions must maintain a register
   of all outsourcing arrangements (material and non-material).
   Cyrenza supplies a register-entry template (vendor name, services,
   data-processing scope, material/non-material classification, exit
   plan, BCM testing).
3. **Sub-outsourcing notification** — material sub-contracting
   changes notified in advance. Cyrenza's DPA contains advance-notice
   provisions for foundation-model-provider changes.
4. **Audit access** — institution + MAS audit rights are contractually
   embedded; on-site audit + remote audit + pooled audit options.
5. **Exit + business-continuity** — documented exit plan; data
   portability in standard formats (DOCX, XLSX, JSON, CSV); 30-day
   restitution window.

### 2.3 MAS expectations for AI use in financial services

MAS has issued specific AI-supervision guidance:

* **FEAT Principles (2018)** — Fairness, Ethics, Accountability,
  Transparency principles for AI/data analytics use
* **Veritas Toolkit (2020-2024)** — open-source assessment
  methodology covering FEAT (jointly published with industry
  consortium led by MAS)
* **AI Verify (2023)** — IMDA + AI Verify Foundation testing
  framework with Generative-AI Companion (2024)
* **MAS Information Paper on AI Model Risk Management (December
  2024)** — sets supervisory expectations for AI/ML model risk:
  governance, lifecycle controls, data quality, validation,
  monitoring, third-party AI

Cyrenza supports these expectations through:
* **Provenance markers** (PROV / WEB / FACT / CONSULT) on every
  factual claim — enabling explainability + auditability
* **Reviewer agents** — industry-specialised editorial review on
  every artifact, with `review_status` recorded per output
* **Audit logs** — tool invocations, model calls, artifact
  generations stored with tenant + user attribution
* **Human-in-the-loop default** — no fully automated
  customer-facing decisions; outputs require institution review
* **Model-risk documentation** — tier registry, fallback chains,
  circuit-breaker telemetry available under NDA

---

## 3. Market-conduct compliance (SFA Part XII + insider trading)

### 3.1 SFA market-conduct framework

Under the SFA, market-conduct offences apply to dealings in capital-
markets products:

* **Section 197 SFA** — false trading and market rigging
* **Section 198-199 SFA** — false or misleading statements
* **Section 218 SFA** — insider trading prohibition (possession-based,
  with the connected-person presumption in Section 218(2))
* **Section 219 SFA** — communicating inside information (tipping)
* **Sections 235-238 SFA** — short-selling disclosure
* **Section 137A SFA** — substantial-shareholder notifications (5%+
  initial; 1% incremental; T+2 business days)
* **MAS investigation + enforcement** — civil-penalty regime under
  Section 232 SFA (no need for criminal proof); criminal penalties
  up to S$250,000 + 7 years imprisonment

### 3.2 Inside-information handling within Cyrenza

For Cyrenza usage on M&A advisory, IPO sponsorship, takeover defence,
sensitive ECM/DCM mandates, the SFA insider-trading framework
(Section 218) applies.

Cyrenza supports compliance through:

* **Multi-tenant isolation** — PostgreSQL row-level security +
  Weaviate per-tenant isolation + per-tenant encryption keys
* **Matter-level isolation (information barriers / Chinese walls)** —
  within a single tenant, separate matter spaces for sell-side vs
  buy-side teams; underwriter vs research; M&A vs financing
* **Audit-log immutability** — every cross-matter access recorded in
  immutable activity log
* **Insider-list support** — tenant administrators can mark a matter
  as inside-information-bearing; access is logged for inclusion in
  the firm's Section 218 insider list
* **Closed-period awareness** — MD&A drafting agents flag closed
  periods around results announcements

### 3.3 Continuous-disclosure obligation (Listing Rule 703)

For SGX-listed corporate clients, **LR 703** requires immediate
disclosure of material price-sensitive information. Cyrenza's drafting
agents for results announcements, prospectuses, ad-hoc disclosures,
and trading-halt notifications support compliance with the immediacy
+ accuracy + completeness standard. The firm-customer remains
responsible for the disclosure decision; Cyrenza assists drafting and
review.

---

## 4. AML compliance (CDSA + TSFA + MAS Notices)

### 4.1 Scope for financial institutions

Singapore financial institutions are subject to AML/CFT obligations
under the **CDSA** + **TSFA** + sectoral MAS Notices:

* **MAS Notice 626** — Banks
* **MAS Notice 1014** — Merchant Banks
* **MAS Notice SFA04-N02** — CMS-licensees
* **MAS Notice FAA-N06** — Financial Advisers
* **MAS Notice 314** — Insurers
* **MAS Notice TCA-N03** — Trust Companies

Core requirements:

* Customer due diligence (CDD) — identification + verification + UBO
  identification (25%+ ownership threshold)
* Risk-based approach — country, customer, product, channel risk
* Enhanced due diligence (EDD) for higher-risk relationships,
  PEPs, correspondent banking, technology-based remote onboarding
* Simplified due diligence (SDD) for lower-risk relationships
* Suspicious transaction report (STR) filing to STRO (under Section
  39 CDSA / Section 8 TSFA) via STRONG-Hub electronic portal
* Internal AML programmes — risk assessment, policies, training,
  audit, named MLRO
* Record-keeping: **5 years** from end of business relationship or
  completion of transaction (Section 37 CDSA)

### 4.2 Cyrenza contribution to AML compliance

* **KYC drafting + review** — `legal-client-onboarding` and
  `finance-client-onboarding` agents produce structured KYC files
  with PEP screen, sanctions screen (UN, EU, US OFAC, MAS-designated
  list), adverse-media checks
* **Risk-rating templates** — country / customer / product /
  channel-based risk score with documented rationale
* **Audit trail** — every CDD action logged with timestamp +
  reviewer
* **Sanctions feed integration** (optional) — UN consolidated, EU
  consolidated, OFAC SDN, MAS lists

**Important:** Cyrenza does **not** replace MLRO judgement on
suspicion. STR filing to STRO remains the MLRO's decision under the
firm's internal escalation process.

### 4.3 AML data retention

Cyrenza configures default 5-year retention for KYC files + CDD
documents + STR drafts, with deletion-block on retention-locked
records. Tenant administrators may extend retention for matters under
investigation.

---

## 5. Takeover regime — Singapore Code on Take-overs and Mergers

For SGX-listed-target M&A, the **Singapore Code on Take-overs and
Mergers** (administered by the Securities Industry Council (SIC) of
MAS) governs:

* **Rule 14 mandatory offer** — triggered at 30% control acquisition
  (Rule 14.1) or 1% creep above 30% in a 6-month period (Rule 14.2)
* **Possible-Offer Statement** — 28-day "put up or shut up" clock
  (Rule 3.1)
* **Concert-party detection** — Rule 1.4 + chain principle
* **Equality-of-treatment principle** — Rule 9
* **Frustrating-action prohibition** — Rule 5 (target-board action
  during offer period)
* **Compulsory acquisition** — Section 215 Companies Act (90%
  threshold)
* **Schemes of arrangement** — Part VII Companies Act alternative

Cyrenza supports takeover workflows via:
* `system-reviewer-finance-ma` (Singapore-jurisdiction overlay) for
  bid documents, offer announcements, fairness opinions, IFA letters
* Drafting templates aligned with Code formatting expectations
* Information-barrier mechanisms for sell-side advisory teams

---

## 6. AI governance (Singapore Model AI Governance + AI Verify)

### 6.1 Singapore voluntary AI-governance framework

Singapore has chosen a **principles-based + voluntary-tooling**
approach rather than EU-style hard-law obligations:

* **Model AI Governance Framework (2nd Edition, 2020)** — 11
  principles (internal governance, risk-based decision-making,
  operations management, stakeholder communications)
* **Implementation + Self-Assessment Guide for Organisations (ISAGO)**
* **Compendium of Use Cases** (annual updates)
* **Generative AI Model Governance Framework (May 2024)** — 9
  dimensions specific to gen-AI: accountability, data, trusted
  development + deployment, incident reporting, testing + assurance,
  security, content provenance, safety + alignment R&D, AI for public
  good
* **AI Verify** — open-source testing + governance toolkit (with
  Generative-AI Companion 2024)
* **Veritas Initiative** (MAS + industry) — FEAT toolkit specifically
  for financial-sector AI

### 6.2 MAS supervisory expectations (sector-specific)

* **MAS Information Paper on AI Model Risk Management (December
  2024)** — sector-specific overlay; covers:
  * Governance + accountability
  * AI model lifecycle (development, validation, deployment,
    monitoring, retirement)
  * Data quality + lineage
  * Third-party AI (key Cyrenza-relevant section)
  * Incident management + reporting

### 6.3 Cyrenza alignment

Cyrenza supports tenant alignment with the MAS AI Model Risk
Management expectations:
* **Inventory + classification** — model registry with tier system
  (basic / standard / advanced / expert / frontier) and fallback
  chains
* **Data lineage** — provenance markers persist source-document IDs
  + chunk IDs through artifact generation
* **Validation evidence** — eval harness (`eval/`) runs weekly
  per-agent prompt suites with judge scoring
* **Monitoring** — Prometheus metrics for tool duration, model
  fallback frequency, reviewer-failure-class telemetry
* **Incident management** — circuit-breaker + activity-log + DLQ

---

## 7. Data residency + hosting

### 7.1 Available regions for Singapore tenants

* **Singapore** — `asia-southeast1` (Singapore region) is the default
  for Singapore-domiciled tenants
* **Tokyo** — `asia-northeast1` (resilience option for Asia-Pacific)
* **Sydney** — `australia-southeast1` (alternative regional option)
* **Singapore + secondary Asia-Pacific region** — high-availability
  configuration

### 7.2 Cross-border data transfers under the PDPA

The PDPA permits cross-border transfer of personal data only where
the transferring organisation provides a standard of protection
comparable to the PDPA (PDPA Section 26 + PDP Regulations 2014). By
default, Cyrenza tenants in Singapore process data within
Singapore-region infrastructure.

For LLM inference: foundation-model providers (Anthropic, OpenAI,
Google) operate primarily from US regions. Cross-border inference
requires:
* Tenant opt-in via the `cross_border_inference_consent` flag
* Documented TIA (Transfer Impact Assessment) referencing PDPA
  Section 26 + PDPC Advisory Guidelines (Chapter 7 — Transfer
  Limitation Obligation)
* SCC-equivalent contractual clauses with model providers
  (data-processing agreements; no training on tenant data;
  no retention beyond inference window)

### 7.3 MAS Outsourcing Guidelines + cloud concentration risk

* **MAS Guidelines on Outsourcing** + **TRM 2021** require board-
  approved cloud strategy; concentration risk assessed for
  cross-border cloud arrangements
* Cyrenza supports multi-cloud architecture (Google Cloud + AWS +
  Azure where required by tenant)
* Exit strategy + data-portability commitment in DPA

### 7.4 MTCS SS 584:2020

The **Multi-Tier Cloud Security Standard SS 584:2020** is the IMDA-
sponsored Singapore cloud-security standard with three tiers (Levels
1, 2, 3). Cyrenza targets **MTCS Level 3** certification (highest
tier — appropriate for regulated financial-services workloads) by
2027.

---

## 8. Certifications + audits

* **SOC 2 Type II** — annual audit; report under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **MTCS SS 584:2020 Level 3** — target certification 2027 (critical
  for MAS-regulated firms — currently in gap-assessment)
* **OSPAR (Outsourced Service Provider Audit Report) — ABS Guidelines
  on Control Objectives and Procedures for OSPs** — target 2026 H2
  (specifically for MAS-regulated outsourcing)
* **MAS TRM Guidelines** — gap-assessment complete; remediation
  roadmap documented
* **PCI-DSS** — N/A (no card-data processing)
* **PDPA Data Protection Trustmark (DPTM)** — under consideration

---

## 9. Contractual provisions (Master Services Agreement)

The Cyrenza MSA for MAS-regulated firms includes:

1. **Outsourcing-grade contractual terms** aligned with MAS
   Guidelines on Outsourcing, including:
   * MAS access rights (audit + records access on supervisory request)
   * Subcontracting (sub-outsourcing) advance notification
   * Audit rights — annual customer + ad-hoc supervisory
   * Information security + business-continuity obligations
   * Termination + exit-plan with data-portability commitment
2. **MAS notification support** — institution remains responsible for
   notifying MAS of material outsourcing (Annex 2 of Outsourcing
   Guidelines); Cyrenza provides notification-pack template
3. **Banking secrecy + Section 47 Banking Act** — confidentiality
   obligations; no disclosure of customer information to third parties
   without permitted-disclosure exception
4. **PDPA controller-processor terms** — Cyrenza acts as data
   intermediary (processor) under PDPA; institution remains the
   organisation responsible for compliance
5. **Termination + reversibility** — 30 days post-termination data
   restitution + secure deletion certificate
6. **Insurance** — professional indemnity + cyber + data-breach
   coverage at market-appropriate limits
7. **Liability** — capped at 12 months of fees; uncapped for breach
   of confidentiality + personal-data breach + wilful misconduct

---

## 10. Verification checklist (for outside-counsel review)

| # | Check item | Status |
|---|---|---|
| 1 | Accuracy of SFA / Companies Act / Banking Act / Insurance Act citations | To verify |
| 2 | Alignment with current MAS Outsourcing Guidelines (2018, updated 2024) | To verify |
| 3 | Alignment with MAS TRM 2021 (with 2023 updates) | To verify |
| 4 | Adequacy of outsourcing classification analysis (material vs non-material) | To verify |
| 5 | Alignment with MAS Notice 626 / 1014 / SFA04-N02 / FAA-N06 / 314 / TCA-N03 (AML) | To verify |
| 6 | CDSA + TSFA accuracy (5-year retention, STR via STRONG-Hub) | To verify |
| 7 | Singapore Code on Take-overs and Mergers reference accuracy (Rule 14 mandatory offer; 28-day PUSU) | To verify |
| 8 | MAS Information Paper on AI Model Risk Management (Dec 2024) coverage | To verify |
| 9 | Section 47 Banking Act + Section 218 SFA inside-information handling | To verify |
| 10 | Information-barrier mechanisms across multi-matter mandates | To verify |
| 11 | PDPA cross-border transfer (Section 26 + Chapter 7 PDPC Guidelines) | To verify |
| 12 | SIRA 2024 application to Cyrenza-supported FDI workflows | To verify |
| 13 | MTCS SS 584:2020 Level 3 target + OSPAR roadmap appropriateness | To verify |
| 14 | MSA liability + insurance + reversibility provisions | To verify |
| 15 | PDPA Advisory Guidelines on Use of Personal Data in AI Systems (March 2024) alignment | To verify |

---

## 11. Annexes

### Annex A — Glossary

* **MAS** — Monetary Authority of Singapore
* **SFA** — Securities and Futures Act 2001 (Cap. 289)
* **FAA** — Financial Advisers Act 2001 (Cap. 110)
* **CMS** — Capital Markets Services (licence under SFA Part IV)
* **LFMC / RFMC** — Licensed / Registered Fund-Management Company
* **VCC** — Variable Capital Company
* **SIC** — Securities Industry Council (administers Singapore Code
  on Take-overs and Mergers)
* **SGX RegCo** — Singapore Exchange Regulation
* **CDSA** — Corruption, Drug Trafficking and Other Serious Crimes
  (Confiscation of Benefits) Act 1992
* **TSFA** — Terrorism (Suppression of Financing) Act 2002
* **STRO** — Suspicious Transaction Reporting Office (FIU)
* **STR** — Suspicious Transaction Report
* **MLRO** — Money-Laundering Reporting Officer
* **PDPA** — Personal Data Protection Act 2012
* **PDPC** — Personal Data Protection Commission
* **TRM** — MAS Technology Risk Management Guidelines
* **OSPAR** — Outsourced Service Provider Audit Report
* **ABS** — Association of Banks in Singapore
* **MTCS** — Multi-Tier Cloud Security Standard (IMDA SS 584:2020)
* **FEAT** — Fairness, Ethics, Accountability, Transparency
* **SIRA 2024** — Significant Investments Review Act 2024
* **DPA** — Data Processing Agreement
* **TIA** — Transfer Impact Assessment
* **DPTM** — Data Protection Trustmark

### Annex B — Coordinates

* **Cyrenza DPO** — communicated in DPA
* **Cyrenza Security Operations** — communicated in MSA
* **Incident hotline** (24/7) — communicated in DPA
* **Singapore-region operations contact** — communicated in MSA

---

**Status:** DRAFT — outside-counsel review pending. Verification
checklist (15 items) provided in Section 10.

**Last updated:** May 2026
