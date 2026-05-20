# Cyrenza — Compliance with Requirements Applicable to Irish Solicitors and Barristers

**Status:** DRAFT (to be validated by Irish counsel specialising in
data protection + professional conduct law before circulation to clients)
**Draft date:** May 2026
**Scope:** Cyrenza platform compliance for Irish solicitors regulated
by the Law Society of Ireland + Legal Services Regulatory Authority
(LSRA), and barristers regulated by the Bar Council + LSRA
**Audience:** CISO / DPO / Managing Partner / Compliance Officer of
client firm; in-house counsel evaluating AI legal-services platforms;
external auditor

---

## 1. Executive summary

This document describes the compliance posture of Cyrenza with
respect to the regulatory and professional-conduct requirements
applicable to Irish legal professionals when using an AI platform
to produce legal services for their clients.

Cyrenza provides a SaaS generative AI platform specialised by vertical
(legal, finance, commercial + residential real estate, insurance,
consulting, marketing, business operations) with 187+ specialist
agents.

**Regulatory + professional-conduct frameworks of reference:**

1. **Solicitors Acts 1954-2008** — primary legislation regulating
   solicitors in Ireland
2. **Legal Services Regulation Act 2015 (LSRA Act 2015)** — established
   Legal Services Regulatory Authority (LSRA) + LSRA Tribunal +
   Independent Adjudicator framework
3. **Solicitors (Professional Practice, Conduct and Discipline)
   Regulations 1997-2024** — and successor regulations
4. **Code of Conduct for Solicitors** (Law Society of Ireland) +
   **Code of Conduct of the Bar of Ireland** (for barristers)
5. **Regulation (EU) 2016/679 (GDPR)**
6. **Data Protection Act 2018 (DPA 2018)** — Irish national
   implementation
7. **Criminal Justice (Money Laundering and Terrorist Financing) Act
   2010** + 2018 amendments (CJA 2010-2018)
8. **Regulation (EU) 2024/1689 (AI Act)**
9. **Companies Act 2014** — primary corporate law statute
10. **Murphy v Corporation of Dublin [1972] IR 215** — Irish Supreme
    Court case confirming legal professional privilege

---

## 2. Professional conduct framework

### 2.1 Core values + duties of Irish legal professionals

Per the **Solicitors Acts** + **LSRA Act 2015** + **Code of Conduct
for Solicitors**, Irish solicitors owe duties to:

* **The court** (overriding duty)
* **The client** — confidentiality, competence, loyalty, no conflict
* **The profession** — integrity, dignity
* **Other solicitors** — courtesy, fair dealing
* **Third parties** — honesty in dealings

Cyrenza is designed to support these duties: the platform provides
decision-support and content-production tools without replacing the
professional judgment of the solicitor or barrister. Outputs produced
with Cyrenza assistance are the work of the legal professional, who
retains full professional responsibility.

### 2.2 Confidentiality + Legal Professional Privilege

The **Code of Conduct for Solicitors (Code 5)** + **LSRA Code of
Practice** + **Murphy v Corporation of Dublin [1972] IR 215** (Supreme
Court) confirm:

* **Legal professional privilege** — absolute protection against
  compulsory disclosure (subject to narrow exceptions, e.g.,
  fraud/iniquity)
* **Confidentiality** — duty to preserve client secrets indefinitely
* Coverage: client identity, instructions, advice given,
  correspondence, notes, all professional engagement information
* Solicitor-client communications + work product privilege both
  apply (litigation privilege also)
* Communications with EU in-house counsel: post-Akzo Nobel (CJEU
  C-550/07P, 2010), in-house counsel communications NOT protected
  under EU competition law (significant for cross-border M&A)

**Criminal sanction for breach:** No specific criminal offence under
Irish law (unlike continental jurisdictions); professional
discipline + civil tort liability (breach of confidence under
Coco v AN Clark Engineers [1969] RPC 41 framework) + potential
civil contempt.

**Implications for Cyrenza usage:**

1. **Hosting in jurisdiction respecting legal professional privilege**
   — Cyrenza offers hosting in Ireland (`eu-west-1` Dublin — current
   default), Germany, France, Netherlands, avoiding jurisdictions
   with inadequate privilege protection.

