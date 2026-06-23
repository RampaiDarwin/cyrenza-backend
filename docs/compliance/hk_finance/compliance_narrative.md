# Hong Kong Finance — Compliance Narrative

**Status:** DRAFT — to be reviewed by Hong Kong-qualified
financial-services counsel (SFC + HKMA practice; banking + securities
+ AML preferred) prior to client distribution.
**Last updated:** May 2026
**Scope:** Cyrenza-platform compliance for Hong Kong-incorporated or
Hong Kong-licensed financial-services firms — SFC-licensed
intermediaries (Type 1-12 regulated activities); HKMA-authorised
institutions (AIs — licensed banks, restricted-licence banks, deposit-
taking companies); insurers (Insurance Authority licensees); HKEX-
listed corporates and their corporate-finance advisers; M&A boutiques;
ECM/DCM houses; private-equity + venture-capital firms operating in
Hong Kong.
**Audience:** Chief Compliance Officer / Money-Laundering Reporting
Officer (MLRO) / Data Protection Officer (DPO) / Chief Risk Officer /
Responsible Officer (RO) / Manager-In-Charge (MIC) / in-house counsel
evaluating an AI vendor; external auditor; SFC / HKMA / IA supervisor
reviewing third-party-risk-management arrangements.

---

## 1. Executive summary

This document narrates Cyrenza's compliance posture for Hong Kong
financial-services firms operating under Hong Kong's One Country, Two
Systems framework — distinct from PRC mainland regulation (PIPL, CSL,
DSL do not apply to data processed entirely within Hong Kong).

Cyrenza is a SaaS generative-AI platform with vertical specialisation
(legal, finance, insurance, commercial real estate, residential real
estate, consulting, marketing, business operations) with 187+
specialist agents.

**Hong Kong frameworks of reference:**

1. **Securities and Futures Ordinance (Cap. 571) (SFO)** — primary
   securities + futures statute (licensing for Type 1-12 regulated
   activities; market conduct; disclosure of interests; insider
   dealing)
2. **Companies Ordinance (Cap. 622)** — corporate-law overlay
   (prospectuses; schemes of arrangement; compulsory acquisition)
3. **Companies (Winding-Up and Miscellaneous Provisions) Ordinance
   (Cap. 32)** — historical prospectus regime + Schedule 3 content
   requirements
4. **Banking Ordinance (Cap. 155)** — HKMA banking regime + Section 51
   banking secrecy
5. **Insurance Ordinance (Cap. 41)** — Insurance Authority licensing
6. **Hong Kong Code on Takeovers and Mergers + Code on Share Buy-backs**
   — administered by SFC's Takeovers Executive; modelled on UK City Code
7. **Anti-Money Laundering and Counter-Terrorist Financing Ordinance
   (Cap. 615) (AMLO)** — AML/CTF framework
8. **Drug Trafficking (Recovery of Proceeds) Ordinance (Cap. 405)** +
   **Organized and Serious Crimes Ordinance (Cap. 455)** + **United
   Nations (Anti-Terrorism Measures) Ordinance (Cap. 575)** —
   reporting + confiscation framework
9. **Joint Financial Intelligence Unit (JFIU)** — Hong Kong financial
   intelligence unit (joint HKPF + HK Customs); receives Suspicious
   Transaction Reports (STR) via STREAMS portal
10. **Personal Data (Privacy) Ordinance (Cap. 486) (PDPO)** + 6 Data
    Protection Principles + 2021 Anti-Doxxing Amendment + PCPD
    Guidance on Ethical Development and Use of AI (2021)
11. **HKMA Cyber Resilience Assessment Framework (C-RAF 2.0, 2021)** +
    HKMA Cyber Fortification Initiative (CFI 2.0, 2021)
12. **HKMA Supervisory Policy Manual (SPM) Module SA-2 Outsourcing
    (2024 Update)** + **Module CG-3 Senior Management Accountability**
13. **SFC Code of Conduct (revised 2023)** — including Paragraph 14
    (use of analytics + AI in advisory)
14. **Information Technology and Innovation Bureau (ITIB) AI Strategy
    2024** + **HKMA Generative AI Sandbox (2024)**
15. **HKMA Genuine AI Adoption: Principles + Practices (2024)** —
    HKMA AI-supervision expectations for AIs

---

## 2. Regulatory framework (SFC + HKMA + IA + HKEX)

### 2.1 Sectoral split

Hong Kong operates a sectoral regulatory model:

* **Securities and Futures Commission (SFC)** — securities, futures,
  asset management, corporate-finance advisory; licenses Type 1-12
  regulated activities; administers SFO; oversees HKEX as front-line
  listing regulator (joint authorisation for IPOs)
