# Cyrenza — Compliance Pack for Hong Kong Consulting Service Providers (Strategy, Management, Audit, Tax and IT Advisory)

**Status:** DRAFT (to be reviewed by Hong Kong solicitor specialised
in professional regulation + data privacy + financial-sector
outsourcing before distribution to clients)
**Draft date:** May 2026
**Scope:** Cyrenza platform compliance for Hong Kong consulting
service providers — strategy and management consultancies (MBB-style
and specialised boutiques); chartered / public accounting firms
regulated by the Hong Kong Institute of Certified Public Accountants
(HKICPA) and the Accounting and Financial Reporting Council (AFRC);
statutory auditors registered with AFRC under the Financial Reporting
Council Ordinance (Cap. 588); law firms regulated under the Legal
Practitioners Ordinance (Cap. 159) and the Law Society of Hong Kong;
engineering and infrastructure consultants registered with the Hong
Kong Institute of Engineers (HKIE) and applicable disciplines; HR-
advisory and IT consultancies; and public-sector consultants engaged
with HKSAR Government bureaux, departments and statutory bodies
**Audience:** Managing Partner / CEO / CISO / Personal Data
Protection Officer / Compliance Officer of the consulting firm;
in-house counsel evaluating AI solutions; external regulator (Law
Society of Hong Kong, HKICPA, AFRC, SFC for SFC-licensed advisory,
HKMA for banking-sector outsourcing, IA for insurance outsourcing,
PCPD); HKSAR Government Logistics Department procurement officer

---

## 1. Executive Summary

This document describes Cyrenza's compliance posture against the
regulatory, professional-conduct and contractual obligations that
apply to Hong Kong consulting service providers using an AI
platform to produce professional deliverables for clients and
contracting authorities.

Cyrenza provides a SaaS generative-AI platform with industry-specific
specialisation (Legal, Finance, Insurance, Commercial Real Estate,
Residential Real Estate, Consulting, Marketing, Business Operations)
across 187+ specialist agents. The Consulting specialisation covers,
among other deliverables, strategy memoranda, market-entry analyses
(particularly the Mainland-China-Hong-Kong cross-border axis),
due-diligence reports, restructuring opinions, post-merger
integration plans, public-sector advisory studies, regulatory-
impact assessments, and tax / audit working papers.

**Regulatory and professional reference frameworks:**

1. **Legal Practitioners Ordinance Cap. 159** — reserved-practice
   framework for Hong Kong solicitors and barristers; the Hong Kong
   equivalent of UPL; sections 47 (unqualified persons acting as
   solicitor) and 50 (false claim to be solicitor) prohibit
   unauthorised practice
2. **Law Society of Hong Kong — Hong Kong Solicitors' Guide to
   Professional Conduct** + **Hong Kong Bar Association Code of
   Conduct** — confidentiality, independence, client engagement
3. **Professional Accountants Ordinance Cap. 50** + **HKICPA
   Code of Ethics for Professional Accountants** — confidentiality,
   independence, professional-competence obligations administered
   by HKICPA
4. **Financial Reporting Council Ordinance Cap. 588** — AFRC
   independent oversight of statutory auditors of PIE listed
   issuers (since 2022 reform); Inspection, Investigation, Discipline,
   Registration and Standards-Setting jurisdictions transferred from
   HKICPA to AFRC
5. **Companies Ordinance Cap. 622** — corporate-law framework
   relevant to corporate-advisory work; Part 9 financial statements
   for audit-adjacent advice
6. **Personal Data (Privacy) Ordinance Cap. 486 (PDPO)** + 2021
   anti-doxxing amendment + 2024–2026 reforms underway — PCPD
   supervision; Data Protection Principles (DPPs)
7. **Anti-Money Laundering and Counter-Terrorist Financing Ordinance
   Cap. 615 (AMLO)** — AML regime applicable to financial institutions
   and Designated Non-Financial Businesses and Professions (DNFBPs)