2. **Strict tenant isolation (multi-tenancy)** — client firm data is
   never accessible to another client firm. Technical isolation:
   PostgreSQL Row-Level Security + per-tenant Weaviate isolation +
   per-tenant encryption.

3. **Matter-level isolation** — within the same firm, Cyrenza supports
   matter-level access control, enabling Chinese walls / information
   barriers for conflict-of-interest management.

4. **No use of client data for model training** — data processed by
   Cyrenza on behalf of a client firm is NEVER used to train or
   improve foundation models (Anthropic Claude, OpenAI GPT, Google
   Gemini). Contractual commitment in DPA with each model provider.

5. **Restricted Cyrenza staff access to client data** — Cyrenza
   personnel do not access client professional data except on explicit
   client request for technical support. Every intervention logged in
   immutable audit trail.

6. **End-to-end encryption** — data encrypted at rest (AES-256) and
   in transit (TLS 1.3). Keys managed via KMS with periodic rotation.

### 2.3 Conflicts of interest

The **Code of Conduct for Solicitors (Code 4)** + **Solicitors
Regulations** prohibit acting for clients with conflicting interests
(actual or apparent) without informed consent.

Cyrenza supports conflict management:

* **Native ethical-walls / Chinese walls mechanism** — firms can
  configure information barriers between teams
* **Conflict checking** — `legal-conflict-checker` agent produces
  conflict reports cross-referencing client + matter databases
* **Immutable audit log** of cross-matter access
* **Firm-administrator validation** for wall removal

### 2.4 Law Society of Ireland + LSRA position on AI

The **Law Society of Ireland** has issued guidance on AI use:

* **Solicitors and Generative AI Practice Guidance 2024** —
  emphasises verification + competence + client information

The **Bar Council of Ireland** has similar guidance for barristers.

Key principles:

* **Competence (Code 1)** — solicitor using AI must understand
  limitations + verify outputs systematically (case authorities,
  citations, legal analysis)
* **Client information** — inform client of AI tool use in service
  production
* **Prudence** — do not delegate to AI tasks requiring human judgment
* **Systematic output verification** — solicitor must review and
  verify every AI output before incorporating in client services

Cyrenza integrates supporting technical features:

* **Automatic reviewer system (artifact reviewer)**
* **Provenance markers (PROV markers)**
* **Confidence indicators**

---

## 3. Data protection (GDPR + DPA 2018)

### 3.1 General framework

Cyrenza processes personal data as **data processor (processor)
under art. 4(8) GDPR** for client firms, who are **controllers
under art. 4(7) GDPR**.

**Lawful bases for processing:**

* Performance of contract (art. 6(1)(b) GDPR)
* Legitimate interest of controller (art. 6(1)(f) GDPR) — service
  improvement, security
* Consent (art. 6(1)(a) GDPR) — optional features

### 3.2 Categories of data processed

* **User identification data** — name, surname, professional email,
  function, firm
* **Professional data confided by client** — legal documents, notes,
  analyses, communications, court documents (some may include
  third-party personal data)
* **Technical data** — access logs, performance metrics

**Special category data** (art. 9 GDPR + ss.36-44 DPA 2018) —
Cyrenza may process sensitive data via solicitor use. Subject to:

* General GDPR + DPA 2018 framework
* Children First Act 2015 + sectoral guidance (DPC) for child data
* Health Information and Quality Authority (HIQA) framework for
  healthcare contexts

### 3.3 Data localisation + international transfers

**Storage regions available for Irish firms:**

* **Ireland (Dublin)** — `eu-west-1` (current default — Irish-hosted
  for Irish firms)
* **Germany (Frankfurt)** — `eu-central-1`
* **France (Paris)** — `eu-west-3`
* **Netherlands (Amsterdam)** — `eu-west-3` (planned H2 2026)

**Transfers outside the EEA:**

Commitment to not transfer client data outside EU/EEA without
explicit consent, except:

* API calls to foundation models — by default in European regions;
  transfers outside EEA only if requested model not available in
  EEA region and with tenant consent
* Technical support — Cyrenza personnel access from outside EEA
  only on explicit request + complete traceability

**Safeguards for non-EEA transfers (art. 46 GDPR):**

* European Commission Standard Contractual Clauses (SCCs — Decision
  2021/914)
