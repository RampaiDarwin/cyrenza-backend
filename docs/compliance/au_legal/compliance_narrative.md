# Cyrenza — Compliance with Requirements Applicable to Australian Legal Profession

**Status:** DRAFT (to be validated by Australian counsel specialising in
data protection + Legal Profession Uniform Law compliance before
circulation)
**Draft date:** May 2026
**Scope:** Cyrenza platform compliance for Australian solicitors and
barristers regulated under the Legal Profession Uniform Law (LPUL —
NSW + Victoria + WA) and Legal Profession Acts in other states (Queensland,
South Australia, Tasmania, Northern Territory, ACT)
**Audience:** CISO / DPO / Managing Partner / Compliance Officer of
Australian client firm; in-house counsel evaluating AI legal-services
platforms; external auditor

---

## 1. Executive summary

This document describes the compliance posture of Cyrenza with respect
to regulatory and professional-conduct requirements applicable to
Australian legal professionals when using an AI platform to produce
legal services for their clients.

Cyrenza provides a SaaS generative AI platform specialised by vertical
(legal, finance, commercial + residential real estate, insurance,
consulting, marketing, business operations) with 187+ specialist agents.

**Regulatory + professional-conduct frameworks of reference:**

1. **Legal Profession Uniform Law (LPUL)** — NSW + Victoria + Western
   Australia (uniform code); **Legal Profession Acts** for Queensland,
   South Australia, Tasmania, Northern Territory, ACT (state-specific
   but substantially similar)
2. **Legal Profession Uniform General Rules 2015** + **Legal Profession
   Uniform Conduct (Solicitors) Rules 2015** + **Australian Solicitors'
   Conduct Rules** (ASCR — Law Council of Australia)
3. **Privacy Act 1988 (Cth) + Australian Privacy Principles (APPs)**
4. **Notifiable Data Breaches Scheme (Privacy Act Part IIIC)** — mandatory
   breach notification (since 2018)
5. **Anti-Money Laundering and Counter-Terrorism Financing Act 2006
   (AML/CTF Act) + 2024 Tranche 2 Reform** — extending to lawyers
6. **Corporations Act 2001 (Cth)** — corporate law (relevant for
   client-onboarding workflows)
7. **EU AI Act 2024/1689 — voluntary alignment** (Australia has Voluntary
   AI Safety Standard 2024 published by DISR; binding regulation
   anticipated 2025-2026 via Privacy Act + sectoral)
8. **Evidence Acts 1995 (Cth + state)** — confirming legal professional
   privilege under Section 118 + 119 (advice + litigation privilege)

---

## 2. Professional conduct framework

### 2.1 Core values + duties of Australian lawyers

Per the **LPUL** + **ASCR** + state Legal Profession Acts, Australian
solicitors and barristers owe duties to:

* **The court** (paramount duty — Rule 3 ASCR)
* **The client** — confidentiality, competence, loyalty, no conflict
  (Rules 4-12 ASCR)
* **The profession** — integrity, dignity (Rule 5 ASCR)
* **Other practitioners** — courtesy, fair dealing
* **The administration of justice**

Cyrenza is designed to support these duties: the platform provides
decision-support and content-production tools without replacing the
professional judgment of the lawyer. Outputs produced with Cyrenza
assistance are the work of the lawyer, who retains full professional
responsibility.

### 2.2 Confidentiality + Legal Professional Privilege

The **ASCR Rule 9** + **Evidence Act 1995 (Cth) Sections 118-119** +
extensive case law confirm:

* **Legal advice privilege** (Section 118 Evidence Act 1995 (Cth)) —
  client communications for the dominant purpose of obtaining legal
  advice
* **Litigation privilege** (Section 119 Evidence Act 1995 (Cth)) —
  documents prepared for the dominant purpose of pending or anticipated
  litigation
* **Coverage** — client identity, instructions, advice given,
  correspondence, notes, all professional engagement information
* Australian High Court jurisprudence: *Daniels Corporation
  International Pty Ltd v ACCC* [2002] HCA 49 (legal professional
  privilege as substantive right, not merely procedural rule)

**Sanction for breach:** Professional discipline through state
Legal Profession Board / Tribunal + civil tort liability (breach of
confidence) + potential contempt for compelled-disclosure breach.

**Implications for Cyrenza usage:**

1. **Hosting in jurisdiction respecting legal professional privilege**
   — Cyrenza offers hosting in Sydney (`ap-southeast-2` Sydney —
   default for Australian tenants), Singapore, Tokyo, or other supported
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

