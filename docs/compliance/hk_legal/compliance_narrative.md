# Cyrenza — Compliance with Requirements Applicable to Hong Kong Legal Profession

**Status:** DRAFT (to be validated by Hong Kong counsel specialising in
data protection + Legal Practitioners Ordinance compliance before
circulation)
**Draft date:** May 2026
**Scope:** Cyrenza platform compliance for Hong Kong solicitors and
barristers regulated by the Law Society of Hong Kong + Hong Kong Bar
Association
**Audience:** CISO / DPO / Managing Partner / Compliance Officer of
Hong Kong client firm; in-house counsel evaluating AI legal-services
platforms; external auditor

---

## 1. Executive summary

This document describes the compliance posture of Cyrenza with respect
to regulatory and professional-conduct requirements applicable to Hong
Kong legal professionals when using an AI platform to produce legal
services for their clients.

Cyrenza provides a SaaS generative AI platform specialised by vertical
(legal, finance, commercial + residential real estate, insurance,
consulting, marketing, business operations) with 187+ specialist agents.

**Key Hong Kong context:** Hong Kong operates under the "One Country,
Two Systems" framework per the **Basic Law of the Hong Kong Special
Administrative Region**. Hong Kong has its own legal system distinct
from mainland China, derived from English common law. This pack
addresses Hong Kong-specific compliance; mainland China PIPL
considerations require the separate CN compliance pack.

**Regulatory + professional-conduct frameworks of reference:**

1. **Legal Practitioners Ordinance (Cap. 159)** — primary legislation
   regulating Hong Kong solicitors + barristers
2. **Solicitors' Practice Rules (Cap. 159C)** + **Hong Kong Solicitors'
   Guide to Professional Conduct (Volume 1 + 2)** + **Code of Conduct
   for the Bar of HKSAR**
3. **Personal Data (Privacy) Ordinance (Cap. 486) (PDPO) + 2021
   amendments** (Anti-Doxxing Reform — Section 64)
4. **Anti-Money Laundering and Counter-Terrorist Financing Ordinance
   (Cap. 615) (AMLO)** + Law Society Practice Direction P
5. **Companies Ordinance (Cap. 622)** + **Securities and Futures
   Ordinance (Cap. 571)** — relevant for client-onboarding workflows
6. **Cybersecurity (Bill)** — pending; HKSAR is enhancing cybersecurity
   framework for critical infrastructure operators
7. **HK Court of Final Appeal + Court of Appeal precedents** on legal
   professional privilege (e.g., *Citic Pacific Ltd v Secretary for
   Justice* (2015) 18 HKCFAR 137)

---

## 2. Professional conduct framework

### 2.1 Core values + duties of Hong Kong lawyers

Per the **Legal Practitioners Ordinance** + **Solicitors' Practice
Rules** + **HK Solicitors' Guide**, Hong Kong solicitors and barristers
owe duties to:

* **The court** (paramount overriding duty)
* **The client** — confidentiality, competence, loyalty, no conflict
* **The profession** — integrity, dignity
* **Other practitioners** — courtesy, fair dealing
* **The administration of justice**

Hong Kong has a **two-branch profession** (solicitors regulated by Law
Society of Hong Kong; barristers regulated by Hong Kong Bar Association).

Cyrenza is designed to support these duties: the platform provides
decision-support and content-production tools without replacing the
professional judgment of the lawyer. Outputs produced with Cyrenza
assistance are the work of the lawyer, who retains full professional
responsibility.

### 2.2 Confidentiality + Legal Professional Privilege

The **Solicitors' Practice Rules** + **HK Solicitors' Guide Chapter 8**
+ extensive Hong Kong + English case law confirm:

* **Legal advice privilege** — between client and legal adviser for
  legal advice (English common-law tradition)
* **Litigation privilege** — communications + documents created with
  sole/dominant purpose of litigation in reasonable contemplation
* **Coverage** — client identity, instructions, advice given,
  correspondence, notes, all professional engagement information
* HK Court of Final Appeal jurisprudence: *Citic Pacific Ltd v Secretary
  for Justice* (2015) 18 HKCFAR 137 (privilege confirmed as fundamental
  common-law right); *AKZO Nobel* CJEU privilege limitations relevant
  for in-house counsel

**Sanction for breach:** Professional discipline through Law Society
Solicitors Disciplinary Tribunal (or Bar Association equivalent for
barristers) + civil tort liability. No specific criminal offence under
HK law for breach by lawyer.

**Implications for Cyrenza usage:**

1. **Hosting in jurisdiction respecting legal professional privilege**
   — Cyrenza offers hosting in Hong Kong (`ap-east-1` Hong Kong —
   default for Hong Kong tenants), Singapore, Tokyo, or other supported
   regions, avoiding jurisdictions with inadequate privilege protection.
   **Important:** Hong Kong tenants serving mainland China clients can
   override to PIPL framework via `preferred_jurisdictions=["CN"]`.

