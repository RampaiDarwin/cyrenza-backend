# Australia Finance — Compliance Narrative

**Status:** DRAFT — to be reviewed by Australian-qualified
financial-services counsel (ASIC + APRA + AUSTRAC practice; banking +
securities + AML; preferably with AFSL-holder advisory experience)
prior to client distribution.
**Last updated:** May 2026
**Scope:** Cyrenza-platform compliance for Australian financial-services
firms operating under ASIC + APRA + AUSTRAC + ACCC supervision —
AFSL-holders (banks, investment banks, asset managers, financial
advisers, broker-dealers); ADIs (Authorised Deposit-taking
Institutions); responsible entities of registered managed investment
schemes; superannuation trustees (RSE licensees); insurers (general +
life); ASX-listed corporates and their corporate-finance advisers.
**Audience:** Chief Compliance Officer / AML/CTF Compliance Officer /
Privacy Officer / Chief Risk Officer / Responsible Manager / in-house
counsel evaluating an AI vendor; external auditor; ASIC / APRA /
AUSTRAC supervisor reviewing third-party-risk-management arrangements.

---

## 1. Executive summary

This document narrates Cyrenza's compliance posture for Australian
financial-services firms operating under the multi-regulator architecture:
ASIC (conduct + market-integrity), APRA (prudential), AUSTRAC (AML/CTF +
financial intelligence), ACCC (consumer + competition + Privacy Act
co-regulator with OAIC).

Cyrenza is a SaaS generative-AI platform with vertical specialisation
(legal, finance, insurance, commercial real estate, residential real
estate, consulting, marketing, business operations) with 187+
specialist agents.

**Australian frameworks of reference:**

1. **Corporations Act 2001 (Cth)** — primary corporate + financial-
   services statute
   * Chapter 6 — takeovers
   * Chapter 6D — fundraising + disclosure (prospectuses, OIS,
     short-form prospectus)
   * Chapter 7 — financial services + markets (AFSL regime, market
     conduct, insider trading, continuous disclosure)
2. **Australian Securities and Investments Commission Act 2001 (Cth)
   (ASIC Act)** — ASIC's enabling Act + ACL provisions for financial
   products + services (Sections 12BA-12GNB)
3. **Banking Act 1959 (Cth)** — ADI prudential supervision (APRA)
4. **Insurance Act 1973 (Cth)** + **Life Insurance Act 1995 (Cth)** —
   insurance prudential supervision (APRA)
5. **Superannuation Industry (Supervision) Act 1993 (Cth) (SIS Act)** —
   RSE (super-trustee) supervision (APRA)
6. **Anti-Money Laundering and Counter-Terrorism Financing Act 2006
   (Cth) (AML/CTF Act)** + **AML/CTF Rules** + **AML/CTF (Tranche 2
   Reform) Act 2026** extending to lawyers, accountants, real-estate
   agents, and trust + company-service providers
7. **Privacy Act 1988 (Cth)** + **Australian Privacy Principles (APP
   Schedule)** + **Notifiable Data Breaches scheme (Part IIIC)** +
   **Privacy and Other Legislation Amendment Act 2024** (statutory
   tort + automated-decision-making transparency obligations)
8. **ASX Listing Rules + ASX Operating Rules** — for ASX-listed
   issuers (continuous disclosure LR Chapter 3; periodic disclosure
   LR Chapter 4)
9. **Foreign Acquisitions and Takeovers Act 1975 (Cth) (FATA)** + FIRB
   review for foreign acquirers
10. **APRA Prudential Standards CPS 230 Operational Risk Management
    (in force 1 July 2025)** — operational-risk + service-provider
    management; CPS 234 Information Security; CPS 232 Business
    Continuity Management
11. **APRA Prudential Practice Guide CPG 234 (Information Security
    expectations)** + **CPG 235 Managing Data Risk**