The **ASCR Rules 10-12** + state Legal Profession Acts prohibit acting
for clients with conflicting interests (actual or apparent) without
informed consent.

Cyrenza supports conflict management:

* **Native ethical-walls / Chinese walls mechanism**
* **Conflict checking** — `legal-conflict-checker` agent produces
  conflict reports cross-referencing client + matter databases
* **Immutable audit log** of cross-matter access
* **Firm-administrator validation** for wall removal

### 2.4 Law Society / Bar Association + Law Council of Australia position on AI

The **Law Council of Australia** and state Law Societies have issued
guidance on AI use:

* **LCA Generative AI in Legal Practice (2024)** — emphasises competence
  + verification + supervision + client information

Key principles:

* **Competence (ASCR 4)** — lawyer using AI must understand limitations
  + verify outputs systematically (case authorities, citations, legal
  analysis)
* **Client information** — best practice to inform client of AI tool use
* **Prudence** — do not delegate to AI tasks requiring human judgment
* **Systematic output verification** — lawyer must review and verify
  every AI output before incorporating in client services
* **Fabricated citations** — major emphasis post-Mata v Avianca + similar
  Australian incidents (e.g., *Re Phillip Doherty* lawyer struck off for
  fabricated AI citations 2023)

---

## 3. Data protection (Privacy Act 1988 (Cth) + APPs)

### 3.1 General framework

Cyrenza processes personal information as **APP entity** for client
firms, who are **APP entities** with primary obligations under Privacy
Act 1988 (Cth) + Australian Privacy Principles (APPs).

**13 Australian Privacy Principles (APPs):**

* APP 1 — Open and transparent management of personal information
* APP 2 — Anonymity and pseudonymity
* APP 3 — Collection of solicited personal information
* APP 4 — Dealing with unsolicited personal information
* APP 5 — Notification of the collection
* APP 6 — Use or disclosure
* APP 7 — Direct marketing
* APP 8 — Cross-border disclosure
* APP 9 — Government identifiers
* APP 10 — Quality of personal information
* APP 11 — Security of personal information
* APP 12 — Access
* APP 13 — Correction

**Recent Privacy Act reform (2022-2025):**
* Penalties up to **$50M / 30% adjusted turnover** (significantly
  increased 2022)
* Pending: direct right of action; expanded definition of personal
  information; "small business" exemption removal; mandatory
  privacy-impact assessments

### 3.2 Categories of data processed

* **User identification data** — name, email, role, firm affiliation
* **Professional data confided by client** — legal documents, notes,
  analyses, communications, court documents (some include third-party
  personal data)
* **Sensitive information** (Privacy Act s.6) — health, racial/ethnic
  origin, political opinions, sexual orientation, criminal record,
  biometric (special protections under APPs)
* **Technical data** — access logs, performance metrics

### 3.3 Data localisation + international transfers

**Storage regions available for Australian firms:**

* **Sydney** — `ap-southeast-2` Sydney (default for Australian tenants)
* **Singapore** — `ap-southeast-1` (option)
* **Tokyo / Osaka** — `ap-northeast-1/3` (option)

**Transfers outside Australia (APP 8 — Cross-Border Disclosure):**

APP 8 imposes "accountability approach" — Australian APP entity remains
accountable for cross-border disclosure recipient's compliance with
APPs (UNLESS overseas recipient is subject to substantially-similar law
enforceable by data subject).

Cyrenza commits to keeping Australian-tenant data within `ap-southeast-2`
Sydney by default. Cross-border AI inference disabled by default; opt-in
via tenant parameter `cross_border_inference_consent`. APP 8 contractual
undertakings in foundation-model provider DPAs.

### 3.4 Data subject rights

* **Right of access** (APP 12) — Cyrenza GDPR-export endpoint serves
  Privacy Act access requests (30-day response window)
* **Right of correction** (APP 13) — interface admin
* **Right to anonymity / pseudonymity** (APP 2) — supported where
  practicable

### 3.5 Security of personal information (APP 11)

* **Encryption** — AES-256 at rest; TLS 1.3 in transit; key rotation
  90 days
* **Pseudonymisation** — where technically feasible
* **Availability** — SLA 99.9%; daily backups; DR plan annually tested
* **Security testing** — quarterly pen-test by external qualified third
  party; annual SOC 2 Type II audit; ISO 27001 + ISO 27018 certification