8. **Prevention of Bribery Ordinance Cap. 201 (POBO)** — anti-
   corruption regime; ICAC enforcement; sections 4 (bribery of
   public servants) and 9 (corrupt transactions with agents)
9. **HKMA Supervisory Policy Manual** (especially SA-2 — Outsourcing,
   TM-G-1 — General Principles for Technology Risk Management,
   OR-1 — Operational Risk Management) — for consulting representing
   material outsourcing for HKMA-regulated authorised institutions
10. **SFC Code of Conduct + SFC Guidelines on Outsourcing** + **SFC
    Operational Resilience Framework (2025+)** — for consulting
    representing material outsourcing for SFC-licensed corporations
11. **Insurance Authority Guidelines** + **GL14 Outsourcing for
    Authorised Insurers** — for insurance-sector outsourcing
12. **ITIB AI Strategy 2024** + **HKMA AI Use in the Banking Sector
    (Genai Sandbox 2024+)** + **PCPD Guidance on the Ethical
    Development and Use of AI (2021, refreshed 2024)** — Hong Kong
    AI governance landscape
13. **HKSAR Government Stores and Procurement Regulations** + **DEVB
    Technical Circular on Engagement of Consultants** — for HKSAR
    public-sector mandates
14. **Companies Registry filings** + **Stamp Duty Ordinance** —
    transactional contexts for advisory work

---

## 2. Professional-Services Regulatory Framework

### 2.1 Reserved Practice and Unauthorised Practice (UPL Equivalents)

Three reserved-practice frameworks apply to Hong Kong consulting
firms:

**(a) Reserved legal services — Legal Practitioners Ordinance Cap. 159**

Section 47 LPO makes it an offence for an unqualified person to act
as a solicitor; section 50 prohibits a false claim of being a
solicitor. Foreign-lawyer registration is via the Foreign Lawyers
Registration Rules administered by the Law Society of Hong Kong;
registered foreign lawyers may practise foreign law in Hong Kong
within their authorised scope.

Penalty under LPO sections 47 + 50: fine HKD 50,000–500,000 and / or
imprisonment up to 3 years.

**(b) Reserved audit work — FRCO Cap. 588 + PAO Cap. 50**

Statutory audits of Hong Kong-incorporated companies are reserved
to certified public accountants (practising) registered with HKICPA.
Listed-issuer audits are subject to AFRC oversight (since the 2022
expansion of AFRC powers).

Holding out as a CPA (Practising) without HKICPA registration is an
offence under PAO section 42.

**(c) Tax-representation scope — IRD**

Tax representation before the IRD is open more broadly than UPL
reserved areas; HKICPA member CPAs and Law Society members are
typical tax representatives. Holding out as a CPA without
registration remains a PAO offence.

**Implications for Cyrenza deployment:**

Cyrenza is NOT a solicitor, CPA (Practising) or registered foreign
lawyer. Cyrenza is a tool that supports the regulated professional
in producing professional work product. Professional-conduct
responsibility for the content, quality and suitability of any
deliverable remains with the responsible professional.

* Default disclaimer: "Produced with Cyrenza AI assistance; final
  professional judgment and responsibility rest with the engaged
  professional / firm partner"
