# Cyrenza — Compliance with Requirements Applicable to Singapore Legal Profession

**Status:** DRAFT (to be validated by Singapore counsel specialising in
data protection + Legal Profession Act compliance before circulation)
**Draft date:** May 2026
**Scope:** Cyrenza platform compliance for Singapore advocates and
solicitors regulated by the Law Society of Singapore + Singapore Institute
of Legal Education (SILE), and members of the Singapore Bar
**Audience:** CISO / DPO / Managing Partner / Compliance Officer of
Singapore client firm; in-house counsel evaluating AI legal-services
platforms; external auditor

---

## 1. Executive summary

This document describes the compliance posture of Cyrenza with respect
to regulatory and professional-conduct requirements applicable to
Singapore legal professionals when using an AI platform to produce legal
services for their clients.

Cyrenza provides a SaaS generative AI platform specialised by vertical
(legal, finance, commercial + residential real estate, insurance,
consulting, marketing, business operations) with 187+ specialist agents.

**Regulatory + professional-conduct frameworks of reference:**

1. **Legal Profession Act 1966 (LPA)** — primary legislation regulating
   the Singapore legal profession
2. **Legal Profession (Professional Conduct) Rules 2015 (LPR 2015)** —
   detailed code of conduct
3. **Personal Data Protection Act 2012 (PDPA) + 2020 amendments** — data
   protection framework
4. **Cybersecurity Act 2018** — critical-information-infrastructure
   regime + cybersecurity baseline
5. **Corruption, Drug Trafficking and Other Serious Crimes (Confiscation
   of Benefits) Act 1992 (CDSA)** — primary AML legislation
6. **Significant Investments Review Act 2024 (SIRA)** — recent FDI
   screening regime (relevant for client-onboarding workflows)
7. **MAS Notice 626 / 1014** + related Notices on AML/CFT for financial
   institutions (relevant for finance-vertical engagement)
8. **AI Verify (IMDA)** + **MAS Veritas Initiative** + **Singapore Model
   AI Governance Framework** (revised 2024) — Singapore AI governance
9. **Court of Appeal + High Court precedents** on legal professional
   privilege (e.g., *Skandinaviska Enskilda Banken AB v Asia Pacific Breweries
   (Singapore) Pte Ltd* [2007] SGCA 9)

---

## 2. Professional conduct framework

### 2.1 Core values + duties of Singapore lawyers

Per the **LPA 1966** + **LPR 2015**, Singapore advocates and solicitors
owe duties to:

* **The court** (overriding duty)
* **The client** — confidentiality, competence, loyalty, no conflict
* **The profession** — integrity, dignity
* **Other practitioners** — courtesy, fair dealing
* **Third parties** — honesty in dealings

Cyrenza is designed to support these duties: the platform provides
decision-support and content-production tools without replacing the
professional judgment of the lawyer. Outputs produced with Cyrenza
assistance are the work of the lawyer, who retains full professional
responsibility.

### 2.2 Confidentiality + Legal Professional Privilege

The **LPR 2015 Rule 6** + **LPA Section 128** confirm:

* **Legal professional privilege** — absolute protection against
  compulsory disclosure (subject to narrow exceptions, e.g., crime/fraud)
* **Confidentiality** — duty to preserve client secrets indefinitely
* Coverage: client identity, instructions, advice given, correspondence,
  notes, all professional engagement information
* Solicitor-client communications + work product privilege both apply
* Singapore High Court + Court of Appeal jurisprudence confirms
  privilege extends to all material acquired in solicitor-client
  relationship (e.g., *Skandinaviska Enskilda Banken AB v APB
  Singapore* [2007] SGCA 9)

**Sanction for breach:** Professional discipline through Disciplinary
Tribunal + civil tort liability (breach of confidence). No specific
criminal offence under Singapore law for breach by lawyer (as in UK).

**Implications for Cyrenza usage:**

1. **Hosting in jurisdiction respecting legal professional privilege**
   — Cyrenza offers hosting in Singapore (`ap-southeast-1` Singapore —
   default for Singapore tenants), Australia, Tokyo, or other supported
   regions, avoiding jurisdictions with inadequate privilege protection.