* **Intrusion detection** — 24/7 SIEM + dedicated SOC team
* **Incident management** — documented procedure + OAIC notification +
  client firm notification

### 3.6 Notifiable Data Breaches Scheme (Privacy Act Part IIIC)

NDB Scheme (effective 2018) mandates:

* **Notification to OAIC** — when "eligible data breach" likely to
  result in serious harm; "as soon as practicable"
* **Notification to affected individuals** — when feasible; when not
  feasible, publish on website
* **Cyrenza commits**: OAIC notification "as soon as practicable" +
  client firm notification within 24 hours of assessment

### 3.7 Privacy Officer

Cyrenza has appointed a Privacy Officer (analogous to DPO under EU GDPR).
Contact information communicated in DPA with each client firm.

### 3.8 Supervisory authority — OAIC

The **Office of the Australian Information Commissioner (OAIC)** is the
supervisory authority. Located in Sydney + Canberra. Penalties: up to
$50M / 30% adjusted turnover (post-2022 reforms).

Cyrenza cooperates fully with OAIC. Client firms retain right to lodge
complaints with OAIC.

---

## 4. Anti-Money Laundering (AML/CTF Act 2006 + Tranche 2 Reform)

### 4.1 Framework applicable to Australian lawyers

Australian lawyers historically NOT covered by AML/CTF Act (Tranche 2
DNFBPs — designated non-financial businesses and professions — was long
deferred). **Tranche 2 Reform (2024-2025)** extends AML/CTF Act
obligations to:

* Lawyers
* Accountants
* Real estate agents
* Dealers in precious metals + stones (DPMS)

Effective dates: **Phase 1 from 1 July 2026** + Phase 2 thereafter (subject
to final legislation).

When acting in:
* Real estate transactions (purchase + sale)
* Company formation + management + administration
* Trust formation + management + administration
* Buying/selling business interests, shares, or securities

The supervisory authority is **AUSTRAC (Australian Transaction Reports
and Analysis Centre)**.

### 4.2 Cyrenza's contribution to AML compliance

* **Customer Due Diligence (CDD / KYC)** — `legal-client-onboarding`
  agent produces structured KYC files
* **Risk assessment** — risk classification (low / standard / high)
* **Diligence documentation** — automatic audit trails
* **Sanctions screening** — optional integration with consolidated
  sanctions lists (DFAT + OFAC + UN)

**IMPORTANT:** Cyrenza does not replace lawyer judgment in qualifying a
situation as suspicious. SMR (Suspicious Matter Report) filing with
AUSTRAC remains a lawyer decision.

### 4.3 AML data retention

Per AML/CTF Act, designated entities must retain documentation **7 years**
from end of business relationship.

Cyrenza automatically configures 7-year retention for KYC files + AML
diligence documents (longer than other jurisdictions; reflecting
Australian requirement).

---

## 5. AI governance (Australia)

### 5.1 Application to Cyrenza

Australia does not yet have an EU AI Act-equivalent binding regulation
but has comprehensive voluntary + sector-specific frameworks:

* **Voluntary AI Safety Standard (DISR — Department of Industry, Science
  and Resources, September 2024)** — 10 voluntary guardrails for AI
  systems
* **AI Ethics Principles** (DISR, 2019) — Fairness, Privacy, Reliability,
  Safety, Transparency, Contestability, Accountability, Human-centered
* **Pending: mandatory AI guardrails** for high-risk applications
  (DISR consultation 2024-2025); Privacy Act reform Tranche 2 introducing
  AI-related provisions
* **APRA + ASIC + ACCC** sector-specific AI guidance (financial services
  + corporate disclosure + competition)

**Cyrenza classification:** General Purpose AI (GPAI) system functioning
as integrator of foundation models. Cyrenza demonstrates compliance with:

* Voluntary AI Safety Standard 10 guardrails (governance, accountability,
  testing + monitoring, transparency, etc.)
* AI Ethics Principles alignment
* Sector-specific guidance for finance + legal applications

### 5.2 Information obligation to client

For user firms:
* Recommendation: include statement in cost agreements / engagement
  letters specifying AI tool use in service production (best practice
  + LCA guidance)
* Model statement available in Cyrenza service agreements

---

## 6. Certifications and audits

* **SOC 2 Type II** — annual audit; report available under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **IRAP (Information Security Registered Assessors Program)** — Australian
  Government cybersecurity assessment for cloud services; PROTECTED
  level target Q1 2027 (for federal-government client adoption)