2. **Strict tenant isolation (multi-tenancy)** — client firm data is
   never accessible to another client firm. Technical isolation:
   PostgreSQL Row-Level Security + per-tenant Weaviate isolation +
   per-tenant encryption.

3. **Matter-level isolation** — within the same firm, Cyrenza supports
   matter-level access control, enabling Chinese walls / information
   barriers for conflict-of-interest management.

4. **No use of client data for model training** — data processed by
   Cyrenza on behalf of a client firm is NEVER used to train or improve
   foundation models. Contractual commitment in DPA with each model
   provider.

5. **Restricted Cyrenza staff access to client data** — Cyrenza
   personnel do not access client professional data except on explicit
   client request for technical support.

6. **End-to-end encryption** — data encrypted at rest (AES-256) and in
   transit (TLS 1.3). Keys managed via KMS with periodic rotation.

### 2.3 Conflicts of interest

The **HK Solicitors' Guide** + **Solicitors' Practice Rules** prohibit
acting for clients with conflicting interests (actual or apparent)
without informed consent.

Cyrenza supports conflict management:

* **Native ethical-walls / Chinese walls mechanism**
* **Conflict checking** — `legal-conflict-checker` agent produces
  conflict reports cross-referencing client + matter databases
* **Immutable audit log** of cross-matter access
* **Firm-administrator validation** for wall removal

### 2.4 Law Society of Hong Kong + Bar Association position on AI

The **Law Society of Hong Kong** has issued guidance on AI use:

* **Practice Direction on AI (2024 in development)** — emphasises
  competence + verification + supervision + client information

Key principles:

* **Competence** — lawyer using AI must understand limitations + verify
  outputs systematically
* **Client information** — best practice to inform client of AI tool use
* **Prudence** — do not delegate to AI tasks requiring human judgment
* **Systematic output verification** — lawyer must review and verify
  every AI output before incorporating in client services

---

## 3. Data protection (PDPO Cap. 486 + 2021 Amendments)

### 3.1 General framework

Cyrenza processes personal data as **data processor under PDPO Schedule 4**
for client firms, who are **data users** with primary obligations under
PDPO.

**Six Data Protection Principles (DPPs):**

* DPP 1 — Purpose and manner of collection
* DPP 2 — Accuracy and duration of retention
* DPP 3 — Use of personal data
* DPP 4 — Security of personal data
* DPP 5 — Information to be generally available
* DPP 6 — Access to personal data

**2021 PDPO Amendment (effective October 2021):**
* Section 64 anti-doxxing offences — criminal sanctions (up to 5 years
  prison + HK$1M fine for serious cases)
* Two-tier structure: doxxing offence + aggravated doxxing
* PCPD enhanced enforcement powers (cease + desist notices)

**Pending PDPO Reform** (timing uncertain):
* Mandatory data breach notification (Hong Kong currently has NO
  mandatory breach notification — significant gap)
* Cross-border transfer regime (Section 33 PDPO not yet operational —
  long-standing limbo since 1995 enactment)
* Direct marketing reform

### 3.2 Categories of data processed

* **User identification data** — name, email, role, firm affiliation
* **Professional data confided by client** — legal documents, notes,
  analyses, communications, court documents (some include third-party
  personal data)
* **Technical data** — access logs, performance metrics

### 3.3 Data localisation + international transfers

**Storage regions available for Hong Kong firms:**

* **Hong Kong** — `ap-east-1` Hong Kong (default for Hong Kong tenants)
* **Singapore** — `ap-southeast-1` (option)
* **Tokyo / Osaka** — `ap-northeast-1/3` (option)
* **Sydney** — `ap-southeast-2` (option)

**Transfers outside Hong Kong:**

PDPO Section 33 (Cross-Border Transfer) — NOT YET OPERATIONAL since
PDPO enactment in 1995; long-standing legislative limbo. PCPD has
issued Recommended Model Clauses for cross-border transfers (best-
practice guidance).

**Mainland China considerations:** Hong Kong-mainland China data flows
require careful consideration:
* PRC PIPL applies to processing of PRC residents' data; PRC Cybersecurity
  Law + Data Security Law impose additional requirements
* Hong Kong-mainland China data flows MAY trigger PRC cross-border data
  transfer regime requirements
* Cyrenza can override Hong Kong-default routing to PIPL framework via
  `preferred_jurisdictions=["CN"]` for tenants serving mainland clients

Cyrenza commits to keeping Hong Kong-tenant data within `ap-east-1`
Hong Kong by default. Cross-border AI inference disabled by default;
opt-in via tenant parameter `cross_border_inference_consent`.

