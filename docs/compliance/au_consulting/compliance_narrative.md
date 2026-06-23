# Cyrenza — Compliance Pack for Australian Consulting Service Providers (Strategy, Management, Audit, Tax and IT Advisory)

**Status:** DRAFT (to be reviewed by Australian solicitor specialised
in professional regulation + privacy + Commonwealth procurement
before distribution to clients)
**Draft date:** May 2026
**Scope:** Cyrenza platform compliance for Australian consulting
service providers — strategy and management consultancies (MBB-style
and specialised boutiques); chartered / public accounting firms
regulated by Chartered Accountants Australia and New Zealand (CA ANZ)
and CPA Australia; statutory auditors registered with ASIC under
the Corporations Act 2001; law firms regulated under the Legal
Profession Uniform Law (NSW + VIC + WA, plus Legal Profession Acts
in QLD, SA, TAS, NT, ACT); engineering and infrastructure consultants
registered with Engineers Australia and applicable state
architectural / professional-engineer regulators; HR-advisory and
IT consultancies; and public-sector consultants engaged with
Commonwealth, State and Local Government clients
**Audience:** Managing Partner / CEO / CISO / Privacy Officer /
Compliance Officer of the consulting firm; in-house counsel
evaluating AI solutions; external regulator (Law Society of NSW /
VIC / etc., CA ANZ / CPA Australia, ASIC, APRA, OAIC); Commonwealth
Procurement Officer

---

## 1. Executive Summary

This document describes Cyrenza's compliance posture against the
regulatory, professional-conduct and contractual obligations that
apply to Australian consulting service providers using an AI platform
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

1. **Legal Profession Uniform Law (LPUL) (NSW + VIC + WA)** + **Legal
   Profession Acts (QLD, SA, TAS, NT, ACT)** — reserved-practice
   framework for Australian legal practitioners; State Law Society
   disciplinary jurisdiction; Australian equivalent of UPL
2. **Corporations Act 2001 (Cth)** — Part 9.2 registered company
   auditors and authorised audit companies; Part 9.2A audit firm
   transparency
3. **Chartered Accountants Australia and New Zealand (CA ANZ) +
   CPA Australia + IPA Codes of Ethics (APES 110)** — confidentiality,
   independence, professional-competence obligations administered
   by APESB (Accounting Professional and Ethical Standards Board)
4. **Tax Agent Services Act 2009 (Cth)** + **Tax Practitioners Board
   (TPB) Code of Professional Conduct** — registered tax agents and
   BAS agents
5. **Privacy Act 1988 (Cth)** + **Australian Privacy Principles (APP)**
   + **Notifiable Data Breach (NDB) Scheme** + Privacy Act 1988
   amendments (2022 + Privacy Act Review reforms 2024–2026)
6. **AML/CTF Act 2006 (Cth) + Tranche 2 Reform 2026** — extends
   reporting obligations to lawyers, accountants, real-estate
   professionals, trust and company service providers, dealers in
   precious metals and stones (transitioning into force from
   1 July 2026)
7. **Criminal Code Act 1995 (Cth) Division 70 (foreign bribery) +
   Division 141 (domestic bribery)** + state criminal codes for
   private-sector bribery
8. **Corporations Act 2001 (Cth) section 1317AC + Treasury Laws
   Amendment (Combatting Corporate Crime) Act 2024** — failure-to-
   prevent foreign-bribery corporate offence (in force from
   8 September 2024) with adequate-procedures defence
9. **Voluntary AI Safety Standard (Department of Industry, Science
   and Resources, September 2024)** + **AI Ethics Principles (DISR
   2019)** + **Australian Government's Interim Response to the AI
   Safe and Responsible AI consultation (2024)** — voluntary but
   widely adopted by Commonwealth and ASX-200
10. **APRA CPS 230 (Operational Risk Management, in force 1 July
    2025)** + **APRA CPS 234 (Information Security)** — for consulting
    representing material outsourcing for APRA-regulated entities