* Transfer Impact Assessment (TIA) per CJEU Schrems II (C-311/18,
  16 July 2020)
* EU-US Data Privacy Framework (EU-US DPF — adequacy Decision
  2023/1795 of 10 July 2023) for transfers to certified US
  recipients
* Supplementary technical measures (end-to-end encryption,
  pseudonymisation)
* No transfer to non-DPF-certified US recipients of legally privileged
  data without explicit agreement + enhanced DPA

### 3.4 Data subject rights

Cyrenza provides technical means to support data subject rights:

* **Right of access** (art. 15 GDPR) — API endpoint + GDPR export
* **Right to rectification** (art. 16 GDPR)
* **Right to erasure** (art. 17 GDPR) — `/v1/gdpr/data-purge`
  endpoint with full cascade + 30-day response window
* **Right to restriction** (art. 18 GDPR)
* **Right to data portability** (art. 20 GDPR)
* **Right to object** (art. 21 GDPR)
* **Automated decision-making** (art. 22 GDPR) — Cyrenza does not
  make purely automated decisions with legal effects

### 3.5 Security of processing (art. 32 GDPR)

* **Encryption** — AES-256 at rest; TLS 1.3 in transit; key
  rotation 90 days
* **Pseudonymisation** — where technically feasible
* **Availability** — SLA 99.9%; daily backups; DR plan annually
  tested
* **Security testing** — quarterly pen-test by external qualified
  third party; annual SOC 2 Type II audit; ISO 27001 + ISO 27018
  certification
* **Intrusion detection** — 24/7 SIEM + dedicated SOC team
* **Incident management** — documented procedure + DPC notification
  within 72h on breach (art. 33 GDPR) + client firm notification
  within 24h

### 3.6 Breach notification (arts. 33-34 GDPR)

* **DPC** — 72 hours
* **Client firm** — 24 hours
* **Data subjects** (art. 34 GDPR) — under client firm responsibility
  with Cyrenza assistance

### 3.7 Data Protection Officer (DPO)

Cyrenza has appointed a DPO; coordinates communicated in DPA with
each client firm.

### 3.8 Supervisory authority — DPC

The **Data Protection Commission (DPC)**, located at 21 Fitzwilliam
Square South, Dublin 2 D02 RD28, is the competent authority for
Cyrenza in Ireland.

**Important note:** The DPC is the EU lead supervisory authority
for many international tech companies (Google, Meta, X, TikTok,
Apple) headquartered in Ireland under the GDPR one-stop-shop
mechanism. The DPC's approach to enforcement (notably Helen Dixon
era 2014-2024) sets precedent for the wider EU.

Cyrenza cooperates fully with the DPC. Client firms retain their
right to complain to the DPC.

---

## 4. Anti-Money Laundering (CJA 2010-2018)

### 4.1 Framework applicable to Irish solicitors

Irish solicitors are subject to AML obligations under the **Criminal
Justice (Money Laundering and Terrorist Financing) Act 2010** (CJA
2010) + 2018 amendments + **Beneficial Ownership of Companies
Regulations 2019** when:

* Carrying out financial or real-estate transactions for client
* Forming, managing, or administering companies
* Forming, managing, or administering trusts or similar structures
* Buying/selling business interests, shares, or other securities

The supervisory authority is the **Law Society of Ireland**
(statutory functions delegated under CJA 2010 + LSRA Act 2015) +
**FIU-Ireland** (financial intelligence unit at An Garda Síochána),
which receives Suspicious Transaction Reports (STRs).

### 4.2 Cyrenza's contribution to AML compliance

* **Customer Due Diligence (CDD / KYC)** — `legal-client-onboarding`
  agent produces structured KYC files
* **Risk assessment** — risk classification (low / standard / high)
* **Diligence documentation** — automatic audit trails
* **Sanctions screening** — optional integration with consolidated
  sanctions lists (EU, OFAC, UN)

**IMPORTANT:** Cyrenza does not replace solicitor judgment in
qualifying a situation as suspicious under section 42 CJA 2010. STR
filing with FIU-Ireland remains a solicitor decision under the
filtering arrangement with the Law Society of Ireland.

### 4.3 AML data retention

Per **section 35 CJA 2010**, solicitors must retain documentation
**5 years** from end of business relationship.