* **ASD Essential Eight** — alignment with Australian Cyber Security
  Centre (ACSC) baseline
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
* Notification SLA: 24h to firms / "as soon as practicable" to OAIC /
  immediate (< 4h) for major incidents

### 7.7 Audit + journaling

* 12-month access logs (extendable up to 7 years)
* Immutable logs (write-once) for critical operations
* Export available via API
* SIEM-based anomaly detection + real-time alerts

---

## 8. Contractual representations and warranties

In the Master Service Agreement (MSA):

1. **Regulatory compliance** — Privacy Act, AML/CTF Act, applicable
   Australian regulations
2. **Hosting** — chosen region (default Sydney `ap-southeast-2`); no
   transfer outside Australia without consent
3. **No data reuse** — no training of foundation models, no improvement
   of Cyrenza for other firms without opt-in
4. **Subprocessors** — list communicated + advance notification of
   changes
5. **Client right to audit** — annual, on-site or remote, with
   reasonable notice
6. **Reversibility** — restitution in standard format; complete deletion
   within 30 days
7. **Liability cap** — 12 months of fees (standard SaaS B2B); uncapped
   for breach of legal professional privilege + personal information
   breach (subject to force majeure)
8. **Professional insurance** — professional liability + cyber + data
   breach with market-aligned limits

---

## 9. Outside Australian counsel verification checklist (DRAFT review)

| # | Verification point | Status |
|---|---|---|
| 1 | Accuracy of LPUL + ASCR references (versions current as of 2025) | To verify |
| 2 | Coherence with recent legal-professional-privilege jurisprudence (Daniels Corporation + recent High Court / Federal Court decisions) | To verify |
| 3 | Coherence with Law Council of Australia + state Law Society positions on AI | To verify |
| 4 | Accuracy of Privacy Act + APP citations (post-2022 amendments) | To verify |
| 5 | Validation of APP entity / processor analogy for Cyrenza | To verify |
| 6 | Conformity of OAIC notification procedure (24h firm + "as soon as practicable" OAIC) | To verify |
| 7 | Adequacy of cross-border transfer framework (APP 8 accountability approach) | To verify |
| 8 | Validation of AML/CTF Tranche 2 Reform compliance preparedness (effective July 2026) | To verify |
| 9 | Coherence of AML retention (7 years — longer than EU 5-year average) | To verify |
| 10 | Conformity of AUSTRAC SMR procedure | To verify |
| 11 | Validation of certifications (IRAP PROTECTED target + Essential Eight) | To verify |
| 12 | Validation of MSA contractual clauses | To verify |
| 13 | Adequacy of Voluntary AI Safety Standard alignment | To verify |
| 14 | Verification of reversibility procedure (30 days vs Law Society requirements) | To verify |
| 15 | Adequacy of cross-border privilege protection (Australian-Asian data flows, US privilege concerns) | To verify |
| 16 | State-specific variations (NSW LPUL vs Victoria LPUL vs Qld Legal Profession Act etc.) | To verify |
| 17 | Coherence with Corporations Act 2001 (Cth) for client-onboarding workflows | To verify |

---

## 10. Annexes

### Annex A — Glossary

* **LPUL** — Legal Profession Uniform Law (NSW + Vic + WA)
* **ASCR** — Australian Solicitors' Conduct Rules
* **OAIC** — Office of the Australian Information Commissioner
* **APP** — Australian Privacy Principles
* **NDB** — Notifiable Data Breaches Scheme
* **AUSTRAC** — Australian Transaction Reports and Analysis Centre
* **AML/CTF Act** — Anti-Money Laundering and Counter-Terrorism
  Financing Act 2006
* **DNFBP** — Designated Non-Financial Business and Profession
  (Tranche 2 reform)
* **DISR** — Department of Industry, Science and Resources
* **APRA** — Australian Prudential Regulation Authority
* **ASIC** — Australian Securities and Investments Commission
* **ACCC** — Australian Competition and Consumer Commission
* **IRAP** — Information Security Registered Assessors Program
* **ASD** — Australian Signals Directorate

### Annex B — Coordinates

* **Cyrenza Privacy Officer** — communicated in DPA
* **Cyrenza security team** — communicated in master agreement
* **Emergency procedure (security incident)** — 24/7 hotline
  communicated in DPA

---

**Status:** DRAFT — outside Australian counsel review pending.
Verification checklist (17 items) provided in section 9.

**Date:** May 2026
