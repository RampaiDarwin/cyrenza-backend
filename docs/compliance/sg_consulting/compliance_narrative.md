# Cyrenza — Compliance Pack for Singapore Consulting Service Providers (Strategy, Management, Audit, Tax and IT Advisory)

**Status:** DRAFT (to be reviewed by Singapore advocate and solicitor
specialised in professional regulation + data protection + financial-
sector outsourcing before distribution to clients)
**Draft date:** May 2026
**Scope:** Cyrenza platform compliance for Singapore consulting
service providers — strategy and management consultancies (MBB-style
and specialised boutiques); chartered / public accounting firms
regulated by ACRA and the Institute of Singapore Chartered Accountants
(ISCA); statutory auditors approved under the Accountants Act 2004;
law-practice entities regulated by the Legal Services Regulatory
Authority (LSRA) of the Ministry of Law and the Law Society of
Singapore; tax-advisory firms (SCTP / SIATP); engineering and
infrastructure consultants registered with the Professional Engineers
Board (PEB) and the Institution of Engineers Singapore (IES);
HR-advisory and IT consultancies; and public-sector consultants
engaged with Singapore government agencies and statutory boards
**Audience:** Managing Partner / CEO / CISO / DPO / Compliance Officer
of the consulting firm; in-house counsel evaluating AI solutions;
external regulator (ACRA, ISCA, Law Society of Singapore, MAS for
financial-sector outsourcing, PDPC); GeBIZ procurement officer

---

## 1. Executive Summary

This document describes Cyrenza's compliance posture against the
regulatory, professional-conduct and contractual obligations that
apply to Singapore consulting service providers using an AI platform
to produce professional deliverables for clients and contracting
authorities.

Cyrenza provides a SaaS generative-AI platform with industry-specific
specialisation (Legal, Finance, Insurance, Commercial Real Estate,
Residential Real Estate, Consulting, Marketing, Business Operations)
across 187+ specialist agents. The Consulting specialisation covers,
among other deliverables, strategy memoranda, market-entry analyses,
due-diligence reports, restructuring opinions, post-merger integration
plans, public-sector advisory studies, regulatory-impact assessments,
and tax / audit working papers.

**Regulatory and professional reference frameworks:**

1. **Legal Profession Act 1966 (LPA, as amended through 2024)** —
   reserved legal-services framework for Singapore advocates and
   solicitors; Law Society of Singapore disciplinary jurisdiction;
   the Singapore equivalent of UPL (unauthorised practice of law);
   sections 32–33 LPA on unauthorised practice
2. **Legal Services Regulatory Authority (LSRA) regulations** under
   the Ministry of Law — registration of foreign-law entities,
   formal-law alliances, joint-law ventures, qualifying foreign-law
   practices and licensed foreign-law practices
3. **Accountants Act 2004 (as amended through 2023)** + **ACRA
   public-accountant registration framework** — reserved scope for
   audit work; ACRA Practice Monitoring; ISCA Code of Professional
   Conduct and Ethics
4. **Companies Act 1967 (as amended)** — corporate-law framework
   relevant to corporate-advisory work; Part VI (financial statements)
   for audit-adjacent advice
5. **Personal Data Protection Act 2012 (PDPA, including 2020 and
   2021 amendments)** — PDPC supervision; mandatory data-breach
   notification (since 1 February 2021); Do Not Call provisions
6. **Corruption, Drug Trafficking and Other Serious Crimes
   (Confiscation of Benefits) Act 1992 (CDSA, as amended)** — AML
   regime applicable to legal practitioners, public accountants,
   accountants performing certain services, corporate service
   providers
7. **Prevention of Corruption Act 1960 (as amended)** — anti-bribery
   regime; CPIB enforcement; broad extraterritorial reach (section 37)
8. **MAS Notice 658 — Notice on Outsourcing (Banks)** + **MAS
   Guidelines on Outsourcing (revised October 2018, updates 2024)** +
   **MAS Notice on Cyber Hygiene (2019)** + **MAS TRM Guidelines
   (2021)** — for consulting represented as material outsourcing for
   MAS-regulated financial institutions
9. **Cybersecurity Act 2018** — Critical Information Infrastructure
   (CII) provisions; for consulting touching CII operators
10. **Singapore Model AI Governance Framework (revised 2024)** +
    **AI Verify Foundation (2023+)** + **Generative AI Model
    Governance Framework (2024)** — voluntary but increasingly
    expected by MAS and IMDA