12. **Australian Voluntary AI Safety Standard (DISR, September 2024)**
    + **Proposed Mandatory Guardrails for High-Risk AI** (DISR
    consultation, paused February 2025; status: voluntary)
13. **Information Security Registered Assessors Program (IRAP)** —
    Australian Cyber Security Centre (ACSC) cybersecurity-assessment
    framework for cloud/IT vendors handling government + regulated
    workloads

---

## 2. Regulatory framework (ASIC + APRA + AUSTRAC + ACCC)

### 2.1 Sectoral split (the "twin peaks plus")

Australia operates a "twin-peaks-plus" model:

* **ASIC** — market-integrity + conduct regulator (financial services,
  markets, corporate behaviour). Issues Australian Financial Services
  Licences (AFSL); administers Corporations Act Chapters 6, 6D, 7;
  publishes Regulatory Guides (RGs) — e.g. RG 228 Prospectuses; RG
  104 AFS licensee general obligations; RG 271 Internal Dispute
  Resolution
* **APRA** — prudential regulator (capital, governance, operational
  risk for ADIs, insurers, RSE licensees). Issues Prudential
  Standards (CPS / SPS) and Prudential Practice Guides (CPG / SPG)
* **AUSTRAC** — AML/CTF regulator + Australian financial intelligence
  unit. Receives Suspicious Matter Reports (SMR), Threshold
  Transaction Reports (TTR — A$10,000+), International Funds
  Transfer Instructions (IFTI)
* **ACCC** — competition + consumer protection (administers ACL;
  joint role on Privacy Act with OAIC for some matters)
* **OAIC** — Office of the Australian Information Commissioner
  (Privacy Act enforcement; NDB scheme administration)
* **Takeovers Panel** — specialist tribunal for disputed takeovers
  (peer-reviewed, fast)

### 2.2 Cyrenza's regulatory posture

Cyrenza is **not** an AFSL-holder, ADI, RSE licensee, or
APRA-regulated entity. The regulated firm-customer remains the licensed
entity.

**APRA CPS 230 Operational Risk Management (in force 1 July 2025) —
service-provider management implications:**

CPS 230 consolidates and replaces CPS 231 (Outsourcing) and CPS 232
(Business Continuity Management) for APRA-regulated entities. Key
service-provider expectations for Cyrenza usage:

1. **Material service provider classification** — APRA-regulated
   entity must assess whether Cyrenza is a "material service
   provider" (services on which the entity has material reliance,
   the disruption of which would significantly impact ability to
   meet obligations). Material service providers trigger:
   * Board-approved service-provider policy + register
   * Risk assessment + due-diligence requirements
   * Specific contractual terms (audit, BCP, termination, data
     access on request by APRA)
   * Notification to APRA on entry + exit + material-change
2. **Service-provider register** — Cyrenza supplies a register-entry
   template (vendor, services, criticality classification, exit
   plan, BCM testing).
3. **Subcontracting (sub-outsourcing) arrangements** — must be
   approved + tracked; advance notification of material changes.
4. **Operational-resilience tolerances** — APRA-regulated entity sets
   tolerances for critical operations; Cyrenza supports tolerance
   testing via SLA + uptime telemetry + incident-management
   integration.

**APRA CPS 234 Information Security:**

Material service providers under CPS 234 must maintain information-
security capability commensurate with the entity's information-
security obligations. Cyrenza-side controls (SOC 2 Type II + ISO
27001 + ISO 27018) support APRA-regulated entity compliance.

### 2.3 ASIC + APRA expectations for AI use in financial services

* **ASIC Information Sheet INFO 271 Generative AI (October 2024)** —
  ASIC's AI-supervision expectations:
  * Governance + accountability
  * Risk-management framework integration
  * Customer + consumer outcomes (Consumer Data Right + Design and
    Distribution Obligations DDO)
  * Disclosure to customers
  * Record-keeping + auditability