11. **Security of Critical Infrastructure (SOCI) Act 2018** — for
    consultants advising designated CI entities
12. **Commonwealth Procurement Rules + AusTender + Indigenous
    Procurement Policy** — for Commonwealth-government mandates
13. **Public Interest Disclosure Act 2013 (Cth) + State equivalents**
    — whistleblowing framework relevant to public-sector and large
    private-sector consulting firms
14. **PJCIS critical-technology shareholding scrutiny** (under SOCI
    + Foreign Investment Review Board) — for consulting firms with
    foreign-controlled shareholding advising on CI

---

## 2. Professional-Services Regulatory Framework

### 2.1 Reserved Practice and Unauthorised Practice (UPL Equivalents)

Three reserved-practice frameworks apply to Australian consulting
firms:

**(a) Reserved legal services — Legal Profession Uniform Law (NSW + VIC + WA) and state Legal Profession Acts (QLD, SA, TAS, NT, ACT)**

Section 10 LPUL (and equivalents) reserves "engaging in legal
practice" — defined as practising law for fee, gain or reward — to
holders of an Australian Practising Certificate. Section 11 LPUL
makes engaging in legal practice without a current PC an offence.
Foreign-law work by Australian Registered Foreign Lawyers (ARFLs)
is permitted within the foreign-law scope.

Penalty under LPUL section 11: AUD 25,000 fine; for second offence,
AUD 50,000 + imprisonment up to 2 years.

**(b) Reserved audit work — Corporations Act 2001 Part 9.2**

Statutory audits of Australian companies are reserved to registered
company auditors and authorised audit companies registered with
ASIC. Holding out as a registered company auditor without ASIC
registration is an offence.

For listed-entity audits, ASIC + ASX listing rules apply additional
independence standards and audit committee approvals.

**(c) Tax-agent registration — Tax Agent Services Act 2009**

Tax representation before the ATO is reserved to registered tax
agents under the TASA 2009; the TPB Code of Professional Conduct
applies. Holding out as a tax agent without TPB registration is an
offence under section 50-5 TASA.

**Implications for Cyrenza deployment:**

Cyrenza is NOT a legal practitioner, registered company auditor or
registered tax agent. Cyrenza is a tool that supports the regulated
professional in producing professional work product. Professional-
conduct responsibility for the content, quality and suitability of
any deliverable remains with the responsible professional.

* Default disclaimer: "Produced with Cyrenza AI assistance; final
  professional judgment and responsibility rest with the engaged
  professional / firm partner"