### 3.4 Data subject rights

* **Data Access Request (DAR)** (PDPO s.18) — Cyrenza GDPR-export
  endpoint serves DARs (40-day statutory response window — longer than
  GDPR 30 days)
* **Data Correction Request (DCR)** (PDPO s.22) — interface admin
* **Right to opt-out of direct marketing** (PDPO Part VIA) — supported

### 3.5 Security of personal data (DPP 4)

* **Encryption** — AES-256 at rest; TLS 1.3 in transit; key rotation
  90 days
* **Pseudonymisation** — where technically feasible
* **Availability** — SLA 99.9%; daily backups; DR plan annually tested
* **Security testing** — quarterly pen-test by external qualified third
  party; annual SOC 2 Type II audit; ISO 27001 + ISO 27018 certification
* **Intrusion detection** — 24/7 SIEM + dedicated SOC team
* **Incident management** — documented procedure; client firm
  notification within 24 hours of assessment

### 3.6 Breach notification (PDPO — voluntary)

PDPO does NOT mandate breach notification (significant gap; reform
pending). PCPD recommends voluntary notification.

Cyrenza commits to:
* PCPD voluntary notification within 72 hours
* Client firm notification within 24 hours of assessment
* Notification of affected individuals at firm's direction

### 3.7 Data Protection Officer / Privacy Officer

Cyrenza has appointed a Privacy Officer (no PDPO statutory DPO requirement
but best practice). Contact information communicated in DPA with each
client firm.

### 3.8 Supervisory authority — PCPD

The **Office of the Privacy Commissioner for Personal Data, Hong Kong
(PCPD)** is the supervisory authority. PCPD enforcement powers
significantly enhanced post-2021 anti-doxxing reforms. Maximum fine:
HK$1M per offence (escalating for repeat offences).

Cyrenza cooperates fully with PCPD. Client firms retain right to lodge
complaints with PCPD.

---

## 4. Anti-Money Laundering (AMLO Cap. 615 + Law Society Practice Direction P)

### 4.1 Framework applicable to Hong Kong lawyers

Hong Kong lawyers are subject to AML/CFT obligations under:

* **AMLO 2012 + 2022 Amendments** — primary AML framework
* **Companies Ordinance (Cap. 622) + Companies (Significant Controllers
  Register) Regulation** — beneficial ownership + significant
  controllers register (since March 2018)
* **Law Society Practice Direction P** — professional CDD obligations
  for solicitors

When acting in:
* Real estate transactions (purchase + sale)
* Company formation + management + administration
* Trust formation + management + administration
* Buying/selling business interests, shares, or securities

The supervisory authority is the **Law Society of Hong Kong** (delegated
under Practice Direction P); STRs filed with **Joint Financial
Intelligence Unit (JFIU)** (joint Hong Kong Police + Customs &
Excise unit).

### 4.2 Cyrenza's contribution to AML compliance

* **Customer Due Diligence (CDD / KYC)** — `legal-client-onboarding`
  agent produces structured KYC files
* **Risk assessment** — risk classification (low / standard / high)
* **Diligence documentation** — automatic audit trails
* **Sanctions screening** — optional integration with consolidated
  sanctions lists (HKMA + UN + relevant)

**IMPORTANT:** Cyrenza does not replace lawyer judgment in qualifying
a situation as suspicious. STR filing with JFIU remains a lawyer
decision.

### 4.3 AML data retention

Per AMLO + Law Society Practice Direction P, lawyers must retain
documentation **5 years** from end of business relationship.

Cyrenza automatically configures 5-year retention for KYC files +
AML diligence documents.

---

## 5. AI governance (Hong Kong)

### 5.1 Application to Cyrenza

Hong Kong does not yet have an EU AI Act-equivalent binding regulation
but has:

* **Innovation, Technology and Industry Bureau (ITIB)** + **HKSAR
  Government AI Strategy** (released 2024) — voluntary policy framework
* **HKMA Generative AI Guidance** (financial services sector) — banking-
  specific AI governance
* **PCPD Privacy + AI Guidance** — data-protection considerations
* **Insurance Authority** (IA) AI guidance for insurance sector

**Cyrenza classification:** General Purpose AI (GPAI) system functioning
as integrator of foundation models. Cyrenza demonstrates compliance with
Hong Kong AI guidance frameworks.

### 5.2 Information obligation to client

For user firms:
* Recommendation: include statement in engagement letters specifying AI
  tool use in service production (best practice + Law Society guidance)
* Model statement available in Cyrenza service agreements

---

## 6. Certifications and audits

* **SOC 2 Type II** — annual audit; report available under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **HKMA cybersecurity baseline** — alignment with HKMA Cybersecurity
  Fortification Initiative 2.0 + Quantum Risk Mitigation roadmap