* **APRA CPS 230 (operational risk)** — extends to AI-driven
  operations
* **AFCA decisions** (ombudsman) — emerging case law on AI-driven
  customer-facing decisions

Cyrenza supports these expectations through:
* **Provenance markers** (PROV / WEB / FACT / CONSULT) — every
  factual statement traceable to source
* **Reviewer agents** — industry-specialised editorial review per
  artifact; `review_status` recorded
* **Audit logs** — tool invocations, model calls, artifact
  generations stored with tenant + user attribution
* **Human-in-the-loop default** — no fully automated
  customer-facing decisions; outputs require firm review
* **Model registry + tier system** — basic / standard / advanced /
  expert / frontier with documented fallback chains

---

## 3. Market-conduct compliance (Corporations Act Chapter 7)

### 3.1 Market-conduct framework

* **Section 1041H Corporations Act** — misleading or deceptive
  conduct (financial services / products)
* **Section 1041B** — false trading + market rigging
* **Section 1041D-E** — market manipulation
* **Section 1043A** — insider trading prohibition (information +
  identity-of-issuer test)
* **Section 1043B-J** — insider-trading defences and exceptions
* **Section 671B** — substantial-shareholder notification (5%+
  initial; 1% incremental; T+2 business days)
* **Section 674** — continuous disclosure (combined with ASX LR 3.1)
* **Section 1042B** — closed-period framework (around earnings +
  material events)

### 3.2 Inside-information handling within Cyrenza

For Cyrenza usage on M&A advisory, IPO, equity-capital-markets,
debt-capital-markets, takeover defence, the Section 1043A insider-
trading framework applies.

Cyrenza supports compliance through:

* **Multi-tenant isolation** — PostgreSQL row-level security +
  Weaviate per-tenant isolation
* **Matter-level isolation (information barriers / Chinese walls)** —
  separate matter spaces for sell-side vs buy-side, advisory vs
  underwriter, advisory vs research
* **Audit-log immutability** — every cross-matter access recorded
* **Access-logged inside-information indexing** — tenant administrators
  may mark a matter as inside-information-bearing for inclusion in
  the firm's insider register

### 3.3 Continuous-disclosure obligation (Section 674 + ASX LR 3.1)

For ASX-listed corporate clients, continuous disclosure under Section
674 + LR 3.1 requires immediate disclosure of material price-
sensitive information.

Note the **2021 reform** which inserted a fault element (knowledge,
recklessness, or negligence) for civil-penalty actions; criminal-fault
standard unchanged. ASIC + ASX joint enforcement.

Cyrenza's drafting agents for results announcements, market updates,
corporate-action notifications, prospectuses, and trading-halt
requests support compliance with the immediacy + accuracy +
completeness standard.

---

## 4. AML compliance (AML/CTF Act + Tranche 2 Reform)

### 4.1 Scope for reporting entities

Australian financial-services firms are "reporting entities" under
the **AML/CTF Act 2006** for designated services in Section 6 (Tables
1-4):

* Account opening, deposit-taking, lending
* Investment-management services
* Securities + derivatives trading + broker-dealing
* Foreign-exchange + remittance services
* Custodial services
* Insurance + superannuation services

**Tranche 2 Reform (AML/CTF (Tranche 2 Reform) Act 2026)** extends the
regime to:
* Lawyers + conveyancers (real-estate + corporate work)
* Accountants (formation + management of corporate vehicles)
* Real-estate agents (residential + commercial transactions)
* Trust + company-service providers
* Dealers in precious metals + stones

Core requirements:
* Customer due diligence (CDD) — identification + verification + UBO
  identification (25%+ or "other means" of control)
* Risk-based approach — country, customer, product, channel risk
* Enhanced customer due diligence (ECDD) for higher-risk relationships,
  PEPs, correspondent banking
* Suspicious Matter Reports (SMR) — report to AUSTRAC within 3
  business days of suspicion forming (24 hours if linked to
  terrorism financing)