11. **Public Sector (Governance) Act 2018** + **Government
    Procurement Act 1997** + **GeBIZ procurement framework** — for
    Singapore-government and statutory-board mandates
12. **Foreign Interference (Countermeasures) Act 2021 (FICA)** —
    for politically significant entities and consulting on
    influence campaigns

---

## 2. Professional-Services Regulatory Framework

### 2.1 Reserved Practice and Unauthorised Practice (UPL Equivalents)

Three reserved-practice frameworks apply to Singapore consulting
firms:

**(a) Reserved legal services — Legal Profession Act 1966**

Section 33 LPA 1966 makes it an offence for any unauthorised person
to act as an advocate or solicitor or to do any act in the capacity
of an advocate or solicitor. Section 32 LPA reserves legal services
to advocates and solicitors with a current Practising Certificate
issued by the Law Society. Foreign-law work in permitted areas may
be undertaken by registered foreign-law practices, qualifying foreign-
law practices, licensed foreign-law practices and registered foreign
lawyers.

Penalty under section 33: fine up to SGD 50,000 and / or imprisonment
up to 6 months (and SGD 100,000 / 12 months for repeat offences).

**(b) Reserved audit work — Accountants Act 2004**

Statutory audits of Singapore companies are reserved to public
accountants approved by ACRA and registered under the Accountants
Act 2004. Holding out as a public accountant without ACRA approval
is an offence.

For listed-issuer audits, additional ACRA Practice Monitoring +
SGX-specific independence requirements apply.

**(c) Tax-agent recognition — IRAS**

Tax representation before IRAS is open to a wider profile (the
Accredited Tax Practitioner / Accredited Tax Advisor scheme of the
Singapore Chartered Tax Professionals (SCTP) is voluntary credentialing).
Practitioners holding out as Accredited Tax Advisors must comply with
the SCTP Code of Professional Conduct and Ethics.

**Implications for Cyrenza deployment:**

Cyrenza is NOT an advocate, public accountant or law practice.
Cyrenza is a tool that supports the regulated professional in
producing professional work product. Professional-conduct
responsibility for the content, quality and suitability of any
deliverable remains with the responsible professional.

* Default disclaimer: "Produced with Cyrenza AI assistance; final
  professional judgment and responsibility rest with the engaged
  professional / firm partner"