Cyrenza automatically configures 5-year retention for KYC files +
AML diligence documents, with hold against premature deletion.

---

## 5. AI Act — EU Regulation 2024/1689

### 5.1 Application to Cyrenza and user firms

Regulation (EU) 2024/1689 entered into force 1 August 2024 with
phased application (2025-2027).

**Cyrenza classification:** General Purpose AI (GPAI) system per art.
3(63) AI Act, based on foundation models. As integrator (art. 25),
Cyrenza assumes:

* Technical documentation (art. 53)
* EU copyright respect policy (art. 53(1)(c))
* Transparency (art. 53(1)(d))
* AI-generated output marking (art. 50(2))

**High-risk applications (Annex III):**

* Annex III §8(a) — AI systems intended for use by judicial
  authorities or on their behalf. Firms providing services to
  judicial authorities act as **deployer** (art. 3(4)) and assume:
  - Fundamental Rights Impact Assessment (FRIA) (art. 27)
  - Adequate human oversight (art. 14)
  - Serious incident documentation (art. 73)

Cyrenza provides technical framework (exhaustive logs, integrated
human-oversight mechanisms, automated alerts).

### 5.2 Irish implementation of AI Act

* **DPC** — coordinator for AI Act + GDPR interface
* **CBI** — for financial services AI applications
* **CCPC** — for consumer AI applications
* **HSE** — for health AI applications
* **Strategic AI Plan + AI Observatory** — Government of Ireland
  initiatives

**Significant context:** Many international AI providers (OpenAI,
Anthropic, Google DeepMind, Meta) have substantial Irish presence.
Ireland is likely to be lead supervisory authority for AI Act
enforcement against these providers under the one-stop-shop mechanism
(modeled on GDPR enforcement).

### 5.3 Information obligation to client (art. 50 AI Act)

For user firms:
* Recommendation: include statement in engagement letters or
  terms of business specifying AI tool use in service production

---

## 6. Certifications and audits

* **SOC 2 Type II** — annual audit; report available under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **NCSC (National Cyber Security Centre)** — coordination for
  incident reporting
* **Quarterly pen-test** — external qualified third party
* **Annual ISO 27001 + 27018 audit** — accredited certification body

---

## 7. Control posture

### 7.1 Governance

* Security Steering Committee — quarterly
* Formalised information security policy + annual review
* Acceptable use policy + mandatory annual training

### 7.2 Identity + access management

* SSO mandatory for Cyrenza control plane access
* MFA mandatory for administrators
* Least-privilege principle
* Quarterly access rights review
* Revocation within one hour of employment termination

### 7.3 Data protection

* Encryption at rest AES-256 (KMS, 90-day rotation)
* Encryption in transit TLS 1.3 minimum
* Tokenisation of sensitive identifiers in logs
* Anonymisation/pseudonymisation for development + testing

### 7.4 Client confidentiality

* Strict multi-tenancy — PostgreSQL Row-Level Security + per-tenant
  Weaviate isolation + per-tenant encryption
* Optional matter-level isolation
* No "machine learning on client data" without explicit opt-in

### 7.5 Ethical walls

* Native mechanism for multi-practice firms
* Immutable audit log of cross-matter access
* Firm administrator validation for wall removal

### 7.6 Incident management

* Documented response plan + annually tested
* 24/7 SOC team
* Notification SLA: 24h to firms / 72h to DPC / immediate (< 4h)
  for major incidents

### 7.7 Audit + journaling

* 12-month access logs (extendable up to 7 years)
* Immutable logs (write-once) for critical operations
* Export available via API
* SIEM-based anomaly detection + real-time alerts

---

## 8. Contractual representations and warranties

In the Master Service Agreement (MSA):

1. **Regulatory compliance** — GDPR, AI Act, Irish + EU regulation
2. **Hosting** — chosen region (default Ireland); no transfer
   outside EU without consent
3. **No data reuse** — no training of foundation models, no
   improvement of Cyrenza for other firms without opt-in
4. **Subprocessors** — list communicated + advance notification of
   changes
5. **Client right to audit** — annual, on-site or remote, with
   reasonable notice
6. **Reversibility** — restitution in standard format; complete
   deletion within 30 days
7. **Liability cap** — 12 months of fees (standard SaaS B2B);
   uncapped for breach of legal professional privilege + personal
   data breach (subject to force majeure)