* Threshold Transaction Reports (TTR) — A$10,000+ cash transactions
* International Funds Transfer Instructions (IFTI) reports
* Internal AML/CTF programme (Part A + Part B), AML/CTF compliance
  officer, training, audit
* Record-keeping: **7 years** (Section 107 AML/CTF Act)

### 4.2 Cyrenza contribution to AML/CTF compliance

* **KYC drafting + review** — `legal-client-onboarding` and
  `finance-client-onboarding` agents produce structured KYC files
  with PEP screen, sanctions screen (UN, DFAT consolidated, OFAC,
  EU lists), adverse-media checks
* **Risk-rating templates** — country / customer / product /
  channel-based risk rating with documented rationale
* **Audit trail** — every CDD action logged with timestamp +
  reviewer
* **SMR drafting templates** — structured templates supporting the
  AUSTRAC online lodgement format (institution remains responsible
  for filing the SMR)
* **Sanctions feed integration** (optional)

**Important:** Cyrenza does **not** replace AML/CTF compliance officer
judgement on suspicion. SMR filing to AUSTRAC remains the firm's
responsibility under the firm's internal escalation process.

### 4.3 AML retention

Cyrenza configures default 7-year retention for KYC + ECDD + SMR
drafts + transaction monitoring outputs, with deletion-block on
retention-locked records.

---

## 5. Takeover regime — Corporations Act Chapter 6

For ASX-listed-target M&A:

* **Section 606** — 20% prohibition (cannot acquire above 20%
  voting power without exemption — note: 20% threshold differs from
  UK 30% / EU 30% / SG Rule 14 30%)
* **Section 611** — 19 categories of exemption (item 7: bid-class
  exemption; item 9: creep allowance 3% per 6 months)
* **Section 633** — bid timetable (off-market or market bid;
  minimum 1 month, maximum 12 months)
* **Section 661A-661D** — compulsory acquisition (90% threshold)
* **Section 671B** — substantial-holding notice (5%+)
* **Takeovers Panel** — Section 657A "unacceptable circumstances"
  jurisdiction; primary forum for disputed takeovers; peer-reviewed,
  fast (Panel Procedural Rules)
* **Schemes of arrangement** — Part 5.1 Corporations Act alternative
  to bid

Foreign-investment overlay:
* **FIRB / FATA** — Foreign Investment Review Board screening for
  foreign-acquirer + significant actions; thresholds in Foreign
  Acquisitions and Takeovers Regulation 2015

Cyrenza supports takeover workflows via:
* `system-reviewer-finance-ma` (Australia-jurisdiction overlay) for
  bid documents, target's statement, scheme booklet, IER (Independent
  Expert's Report)
* Drafting templates aligned with Takeovers Panel procedural
  expectations

---

## 6. AI governance (Voluntary AI Safety Standard + Mandatory
Guardrails consultation)

### 6.1 Australian AI governance framework

Australia has chosen a **principles-based + voluntary** approach
(with proposed mandatory guardrails for high-risk AI):

* **Australia's AI Ethics Principles (DISR, 2019)** — 8 voluntary
  principles
* **Voluntary AI Safety Standard (DISR, September 2024)** — 10
  guardrails covering accountability, risk management, data
  governance, monitoring, transparency, human oversight, end-user
  protection, contestability, supply-chain transparency, conformity
  assessment
* **Proposed Mandatory Guardrails for High-Risk AI (DISR
  consultation, September 2024 — paused February 2025)** — would
  introduce mandatory guardrails for high-risk AI; consultation
  responses being analysed; status: voluntary as of May 2026
* **Privacy and Other Legislation Amendment Act 2024** — automated-
  decision-making transparency obligations (Privacy Act amendment);
  effective late 2026

### 6.2 ASIC + APRA expectations (sector-specific overlay)