* **Hong Kong Monetary Authority (HKMA)** — banking regulator
  (Banking Ordinance); also administers SFC Type 1, 4, 6 + 9
  registrations for AI registered institutions (RIs)
* **Insurance Authority (IA)** — insurance industry regulator
  (Insurance Ordinance); administers GL on Use of Personal Data and
  AI in Insurance (2024)
* **Competition Commission** — competition (Competition Ordinance,
  Cap. 619)
* **HKEX (Hong Kong Exchanges and Clearing)** — front-line listing
  + market-operation regulator
* **Privacy Commissioner for Personal Data (PCPD)** — PDPO regulator
* **Customs and Excise (C&CE) + Hong Kong Police Force (HKPF)** —
  joint financial intelligence (JFIU)

### 2.2 Cyrenza's regulatory posture

Cyrenza is **not** an SFC-licensee, HKMA-authorised institution, or
IA-regulated insurer. The regulated firm-customer remains the licensed
entity.

**HKMA SPM SA-2 Outsourcing — third-party-risk-management
implications for AIs:**

1. **Outsourcing classification** — AI must assess whether Cyrenza
   usage is "outsourcing" (as defined in SPM SA-2) and whether it
   meets the "material outsourcing" threshold (likely if used for
   functions integral to the AI's core regulated business).
2. **HKMA notification of material outsourcing** — required for
   material outsourcing arrangements; Cyrenza supplies notification-
   pack template.
3. **Outsourcing register** — AIs must maintain a register of all
   outsourcing arrangements; Cyrenza supplies register-entry
   template.
4. **Sub-outsourcing notification** — advance notification for
   material sub-contracting changes; Cyrenza's DPA contains
   advance-notice provisions for foundation-model-provider changes.
5. **HKMA access rights** — institution and HKMA audit rights
   contractually embedded.

**SFC Internal Control Guidelines + Code of Conduct (paragraph
4.2 — Senior management responsibilities + Manager-In-Charge regime):**

For SFC-licensed firms, the Manager-In-Charge regime (8 core functions)
applies. Use of Cyrenza for client-facing or compliance-critical
activities falls under the appropriate MIC's responsibility.

### 2.3 SFC + HKMA expectations for AI use in financial services

* **SFC Circular on the use of generative AI language models (Nov
  2024)** — SFC supervisory expectations for licensed corporations
  using generative-AI; covers governance, model-risk management,
  cybersecurity, third-party AI providers, customer protection
* **HKMA Generative AI in Banking — Principles and Practices (2024)**
  — HKMA expectations for AIs:
  * Governance + accountability (Senior Management responsibility)
  * Risk management + model lifecycle
  * Data governance + privacy
  * Cybersecurity (C-RAF 2.0 alignment)
  * Customer protection + fair treatment
  * Third-party AI risk management
* **IA GL on Use of Personal Data and AI in Insurance (2024)** —
  insurer-specific overlay
* **PCPD Guidance on Ethical Development and Use of AI (2021)** —
  cross-sectoral guidance on AI + privacy

### 2.4 Cyrenza alignment

Cyrenza supports tenant alignment through:
* **Provenance markers** (PROV / WEB / FACT / CONSULT) on every
  factual statement — supports SFC + HKMA explainability +
  auditability expectations
* **Reviewer agents** — industry-specialised editorial review per
  artifact
* **Audit logs** — tool invocations, model calls, artifact
  generations stored with tenant + user attribution
* **Human-in-the-loop default** — no fully automated customer-facing
  decisions
* **C-RAF 2.0-aligned cybersecurity controls** (under documentation)

---

## 3. Market-conduct compliance (SFO Parts XIII + XIV + XIVA)

### 3.1 Market-conduct framework

* **Section 270 SFO** — insider dealing (criminal)
* **Section 271 SFO** — false trading
* **Section 274 SFO** — price rigging
* **Section 277 SFO** — disclosure of false or misleading information
  inducing transactions
* **Section 295 SFO** — stock-market manipulation
* **Sections 305-306 SFO** — market-misconduct civil regime (Market
  Misconduct Tribunal — MMT)
* **Section 307A-307G SFO Part XIVA** — Inside-information statutory
  disclosure regime (post-Part XIVA reform 2013)
* **Section 308 SFO + Part XV** — Substantial Shareholder
  Notifications (5%+ initial; 1% incremental); Director +
  Chief-Executive transactions
* **Sections 174-177 SFO** — insider-trading civil regime

### 3.2 Inside-information handling within Cyrenza

For Cyrenza usage on M&A advisory, IPO sponsorship, takeover defence,
ECM/DCM mandates, the Section 270 SFO + Part XIVA Inside-Information
framework applies.

Cyrenza supports compliance through:

* **Multi-tenant isolation** — PostgreSQL row-level security +
  Weaviate per-tenant isolation
* **Matter-level isolation (information barriers / Chinese walls)** —
  separate matter spaces for sell-side vs buy-side, sponsor vs IFA,
  underwriter vs research
* **Audit-log immutability** — every cross-matter access recorded
* **Inside-information indexing** — tenant administrators may mark a
  matter as inside-information-bearing for inclusion in the firm's
  inside-information records (SFC Code of Conduct paragraph 11.1
  expectation)

### 3.3 Continuous-disclosure obligation (Section 307B SFO)

For HKEX-listed corporate clients, **Section 307B SFO Part XIVA**
requires disclosure of inside information as soon as reasonably
practicable. SFC + HKEX joint enforcement; civil-penalty regime via
MMT.

Cyrenza's drafting agents for results announcements, profit warnings,
ad-hoc inside-information disclosures, and trading-halt requests
support compliance with the immediacy + accuracy + completeness
standard.

---

## 4. AML compliance (AMLO + JFIU reporting)

### 4.1 Scope for financial institutions

Hong Kong financial institutions are "financial institutions" (FIs)
under the **AMLO (Cap. 615)** for AML/CTF purposes:

* AIs (HKMA-authorised institutions)
* SFC-licensed corporations (Type 1, 2, 4, 5, 6, 9)
* Insurers + insurance intermediaries (selected types)
* Stored-value-facility licensees
* Money-service operators
* Designated non-financial businesses + professions (DNFBPs) —
  lawyers, accountants, real-estate agents, TCSPs

Core requirements (Schedule 2 to AMLO):
* Customer due diligence (CDD) — identification + verification + UBO
  identification (25%+ ownership / control threshold)
* Risk-based approach — country, customer, product, channel, and
  delivery-channel risk
* Enhanced customer due diligence (ECDD) for higher-risk relationships,
  PEPs, correspondent banking, technology-based onboarding
* Suspicious Transaction Reports (STR) to the Joint Financial
  Intelligence Unit (JFIU) via STREAMS portal under Section 25A
  Drug Trafficking (Recovery of Proceeds) Ordinance (Cap. 405) +
  Section 25A Organized and Serious Crimes Ordinance (Cap. 455) +
  Section 12 United Nations (Anti-Terrorism Measures) Ordinance
  (Cap. 575)
* Internal AML programme — risk assessment, policies, training,
  audit, named MLRO + Compliance Officer
* Record-keeping: **5 years** from end of business relationship or
  completion of transaction

### 4.2 Cyrenza contribution to AML compliance

* **KYC drafting + review** — `legal-client-onboarding` and
  `finance-client-onboarding` agents produce structured KYC files
  with PEP screen, sanctions screen (UN, OFAC, EU, HKMA-published
  lists), adverse-media checks
* **Risk-rating templates** — country / customer / product /
  channel-based risk rating with documented rationale
* **Audit trail** — every CDD action logged with timestamp +
  reviewer
* **STR drafting templates** — structured templates for JFIU STREAMS
  format (institution remains responsible for filing)
* **Sanctions feed integration** (optional)

**Important:** Cyrenza does **not** replace MLRO judgement on
suspicion. STR filing to JFIU remains the firm's responsibility under
the firm's internal escalation process.

### 4.3 AML retention

Cyrenza configures default 5-year retention for KYC + ECDD + STR
drafts + transaction monitoring outputs, with deletion-block on
retention-locked records.

---

## 5. Takeover regime — Hong Kong Code on Takeovers and Mergers

For HKEX-listed-target M&A:

* **Hong Kong Code on Takeovers and Mergers + Code on Share
  Buy-backs** — administered by **SFC's Takeovers Executive**;
  closely modelled on the UK City Code
* **Rule 26 mandatory offer** — triggered at 30% control acquisition
  or 2% creep above 30% in a 12-month period (more restrictive than
  Singapore's 1% / 6 months)
* **4-week + 4-week Possible Offer extension cycle** — 28-day initial
  PUSU clock with 28-day extensions
* **Concert party detection** — Rule 1 + chain principle
* **Rule 7** — equality of treatment
* **Frustrating-action restriction** — Rule 4
* **Compulsory acquisition** — Section 248 Companies Ordinance
  (Cap. 622) (90% threshold)
* **Schemes of arrangement** — Sections 670-686 Companies Ordinance
  (Cap. 622) alternative

Cyrenza supports takeover workflows via:
* `system-reviewer-finance-ma` (Hong Kong-jurisdiction overlay) for
  bid documents, offer announcements, fairness opinions, IFA
  letters
* Drafting templates aligned with Code formatting expectations
* Information-barrier mechanisms

---

## 6. AI governance (ITIB AI Strategy + sectoral overlays)

### 6.1 Hong Kong AI governance framework

Hong Kong has chosen a **sectoral + principles-based** approach
without comprehensive cross-sectoral AI legislation:

* **ITIB AI Strategy 2024** — overarching AI policy; emphasises AI
  development + adoption with risk management
* **PCPD Guidance on Ethical Development and Use of AI (2021)** —
  cross-sectoral; based on Privacy Management Programme
* **PCPD Model Personal Data Protection Framework (2024)** — AI-
  specific privacy-impact-assessment methodology
* **HKMA Generative AI in Banking — Principles and Practices (2024)**
  — sectoral overlay for AIs
* **HKMA Generative AI Sandbox (2024)** — supervisory sandbox for
  banks to pilot generative-AI use cases
* **SFC Circular on use of generative AI (November 2024)** — sectoral
  overlay for SFC-licensed corporations
* **IA GL on Use of Personal Data and AI in Insurance (2024)** —
  sectoral overlay for insurers

### 6.2 Cyrenza alignment

Cyrenza supports tenant alignment with:
* **HKMA Generative AI Principles** — governance, risk management,
  data governance, cybersecurity, customer protection, third-party AI
* **SFC Circular on generative AI** — model-risk management,
  third-party-AI controls, customer-protection
* **PCPD AI guidance** — privacy-impact assessment, transparency,
  accountability

### 6.3 One Country, Two Systems — distinct from PRC PIPL

Cyrenza tenants in Hong Kong process data within Hong Kong region
infrastructure. Hong Kong is not subject to PRC PIPL / CSL / DSL when
data is processed entirely within Hong Kong territory and not
transferred to mainland China.

For Hong Kong tenants with mainland-China data flows (e.g. H-share
companies with mainland operations, Greater Bay Area connectivity),
PIPL + CSL + DSL apply to the mainland-China leg. Cyrenza's
default-Hong-Kong-region configuration avoids mainland transfer; an
opt-in flag (`prc_data_transfer_consent`) supports tenants requiring
PRC-mainland processing.

---

## 7. Data residency + hosting

### 7.1 Available regions for Hong Kong tenants

* **Hong Kong** — `asia-east2` (default for Hong Kong-domiciled
  tenants)
* **Tokyo** — `asia-northeast1` (resilience option)
* **Singapore** — `asia-southeast1` (Asia-Pacific resilience option)
* **Hong Kong + secondary Asia-Pacific region** — high-availability
  configuration

### 7.2 Cross-border data transfers under the PDPO

The PDPO **Section 33** cross-border transfer restriction has not
yet been brought into force (status unchanged as of May 2026), but
**PCPD Guidance on Cross-border Data Transfer (December 2014)**
provides practical compliance expectations.

For LLM inference: foundation-model providers (Anthropic, OpenAI,
Google) operate primarily from US regions. Cross-border inference
requires:
* Tenant opt-in via the `cross_border_inference_consent` flag
* PCPD-aligned cross-border-transfer assessment
* Data-processing agreements with model providers (no training on
  tenant data; no retention beyond inference window)

### 7.3 HKMA cloud-concentration risk + C-RAF 2.0

* **HKMA SPM SA-2** — outsourcing risk-assessment requirements
* **C-RAF 2.0** — cyber-resilience-assessment framework with three
  inherent-risk tiers; AIs perform inherent-risk-assessment +
  maturity-assessment +  iCAST (intelligence-led cyber attack
  simulation testing) for higher-tier AIs
* **HKMA Cyber Fortification Initiative (CFI 2.0)** — supplementary
  cyber-resilience expectations
* Cyrenza supports multi-cloud architecture (Google Cloud + AWS +
  Azure)
* Exit strategy + data-portability commitment in DPA

---

## 8. Certifications + audits

* **SOC 2 Type II** — annual audit; report under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **HKMA C-RAF 2.0 alignment** — vendor-side documentation pack
  available; supports AI's own C-RAF assessment
* **HKMA SPM SA-2 outsourcing** — vendor-side documentation pack
  available
* **HKMA TM-G-1 General Principles for Technology Risk Management**
  — alignment documented
* **PCI-DSS** — N/A (no card-data processing)
* **PDPO compliance** — Privacy Management Programme; Data Protection
  Officer designated; PDPA/PDPO-aligned breach-notification process

---

## 9. Contractual provisions (Master Services Agreement)

The Cyrenza MSA for SFC / HKMA / IA-regulated firms includes:

1. **HKMA SPM SA-2-aligned terms** for material outsourcing,
   including:
   * HKMA access rights (audit + records access on supervisory
     request)
   * Subcontracting + sub-outsourcing advance notification
   * Audit rights — annual customer + ad-hoc supervisory
   * Information-security obligations aligned with C-RAF 2.0
   * Business-continuity + operational-resilience obligations
   * Termination + exit-plan with data-portability
2. **Banking Ordinance Section 51 banking-secrecy** — confidentiality
   obligations
3. **PDPO controller-processor terms** — Cyrenza acts as data
   processor; institution remains data user
4. **SFC Code of Conduct alignment** — paragraph 14 (use of
   analytics + AI), paragraph 11 (insider information records)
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
| 1 | Accuracy of SFO / Companies Ordinance / Banking Ordinance / Insurance Ordinance citations | To verify |
| 2 | Alignment with HKMA SPM SA-2 (2024 update) outsourcing expectations | To verify |
| 3 | Adequacy of "material outsourcing" classification framework (HKMA criteria) | To verify |
| 4 | Alignment with HKMA C-RAF 2.0 + CFI 2.0 cybersecurity expectations | To verify |
| 5 | AMLO Schedule 2 CDD / ECDD / risk-based approach coverage | To verify |
| 6 | JFIU STR reporting (STREAMS portal) accuracy | To verify |
| 7 | 5-year AML retention accuracy | To verify |
| 8 | Hong Kong Code on Takeovers and Mergers reference accuracy (Rule 26 / 2% creep / Companies Ordinance s.248) | To verify |
| 9 | SFO Part XIVA Inside-Information disclosure framework accuracy | To verify |
| 10 | Banking Ordinance Section 51 banking-secrecy contractual handling | To verify |
| 11 | One-Country-Two-Systems framework — mainland-PRC data-flow handling | To verify |
| 12 | HKMA Generative AI Principles + SFC Circular on generative AI alignment | To verify |
| 13 | PDPO + PCPD AI Guidance + Anti-Doxxing Amendment alignment | To verify |
| 14 | MIC regime (8 core functions) impact on Cyrenza-supported activities | To verify |
| 15 | MSA liability + insurance + reversibility provisions | To verify |

---

## 11. Annexes

### Annex A — Glossary

* **SFC** — Securities and Futures Commission
* **HKMA** — Hong Kong Monetary Authority
* **IA** — Insurance Authority
* **HKEX** — Hong Kong Exchanges and Clearing
* **PCPD** — Privacy Commissioner for Personal Data
* **JFIU** — Joint Financial Intelligence Unit (HKPF + Customs)
* **AI** — Authorised Institution (HKMA — licensed bank, RLB, DTC)
* **RI** — Registered Institution (AI registered with SFC for Type 1,
  4, 6, 9)
* **RO** — Responsible Officer (SFC)
* **MIC** — Manager-In-Charge (SFC's 8-core-function regime)
* **MLRO** — Money-Laundering Reporting Officer
* **SFO** — Securities and Futures Ordinance (Cap. 571)
* **AMLO** — Anti-Money Laundering and Counter-Terrorist Financing
  Ordinance (Cap. 615)
* **PDPO** — Personal Data (Privacy) Ordinance (Cap. 486)
* **MMT** — Market Misconduct Tribunal
* **STR** — Suspicious Transaction Report
* **STREAMS** — JFIU electronic STR portal
* **C-RAF** — Cyber Resilience Assessment Framework (HKMA)
* **CFI** — Cyber Fortification Initiative (HKMA)
* **iCAST** — Intelligence-led Cyber Attack Simulation Testing
* **SPM** — Supervisory Policy Manual (HKMA)
* **ITIB** — Information Technology and Innovation Bureau
* **DPA** — Data Processing Agreement
* **TIA** — Transfer Impact Assessment

### Annex B — Coordinates

* **Cyrenza Privacy Officer** — communicated in DPA
* **Cyrenza Security Operations** — communicated in MSA
* **Incident hotline** (24/7) — communicated in DPA
* **Hong Kong-region operations contact** — communicated in MSA

---

**Status:** DRAFT — outside-counsel review pending. Verification
checklist (15 items) provided in Section 10.

**Last updated:** May 2026