* Reviewer agents flag output that touches a reserved area (e.g.
  "This statement contains a concrete legal qualification — Singapore
  advocate review required" or "This statement contains a tax
  position — ATA / ATP review required")
* For non-regulated management consultancies, explicit guardrails
  prevent AI-generated output from constituting reserved legal
  services under section 32 LPA

### 2.2 Confidentiality + Legal Professional Privilege

Advocates and solicitors are subject to strict confidentiality under
the Professional Conduct Rules 2015 (rule 6); Singapore recognises
both legal-advice privilege and litigation privilege under Evidence
Act sections 128 and 131.

Public accountants are subject to confidentiality under the ISCA
Code of Professional Conduct and Ethics (section 114).

**Cyrenza confidentiality mechanisms:**

* **Multi-tenant isolation** (PostgreSQL Row-Level Security +
  Weaviate per-tenant isolation + per-tenant encryption at-rest
  and in-transit)
* **Matter-level isolation** within the same tenant — separation by
  client and engagement
* **Sub-processors (LLM providers) contractually bound** — DPA with
  enhanced confidentiality clauses; express prohibition on use of
  tenant data for model training
* **Audit logs** with immutable write-once recording of every access
  to client data
* **Information Barriers (Chinese walls)** between audit and advisory
  teams within the same tenant — critical for hybrid ACRA-regulated
  firms

### 2.3 Independence (ACRA + ISCA)

Public accountants performing statutory audits are subject to
independence requirements under the ACRA Audit Quality Indicators
Disclosure Framework, the ISCA Code section 290 (Independence —
Audit and Review Engagements) and SGX listing rules:

* Restriction of certain non-audit services
* Audit-engagement-partner rotation
* Long-association safeguards
* Audit-committee approval workflows for non-prohibited NAS

Cyrenza supports independence by:

* **Engagement classification** (statutory audit / permitted NAS /
  prohibited NAS / out-of-scope) at engagement level
* **Reviewer agents** flag statements that may trigger an independence
  conflict for an audit client
* **Information Barriers** between audit and advisory teams within
  the same tenant

---

## 3. Client Engagement + Scope-of-Work Compliance

### 3.1 Engagement Acceptance under Professional Codes

Mandatory acceptance checks:

* Competence + capacity
* Independence (especially for ACRA-regulated audit work)
* Conflict-of-interest screening (existing clients, opposing parties)
* AML risk assessment under CDSA + sectoral AML regulations
* Public-procurement eligibility (GeBIZ) for Singapore-government
  mandates
* MAS Outsourcing Guidelines material-outsourcing test for
  financial-institution mandates

Cyrenza provides:

* Standardised engagement-acceptance workflows aligned with the
  Professional Conduct Rules + ISCA Code
* Conflict-screening tool against tenant's existing client list
* Engagement-letter templates compatible with Legal Profession Act
  and ISCA-approved standards

### 3.2 Engagement Letter (Letter of Engagement)

Mandatory contents:

* Scope of work (deliverables, exclusions)
* Fee basis (fixed / time-and-materials / value-based)
* Liability limitation (Professional Conduct Rules + Unfair Contract
  Terms Act constraints; for non-regulated consultancies, market
  practice caps at 12 months of fees subject to carve-outs)
* Confidentiality and IT-security undertakings
* Sub-processor flow-down for AI processing of client data
* Termination, complaints procedure (Law Society of Singapore for
  legal practitioners) and dispute resolution
* MAS-Outsourcing-Guidelines-required clauses where applicable
  (audit access, sub-processor consent, business continuity, data
  segregation)

Cyrenza tool `consulting-engagement-letter-builder` generates
LPA / ISCA-compliant letters with standard liability limitations and
AI-disclosure clauses.

### 3.3 Scope-Drift Control

Cyrenza mechanisms:

* Engagement scope held in `engagement_metadata` schema
* Reviewer agents flag output that exceeds the documented scope
* Change-order workflow with client sign-off required for scope
  expansion before extra-scope deliverables proceed

---

## 4. Confidentiality + Client-Data Handling

### 4.1 Three Layers of Confidentiality

1. **Common-law confidentiality + LPP** — for advocate / solicitor
   mandates; legal-advice privilege under Evidence Act section 128;
   litigation privilege under section 131
2. **Professional-code confidentiality** — ISCA Code section 114,
   Professional Conduct Rules rule 6
3. **Statutory data protection** — PDPA 2012 for personal data;
   common-law breach of confidence + the Trade Secrets framework
   (no codified Trade Secrets Act; protection arises through common
   law and contractual NDAs)

### 4.2 Trade Secrets and Confidential Information

Singapore protects trade secrets through common-law breach of confidence
(Coco v AN Clark) + contractual NDAs + Computer Misuse Act 1993 for
unauthorised access. Holding client confidential information on an
AI platform requires technically and organisationally reasonable
safeguards.

Cyrenza measures:

* Encryption at-rest (AES-256) + in-transit (TLS 1.3)
* Tenant isolation at DB and vector-store level
* RBAC + ABAC with least-privilege
* Audit logs of all access (forensic traceability)
* SOC 2 Type II + ISO 27001:2022 + ISO 27018:2019 external attestations
* MAS-OSPAR (Outsourced Service Provider Audit Report) target

### 4.3 Client-Data Lifecycle

* **Capture** — via Vault (upload, connector sync, conversation);
  each data point classified (public / internal / confidential /
  highly confidential)
* **Storage** — within the tenant perimeter; Singapore (`ap-
  southeast-1`) is the default
* **Processing** — by licensed LLM providers under the DPA; no model
  training reuse
* **Retention** — configurable per matter; default 7 years for ACRA /
  audit / tax records; 6 years for legal matters
* **Deletion** — automatic at expiry; earlier on data subject request
  where no overriding retention obligation under PDPA + ACRA + IRAS
  rules

---

## 5. AML for Consulting Firms

### 5.1 Designated-Person / Reporting-Entity Status

Under the Corruption, Drug Trafficking and Other Serious Crimes
(Confiscation of Benefits) Act 1992 (CDSA) and sectoral AML
regulations, the following consulting profiles are reporting entities:

* **Legal practitioners** (Legal Profession (Prevention of Money
  Laundering and Financing of Terrorism) Rules 2015) — when carrying
  out designated activities (acting in real-estate transactions,
  managing client money, organising contributions for the formation,
  operation or management of companies, or buying / selling a
  business entity)
* **Public accountants** (ACRA AML Guidelines on prevention of money
  laundering / financing of terrorism applicable to professional
  accountants, 2014, updated)
* **Corporate service providers** (Corporate Service Providers Act
  2024, in force from 9 June 2025) — registration with ACRA + AML
  obligations
* **Tax advisers** (sectoral guidance via SCTP)

Pure management / strategy consultancies WITHOUT activity in any of
the categories above are not reporting entities; they are
nevertheless subject to general anti-bribery obligations under PCA
1960 and may be brought into scope when their work touches accountancy,
audit, transactional or corporate-services advisory.

Supervision: ACRA (public accountants, corporate service providers);
Law Society of Singapore (legal practitioners); MAS (financial-
institution AML); STRO (Suspicious Transaction Reporting Office).

### 5.2 Reporting-Entity Obligations

* Customer Due Diligence (CDD) — sectoral rules
* Enhanced Due Diligence for high-risk: PEPs, high-risk jurisdictions
  on the FATF black/grey list
* Internal AML policies, controls and procedures; designated MLRO
* Suspicious Transaction Reports (STRs) to STRO under section 39
  CDSA — mandatory within 15 business days
* Record retention 5 years (sectoral)

### 5.3 Cyrenza Contribution

* `consulting-client-onboarding` agent generates a structured KYC
  file with PEP-list checks, EU / UN / OFAC / MAS sanctions screening
* Risk-tagging with audit trail
* Reviewer flags transaction patterns warranting STR — final STR
  decision rests with the firm's MLRO

---

## 6. Anti-Corruption + Anti-Bribery

### 6.1 Legal Framework

* **Prevention of Corruption Act 1960** — broad bribery offence for
  public and private sector; section 37 extraterritorial application
  to Singapore citizens / residents anywhere in the world
* **Penal Code 1871 sections 161–165** — public-servant corruption
* **CDSA 1992** — money-laundering of corruption proceeds
* **US FCPA** — for Singapore firms with US subsidiaries / NYSE
  listings
* **UK Bribery Act 2010 (extraterritorial)** — for Singapore firms
  carrying on part of their business in the UK
* **Singapore-administered FATF and OECD anti-corruption commitments**

### 6.2 Consulting-Specific Risks

Consulting firms are particularly exposed to:

* Public-sector mandates with Singapore-government and
  statutory-board clients (CPIB ZERO-tolerance)
* International engagements — exposure to local corruption laws
  (FCPA, UK Bribery, China Anti-Unfair-Competition Law)
* Introducer / referral fees and commercial-agent arrangements
* Hospitality, gifts, travel and entertainment (CPIB has a
  zero-tolerance posture on government-official gifts)

### 6.3 Cyrenza Support

* Compliance-programme templates aligned with the PCA 1960 corporate
  culpability and CPIB enforcement priorities
* `consulting-anti-corruption-due-diligence` agent for third-party
  screening
* Reviewer agent flags output suggesting suspicious payment patterns
  (sham commissions, off-book arrangements)
* Audit trail of all recommendations made within the engagement —
  forensically defensible

---

## 7. Data Protection (PDPA 2012 + 2020/2021 amendments)

### 7.1 Role in the PDPA Architecture

* The consulting firm is typically a **data intermediary** (PDPA's
  equivalent of a processor) for personal data of its clients —
  for example HR data in an HR restructuring engagement, customer
  files in a customer-analytics engagement
* Where the consulting firm sets its own purpose (e.g. lead databases,
  marketing-advisory with proprietary targeting logic), it is an
  **organisation** (PDPA's equivalent of a controller) and is
  primarily liable under the consent / purpose / notification /
  access / accuracy / protection / retention / transfer / openness
  obligations
* Cyrenza acts as a sub-data-intermediary or data intermediary
  depending on the configuration

### 7.2 Consulting-Specific Risks

* HR data — careful handling of sensitive categories under PDPA
  Advisory Guidelines (NRIC numbers under the NRIC Advisory Guidelines)
* Customer data and profiling — Mandatory Data Breach Notification
  obligation since 1 February 2021 (notification to PDPC + affected
  individuals where significant harm)
* Public-sector data — Public Sector (Governance) Act overlay
* International engagements — cross-border transfer under PDPA
  section 26 + Data Transfer Limitation Obligation

### 7.3 Cyrenza Measures

* Standard PDPA-compliant data-intermediary agreement
* Cross-Border Transfer compliance via Cyrenza's Approved
  Cross-Border Transfer Mechanism (ABC TM) + supplementary technical
  measures for non-Singapore model providers
* DPIA templates for high-risk processing
* Pseudonymisation + data-minimisation by default
* Mandatory Data Breach Notification workflow (PDPC + impacted
  individuals)

---

## 8. AI Governance for Consulting Firms

### 8.1 Professional-Conduct Aspects

No Singapore professional code (LPA, Accountants Act, ISCA Code)
prohibits AI use. Core principles remain unchanged:

* Independent professional judgment over AI output
* No adoption of AI results without review
* Confidentiality + data protection on AI deployment
* Fee transparency — AI-driven efficiency gains transparently treated

The Law Society of Singapore Guide on the Responsible Use of AI in
Legal Practice (2024); ISCA Tech-Excellence pronouncements 2024–2025;
and ACRA observations on AI tools all stress that:

* AI is a tool, not a substitute for professional judgment
* Professional responsibility remains with the engaged professional
* Client information about AI use is recommended

### 8.2 Singapore Model AI Governance Framework

The IMDA / PDPC Model AI Governance Framework (revised 2024) is
voluntary but increasingly expected by MAS and IMDA for
financial-sector and government-adjacent deployments. The Generative
AI Model Governance Framework (2024) supplements it for foundation
models.

Key principles:

* Internal governance structures + measures
* Determining the level of human involvement in AI-augmented
  decision-making
* Operations management (selection, data, risk)
* Stakeholder interaction and communication

AI Verify (2023+) provides a testing framework + toolkit for
self-assessment of AI systems.

Cyrenza supports:

* Risk classification per engagement
* Reviewer agents + provenance markers as the explainability layer
* Model-Governance-Framework-aligned templates with Singapore
  adaptations
* AI Verify self-assessment workflow integration
* Incident logging in `incident_log`

### 8.3 MAS FEAT Principles + AIDA

MAS Principles to Promote Fairness, Ethics, Accountability and
Transparency (FEAT, 2018) and the Veritas Initiative (AI Verification
Toolkit, 2022) apply to financial-institution clients of Singapore
consulting firms; Cyrenza outputs that touch financial-services
decisions trigger FEAT review prompts at the reviewer layer.

---

## 9. Data Residency + Hosting

### 9.1 Available Regions

* **Singapore** — `ap-southeast-1` (default for Singapore tenants;
  co-located with the major financial-institution and government-
  agency cloud workloads)
* **Tokyo** — `ap-northeast-1` (option)
* **Sydney** — `ap-southeast-2` (option)
* **Singapore + Tokyo failover** — high-availability option

### 9.2 Cross-Border Restriction

By default no transfer outside ASEAN-permitted region. Options:

* **US FedRAMP-accredited provider** for specific use cases (with
  tenant opt-in)
* **Tenant opt-in via `cross_border_inference_consent`** for AI
  inference at international model providers
* PDPA section 26 cross-border transfer compliance via Approved
  Cross-Border Transfer Mechanism + supplementary technical measures

### 9.3 Public-Sector + Financial-Sector Specifics

For Singapore-government, statutory-board and MAS-regulated mandates:

* Singapore hosting with regional inference is standard
* GeBIZ procurement framework eligibility maintained
* MAS Outsourcing Guidelines (October 2018, updates 2024) audit
  rights, sub-processor flow-down, business continuity provisions
  flowed through
* MAS-OSPAR (Outsourced Service Provider Audit Report) target
* MAS Notice 658 cyber-hygiene requirements observed
* No third-country processing without explicit contracting-authority
  consent
* Cybersecurity Act CII compliance for advice on Critical Information
  Infrastructure

---

## 10. Certifications + Audits

* **SOC 2 Type II** — annual audit; report under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current (PII protection in cloud)
* **ISO 42001:2023** (AI management system) — target 2027
* **MAS-OSPAR (Outsourced Service Provider Audit Report)** — target
  2026 (critical for MAS-regulated financial-institution mandates)
* **MTCS SS 584:2020 (Multi-Tier Cloud Security)** — Tier 3 target
  2026 (Singapore-government and stat-board procurement)
* **AI Verify self-assessment** — completed; results published
  annually

---

## 11. Contractual Provisions

In the Master Services Agreement (MSA) for Singapore consulting firms:

1. **Data Intermediary Agreement under PDPA** with enhanced
   confidentiality clauses (covering ISCA Code section 114, Professional
   Conduct Rules rule 6, MAS Outsourcing Guidelines)
2. **Confidentiality** with common-law breach-of-confidence and
   contractual protection
3. **Audit rights** — annual client audit + ad-hoc on reasonable
   cause + flow-through audit access for Law Society / ACRA / MAS on
   regulator request (the MAS Outsourcing Guidelines specifically
   require regulator audit access)
4. **Data localisation** — Singapore default; binding contractual
   commitment
5. **Sub-processor notification** — advance notice for each new LLM
   provider; right of objection
6. **Termination rights** + **data portability** + **handover** in
   standard formats (DOCX, XLSX, PDF, JSON, CSV)
7. **Liability cap** — for advocate / solicitor mandates, in line
   with Professional Conduct Rules; for ACRA-regulated mandates, in
   line with ISCA Code; for non-regulated consultancies, 12 months of
   fees with carve-outs for personal-data breach + gross negligence;
   consistent with Unfair Contract Terms Act constraints
8. **Insurance** — Professional Indemnity (LPA-required cover for
   law practices) + Cyber + Data-Breach insurance
9. **Reversibility** — 30 days post-termination data deletion
10. **MAS Outsourcing Guidelines mandatory clauses** where applicable
    (audit access, sub-processor consent, business continuity, data
    segregation, exit management)

---

## 12. Verification Checklist for External Singapore Counsel

| # | Verification Item | Status |
|---|---|---|
| 1 | Accuracy of Legal Profession Act 1966 references (especially sections 32–33 reserved-practice scope) | To verify |
| 2 | Consistency with current ISCA Code of Professional Conduct and Ethics (especially section 114 confidentiality) | To verify |
| 3 | Accountants Act 2004 + ACRA Practice Monitoring + listed-issuer audit independence handling | To verify |
| 4 | Treatment of LPP (Evidence Act sections 128 + 131) for solicitor mandates including AI-assisted communications | To verify |
| 5 | Reserved-practice handling for management consultancies without in-house regulated professionals | To verify |
| 6 | Accuracy of CDSA + sectoral AML regulations + reporting-entity scope + retention periods | To verify |
| 7 | Prevention of Corruption Act 1960 + UK Bribery Act extraterritorial reach + CPIB enforcement priorities | To verify |
| 8 | PDPA role clarity (data intermediary vs organisation depending on engagement type) | To verify |
| 9 | Singapore Model AI Governance Framework + MAS FEAT alignment + Generative AI Framework triggers | To verify |
| 10 | Trade Secrets / common-law confidence reasonable-safeguards posture | To verify |
| 11 | Public-procurement requirements (GeBIZ + Public Sector (Governance) Act) for Singapore-government mandates | To verify |
| 12 | Certification fitness (MAS-OSPAR + MTCS SS 584 Tier 3 target) | To verify |
| 13 | Validation of MSA contractual provisions (liability cap, insurance, MAS Outsourcing Guidelines flow-through) | To verify |
| 14 | Information-Barrier mechanisms for multi-client conflicts and audit / advisory split | To verify |
| 15 | Cross-border data-transfer protection (especially Singapore-US flows for US model providers; Approved Cross-Border Transfer Mechanism) | To verify |

---

## 13. Annexes

### Annex A — Glossary

* **ACRA** — Accounting and Corporate Regulatory Authority
* **ISCA** — Institute of Singapore Chartered Accountants
* **IES** — Institution of Engineers Singapore
* **PEB** — Professional Engineers Board (Singapore)
* **LSRA** — Legal Services Regulatory Authority (under the Ministry
  of Law)
* **LPA** — Legal Profession Act 1966
* **MAS** — Monetary Authority of Singapore
* **PDPC** — Personal Data Protection Commission
* **PDPA** — Personal Data Protection Act 2012
* **CDSA** — Corruption, Drug Trafficking and Other Serious Crimes
  (Confiscation of Benefits) Act 1992
* **PCA** — Prevention of Corruption Act 1960
* **CPIB** — Corrupt Practices Investigation Bureau
* **STRO** — Suspicious Transaction Reporting Office
* **MLRO** — Money Laundering Reporting Officer
* **GeBIZ** — Singapore-government electronic procurement portal
* **CII** — Critical Information Infrastructure
* **OSPAR** — Outsourced Service Provider Audit Report
* **MTCS** — Multi-Tier Cloud Security (Singapore Standard SS 584)
* **SCTP** — Singapore Chartered Tax Professionals
* **ATA / ATP** — Accredited Tax Advisor / Practitioner
* **PEP** — Politically Exposed Person
* **FRIA** — Fundamental Rights Impact Assessment

### Annex B — Contacts

* **Cyrenza DPO** — disclosed in DPA
* **Cyrenza Security Team** — disclosed in MSA
* **Incident Hotline (24/7)** — disclosed in DPA

---

**Status:** DRAFT — outside Singapore counsel review pending.
Verification checklist (15 items) provided in section 12.

**Date:** May 2026
