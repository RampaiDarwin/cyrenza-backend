# Cyrenza — Compliance Pack for Irish Consulting Service Providers (Strategy, Management, Audit, Tax and IT Advisory)

**Status:** DRAFT (to be reviewed by Irish solicitor specialised in
professional regulation + data protection + public procurement before
distribution to clients)
**Draft date:** May 2026
**Scope:** Cyrenza platform compliance for Irish consulting service
providers — strategy and management consultancies (MBB-style and
specialised boutiques); chartered accounting firms regulated by
Chartered Accountants Ireland (CAI) and CPA Ireland; statutory audit
firms registered with IAASA; law firms operating advisory practices;
tax-advisory firms regulated by the Irish Tax Institute (ITI);
HR-advisory firms; IT and digital consultancies; and public-sector
advisors engaged with Government Departments, semi-State bodies and
local authorities
**Audience:** Managing Partner / CEO / CISO / DPO / Compliance Officer
of the consulting firm; in-house legal evaluating AI solutions;
external regulator (Law Society of Ireland, CAI, IAASA, Bar of
Ireland); public-sector contracting authority

---

## 1. Executive Summary

This document describes Cyrenza's compliance posture against the
regulatory, professional-conduct and contractual obligations that
apply to Irish consulting service providers using an AI platform to
produce professional deliverables for clients and contracting
authorities.

Cyrenza provides a SaaS generative-AI platform with industry-specific
specialisation (Legal, Finance, Insurance, Commercial Real Estate,
Residential Real Estate, Consulting, Marketing, Business Operations)
across 187+ specialist agents. The Consulting specialisation covers,
among other deliverables, strategy memoranda, market-entry analyses,
due-diligence reports, restructuring opinions, post-merger integration
plans, public-sector advisory studies, regulatory impact assessments,
and tax / audit working papers.

**Regulatory and professional reference frameworks:**

1. **Solicitors Acts 1954–2015** — reserved-practice framework for
   Irish solicitors; Law Society of Ireland disciplinary jurisdiction;
   the Irish equivalent of UPL (unauthorised practice of law)
2. **Legal Services Regulation Act 2015 (as amended)** — Legal
   Services Regulatory Authority (LSRA) and the legal-services
   regulatory regime
3. **Companies Act 2014 (as amended)** — Irish company-law framework
   relevant to corporate-advisory work; Part 6 (financial statements)
   for audit-adjacent advice
4. **Companies (Statutory Audits) Act 2018** + EU Audit Regulation
   537/2014 + Audit Directive 2006/43/EC (transposed) — IAASA
   oversight of statutory auditors and audit firms; non-audit-services
   restrictions for Public Interest Entities (PIEs)
5. **Chartered Accountants Ireland (CAI) Code of Ethics + Bye-Laws** —
   confidentiality, independence, professional competence,
   anti-money-laundering obligations
6. **Bar of Ireland Code of Conduct** — for barristers operating in an
   advisory capacity
7. **GDPR + Data Protection Act 2018** — Irish DPC supervision; see
   IE Legal Compliance Pack for the controller / processor matrix
8. **Criminal Justice (Money Laundering and Terrorist Financing) Act
   2010 (as amended 2018, 2021)** — AML obligations apply to
   accountants, auditors, tax advisers, trust and company service
   providers (TCSPs); Central Bank of Ireland and the Department of
   Justice supervise designated persons
9. **Criminal Justice (Corruption Offences) Act 2018** — replaced the
   Prevention of Corruption Acts 1889–2010; corporate liability under
   section 18 (failure to prevent corruption) inspired by UK Bribery
   Act 2010 section 7
10. **UK Bribery Act 2010** — extraterritorial reach into Irish firms
    that do business in the UK or carry out part of their activity
    there (section 7 strict-liability offence applies)
11. **Section 110 Taxes Consolidation Act 1997** + ICAV Act 2015 +
    Investment Funds — specialised structures used by international
    asset managers and clients of Irish consulting firms
12. **Public Procurement Acts + EU Directives 2014/24/EU + 2014/25/EU
    (transposed by S.I. 284/2016)** — for public-sector mandates;
    Office of Government Procurement (OGP) framework agreements; and
    the National Procurement Service