* Reviewer agents flag output that touches a reserved area (e.g.
  "This statement contains a concrete legal qualification — Hong
  Kong solicitor review required" or "This statement contains a
  tax position — CPA review required")
* For non-regulated management consultancies, explicit guardrails
  prevent AI-generated output from constituting unauthorised legal
  practice under LPO section 47

### 2.2 Confidentiality + Legal Professional Privilege

Hong Kong solicitors are subject to confidentiality obligations under
the Hong Kong Solicitors' Guide to Professional Conduct (chapter 8)
+ common law. Hong Kong recognises both legal-advice privilege and
litigation privilege under common law.

CPAs are subject to confidentiality under the HKICPA Code of Ethics
(section 114).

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
  teams within the same tenant — critical for hybrid HKICPA-regulated
  firms

### 2.3 Independence (AFRC + HKICPA)

CPAs (Practising) auditing PIE listed issuers are subject to
independence requirements under FRCO + HKICPA Code Part 4A:

* General requirement of independence in mind and appearance
* Specific prohibition of conflicting employment, financial interests,
  business relationships
* Audit-engagement-partner rotation (5 years for PIE)
* Non-audit-services restrictions for PIEs
* Audit-committee approval workflows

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
* Independence (especially for AFRC-overseen audit work)
* Conflict-of-interest screening (existing clients, opposing parties)
* AML risk assessment under AMLO + sectoral AML regulations
* Public-procurement eligibility for HKSAR mandates
* HKMA SA-2 / SFC Outsourcing Guidelines material-outsourcing test
  for financial-institution mandates
* Sanctions screening (HK-applicable UN sanctions; mainland-China-
  applicable cross-border considerations)

Cyrenza provides:

* Standardised engagement-acceptance workflows aligned with the Hong
  Kong Solicitors' Guide and HKICPA Code
* Conflict-screening tool against tenant's existing client list
* Engagement-letter templates compatible with LPO + HKICPA + AFRC
  requirements

### 3.2 Engagement Letter (Letter of Engagement)

Mandatory contents:

* Scope of work (deliverables, exclusions)
* Fee basis (hourly / fixed / retainer / contingency-prohibited for
  legal except in specified circumstances)
* Liability limitation (Hong Kong Solicitors' Guide + HKICPA +
  contractual norms; for non-regulated consultancies, market
  practice caps at 12 months of fees with carve-outs)
* Confidentiality and IT-security undertakings
* Sub-processor flow-down for AI processing of client data
* Termination, complaints procedure (Law Society of Hong Kong for
  legal practitioners; HKICPA for CPAs) and dispute resolution
* HKMA SA-2 + SFC Outsourcing-required clauses for material
  outsourcing to authorised institutions / SFC-licensed corporations

Cyrenza tool `consulting-engagement-letter-builder` generates LPO +
HKICPA-compliant letters with standard liability limitations and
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

1. **Common-law confidentiality + LPP** — for solicitor / barrister
   mandates; legal-advice privilege and litigation privilege
2. **Professional-code confidentiality** — HKICPA Code section 114,
   Hong Kong Solicitors' Guide chapter 8
3. **Statutory data protection** — PDPO Cap. 486 for personal data;
   common-law breach of confidence for trade secrets (no codified
   Trade Secrets Ordinance)

### 4.2 Trade Secrets and Confidential Information

Hong Kong protects trade secrets through common-law breach of
confidence (Coco v AN Clark) + contractual NDAs + the Crimes
Ordinance (computer misuse). Holding client confidential information
on an AI platform requires technically and organisationally
reasonable safeguards.

Cyrenza measures:

* Encryption at-rest (AES-256) + in-transit (TLS 1.3)
* Tenant isolation at DB and vector-store level
* RBAC + ABAC with least-privilege
* Audit logs of all access (forensic traceability)
* SOC 2 Type II + ISO 27001:2022 + ISO 27018:2019 external
  attestations

### 4.3 Client-Data Lifecycle

* **Capture** — via Vault (upload, connector sync, conversation);
  each data point classified (public / internal / confidential /
  highly confidential)
* **Storage** — within the tenant perimeter; Hong Kong (`ap-east-1`)
  is the default
* **Processing** — by licensed LLM providers under the DPA; no model
  training reuse
* **Retention** — configurable per matter; default 7 years for HKICPA
  / audit / tax records; 6 years for legal matters (Limitation
  Ordinance Cap. 347 contract claims)
* **Deletion** — automatic at expiry; earlier on data-access /
  data-correction request under PDPO where no overriding retention
  obligation under HKICPA + IRD + Companies Ordinance

---

## 5. AML for Consulting Firms

### 5.1 DNFBP Status

Under the Anti-Money Laundering and Counter-Terrorist Financing
Ordinance Cap. 615 (AMLO), the following consulting profiles are
DNFBPs:

* **Legal practitioners** (when carrying out specified transactions:
  buying / selling real-estate, managing client money, organising
  contributions for company formation, creating / operating /
  managing companies / trusts, buying / selling business entities)
* **Accountants** (CPAs, when carrying out specified transactions
  — similar scope)
* **TCSPs** (trust and company service providers — Cap. 615 Schedule
  1; require TCSP licence from Companies Registry)
* **Real-estate agents** (Cap. 615 — when buying / selling real
  estate for clients)
* **Dealers in precious metals and stones** (Cap. 615)

Pure management / strategy consultancies WITHOUT activity in any
DNFBP-specified transaction category are not DNFBPs; they remain
subject to anti-corruption obligations under POBO.

Supervision: Law Society of Hong Kong (legal practitioners); HKICPA
(CPAs); Companies Registry (TCSPs); Estate Agents Authority (real
estate); Customs and Excise Department (dealers in precious metals
and stones); JFIU (Joint Financial Intelligence Unit) for STR
receipt.

### 5.2 DNFBP Obligations

* Customer Due Diligence (CDD) — Schedule 2 AMLO
* Enhanced Due Diligence for high-risk: PEPs, high-risk jurisdictions
* AML/CTF programme + designated MLRO
* Suspicious Transaction Reports (STRs) to JFIU under Cap. 405
  Drug Trafficking (Recovery of Proceeds) Ordinance + Cap. 455
  Organized and Serious Crimes Ordinance + Cap. 575 United Nations
  (Anti-Terrorism Measures) Ordinance
* Record retention 6 years

### 5.3 Cyrenza Contribution

* `consulting-client-onboarding` agent generates a structured KYC
  file with PEP-list checks, UN / HKMA / OFAC / EU sanctions
  screening
* Risk-tagging with audit trail
* Reviewer flags transaction patterns warranting STR — final STR
  decision rests with the firm's MLRO

---

## 6. Anti-Corruption + Anti-Bribery

### 6.1 Legal Framework

* **Prevention of Bribery Ordinance Cap. 201 (POBO)** — sections 4
  (bribery of public servants), 5 (bribery for procuring
  contracts), 8 (offences by prescribed officers) and 9 (corrupt
  transactions with agents — applicable to private-sector commercial
  bribery between agent and principal)
* **ICAC Ordinance Cap. 204** — Independent Commission Against
  Corruption powers
* **US FCPA** — for Hong Kong firms with US subsidiaries / NYSE
  listings
* **UK Bribery Act 2010 (extraterritorial)** — for Hong Kong firms
  carrying on part of their business in the UK
* **Mainland China Anti-Unfair-Competition Law + Criminal Law
  articles 163–164 (commercial bribery)** — for cross-border
  Mainland-China-engaged advisory work

### 6.2 Consulting-Specific Risks

Consulting firms are particularly exposed to:

* Public-sector mandates with HKSAR Government bureaux and
  departments (ICAC ZERO-tolerance)
* Cross-border Mainland-China engagements — exposure to PRC
  anti-corruption regime
* Introducer / referral fees and commercial-agent arrangements
  (POBO section 9)
* Hospitality, gifts, travel and entertainment (ICAC has detailed
  guidance on government-official gifts)

### 6.3 Cyrenza Support

* Compliance-programme templates aligned with POBO + ICAC's
  "Practical Guide for Management" + cross-border mainland-China
  considerations
* `consulting-anti-corruption-due-diligence` agent for third-party
  screening
* Reviewer agent flags output suggesting suspicious payment patterns
  (sham commissions, off-book arrangements)
* Audit trail of all recommendations made within the engagement —
  forensically defensible

---

## 7. Data Protection (PDPO Cap. 486)

### 7.1 Role in the PDPO Architecture

* The consulting firm is typically a **data user** for personal data
  of its clients — for example HR data in an HR restructuring
  engagement, customer files in a customer-analytics engagement
* Cyrenza acts as a data processor under PDPO; the data user remains
  primarily responsible for compliance with the six DPPs
* **Note:** PDPO does not formally define "processor" but section
  65(2) makes the data user liable for the acts of its agents +
  contractors; DPP 2(3) and DPP 4(2) require contractual measures
  with data processors

### 7.2 Consulting-Specific Risks

* Sensitive personal data — careful handling (PDPO has no formal
  "sensitive data" category but PCPD guidance treats health, biometric,
  HKID and certain other categories with heightened expectation)
* HKID Card numbers — PCPD Guidance on HKID Card Numbers
* Direct marketing — Part VIA PDPO requires opt-in consent
* Cross-border transfer — section 33 PDPO (currently dormant; PCPD
  expected to operationalise by 2026)
* Anti-doxxing amendment 2021 — sections 64 + 64A criminalise
  unauthorised disclosure of personal data with intent to cause harm

### 7.3 PDPO 2024–2026 Reforms

The PCPD has signalled reforms underway:

* Operationalisation of section 33 (cross-border transfer)
* Mandatory data breach notification (currently voluntary)
* Stronger PCPD enforcement powers
* AI-specific guidance refreshed (2024 supplement to the 2021 Ethical
  Development and Use of AI guidance)

### 7.4 Cyrenza Measures

* Standard PDPO-compliant data-processor agreement
* Cross-border accountability via SCCs equivalent + supplementary
  technical measures for non-Hong-Kong model providers (in
  preparation for section 33 operationalisation)
* PIA (Privacy Impact Assessment) templates for high-risk processing
* Pseudonymisation + data-minimisation by default
* Voluntary data breach notification workflow (PCPD + impacted
  individuals)

---

## 8. AI Governance for Consulting Firms

### 8.1 Professional-Conduct Aspects

No Hong Kong professional code (LPO, PAO, FRCO) prohibits AI use.
Core principles remain unchanged:

* Independent professional judgment over AI output
* No adoption of AI results without review
* Confidentiality + privacy on AI deployment
* Fee transparency — AI-driven efficiency gains transparently treated

The Law Society of Hong Kong Practice Direction on AI in legal
practice 2024; HKICPA AI in audit + advisory 2024–2025 publications;
and the HKMA Genai Sandbox 2024 outputs all stress that:

* AI is a tool, not a substitute for professional judgment
* Professional responsibility remains with the engaged professional
* Client information about AI use is recommended

### 8.2 ITIB AI Strategy 2024

The Innovation, Technology and Industry Bureau released the AI
Strategy 2024 framework; voluntary but influential for Smart
Government and HKSAR-adjacent deployments.

### 8.3 PCPD Ethical Development and Use of AI (2021, 2024 supplement)

Six principles: accountability, human oversight, transparency,
fairness, data privacy, safety and security.

### 8.4 HKMA Genai Sandbox + SFC AI Use Guidance

HKMA Generative AI Sandbox (2024+) supports authorised institutions
in piloting AI use cases under HKMA supervisory observation. SFC
2024 Circular on AI use in dealing with clients sets governance
expectations for SFC-licensed corporations.

### 8.5 Cyrenza Support

* Risk classification per engagement
* Reviewer agents + provenance markers as the explainability layer
* PCPD-aligned templates with Hong Kong adaptations
* HKMA Genai Sandbox-ready posture for banking-sector deployments
* Incident logging in `incident_log`

---

## 9. Data Residency + Hosting

### 9.1 Available Regions

* **Hong Kong** — `ap-east-1` (default for Hong Kong tenants;
  co-located with major financial-institution and HKSAR cloud
  workloads)
* **Tokyo** — `ap-northeast-1` (option)
* **Singapore** — `ap-southeast-1` (option)
* **Hong Kong + Tokyo failover** — high-availability option

### 9.2 Cross-Border Restriction

By default no transfer outside Hong Kong. Options:

* **US FedRAMP-accredited provider** for specific use cases (with
  tenant opt-in)
* **Tenant opt-in via `cross_border_inference_consent`** for AI
  inference at international model providers
* PDPO section 33 readiness; SCCs-equivalent contractual measures
  for cross-border flows
* **No mainland-China data transfer by default** — explicit
  contracting required given PRC PIPL + DSL + CSL extraterritorial
  considerations and outbound-data-security assessments

### 9.3 Public-Sector + Financial-Sector Specifics

For HKSAR Government, statutory-body and HKMA / SFC / IA-regulated
mandates:

* Hong Kong hosting with regional inference is standard
* OGCIO Government Cloud Infrastructure Services (GCIS) eligibility
  maintained
* HKMA SA-2 + TM-G-1 + OR-1 contract clauses flowed through for
  HKMA-regulated mandates
* SFC Outsourcing Guidelines + Operational Resilience Framework
  contract clauses for SFC-licensed corporations
* IA GL14 contract clauses for authorised insurers
* No third-country (including mainland-China) processing without
  explicit contracting-authority consent

---

## 10. Certifications + Audits

* **SOC 2 Type II** — annual audit; report under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current (PII protection in cloud)
* **ISO 42001:2023** (AI management system) — target 2027
* **HKQAA Hong Kong Cybersecurity Audit Mark** — target 2026
* **OGCIO Cloud Service Recommendation List eligibility** — target
  2026 (HKSAR public-sector procurement)
* **HKMA Genai Sandbox alignment** — current

---

## 11. Contractual Provisions

In the Master Services Agreement (MSA) for Hong Kong consulting
firms:

1. **PDPO-compliant Data Processor Agreement** with enhanced
   confidentiality clauses (covering HKICPA Code section 114,
   Hong Kong Solicitors' Guide chapter 8, HKMA SA-2 + TM-G-1)
2. **Confidentiality** with common-law breach-of-confidence and
   contractual protection
3. **Audit rights** — annual client audit + ad-hoc on reasonable
   cause + flow-through audit access for Law Society / HKICPA / AFRC /
   HKMA / SFC / IA on regulator request
4. **Data localisation** — Hong Kong default; binding contractual
   commitment; mainland-China transfer expressly prohibited unless
   tenant explicitly opts in with regulatory clearance
5. **Sub-processor notification** — advance notice for each new LLM
   provider; right of objection
6. **Termination rights** + **data portability** + **handover** in
   standard formats (DOCX, XLSX, PDF, JSON, CSV)
7. **Liability cap** — for solicitor mandates, in line with Law
   Society guidance + Solicitors (Professional Indemnity) Rules; for
   HKICPA-regulated mandates, in line with the HKICPA Code; for
   non-regulated consultancies, 12 months of fees with carve-outs for
   personal-data breach + gross negligence
8. **Insurance** — Solicitors' Professional Indemnity (Solicitors
   (Professional Indemnity) Rules + Solicitors Indemnity Fund) +
   Cyber + Data-Breach insurance for consulting practice
9. **Reversibility** — 30 days post-termination data deletion
10. **HKMA SA-2 + SFC Outsourcing + IA GL14 mandatory clauses** where
    applicable (audit access, sub-processor consent, business
    continuity, data segregation, exit management, regulator
    notification)

---

## 12. Verification Checklist for External Hong Kong Counsel

| # | Verification Item | Status |
|---|---|---|
| 1 | Accuracy of LPO Cap. 159 references (especially sections 47 + 50 reserved-practice scope and Foreign Lawyers Registration handling) | To verify |
| 2 | Consistency with current HKICPA Code of Ethics (especially section 114 confidentiality + Part 4A independence) | To verify |
| 3 | FRCO Cap. 588 + AFRC oversight + PIE listed-issuer audit independence handling (post-2022 reform) | To verify |
| 4 | Treatment of LPP for solicitor mandates including AI-assisted communications | To verify |
| 5 | Reserved-practice handling for management consultancies without in-house regulated professionals | To verify |
| 6 | Accuracy of AMLO Cap. 615 + DNFBP scope + retention periods + STR thresholds | To verify |
| 7 | POBO Cap. 201 sections 4 + 9 + UK Bribery Act extraterritorial reach + ICAC enforcement priorities + cross-border PRC anti-corruption | To verify |
| 8 | PDPO role clarity (data user vs data processor) + 2024–2026 reform readiness (section 33 + mandatory breach notification) | To verify |
| 9 | ITIB AI Strategy + PCPD Ethical Development of AI + HKMA Genai Sandbox + SFC AI Circular alignment | To verify |
| 10 | Common-law breach-of-confidence reasonable-safeguards posture | To verify |
| 11 | Public-procurement requirements (HKSAR SPR + DEVB Technical Circular + GCIS eligibility) for HKSAR mandates | To verify |
| 12 | Certification fitness (HKQAA Cybersecurity Audit Mark + OGCIO Cloud Service Recommendation List target) | To verify |
| 13 | Validation of MSA contractual provisions (liability cap, Solicitors' Professional Indemnity, HKMA / SFC / IA flow-through) | To verify |
| 14 | Information-Barrier mechanisms for multi-client conflicts and audit / advisory split | To verify |
| 15 | Cross-border data-transfer protection — particularly Hong Kong–US flows (model providers) and Hong Kong–mainland-China flows (PIPL + DSL + CSL outbound-data-security assessments) | To verify |

---

## 13. Annexes

### Annex A — Glossary

* **LPO** — Legal Practitioners Ordinance Cap. 159
* **PAO** — Professional Accountants Ordinance Cap. 50
* **FRCO** — Financial Reporting Council Ordinance Cap. 588
* **HKICPA** — Hong Kong Institute of Certified Public Accountants
* **HKIE** — Hong Kong Institute of Engineers
* **AFRC** — Accounting and Financial Reporting Council
* **PCPD** — Office of the Privacy Commissioner for Personal Data
* **PDPO** — Personal Data (Privacy) Ordinance Cap. 486
* **AMLO** — Anti-Money Laundering and Counter-Terrorist Financing
  Ordinance Cap. 615
* **POBO** — Prevention of Bribery Ordinance Cap. 201
* **ICAC** — Independent Commission Against Corruption
* **HKMA** — Hong Kong Monetary Authority
* **SFC** — Securities and Futures Commission
* **IA** — Insurance Authority
* **JFIU** — Joint Financial Intelligence Unit
* **MLRO** — Money Laundering Reporting Officer
* **DNFBP** — Designated Non-Financial Business and Profession
* **PIE** — Public Interest Entity (listed issuer audited entity)
* **DPP** — Data Protection Principle (PDPO Schedule 1)
* **OGCIO** — Office of the Government Chief Information Officer
* **GCIS** — Government Cloud Infrastructure Services
* **TCSP** — Trust or Company Service Provider
* **PEP** — Politically Exposed Person
* **PIA** — Privacy Impact Assessment

### Annex B — Contacts

* **Cyrenza Personal Data Protection Officer** — disclosed in DPA
* **Cyrenza Security Team** — disclosed in MSA
* **Incident Hotline (24/7)** — disclosed in DPA

---

**Status:** DRAFT — outside Hong Kong counsel review pending.
Verification checklist (15 items) provided in section 12.

**Date:** May 2026