* Reviewer agents flag output that touches a reserved area (e.g.
  "This statement contains a concrete legal qualification —
  Australian legal practitioner review required" or "This statement
  contains a tax position — registered tax agent sign-off required")
* For non-regulated management consultancies, explicit guardrails
  prevent AI-generated output from constituting reserved legal
  services under LPUL section 10

### 2.2 Confidentiality + Legal Professional Privilege

Australian legal practitioners are subject to confidentiality
obligations under the Legal Profession Uniform Conduct (Solicitors)
Rules 2015 (rule 9) + state equivalents. Australia recognises both
legal-advice privilege (client-legal-privilege under sections 118–120
of the Evidence Act 1995 (Cth)) and litigation privilege.

Public accountants are subject to APES 110 Code of Ethics (section
114 confidentiality).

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
  teams within the same tenant — critical for hybrid CA ANZ /
  CPA-regulated firms

### 2.3 Independence (ASIC + APES 110)

Registered company auditors are subject to independence requirements
under the Corporations Act 2001 (sections 324CA–324CK) + APES 110
Part 4A (independence — audit and review engagements):

* General requirement of independence
* Specific prohibition of conflicting employment, financial interests,
  business relationships
* Audit-engagement-partner rotation (5 years for listed-entity audits)
* Non-audit-services restrictions for listed entities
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
* Independence (especially for ASIC-regulated audit work)
* Conflict-of-interest screening (existing clients, opposing parties)
* AML risk assessment under AML/CTF Act 2006 (and Tranche 2 Reform
  2026 for newly-covered entities)
* Public-procurement eligibility (Commonwealth Procurement Rules) for
  Commonwealth-government mandates
* APRA CPS 230 material-outsourcing test for APRA-regulated mandates
* Tax-agent / BAS-agent obligations under TASA 2009

Cyrenza provides:

* Standardised engagement-acceptance workflows aligned with LPUL +
  APES 110 + TPB Code
* Conflict-screening tool against tenant's existing client list
* Engagement-letter templates compatible with LPUL + APES 110 + TASA

### 3.2 Engagement Letter (Costs Disclosure / Letter of Engagement)

Mandatory contents:

* Scope of work (deliverables, exclusions)
* Fee basis — for legal practitioners under LPUL Part 4.3, costs
  disclosure obligations apply (lump sum, time-and-materials,
  conditional, contingency-prohibited)
* Liability limitation — Professional Standards Schemes (Professional
  Standards Councils, under state Professional Standards Acts) cap
  certain professional liabilities for participating accounting +
  legal firms; for non-regulated consultancies, market practice
  caps at 12 months of fees with carve-outs
* Confidentiality and IT-security undertakings
* Sub-processor flow-down for AI processing of client data
* Termination, complaints procedure (state Legal Services
  Commissioner) and dispute resolution
* APRA CPS 230 + CPS 234 mandated clauses for material outsourcing
  to APRA-regulated entities

Cyrenza tool `consulting-engagement-letter-builder` generates LPUL +
APES 110 + TASA-compliant letters with standard liability
limitations and AI-disclosure clauses.

### 3.3 Scope-Drift Control

Cyrenza mechanisms:

* Engagement scope held in `engagement_metadata` schema
* Reviewer agents flag output that exceeds the documented scope
* Change-order workflow with client sign-off required for scope
  expansion before extra-scope deliverables proceed

---

## 4. Confidentiality + Client-Data Handling

### 4.1 Three Layers of Confidentiality

1. **Common-law confidentiality + client-legal-privilege** — for
   legal practitioner mandates; client-legal-privilege under sections
   118–120 Evidence Act 1995 (Cth); litigation privilege
2. **Professional-code confidentiality** — APES 110 section 114,
   Solicitors Conduct Rule 9
3. **Statutory data protection** — Privacy Act 1988 (Cth) + APP for
   personal information; common-law breach of confidence + state
   trade-secret protection (no codified federal Trade Secrets Act)

### 4.2 Trade Secrets and Confidential Information

Australia protects trade secrets through common-law breach of
confidence (Coco v AN Clark) + contractual NDAs + Criminal Code
Division 478 for unauthorised computer access. Holding client
confidential information on an AI platform requires technically
and organisationally reasonable safeguards.

Cyrenza measures:

* Encryption at-rest (AES-256) + in-transit (TLS 1.3)
* Tenant isolation at DB and vector-store level
* RBAC + ABAC with least-privilege
* Audit logs of all access (forensic traceability)
* SOC 2 Type II + ISO 27001:2022 + ISO 27018:2019 external
  attestations
* IRAP (Information Security Registered Assessors Program) target
  for Commonwealth mandates

### 4.3 Client-Data Lifecycle

* **Capture** — via Vault (upload, connector sync, conversation);
  each data point classified (public / internal / confidential /
  highly confidential)
* **Storage** — within the tenant perimeter; Sydney
  (`ap-southeast-2`) is the Australian default
* **Processing** — by licensed LLM providers under the DPA; no model
  training reuse
* **Retention** — configurable per matter; default 7 years for CA ANZ /
  audit / tax records; 7 years for legal matters (state Legal
  Profession Acts mandate retention of trust records and most
  practice records)
* **Deletion** — automatic at expiry; earlier on data subject request
  where no overriding retention obligation under Privacy Act + APP
  + ATO + ASIC + state legal requirements

---

## 5. AML for Consulting Firms

### 5.1 Designated-Service / Reporting-Entity Status

Under the AML/CTF Act 2006 and the Tranche 2 Reform 2026 (in force
from 1 July 2026), the following consulting profiles are reporting
entities:

* **Tranche 1 (existing)** — financial-services providers including
  consultants providing certain designated services (e.g. issuing
  designated services on behalf of FIs)
* **Tranche 2 (from 1 July 2026)** — extends to:
  - **Lawyers** when providing designated services (real-estate
    transactions, managing client money, organising contributions for
    company formation, buying / selling business entities)
  - **Accountants** when providing designated services (similar scope
    + tax advice in certain configurations)
  - **Real-estate professionals** for property transactions
  - **TCSPs** (trust and company service providers)
  - **Dealers in precious metals / stones** for high-value transactions

Pure management / strategy consultancies WITHOUT activity in any
designated-services category are not reporting entities; they remain
nevertheless subject to anti-bribery and proceeds-of-crime obligations.

Supervision: AUSTRAC (federal AML/CTF regulator); state Legal Services
Commissioners and Law Societies for legal-practitioner conduct;
CA ANZ / CPA Australia / IPA for accounting-profession conduct.

### 5.2 Reporting-Entity Obligations

* Customer Due Diligence (KYC / CDD)
* Enhanced Due Diligence for high-risk: PEPs, high-risk countries
* AML/CTF program (Part A risk-based + Part B procedures + designated
  ML/CTF compliance officer)
* Suspicious Matter Reports (SMRs) to AUSTRAC
* International Funds Transfer Instruction reports (IFTIs)
* Threshold Transaction Reports (TTRs) for cash transactions
  AUD 10,000+
* Record retention 7 years

### 5.3 Cyrenza Contribution

* `consulting-client-onboarding` agent generates a structured KYC
  file with PEP-list checks, EU / UN / OFAC / DFAT sanctions
  screening
* Risk-tagging with audit trail
* Reviewer flags transaction patterns warranting SMR — final SMR
  decision rests with the firm's AML/CTF Compliance Officer
* Tranche 2 Reform-readiness templates for newly-covered consulting
  profiles

---

## 6. Anti-Corruption + Anti-Bribery

### 6.1 Legal Framework

* **Criminal Code Act 1995 (Cth) Division 70** — foreign-bribery
  offence (bribery of a foreign public official); maximum penalty
  for individuals 10 years imprisonment / AUD 2.625m fine; for
  corporations the greater of AUD 27.5m / 3x benefit / 10 % of
  annual turnover
* **Criminal Code Act 1995 (Cth) Division 141** — domestic-bribery
  (bribery of Commonwealth public officials)
* **State criminal codes** — private-sector bribery and secret
  commissions in NSW, VIC, etc.
* **Treasury Laws Amendment (Combatting Corporate Crime) Act 2024 +
  Corporations Act 2001 section 1317AC** — failure-to-prevent
  foreign-bribery corporate offence (in force 8 September 2024) with
  adequate-procedures defence; corporations strictly liable for
  associates' bribery unless adequate procedures in place
* **US FCPA** — for Australian firms with US subsidiaries / NYSE
  listings
* **UK Bribery Act 2010 (extraterritorial)** — for Australian firms
  carrying on part of their business in the UK
* **Public Interest Disclosure Act 2013 (Cth)** + state PID Acts —
  whistleblowing protection

### 6.2 Consulting-Specific Risks

Consulting firms are particularly exposed to:

* Public-sector mandates with Commonwealth, State and Local
  Government clients
* International engagements — exposure to foreign-bribery and
  local corruption laws
* Introducer / referral fees and commercial-agent arrangements
* Hospitality, gifts, travel and entertainment

### 6.3 Cyrenza Support

* Compliance-programme templates aligned with the section 1317AC
  adequate-procedures defence and AGD's Foreign Bribery: Guidelines
  for Adequate Procedures (in development)
* `consulting-anti-corruption-due-diligence` agent for third-party
  screening
* Reviewer agent flags output suggesting suspicious payment patterns
  (sham commissions, off-book arrangements)
* Audit trail of all recommendations made within the engagement —
  forensically defensible

---

## 7. Data Protection (Privacy Act 1988 + APP + NDB Scheme)

### 7.1 Role in the Privacy Architecture

* The consulting firm is typically a **APP entity** for personal
  information of its clients — for example HR data, customer files
* Cyrenza acts as a service provider in handling APP-entity data;
  contractual obligations flow through the DPA
* Note: Australian privacy law does not formally distinguish
  controller / processor as GDPR does — APP entities are
  collectively responsible for compliance with the APPs

### 7.2 Consulting-Specific Risks

* Sensitive information (APP 3.3 + Privacy Act section 6) — health,
  racial / ethnic origin, political opinions, religious beliefs,
  trade-union membership, sexual orientation, genetic / biometric
  information, criminal record
* Direct marketing (APP 7) — extra protections for direct-marketing
  use of personal information
* Cross-border disclosure (APP 8) — accountability for overseas
  recipients
* Notifiable Data Breach Scheme (Privacy Act Part IIIC) — mandatory
  notification to OAIC and affected individuals where likely
  serious harm

### 7.3 Privacy Act Review Reforms (2024–2026)

The 2024 First-Tranche Privacy Act Amendment introduces:

* Children's Online Privacy Code (in development)
* Direct right of action for breach (proposed)
* New criminal offence for serious privacy infringements
* Statutory tort for serious invasions of privacy (state-level
  in some jurisdictions)
* Substantially expanded penalties (max for serious / repeated
  interference with privacy: AUD 50m / 30 % of turnover / 3x benefit)

### 7.4 Cyrenza Measures

* Standard Privacy Act 1988 + APP-compliant agreement
* APP 8 cross-border transfer compliance via Cyrenza's accountability
  framework + supplementary technical measures
* PIA (Privacy Impact Assessment) templates for high-risk processing
* Pseudonymisation + data-minimisation by default
* NDB Scheme workflow (OAIC + impacted individuals)

---

## 8. AI Governance for Consulting Firms

### 8.1 Professional-Conduct Aspects

No Australian professional code (LPUL, Corporations Act, APES 110,
TASA) prohibits AI use. Core principles remain unchanged:

* Independent professional judgment over AI output
* No adoption of AI results without review
* Confidentiality + privacy on AI deployment
* Fee transparency — AI-driven efficiency gains transparently treated

The Law Society of NSW Solicitors and Generative AI Guidelines
(2024); Victorian Legal Services Board + Commissioner Generative
AI guidance 2024; CA ANZ / CPA Australia AI in audit + advisory
2024–2025; and ATO observations on AI-prepared lodgements all stress
that:

* AI is a tool, not a substitute for professional judgment
* Professional responsibility remains with the engaged professional
* Client information about AI use is recommended

### 8.2 Voluntary AI Safety Standard (DISR September 2024)

The Voluntary AI Safety Standard (10 guardrails) is voluntary but
expected by Commonwealth and large private-sector clients:

1. Establish, implement and publish an accountability process
2. Establish and implement a risk-management process
3. Protect AI systems and implement data governance
4. Test AI models and systems and evaluate ongoing
5. Enable human control or intervention
6. Inform end-users about AI-enabled decisions, interactions and
   content
7. Establish processes to challenge AI-enabled use, decisions or
   outcomes
8. Be transparent about data, models and systems
9. Keep and maintain records to allow third parties to assess
   compliance
10. Engage stakeholders meaningfully

### 8.3 AI Ethics Principles (DISR 2019)

Eight principles: human-centred values, fairness, privacy and
security, reliability and safety, transparency and explainability,
contestability, accountability, human-society wellbeing.

### 8.4 Cyrenza Support

* Risk classification per engagement
* Reviewer agents + provenance markers as the explainability layer
* Voluntary AI Safety Standard 10-guardrail attestation pack
* AI Ethics Principles alignment statement
* Incident logging in `incident_log`

---

## 9. Data Residency + Hosting

### 9.1 Available Regions

* **Sydney** — `ap-southeast-2` (default for Australian tenants;
  IRAP-assessed; co-located with Commonwealth and ASX-200 cloud
  workloads)
* **Melbourne** — `ap-southeast-4` (option, for redundancy + state
  preference)
* **Singapore** — `ap-southeast-1` (option)
* **Sydney + Melbourne failover** — high-availability option

### 9.2 Cross-Border Restriction

By default no transfer outside Australia. Options:

* **US FedRAMP-accredited provider** for specific use cases (with
  tenant opt-in + APP 8 compliance)
* **Tenant opt-in via `cross_border_inference_consent`** for AI
  inference at international model providers
* APP 8 cross-border accountability via SCCs equivalent + supplementary
  technical measures

### 9.3 Public-Sector + Critical-Infrastructure Specifics

For Commonwealth-government, State-government, Local-Government and
SOCI-designated mandates:

* Sydney hosting with regional inference is standard
* IRAP (PROTECTED) assessment maintained for Commonwealth eligibility
* Hosting Certification Framework (HCF) Strategic Hosting status
  target
* APRA CPS 230 + CPS 234 contract clauses flowed through for
  APRA-regulated mandates
* No third-country processing without explicit contracting-authority
  consent
* SOCI Act compliance for advice on Critical Infrastructure assets

---

## 10. Certifications + Audits

* **SOC 2 Type II** — annual audit; report under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current (PII protection in cloud)
* **ISO 42001:2023** (AI management system) — target 2027
* **IRAP (Information Security Registered Assessors Program)
  PROTECTED** — target Q4 2026 (critical for Commonwealth mandates)
* **Hosting Certification Framework (HCF) Strategic Hosting** —
  target 2027 (ASD-certified hosting for Commonwealth use)
* **Voluntary AI Safety Standard 10-guardrail attestation** —
  current

---

## 11. Contractual Provisions

In the Master Services Agreement (MSA) for Australian consulting
firms:

1. **Privacy Act 1988 + APP-compliant Data Processing Agreement** with
   enhanced confidentiality clauses (covering APES 110 section 114,
   Solicitors Conduct Rule 9, APRA CPS 230 + CPS 234)
2. **Confidentiality** with common-law breach-of-confidence and
   contractual protection
3. **Audit rights** — annual client audit + ad-hoc on reasonable
   cause + flow-through audit access for Law Society / ASIC / APRA /
   AUSTRAC on regulator request
4. **Data localisation** — Sydney default; binding contractual
   commitment
5. **Sub-processor notification** — advance notice for each new LLM
   provider; right of objection
6. **Termination rights** + **data portability** + **handover** in
   standard formats (DOCX, XLSX, PDF, JSON, CSV)
7. **Liability cap** — for legal-practitioner mandates, in line with
   Professional Standards Schemes; for CA ANZ / CPA-regulated mandates,
   in line with Professional Standards Schemes; for non-regulated
   consultancies, 12 months of fees with carve-outs for personal-
   information breach + gross negligence
8. **Insurance** — Professional Indemnity (Professional Standards
   Scheme cap conditional on minimum cover, typically AUD 1.5m –
   AUD 75m) + Cyber + Data-Breach insurance
9. **Reversibility** — 30 days post-termination data deletion
10. **APRA CPS 230 + CPS 234 mandatory clauses** where applicable
    (audit access, sub-processor consent, business continuity, data
    segregation, exit management, notification of operational
    incidents)

---

## 12. Verification Checklist for External Australian Counsel

| # | Verification Item | Status |
|---|---|---|
| 1 | Accuracy of LPUL + state Legal Profession Act references (especially reserved-practice scope and ARFL handling) | To verify |
| 2 | Consistency with current APES 110 Code of Ethics (especially section 114 confidentiality + Part 4A independence) | To verify |
| 3 | Corporations Act 2001 Part 9.2 + ASIC Practice Monitoring + listed-entity audit independence handling | To verify |
| 4 | Treatment of client-legal-privilege (Evidence Act sections 118–120) for solicitor mandates including AI-assisted communications | To verify |
| 5 | Reserved-practice handling for management consultancies without in-house regulated professionals | To verify |
| 6 | Accuracy of AML/CTF Act 2006 + Tranche 2 Reform 2026 designated-services scope + retention periods (7 years) | To verify |
| 7 | Criminal Code Division 70 + section 1317AC adequate-procedures defence + UK Bribery Act extraterritorial reach | To verify |
| 8 | Privacy Act + APP role clarity (APP-entity status; cross-border disclosure under APP 8) | To verify |
| 9 | Voluntary AI Safety Standard alignment + AI Ethics Principles + Privacy Act Review reforms readiness | To verify |
| 10 | Common-law breach-of-confidence reasonable-safeguards posture | To verify |
| 11 | Commonwealth Procurement Rules + IRAP eligibility for Commonwealth mandates | To verify |
| 12 | Certification fitness (IRAP PROTECTED + HCF Strategic Hosting target) | To verify |
| 13 | Validation of MSA contractual provisions (liability cap, Professional Standards Schemes, APRA CPS 230 + CPS 234 flow-through) | To verify |
| 14 | Information-Barrier mechanisms for multi-client conflicts and audit / advisory split | To verify |
| 15 | Cross-border data-transfer protection under APP 8 (especially Australia-US flows for US model providers) | To verify |

---

## 13. Annexes

### Annex A — Glossary

* **CA ANZ** — Chartered Accountants Australia and New Zealand
* **CPA Australia** — Certified Practising Accountants Australia
* **IPA** — Institute of Public Accountants
* **APESB** — Accounting Professional and Ethical Standards Board
* **APES 110** — APESB Code of Ethics for Professional Accountants
* **TPB** — Tax Practitioners Board
* **TASA** — Tax Agent Services Act 2009
* **LPUL** — Legal Profession Uniform Law (NSW + VIC + WA)
* **ARFL** — Australian Registered Foreign Lawyer
* **ASIC** — Australian Securities and Investments Commission
* **APRA** — Australian Prudential Regulation Authority
* **AUSTRAC** — Australian Transaction Reports and Analysis Centre
* **OAIC** — Office of the Australian Information Commissioner
* **DISR** — Department of Industry, Science and Resources
* **APP** — Australian Privacy Principles
* **NDB** — Notifiable Data Breaches Scheme
* **SOCI** — Security of Critical Infrastructure Act 2018
* **IRAP** — Information Security Registered Assessors Program
* **HCF** — Hosting Certification Framework
* **PEP** — Politically Exposed Person
* **SMR** — Suspicious Matter Report
* **TTR** — Threshold Transaction Report
* **IFTI** — International Funds Transfer Instruction
* **PIA** — Privacy Impact Assessment

### Annex B — Contacts

* **Cyrenza Privacy Officer** — disclosed in DPA
* **Cyrenza Security Team** — disclosed in MSA
* **Incident Hotline (24/7)** — disclosed in DPA

---

**Status:** DRAFT — outside Australian counsel review pending.
Verification checklist (15 items) provided in section 12.

**Date:** May 2026