13. **Regulation (EU) 2024/1689 (AI Act)** — see IE Legal Compliance
    Pack; consulting-specific high-risk classification discussed below
14. **NIS 2 Directive (transposed via S.I. 360/2024)** — for
    consultants advising designated essential / important entities
15. **Protected Disclosures Act 2014 (as amended 2022)** — whistleblowing
    framework relevant to consulting firms employing 50+ staff

---

## 2. Professional-Services Regulatory Framework

### 2.1 Reserved Practice and Unauthorised Practice (UPL Equivalents)

Three reserved-practice frameworks apply to Irish consulting firms:

**(a) Reserved legal services — Solicitors Acts 1954–2015**

Sections 55–58 of the Solicitors (Amendment) Act 1994 reserve certain
activities to qualified solicitors: drawing or preparing legal documents
for reward (with statutory exceptions for barristers, notaries,
in-house counsel acting for their employer and a small list of others)
and providing legal services for reward in connection with proceedings.
Acting as a solicitor while not on the Roll of Solicitors is an
offence under section 55 of the 1954 Act (as amended).

Penalty: summary conviction up to a Class A fine and / or 12 months
imprisonment; on indictment, unlimited fine and / or 5 years.

**(b) Reserved audit work — Companies (Statutory Audits) Act 2018**

Statutory audits of Irish companies are reserved to statutory auditors
and audit firms approved under the 2018 Act and registered with a
Recognised Accountancy Body (CAI, CPA Ireland, ACCA, ICAEW). IAASA
oversees the supervision of PIE auditors directly.

For PIE audits, EU Regulation 537/2014 applies: black-listed
non-audit services, fee caps (NAS fees ≤ 70 % of average audit fees
over rolling 3 years), partner rotation, audit committee approval
of permitted NAS.

**(c) Tax-agent reserved scope — Revenue Commissioners**

Tax representation before Revenue is reserved to TAIN-registered tax
agents (Tax Adviser Identification Number). Membership of ITI, CAI,
ACCA or the Law Society qualifies. Holding out as a tax agent without
TAIN authorisation is a Revenue offence.

**Implications for Cyrenza deployment:**

Cyrenza is NOT a solicitor, auditor or tax adviser. Cyrenza is a tool
that supports the regulated professional in producing professional
work product. Professional-conduct responsibility for the content,
quality and suitability of any deliverable remains with the responsible
professional.

* Default disclaimer in consulting templates: "Produced with Cyrenza
  AI assistance; final professional judgment and responsibility rest
  with the engaged professional / firm partner"