2. **Strict tenant isolation (multi-tenancy)** — client firm data is
   never accessible to another client firm. Technical isolation:
   PostgreSQL Row-Level Security + per-tenant Weaviate isolation +
   per-tenant encryption.

3. **Matter-level isolation** — within the same firm, Cyrenza supports
   matter-level access control, enabling Chinese walls / information
   barriers for conflict-of-interest management.

4. **No use of client data for model training** — data processed by
   Cyrenza on behalf of a client firm is NEVER used to train or improve
   foundation models (Anthropic Claude, OpenAI GPT, Google Gemini).
   Contractual commitment in DPA with each model provider.

5. **Restricted Cyrenza staff access to client data** — Cyrenza
   personnel do not access client professional data except on explicit
   client request for technical support. Every intervention logged in
   immutable audit trail.

6. **End-to-end encryption** — data encrypted at rest (AES-256) and in
   transit (TLS 1.3). Keys managed via KMS with periodic rotation.

### 2.3 Conflicts of interest

The **LPR 2015 Rule 22** prohibits acting for clients with conflicting
interests (actual or apparent) without informed consent.

Cyrenza supports conflict management:

* **Native ethical-walls / Chinese walls mechanism**
* **Conflict checking** — `legal-conflict-checker` agent produces
  conflict reports cross-referencing client + matter databases
* **Immutable audit log** of cross-matter access
* **Firm-administrator validation** for wall removal

### 2.4 Law Society of Singapore + SILE position on AI

The **Law Society of Singapore** has issued guidance on AI use:

* **Guidance on the Use of Generative AI Tools by Lawyers (2023)** —
  emphasises competence + verification + client-consent considerations

The **Singapore Institute of Legal Education (SILE)** + **Council for
Estate Agencies (CEA)** have parallel guidance for relevant practitioners.

Key principles:

* **Competence (LPR 5)** — lawyer using AI must understand limitations
  + verify outputs systematically (case authorities, citations, legal
  analysis)
* **Client information** — inform client of AI tool use in service
  production (best-practice; not yet codified rule)
* **Prudence** — do not delegate to AI tasks requiring human judgment
* **Systematic output verification** — lawyer must review and verify
  every AI output before incorporating in client services

---

## 3. Data protection (PDPA 2012 + 2020 amendments)

### 3.1 General framework

Cyrenza processes personal data as **data intermediary under PDPA s.4(2)**
for client firms, who are **organisations** with primary data-protection
obligations under PDPA.

**Key PDPA obligations (Singapore distinct from EU GDPR):**

* **Consent obligation** — opt-in consent required (PDPA s.13)
* **Notification obligation** — notify purposes for collection (PDPA s.20)
* **Access + correction obligation** (PDPA ss.21-22)
* **Accuracy obligation** (PDPA s.23)
* **Protection obligation** (PDPA s.24)
* **Retention limitation obligation** (PDPA s.25)
* **Transfer limitation obligation** (PDPA s.26)
* **Mandatory data breach notification** (PDPA Part VIA — Sections 26A-26E,
  effective 1 February 2021)

### 3.2 Categories of data processed

* **User identification data** — name, email, role, firm affiliation
* **Professional data confided by client** — legal documents, notes,
  analyses, communications, court documents (some include third-party
  personal data)
* **Technical data** — access logs, performance metrics

### 3.3 Data localisation + international transfers

**Storage regions available for Singapore firms:**

* **Singapore** — `ap-southeast-1` Singapore (default for Singapore
  tenants)
* **Hong Kong** — `ap-east-1` (option)
* **Sydney** — `ap-southeast-2` (option)
* **Tokyo / Osaka** — `ap-northeast-1/3` (option)

**Transfers outside Singapore:**

PDPA s.26 + PDPA Regulation 9 — transfer requires:
* Recipient has comparable protection (binding corporate rules,
  contractual undertaking, or jurisdiction with comparable framework); OR
* Data subject consent

Cyrenza commits to keeping Singapore-tenant data within `ap-southeast-1`
Singapore by default. Cross-border AI inference disabled by default;
opt-in via tenant parameter `cross_border_inference_consent`.

### 3.4 Data subject rights

* **Right of access** (PDPA s.21) — Cyrenza GDPR-export endpoint serves
  PDPA access requests