* **HKSAR Cybersecurity Bill compliance** — preparation underway pending
  enactment
* **Quarterly pen-test** — external qualified third party (CREST or
  CISSP-equivalent)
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
* Notification SLA: 24h to firms / voluntary 72h to PCPD / immediate
  (< 4h) for major incidents

### 7.7 Audit + journaling

* 12-month access logs (extendable up to 7 years)
* Immutable logs (write-once) for critical operations
* Export available via API
* SIEM-based anomaly detection + real-time alerts

---

## 8. Contractual representations and warranties

In the Master Service Agreement (MSA):

1. **Regulatory compliance** — PDPO, AMLO, applicable HK regulations
2. **Hosting** — chosen region (default Hong Kong `ap-east-1`); no
   transfer outside Hong Kong without consent
3. **No data reuse** — no training of foundation models, no improvement
   of Cyrenza for other firms without opt-in
4. **Subprocessors** — list communicated + advance notification of
   changes
5. **Client right to audit** — annual, on-site or remote, with
   reasonable notice
6. **Reversibility** — restitution in standard format; complete deletion
   within 30 days
7. **Liability cap** — 12 months of fees (standard SaaS B2B); uncapped
   for breach of legal professional privilege + personal data breach
   (subject to force majeure)
8. **Professional insurance** — professional liability + cyber + data
   breach
9. **Cross-border (One Country Two Systems)** — clear contractual
   distinction between Hong Kong-jurisdiction and mainland China-
   jurisdiction data flows

---

## 9. Outside Hong Kong counsel verification checklist (DRAFT review)

| # | Verification point | Status |
|---|---|---|
| 1 | Accuracy of LPO + Solicitors' Practice Rules + HK Solicitors' Guide references | To verify |
| 2 | Coherence with recent legal-professional-privilege jurisprudence (Citic Pacific + recent CFA/CA decisions) | To verify |
| 3 | Coherence with Law Society of Hong Kong + Bar Association positions on AI | To verify |
| 4 | Accuracy of AMLO + Law Society Practice Direction P references | To verify |
| 5 | Validation of data processor / data user structure for Cyrenza | To verify |
| 6 | Conformity of voluntary breach notification procedure (24h firm + 72h PCPD voluntary) | To verify |
| 7 | Adequacy of cross-border transfer framework (PDPO s.33 not operational) | To verify |
| 8 | Adequacy of Hong Kong-mainland China data flow distinction (One Country Two Systems) | To verify |
| 9 | Validation of operational recommendations | To verify |
| 10 | Coherence of AML retention (5 years) | To verify |
| 11 | Conformity of JFIU STR procedure | To verify |
| 12 | Validation of certifications (HKMA cybersecurity + Cybersecurity Bill prep) | To verify |
| 13 | Validation of MSA contractual clauses | To verify |
| 14 | Adequacy of HKSAR AI Strategy alignment | To verify |
| 15 | Verification of reversibility procedure (30 days vs Law Society practice rules) | To verify |
| 16 | Adequacy of cross-border privilege protection (especially Hong Kong-mainland China + Hong Kong-Singapore data flows) | To verify |
| 17 | 2021 Anti-Doxxing Amendment compliance (Section 64) | To verify |
| 18 | Coherence with Companies Ordinance (Cap. 622) for client onboarding (Significant Controllers Register) | To verify |

---

## 10. Annexes

### Annex A — Glossary

* **LPO** — Legal Practitioners Ordinance (Cap. 159)
* **PDPO** — Personal Data (Privacy) Ordinance (Cap. 486)
* **PCPD** — Office of the Privacy Commissioner for Personal Data, Hong
  Kong
* **AMLO** — Anti-Money Laundering and Counter-Terrorist Financing
  Ordinance (Cap. 615)
* **JFIU** — Joint Financial Intelligence Unit (HK Police + C&E)
* **STR** — Suspicious Transaction Report
* **DPP** — Data Protection Principle (PDPO)
* **DAR / DCR** — Data Access Request / Data Correction Request
* **HKMA** — Hong Kong Monetary Authority
* **SFC** — Securities and Futures Commission
* **HKEX** — Hong Kong Exchanges and Clearing
* **IA** — Insurance Authority
* **ICAC** — Independent Commission Against Corruption
* **ITIB** — Innovation, Technology and Industry Bureau
* **PRC** — People's Republic of China (mainland)
* **HKSAR** — Hong Kong Special Administrative Region

### Annex B — Coordinates

* **Cyrenza Privacy Officer** — communicated in DPA
* **Cyrenza security team** — communicated in master agreement
* **Emergency procedure (security incident)** — 24/7 hotline
  communicated in DPA

---

**Status:** DRAFT — outside Hong Kong counsel review pending.
Verification checklist (18 items) provided in section 9.

**Date:** May 2026