* Reviewer agents flag output that touches a reserved-practice area
  (e.g. "This statement contains a concrete legal qualification —
  solicitor review required" or "This statement contains a tax
  position — tax-adviser sign-off required")
* For non-regulated management consultancies, explicit guardrails
  prevent AI-generated output from constituting reserved legal
  services (Cyrenza supplies structure + options + questions for the
  solicitor; not legal qualification)

### 2.2 Confidentiality + Legal Professional Privilege

Solicitors are subject to a strict duty of confidentiality under
Solicitors (Professional Practice, Conduct and Discipline) Regulations
and common law. Legal professional privilege (LPP) — both
legal-advice privilege and litigation privilege — protects qualifying
communications.

Chartered accountants and statutory auditors are subject to
confidentiality obligations under the CAI Code of Ethics
(section 114) and the Bye-Laws; these obligations are not co-extensive
with LPP.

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
  teams within the same tenant — critical for hybrid CAI-regulated
  firms

### 2.3 Independence (IAASA + EU Audit Regulation)

Statutory auditors are subject to strict independence requirements
under the Companies (Statutory Audits) Act 2018, EU Regulation
537/2014 and the IAASA Ethical Standard for Auditors (Ireland).
PIE audits attract enhanced restrictions:

* Black-listed non-audit services
* NAS fee cap (70 % of 3-year average audit fee)
* Partner rotation (key audit partner: 5 years)
* Audit firm rotation (10 years, extendable to 20 with tender)
* Audit-committee approval for permitted NAS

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
* Independence (especially for IAASA-regulated audit work)
* Conflict-of-interest screening (existing clients, opposing parties,
  family / commercial connections)
* AML risk assessment (see section 6)
* PIE-specific checks for audit acceptance
* Public-procurement eligibility for State mandates

Cyrenza provides:

* Standardised engagement-acceptance workflows aligned with CAI Code
  of Ethics and Solicitors Acts
* Conflict-screening tool against tenant's existing client list
* Engagement-letter templates compatible with Solicitors (Professional
  Practice, Conduct and Discipline) Regulations and IAASA Ethical
  Standard

### 3.2 Engagement Letter (Letter of Engagement)

Mandatory contents:

* Scope of work (deliverables, exclusions)
* Fee basis (fixed / time-and-materials / value-based)
* Liability limitation (Solicitors Acts permit cap to a multiple of
  fees for solicitor mandates; for non-regulated consultancies, the
  Sale of Goods and Supply of Services Act 1980 + general contract
  law constrain caps; standard market practice caps at 12 months of
  fees subject to carve-outs)
* Confidentiality and IT-security undertakings
* Sub-processor flow-down for any AI processing of client data
* Termination, complaints procedure (Solicitors Acts require LSRA
  reference) and dispute resolution

Cyrenza tool `consulting-engagement-letter-builder` generates
Solicitors-Acts / CAI / IAASA-compliant letters with standard liability
limitations and AI-disclosure clauses.

### 3.3 Scope-Drift Control

Consulting mandates are prone to scope-drift. Cyrenza mechanisms:

* Engagement scope held in `engagement_metadata` schema
* Reviewer agents flag output that exceeds the documented scope
* Change-order workflow with client sign-off required for scope
  expansion before extra-scope deliverables proceed

---

## 4. Confidentiality + Client-Data Handling

### 4.1 Three Layers of Confidentiality

1. **Common-law confidentiality + LPP** — for solicitor mandates;
   absolute privilege for legal-advice and litigation communications
2. **Professional-code confidentiality** — CAI Code of Ethics
   (section 114), IAASA Ethical Standard, Solicitors Acts; not as
   strict as LPP but enforceable through professional discipline
3. **Statutory data protection** — GDPR + DPA 2018 for personal data;
   Industrial Designs / Patents Acts and the Trade Secrets Directive
   (transposed by S.I. 188/2018) for commercial trade secrets

### 4.2 Trade Secrets (S.I. 188/2018 — Trade Secrets Regulations)

The Trade Secrets Regulations 2018 transpose Directive 2016/943.
Trade-secret protection requires "reasonable steps under the
circumstances to keep [the information] secret". Holding client
trade-secret material on an AI platform requires technically and
organisationally reasonable safeguards.

Cyrenza measures evidencing reasonable safeguards:

* Encryption at-rest (AES-256) + in-transit (TLS 1.3)
* Tenant isolation at DB and vector-store level
* RBAC + ABAC with least-privilege
* Audit logs of all access (forensic traceability)
* SOC 2 Type II + ISO 27001:2022 + ISO 27018:2019 external attestations

### 4.3 Client-Data Lifecycle

* **Capture** — via Vault (upload, connector sync, conversation);
  each data point classified (public / internal / confidential /
  highly confidential)
* **Storage** — within the tenant perimeter; Dublin (`eu-west-1`) is
  the Irish default
* **Processing** — by licensed LLM providers under the DPA; no model
  training reuse
* **Retention** — configurable per matter; default 7 years for CAI /
  audit / tax records (aligned with section 886 TCA 1997 record
  retention); 6 years for solicitors (Statute of Limitations 1957
  for contract claims)
* **Deletion** — automatic at expiry; earlier on data subject request
  (Article 17 GDPR) where no overriding legal-hold or PII exemption

---

## 5. AML for Consulting Firms

### 5.1 Designated-Person Status

Under the Criminal Justice (Money Laundering and Terrorist Financing)
Act 2010, the following consulting profiles are "designated persons":

* **Section 25(1)(g)** — auditors, external accountants and tax
  advisers
* **Section 25(1)(h)** — TCSPs (trust and company service providers)
* **Section 25(1)(i)** — solicitors when participating in financial
  or property transactions on behalf of a client (transactional advice
  on real-estate, trust formation, company formation, opening and
  managing accounts, organisation of contributions for company
  formation, creation / operation / management of trusts and
  companies, buying and selling business entities)

Pure management / strategy consultancies WITHOUT activity in any of
the categories above are not designated persons; they are nevertheless
subject to general anti-bribery obligations and may be brought into
scope when their work touches accountancy, audit or transaction
advisory.

Supervision: Department of Justice (accountants, tax advisers,
TCSPs not in another supervisor's scope); Law Society of Ireland
(solicitors); Central Bank of Ireland (financial services).

### 5.2 Designated-Person Obligations

* Customer Due Diligence (CDD) — sections 33–37
* Enhanced Due Diligence for high-risk: PEPs, high-risk third
  countries — section 37
* Internal AML policies, controls and procedures; designated MLRO —
  section 54
* Suspicious Transaction Reporting to the Financial Intelligence Unit
  (Garda Bureau of Fraud Investigation) and Revenue — sections 42–46
* Record retention 5 years — section 55

### 5.3 Cyrenza Contribution

* `consulting-client-onboarding` agent generates a structured KYC
  file with PEP-list checks and EU / UN / OFAC sanctions screening
* Risk-tagging with audit trail
* Reviewer flags transaction patterns that may warrant STR — final
  STR decision rests with the firm's MLRO

---

## 6. Anti-Corruption + Anti-Bribery

### 6.1 Legal Framework

* **Criminal Justice (Corruption Offences) Act 2018** — replaces
  Prevention of Corruption Acts 1889–2010; section 5 (active /
  passive corruption); section 18 (corporate offence — failure to
  prevent corruption — strict liability with adequate-procedures
  defence)
* **UK Bribery Act 2010 (extraterritorial)** — section 7 strict
  liability for failure to prevent bribery applies to Irish firms
  carrying on part of their business in the UK
* **US FCPA** — for Irish firms with US subsidiaries / NYSE listings
* **Criminal Justice Act 2011** — failure-to-report duty (section 19)
  for arrestable offences including corruption
* **Standards in Public Office Act 1995 + Ethics in Public Office
  Acts** — public-sector mandates

### 6.2 Consulting-Specific Risks

Consulting firms are particularly exposed to:

* Public-sector mandates — bribery risks in procurement
* International engagements — exposure to local corruption laws
  (FCPA, UK Bribery, Loi Sapin II, Wet ter voorkoming van
  witwassen)
* Introducer / referral fees and commercial agency arrangements
* Hospitality, gifts, travel and entertainment

### 6.3 Cyrenza Support

* Compliance-programme templates aligned with the section 18
  adequate-procedures defence
* `consulting-anti-corruption-due-diligence` agent for third-party
  screening
* Reviewer agent flags output suggesting suspicious payment patterns
  (sham commissions, off-book arrangements)
* Audit trail of all recommendations made within the engagement —
  forensically defensible

---

## 7. Data Protection (GDPR + DPA 2018)

### 7.1 Role in the GDPR Architecture

* The consulting firm is typically a **processor** (Article 28 GDPR)
  for personal data of its clients — for example HR data in an HR
  restructuring engagement, customer files in a customer-analytics
  engagement, patient data in a healthcare advisory
* Where the consulting firm sets its own purpose (e.g. lead databases,
  marketing-advisory with proprietary targeting logic), it is a
  **controller** under Article 4(7)
* Cyrenza is a **sub-processor** or processor depending on the
  configuration

### 7.2 Consulting-Specific Risks

* HR data — careful handling of Article 9 special-category data
  (health, trade-union membership, ethnicity)
* Customer data and profiling — Article 22 for automated individual
  decision-making (employment screening, credit-decision support)
* Public-sector data — section 38 DPA 2018 + sectoral statutes
  (Health Service Executive Act, Education Act, etc.)
* International engagements — third-country transfer (Articles 44
  ff. GDPR; Schrems II)

### 7.3 Cyrenza Measures

* Standard Article 28 GDPR DPA
* TIA + EU SCCs + supplementary technical measures for non-EEA
  model providers
* DPIA templates for high-risk processing
* Pseudonymisation + data-minimisation by default

---

## 8. AI Governance for Consulting Firms

### 8.1 Professional-Conduct Aspects

No Irish professional code (Solicitors Acts, CAI Code of Ethics,
IAASA Ethical Standard) prohibits AI use. Core principles remain
unchanged:

* Independent professional judgment over AI output
* No adoption of AI results without review
* Confidentiality + data protection on AI deployment
* Fee transparency — AI-driven efficiency gains transparently treated
  in time-recording and billing

The Law Society of Ireland Practice Notes 2024–2026 on the use of AI
in legal practice; CAI guidance 2025 on AI-assisted audit and
advisory; and IAASA observations on AI tools all stress that:

* AI is a tool, not a substitute for professional judgment
* Professional responsibility remains with the engaged professional
* Client information about AI use is recommended; in some
  configurations supervisors expect express client notice

### 8.2 EU AI Act for Consulting Firms

Consulting firms are typically **deployers** under Article 26 of the
AI Act. High-risk classification may apply for:

* HR consulting with applicant screening (Annex III §4)
* Credit-scoring on behalf of credit institutions (Annex III §5(b))
* Public-sector consulting on welfare assessment (Annex III §5(a))
* Critical-infrastructure design / management (Annex III §2)

Deployer obligations:

* Fundamental Rights Impact Assessment (FRIA, Article 27)
* Human oversight (Articles 14 + 26)
* Documentation of serious incidents (Article 73)
* Transparency to affected persons (Article 50 for synthetic content)

Cyrenza supports:

* Risk classification per engagement
* Reviewer agents + provenance markers as the explainability layer
* FRIA templates with Irish public-law adaptation
* Incident logging in `incident_log`

---

## 9. Data Residency + Hosting

### 9.1 Available Regions

* **Dublin** — `eu-west-1` (default for Irish tenants; co-located
  with most Irish enterprise customers + the EU AWS cluster)
* **Frankfurt** — `eu-central-1` (option)
* **Paris** — `eu-west-3` (option)
* **Dublin + Frankfurt failover** — high-availability option

### 9.2 Cross-Border Restriction

By default no transfer outside the EEA. Options:

* **US FedRAMP-accredited provider** for specific use cases (with
  tenant opt-in)
* **Tenant opt-in via `cross_border_inference_consent`** for AI
  inference at international model providers
* Schrems II compliance (TIA performed; EU SCCs + supplementary
  technical measures)

### 9.3 Public-Sector Specifics

For public-sector mandates (Government Departments, Office of
Government Procurement framework agreements, semi-State bodies,
local authorities, HSE, education sector):

* Dublin hosting with EU-only inference is standard
* OGP IT-Services framework eligibility maintained
* National Cyber Security Centre (NCSC) Cyber Security Baseline
  compliance evidenced
* No third-country processing without explicit contracting-authority
  consent
* NIS 2 alignment for advice to designated essential / important
  entities

---

## 10. Certifications + Audits

* **SOC 2 Type II** — annual audit; report under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current (PII protection in cloud)
* **ISO 42001:2023** (AI management system) — target 2027
* **NCSC Cyber Security Baseline** — alignment evidenced for Irish
  public-sector mandates
* **Cyber Essentials Plus (UK)** — for cross-border consulting work
  in the UK market
* **EU Cybersecurity Certification (EUCS) — Substantial level** —
  target 2027

---

## 11. Contractual Provisions

In the Master Services Agreement (MSA) for Irish consulting firms:

1. **Data Processing Agreement (DPA) under Article 28 GDPR** with
   enhanced confidentiality clauses (covering CAI Code of Ethics
   section 114, Solicitors Acts confidentiality, IAASA Ethical
   Standard)
2. **Confidentiality** with Trade-Secrets-Regulations-compliant
   protective measures
3. **Audit rights** — annual client audit + ad-hoc on reasonable
   cause + flow-through audit access for Law Society / IAASA / CAI
   on regulator request
4. **Data localisation** — Dublin default; binding contractual
   commitment
5. **Sub-processor notification** — advance notice for each new LLM
   provider; right of objection
6. **Termination rights** + **data portability** + **handover** in
   standard formats (DOCX, XLSX, PDF, JSON, CSV)
7. **Liability cap** — for solicitor mandates, in line with
   Solicitors Acts / Law Society limits; for CAI / IAASA mandates,
   in line with the CAI Code; for non-regulated consultancies,
   12 months of fees with carve-outs for personal-data breach + gross
   negligence
8. **Insurance** — Professional Indemnity (Solicitors Acts minimum
   cover EUR 2.5m for solicitors) + Cyber + Data-Breach insurance
9. **Reversibility** — 30 days post-termination data deletion

---

## 12. Verification Checklist for External Irish Counsel

| # | Verification Item | Status |
|---|---|---|
| 1 | Accuracy of Solicitors Acts + Legal Services Regulation Act references (especially the reserved-practice scope) | To verify |
| 2 | Consistency with current CAI Code of Ethics + Bye-Laws (especially section 114 confidentiality + AML) | To verify |
| 3 | IAASA Ethical Standard + EU Audit Regulation 537/2014 NAS handling | To verify |
| 4 | Treatment of LPP for solicitor mandates including AI-assisted communications | To verify |
| 5 | Reserved-practice handling for management consultancies without in-house regulated professionals | To verify |
| 6 | Accuracy of Criminal Justice (MLTF) Act 2010 designated-person scope + retention periods | To verify |
| 7 | Criminal Justice (Corruption Offences) Act 2018 section 18 adequate-procedures workflow + UK Bribery Act extraterritorial reach | To verify |
| 8 | GDPR role clarity (processor vs controller depending on engagement type) | To verify |
| 9 | EU AI Act high-risk classification triggers in HR / credit-decision / public-sector advisory work | To verify |
| 10 | Trade Secrets Regulations 2018 reasonable-safeguards posture | To verify |
| 11 | Public-procurement requirements (S.I. 284/2016 + OGP framework eligibility) for State mandates | To verify |
| 12 | Certification fitness (NCSC Cyber Security Baseline + EU Cybersecurity Certification target) | To verify |
| 13 | Validation of MSA contractual provisions (liability cap, insurance, sub-processor flow-down) | To verify |
| 14 | Information-Barrier mechanisms for multi-client conflicts and audit / advisory split | To verify |
| 15 | Cross-border data-transfer protection (especially Ireland-US flows for US model providers) | To verify |

---

## 13. Annexes

### Annex A — Glossary

* **CAI** — Chartered Accountants Ireland
* **CPA Ireland** — Certified Public Accountants Ireland
* **IAASA** — Irish Auditing and Accounting Supervisory Authority
* **ITI** — Irish Tax Institute
* **LSRA** — Legal Services Regulatory Authority
* **OGP** — Office of Government Procurement
* **PIE** — Public Interest Entity
* **NAS** — Non-Audit Services
* **MLRO** — Money Laundering Reporting Officer
* **TCSP** — Trust or Company Service Provider
* **TAIN** — Tax Adviser Identification Number
* **TIA** — Transfer Impact Assessment
* **NCSC** — National Cyber Security Centre (Ireland)
* **DPC** — Data Protection Commission (Ireland)
* **DPA 2018** — Data Protection Act 2018
* **TCA 1997** — Taxes Consolidation Act 1997
* **ICAV** — Irish Collective Asset-management Vehicle
* **PEP** — Politically Exposed Person
* **FRIA** — Fundamental Rights Impact Assessment

### Annex B — Contacts

* **Cyrenza DPO** — disclosed in DPA
* **Cyrenza Security Team** — disclosed in MSA
* **Incident Hotline (24/7)** — disclosed in DPA

---

**Status:** DRAFT — outside Irish-counsel review pending.
Verification checklist (15 items) provided in section 12.

**Date:** May 2026