* **ASIC INFO 271 Generative AI (October 2024)** — sector overlay
  applied to AFSL-holders
* **APRA CPS 230** — operational-risk lifecycle for AI-driven
  operations
* **APRA CPG 234 + CPG 235** — information-security + data-risk
  expectations applied to AI

### 6.3 Cyrenza alignment

Cyrenza supports tenant alignment with:
* **Voluntary AI Safety Standard guardrails** — accountability,
  governance, transparency, monitoring, human oversight (Cyrenza's
  default architecture aligns)
* **ASIC INFO 271** — disclosure to customers, record-keeping +
  auditability
* **CPS 230** — service-provider classification + register +
  notification

---

## 7. Data residency + hosting

### 7.1 Available regions for Australian tenants

* **Sydney** — `australia-southeast1` (default for Australian-
  domiciled tenants)
* **Melbourne** — `australia-southeast2` (resilience option)
* **Sydney + Melbourne dual-region** — high-availability configuration
* **Singapore** — `asia-southeast1` (Asia-Pacific resilience option;
  consider data-flow under APP 8.2 cross-border accountability)

### 7.2 Cross-border data transfers under the Privacy Act + APP 8

**APP 8 Cross-border disclosure of personal information** — APP
entity remains accountable for personal information disclosed to
overseas recipients unless the recipient is subject to a substantially
similar law or the individual has consented.

For LLM inference: foundation-model providers (Anthropic, OpenAI,
Google) operate primarily from US regions. Cross-border inference
requires:
* Tenant opt-in via the `cross_border_inference_consent` flag
* APP 8.2 accountability assessment (Cyrenza retains accountability)
* Data-processing agreements with model providers (no training on
  tenant data; no retention beyond inference window)
* Notifiable Data Breach (NDB) scheme readiness — Part IIIC Privacy
  Act (notification within "as soon as practicable" of likely-
  serious-harm assessment)

### 7.3 APRA cloud-concentration risk

* **APRA CPS 230** — cloud-concentration risk assessment as part of
  service-provider risk management
* **APRA CPG 234** — information-security expectations for cloud
* Cyrenza supports multi-cloud architecture (Google Cloud + AWS +
  Azure) for concentration mitigation
* Exit strategy + data-portability commitment in DPA

### 7.4 IRAP

The **Information Security Registered Assessors Program (IRAP)** is
the ACSC's cybersecurity-assessment framework. IRAP assessments
classify cloud + IT services for handling Australian government +
regulated workloads (PROTECTED, SECRET, TOP SECRET).

Cyrenza targets **IRAP Assessed at PROTECTED level by Q4 2026**
(appropriate for highly regulated financial-services workloads). The
IRAP assessment also serves as evidence for APRA CPS 234 +
CPS 230 due-diligence packs.

---

## 8. Certifications + audits

* **SOC 2 Type II** — annual audit; report under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **IRAP PROTECTED** — target Q4 2026 (critical for APRA-regulated
  firms + Australian-government work; gap-assessment complete)
* **APRA CPS 230 readiness** — aligned with 1 July 2025 effective
  date; vendor-side documentation pack available
* **APRA CPS 234 alignment** — information-security expectations
  documented + mapped to ISO 27001 controls
* **PCI-DSS** — N/A (no card-data processing)
* **Notifiable Data Breaches** — incident response + notification
  process documented + tested

---

## 9. Contractual provisions (Master Services Agreement)

The Cyrenza MSA for ASIC / APRA-regulated firms includes:

1. **APRA CPS 230 / CPS 234-aligned terms** for material service
   providers, including:
   * APRA access rights (audit + records access on supervisory
     request)
   * Subcontracting + sub-outsourcing advance notification
   * Audit rights — annual customer + ad-hoc supervisory
   * Information-security obligations aligned with CPS 234
   * Business-continuity + operational-resilience obligations
     aligned with CPS 230
   * Termination + exit-plan with data-portability