8. **Professional insurance** — professional liability + cyber +
   data breach

---

## 9. Outside Irish counsel verification checklist (DRAFT review)

| # | Verification point | Status |
|---|---|---|
| 1 | Accuracy of Solicitors Acts + LSRA Act 2015 references | To verify |
| 2 | Coherence with recent legal-professional-privilege jurisprudence + Murphy v Corporation of Dublin [1972] IR 215 | To verify |
| 3 | Coherence with recent Law Society of Ireland + Bar Council positions on AI | To verify |
| 4 | Accuracy of CJA 2010-2018 thresholds + timelines | To verify |
| 5 | Validation of controller/processor structure for Cyrenza usage | To verify |
| 6 | Conformity of DPC notification procedure (72h + 24h firm) | To verify |
| 7 | Accuracy of AI Act references (especially Annex III §8(a)) | To verify |
| 8 | Adequacy of post-Schrems II / EU-US DPF framework discussion | To verify |
| 9 | Validation of operational recommendations | To verify |
| 10 | Coherence of AML retention (5 years — matches France/Netherlands; shorter than Spain/Italy 10 years) | To verify |
| 11 | Conformity of FIU-Ireland + STR filtering procedure | To verify |
| 12 | Validation of certifications mentioned | To verify |
| 13 | Validation of MSA contractual clauses | To verify |
| 14 | Adequacy of governance for Irish AI Act lead supervisory role for international AI providers | To verify |
| 15 | Verification of reversibility procedure (30 days vs Law Society guidance) | To verify |
| 16 | Adequacy of legal-professional-privilege technical guarantees in cross-border (US-Ireland) data flows | To verify |
| 17 | Coherence with Companies Act 2014 references (esp. for client onboarding workflows) | To verify |

---

## 10. Annexes

### Annex A — Glossary

* **LSRA** — Legal Services Regulatory Authority
* **DPC** — Data Protection Commission
* **CBI** — Central Bank of Ireland
* **CCPC** — Competition and Consumer Protection Commission
* **HIQA** — Health Information and Quality Authority
* **IAASA** — Irish Auditing and Accounting Supervisory Authority
* **CJA 2010** — Criminal Justice (Money Laundering and Terrorist
  Financing) Act 2010
* **STR** — Suspicious Transaction Report (AML)
* **FIU-Ireland** — Financial Intelligence Unit Ireland (An Garda
  Síochána)
* **GAA** — Garda Anti-Money Laundering Unit
* **DPF** — EU-US Data Privacy Framework
* **TIA** — Transfer Impact Assessment
* **FRIA** — Fundamental Rights Impact Assessment
* **NCSC** — National Cyber Security Centre

### Annex B — Coordinates

* **Cyrenza DPO** — communicated in DPA
* **Cyrenza security team** — communicated in master agreement
* **Emergency procedure (security incident)** — 24/7 hotline
  communicated in DPA

---

## Summary Table: All Six EU Compliance Packs

| Jurisdiction | Language | Size | Status | Key Distinctive Features |
|---|---|---|---|---|
| Germany (DE) | German + English summary | 18KB | Draft | BRAO + § 203 StGB; BfDI + 16 Land DPAs; civil-law tradition |
| France (FR) | French + English summary | 34KB | Draft | RIN + Article 226-13 CP (1y prison); CNIL; Loi Sapin II + Vigilance |
| Spain (ES) | Spanish + English summary | 26KB | Draft | EGAE + Code Penal art. 199 (1-4y prison); AEPD; AESIA (first EU AI agency); 10y AML retention |
| Italy (IT) | Italian + English summary | 23KB | Draft | CDF + Code Penal art. 622; Garante (first EU AI enforcement); 10y AML retention |
| Netherlands (NL) | Dutch + English summary | 33KB | Draft | Aw + WvSr art. 272 (1y prison); AP; verschoningsrecht (strong privilege); 5y AML retention |
| Ireland (IE) | English | 28KB | Draft | Solicitors Acts + LSRA Act 2015; DPC (one-stop-shop); common-law system; 5y AML retention; lead authority for international AI providers |

**Status:** All packs are DRAFT — outside-counsel review pending in
each jurisdiction. Verification checklists provided in section 9 of
each pack.

**Date:** May 2026