* **Right of correction** (PDPA s.22) — interface admin
* **Right of withdrawal of consent** (PDPA s.16) — interface admin
* **Right to data portability** (under draft amendments — not yet
  operational)

### 3.5 Security of processing (PDPA s.24 — Protection Obligation)

* **Encryption** — AES-256 at rest; TLS 1.3 in transit; key rotation
  90 days
* **Pseudonymisation** — where technically feasible
* **Availability** — SLA 99.9%; daily backups; DR plan annually tested
* **Security testing** — quarterly pen-test by external qualified third
  party; annual SOC 2 Type II audit; ISO 27001 + ISO 27018 certification
* **Intrusion detection** — 24/7 SIEM + dedicated SOC team
* **Incident management** — documented procedure + PDPC notification
  within 72 hours of assessment + client firm notification within 24
  hours

### 3.6 Mandatory data breach notification (PDPA Part VIA)

PDPA Part VIA (Sections 26A-26E) mandates breach notification:

* **Affected individuals** — when data breach is "likely to result in
  significant harm" (PDPA s.26B)
* **PDPC** — when breach affects 500+ individuals, OR causes significant
  harm (PDPA s.26C)
* **Notification timeline** — "as soon as practicable" + within 72 hours
  of assessment

Cyrenza commits to:
* PDPC notification within 72 hours
* Client firm notification within 24 hours of assessment

### 3.7 Data Protection Officer (DPO)

Cyrenza has appointed a Data Protection Officer per PDPA s.11(3); contact
information communicated in DPA with each client firm.

### 3.8 Supervisory authority — PDPC

The **Personal Data Protection Commission (PDPC)** of Singapore is the
supervisory authority. Located within IMDA (Infocomm Media Development
Authority) framework. Penalties: up to S$1M or 10% global turnover for
serious breaches (post-2020 amendments).

Cyrenza cooperates fully with PDPC. Client firms retain right to lodge
complaints with PDPC.

---

## 4. Anti-Money Laundering (CDSA 1992 + MAS framework)

### 4.1 Framework applicable to Singapore lawyers

Singapore lawyers are subject to AML/CFT obligations under:

* **CDSA 1992** — primary money-laundering offences + STR (Suspicious
  Transaction Report) framework
* **Terrorism (Suppression of Financing) Act 2002**
* **Law Society Practice Direction 4 of 2015** (subject to updates) —
  professional CDD obligations

When acting in:
* Real estate transactions (purchase + sale)
* Company formation + management + administration
* Trust formation + management + administration
* Buying/selling business interests, shares, or securities

The supervisory authority is the **Law Society of Singapore** (delegated
under CDSA + Law Society Practice Directions); STRs filed with **STRO
(Suspicious Transaction Reporting Office)** within Singapore Police
Force.

### 4.2 Cyrenza's contribution to AML compliance

* **Customer Due Diligence (CDD / KYC)** — `legal-client-onboarding`
  agent produces structured KYC files
* **Risk assessment** — risk classification (low / standard / high)
* **Diligence documentation** — automatic audit trails
* **Sanctions screening** — optional integration with consolidated
  sanctions lists (MAS prohibited-persons + UN + OFAC)

**IMPORTANT:** Cyrenza does not replace lawyer judgment in qualifying a
situation as suspicious. STR filing with STRO remains a lawyer decision.

### 4.3 AML data retention

Per CDSA + Law Society Practice Direction, lawyers must retain
documentation **5 years** from end of business relationship.

Cyrenza automatically configures 5-year retention for KYC files + AML
diligence documents.

---

## 5. Singapore AI Governance Framework

### 5.1 Application to Cyrenza

Singapore does not have an EU AI Act-equivalent binding regulation but
has comprehensive voluntary + sector-specific frameworks:

* **Model AI Governance Framework (revised 2024)** — voluntary
  best-practice framework administered by IMDA + PDPC
* **AI Verify** (IMDA) — testing framework with technical tools
* **MAS Veritas Initiative** — AI governance for financial services
* **MAS FEAT Principles** (Fairness, Ethics, Accountability,
  Transparency) — for AI in financial services

**Cyrenza classification:** General Purpose AI (GPAI) system functioning
as integrator of foundation models. Cyrenza demonstrates compliance with:

* Model AI Governance Framework's testing + governance recommendations
* AI Verify framework principles (where applicable)
* MAS FEAT principles for finance-vertical engagement

### 5.2 Information obligation to client

For user firms:
* Recommendation: include statement in engagement letters specifying AI
  tool use in service production (Law Society guidance + best practice)
* Model statement available in Cyrenza service agreements

---

## 6. Certifications and audits

* **SOC 2 Type II** — annual audit; report available under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **MTCS SS 584:2020** (Multi-Tier Cloud Security Standard) — Singapore
  cloud security standard; Level 3 target Q3 2026
* **CSA cybersecurity certification** — Cybersecurity Agency of Singapore
  certification track
* **Quarterly pen-test** — external qualified third party (CREST or
  similar)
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
* Notification SLA: 24h to firms / 72h to PDPC / immediate (< 4h) for
  major incidents

### 7.7 Audit + journaling

* 12-month access logs (extendable up to 7 years)
* Immutable logs (write-once) for critical operations
* Export available via API
* SIEM-based anomaly detection + real-time alerts

---

## 8. Contractual representations and warranties

In the Master Service Agreement (MSA):

1. **Regulatory compliance** — PDPA, CDSA, applicable Singapore
   regulations
2. **Hosting** — chosen region (default Singapore `ap-southeast-1`); no
   transfer outside Singapore without consent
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

---

## 9. Outside Singapore counsel verification checklist (DRAFT review)

| # | Verification point | Status |
|---|---|---|
| 1 | Accuracy of LPA 1966 + LPR 2015 references | To verify |
| 2 | Coherence with recent legal-professional-privilege jurisprudence (Skandinaviska Enskilda + recent SGCA decisions) | To verify |
| 3 | Coherence with Law Society of Singapore positions on AI | To verify |
| 4 | Accuracy of CDSA + MAS Notice 626 thresholds + timelines | To verify |
| 5 | Validation of data intermediary structure for Cyrenza usage | To verify |
| 6 | Conformity of PDPC notification procedure (72h + 24h firm) | To verify |
| 7 | Adequacy of cross-border transfer framework (PDPA s.26 comparable protection) | To verify |
| 8 | Validation of operational recommendations | To verify |
| 9 | Coherence of AML retention (5 years — matches France, Netherlands, Ireland) | To verify |
| 10 | Conformity of STRO STR procedure | To verify |
| 11 | Validation of certifications (MTCS Level 3 + CSA targets) | To verify |
| 12 | Validation of MSA contractual clauses | To verify |
| 13 | Adequacy of Singapore AI Governance Framework alignment | To verify |
| 14 | Verification of reversibility procedure (30 days vs Law Society practice direction) | To verify |
| 15 | Adequacy of cross-border privilege protection (especially Singapore-Hong Kong + Singapore-mainland China data flows) | To verify |
| 16 | Coherence with Companies Act 1967 references for client onboarding | To verify |

---

## 10. Annexes

### Annex A — Glossary

* **LPA** — Legal Profession Act 1966
* **LPR 2015** — Legal Profession (Professional Conduct) Rules 2015
* **PDPA** — Personal Data Protection Act 2012
* **PDPC** — Personal Data Protection Commission
* **CDSA** — Corruption, Drug Trafficking and Other Serious Crimes
  (Confiscation of Benefits) Act 1992
* **STRO** — Suspicious Transaction Reporting Office
* **MAS** — Monetary Authority of Singapore
* **IMDA** — Infocomm Media Development Authority
* **ACRA** — Accounting and Corporate Regulatory Authority
* **SGX RegCo** — Singapore Exchange Regulation
* **CCCS** — Competition and Consumer Commission of Singapore
* **SIRA** — Significant Investments Review Act 2024
* **MTCS** — Multi-Tier Cloud Security Standard (SS 584)
* **CSA** — Cyber Security Agency of Singapore

### Annex B — Coordinates

* **Cyrenza DPO** — communicated in DPA
* **Cyrenza security team** — communicated in master agreement
* **Emergency procedure (security incident)** — 24/7 hotline
  communicated in DPA

---

**Status:** DRAFT — outside Singapore counsel review pending. Verification
checklist (16 items) provided in section 9.

**Date:** May 2026