2. **AUSTRAC support** — institution remains responsible for AML/CTF
   programme; Cyrenza provides documentation pack supporting Part A
   programme + risk assessment
3. **Privacy Act + APP terms** — Cyrenza acts as APP entity
   processor; institution remains controller
4. **Notifiable Data Breach (NDB) scheme** — incident response +
   notification commitments aligned with Part IIIC Privacy Act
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
| 1 | Accuracy of Corporations Act / ASIC Act / Banking Act / SIS Act citations | To verify |
| 2 | Alignment with APRA CPS 230 (1 July 2025) service-provider expectations | To verify |
| 3 | Alignment with APRA CPS 234 information-security requirements | To verify |
| 4 | Adequacy of "material service provider" classification framework | To verify |
| 5 | AML/CTF Act + Tranche 2 Reform 2026 scope coverage | To verify |
| 6 | AUSTRAC reporting (SMR within 3 business days; TTR; IFTI) accuracy | To verify |
| 7 | 7-year AML/CTF retention (Section 107 AML/CTF Act) accuracy | To verify |
| 8 | Corporations Act Chapter 6 takeover-regime accuracy (20% threshold; 90% compulsory acquisition) | To verify |
| 9 | FATA / FIRB referencing for foreign-acquirer workflows | To verify |
| 10 | Voluntary AI Safety Standard (Sep 2024) guardrail alignment | To verify |
| 11 | ASIC INFO 271 Generative AI alignment | To verify |
| 12 | Privacy Act + APP 8 cross-border + NDB scheme alignment | To verify |
| 13 | Privacy Act 2024 amendments (statutory tort + ADM transparency) impact | To verify |
| 14 | IRAP PROTECTED roadmap appropriateness for tenant workloads | To verify |
| 15 | MSA liability + insurance + reversibility provisions | To verify |

---

## 11. Annexes

### Annex A — Glossary

* **ASIC** — Australian Securities and Investments Commission
* **APRA** — Australian Prudential Regulation Authority
* **AUSTRAC** — Australian Transaction Reports and Analysis Centre
* **ACCC** — Australian Competition and Consumer Commission
* **OAIC** — Office of the Australian Information Commissioner
* **AFSL** — Australian Financial Services Licence
* **ADI** — Authorised Deposit-taking Institution
* **RSE** — Registered Superannuation Entity (super fund licensee)
* **AFCA** — Australian Financial Complaints Authority
* **CPS** — Prudential Standards (APRA), e.g. CPS 230, CPS 234
* **CPG** — Prudential Practice Guides (APRA), e.g. CPG 234, CPG 235
* **RG** — ASIC Regulatory Guide, e.g. RG 228, RG 271
* **INFO** — ASIC Information Sheet, e.g. INFO 271
* **SMR** — Suspicious Matter Report (to AUSTRAC)
* **TTR** — Threshold Transaction Report (cash transactions A$10k+)
* **IFTI** — International Funds Transfer Instruction
* **APP** — Australian Privacy Principle (Schedule 1 Privacy Act)
* **NDB** — Notifiable Data Breach scheme (Part IIIC Privacy Act)
* **DISR** — Department of Industry, Science and Resources
* **IRAP** — Information Security Registered Assessors Program (ACSC)
* **ACSC** — Australian Cyber Security Centre
* **FATA** — Foreign Acquisitions and Takeovers Act 1975 (Cth)
* **FIRB** — Foreign Investment Review Board
* **DPA** — Data Processing Agreement

### Annex B — Coordinates

* **Cyrenza Privacy Officer** — communicated in DPA
* **Cyrenza Security Operations** — communicated in MSA
* **Incident hotline** (24/7) — communicated in DPA
* **Australia-region operations contact** — communicated in MSA

---

**Status:** DRAFT — outside-counsel review pending. Verification
checklist (15 items) provided in Section 10.

**Last updated:** May 2026
