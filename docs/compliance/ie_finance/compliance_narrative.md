# Cyrenza — Compliance for Irish Financial Services Providers (Investment Banking, Asset Management, PE/VC, Fund Administration)

**Status:** DRAFT (to be validated by Irish counsel specialising in
financial services regulation + data protection prior to client
distribution)
**Draft date:** May 2026
**Scope:** Cyrenza platform compliance posture for Irish
financial-services providers regulated by the Central Bank of Ireland
(CBI) — investment firms, MiFID firms, fund management companies
(ManCos / AIFMs / UCITS ManCos), Irish Collective Asset-management
Vehicles (ICAVs), section 110 SPVs, PE/VC firms, M&A advisers,
corporate-finance boutiques, debt-listing agents (Euronext Dublin)
**Target audience:** CISO / Data Protection Officer (DPO) /
Director / Head of Compliance / Pre-Approval Controlled Function
holder (PCF); in-house counsel evaluating AI solutions; statutory
auditor; CBI inspector

---

## 1. Executive summary

This document describes the Cyrenza compliance posture vis-à-vis the
regulatory and professional requirements applicable to Irish
financial-services providers using an AI platform to produce
financial deliverables for their clients.

Cyrenza provides a SaaS platform for generative AI specialised by
business vertical (legal, finance, insurance, commercial real estate,
residential real estate, consulting, marketing, business operations)
with 187+ specialist agents.

Ireland is a major hub for international investment funds (more than
EUR 4 trillion AuM domiciled), bond listings (Euronext Dublin is one
of the world's largest debt-listing venues), and securitisation
(section 110 SPVs). The compliance posture below reflects this
dual-purpose footprint: domestic Irish financial-services providers
plus international structures hosted in Ireland.

**Frameworks of reference:**

1. **Central Bank Act 1942 + Central Bank Reform Act 2010 + Central
   Bank (Supervision and Enforcement) Act 2013** — establishes the
   CBI as integrated single supervisor (banking, insurance, markets,
   funds)
2. **Companies Act 2014** — primary Irish company law statute
   (consolidating prior Companies Acts); covers directors' duties,
   share capital, audit, financial statements, group structures
3. **Investment Funds, Companies and Miscellaneous Provisions Act 2005**
   — investment funds framework
4. **Irish Collective Asset-management Vehicles Act 2015 (ICAV Act)**
   — corporate fund vehicle dedicated to collective investment;
   distinctive Irish vehicle for cross-border distribution
5. **European Union (Markets in Financial Instruments) Regulations
   2017 (S.I. 375/2017)** — Irish transposition of MiFID II + MiFIR
6. **European Union (Capital Requirements) Regulations 2014 (S.I.
   158/2014)** — CRD IV / CRR transposition
7. **European Union (Alternative Investment Fund Managers) Regulations
   2013 (S.I. 257/2013)** — Irish AIFMD transposition
8. **European Union (Undertakings for Collective Investment in
   Transferable Securities) Regulations 2011 (S.I. 352/2011)** —
   Irish UCITS transposition
9. **European Union (Prospectus) Regulations 2019 (S.I. 380/2019)** +
   **EU Prospectus Regulation 2017/1129** — directly applicable;
   supplemented by S.I. 380/2019
10. **Regulation (EU) 596/2014 (MAR — Market Abuse Regulation)** —
    directly applicable; **European Union (Market Abuse) Regulations
    2016 (S.I. 349/2016)** provide the national overlay
11. **Irish Takeover Panel Act 1997 + Irish Takeover Rules (latest
    edition)** — domestic takeover regime supervised by the **Irish
    Takeover Panel** (independent of CBI for takeover-rule compliance)
12. **Criminal Justice (Money Laundering and Terrorist Financing) Act
    2010 + 2018 + 2021 amendments (CJA 2010)** — primary Irish AML
    statute; FIU is Garda National Economic Crime Bureau (GNECB) +
    Revenue
13. **Taxes Consolidation Act 1997, section 110** — special-purpose
    securitisation vehicle regime; major Irish-distinctive consideration
    for structured finance, debt issuance, and qualifying CLO / RMBS /
    receivables vehicles
14. **Regulation (EU) 2022/2554 (DORA — Digital Operational Resilience
    Act)** — applicable from 17 January 2025; CBI is the competent
    authority
15. **Data Protection Act 2018 + GDPR** — see ie_legal pack
16. **Regulation (EU) 2024/1689 (AI Act)** — see ie_legal pack +
    finance supplement below (Annex III §5(b) credit + §5(c) insurance)
17. **CBI Fitness and Probity regime** — Pre-Approval Controlled
    Functions (PCFs) and Controlled Functions (CFs); standards apply
    where the CF/PCF deploys or relies on AI in regulated activities

---

## 2. Regulatory architecture — CBI as integrated supervisor

### 2.1 Single-supervisor model

Ireland operates an **integrated single-supervisor model**:

* **Central Bank of Ireland (CBI)** — single statutory regulator for:
  * Credit institutions (banking)
  * Investment firms (MiFID firms)
  * Insurance and reinsurance undertakings
  * Fund management companies (ManCos / AIFMs / UCITS ManCos)
  * Investment funds (UCITS, AIFs, ICAVs, common contractual funds)
  * Payment institutions, e-money institutions
  * Credit unions
  * Markets (with overlap with Euronext Dublin)
  * AML supervision for regulated financial entities
* **Irish Takeover Panel** — independent statutory body administering
  the Irish Takeover Rules; supervises public takeovers of Irish-
  registered companies and certain other entities
* **Department of Finance** — primary policy/legislative body
* **Office of the Director of Corporate Enforcement (now Corporate
  Enforcement Authority — CEA)** — corporate-law enforcement
* **Data Protection Commission (DPC)** — data protection
* **Competition and Consumer Protection Commission (CCPC)** —
  competition + consumer protection
* The CBI cooperates with the **ECB** under the Single Supervisory
  Mechanism (SSM) for significant credit institutions
* The CBI coordinates with **ESMA + EBA + EIOPA** on European
  supervision

### 2.2 Implications of Cyrenza deployment

Cyrenza is designed as an AI platform that supports financial-services
providers in producing their professional work, without replacing
their regulatory or professional responsibility. Deliverables produced
with Cyrenza remain those of the financial-services firm, which bears
full regulatory responsibility.

**Key regulatory considerations:**

1. **Outsourcing — CBI Cross-Industry Guidance on Outsourcing
   (December 2021)** — CBI's primary outsourcing guidance applies
   across all regulated firms. The use of Cyrenza may qualify as
   outsourcing of a "critical or important function" depending on
   scope. EBA Guidelines on Outsourcing Arrangements (EBA/GL/2019/02)
   apply to credit institutions and certain investment firms; ESMA
   Guidelines on outsourcing to cloud service providers
   (ESMA50-157-2403) apply to fund management companies and MiFID
   firms.
   * Assessment required: does Cyrenza usage qualify as "outsourcing
     of a critical or important function" within the meaning of CBI
     guidance?
   * If yes, the CBI must be notified, and the firm must:
     * Maintain an outsourcing register
     * Ensure adequate audit rights (CBI + the firm's auditors)
     * Document a risk assessment and exit strategy
     * Notify the CBI of subcontracting changes
   * Cyrenza provides a standardised DPA with rights/obligations
     consistent with CBI guidance + EBA + ESMA Guidelines

2. **Outsourcing register** — per CBI guidance + EBA + ESMA, all
   material outsourcings must be entered in a central register with
   prescribed metadata. Cyrenza provides a register-entry template.

3. **DORA framework (from January 2025)** — DORA establishes uniform
   requirements for digital operational resilience of financial
   entities. CBI is the competent authority. Cyrenza contracts (DPA)
   integrate the mandatory contractual provisions of Article 30 DORA:
   * Precise description of ICT functions and services provided
   * Place of performance of functions/services
   * Conditions for modification or termination
   * Information security (integrity, confidentiality)
   * Availability, performance, capacity
   * Cooperation with competent authorities
   * Rights of access, inspection, audit
   * Notification of major ICT incidents
   * Termination right + exit measures

4. **Confidentiality + professional secrecy (section 33AK Central
   Bank Act 1942 — CBI confidentiality ; sectoral confidentiality
   duties)** — financial-services providers are subject to enhanced
   professional-secrecy duties. Cyrenza mechanisms (multi-tenant
   isolation, encryption, no reuse of data for model training)
   support compliance with these obligations.

5. **Fitness and Probity regime** — directors and senior managers
   holding PCFs must demonstrate ongoing competence + probity. AI
   deployment under their watch is part of their accountability —
   Cyrenza supports F&P-aligned governance through transparent audit
   trails, reviewer outputs, and provenance markers.

### 2.3 CBI expectations on AI in the financial sector

The CBI has set expectations for AI use in the financial sector:

* **CBI — Innovation Hub + sandbox engagement** — open dialogue
  channel for firms deploying novel technology including AI
* **CBI — Cross-Industry Guidance on Operational Resilience
  (December 2021)** — covers technology risk, including AI / ML
* **CBI — Discussion paper on AI / ML in financial services
  (forthcoming consultation)** — sectoral expectations under
  development
* **EIOPA + ESMA + EBA Joint Guidelines** on AI in the financial
  sector — in development; CBI expected to align

Cyrenza supports:
* **Model risk management** — provenance markers (PROV), reviewer
  agents, confidence indicators, audit logs
* **Explainability** — every claim is traceable to source
* **Human oversight** — no fully automated decisions with regulatory
  effect; all outputs require human verification

---

## 3. MAR + market abuse compliance

### 3.1 MAR (Regulation (EU) 596/2014) directly applicable

MAR is directly applicable in Ireland; the European Union (Market
Abuse) Regulations 2016 (S.I. 349/2016) provide the national overlay.

**Areas covered:**
* Insider dealing (Articles 14 + 8 MAR)
* Inside information + disclosure (Article 17 MAR)
* Market manipulation (Articles 12 + 15 MAR)
* PDMR transactions (Article 19 MAR)

### 3.2 Implications for Cyrenza deployment

1. **Inside-information protection** — when using Cyrenza for M&A,
   IPO, restructuring, or debt-issuance dossiers, MAR rules on inside
   information apply. Cyrenza mechanisms (multi-tenant isolation,
   matter-level access, information barriers) support compliance.

2. **Insider lists (Article 18 MAR)** — financial-services providers
   must maintain insider lists. Cyrenza audit logs support
   documentation of access to inside information.

3. **Closed periods (Article 19 MAR)** — 30 days before publication
   of annual or interim financial reports. Cyrenza usage in
   communications preparation must respect these periods.

4. **Inside-information disclosure (Article 17 MAR)** — disclosed via
   Euronext Dublin, the London Stock Exchange (for dual-listed Irish
   issuers), or other relevant trading venues. Cyrenza usage in
   announcement preparation must preserve confidentiality until release.

### 3.3 Information barriers (Chinese walls)

Cyrenza provides native mechanisms for implementing information
barriers:

* **Multi-tenant isolation** at platform level (PostgreSQL Row-Level
  Security + Weaviate per-tenant isolation + per-tenant encryption)
* **Matter-level access** within the same tenant — critical for
  segregation of advisory teams (e.g., buy-side vs sell-side of an
  M&A deal; underwriter vs researcher of an IPO; arranger vs
  collateral manager of a CLO)
* **Immutable audit log** — all cross-matter access is recorded in
  an immutable audit log
* **Compliance-officer validation** for barrier removal

---

## 4. Anti-money laundering (CJA 2010 + amendments)

### 4.1 Scope for financial-services providers

Irish financial-services providers are "designated persons" within
the meaning of **section 25 CJA 2010** with comprehensive AML
obligations:

* Customer due diligence (CDD / KYC) — sections 33-39 CJA 2010
* Beneficial-ownership identification (with access to the **Central
  Register of Beneficial Ownership of Companies (RBO)**) — sections
  35-36
* Enhanced due diligence (EDD) for high-risk relationships — sections
  37-38A
* Simplified due diligence (SDD) for low-risk relationships — section
  34A
* Suspicious-transaction reporting to the **Garda National Economic
  Crime Bureau (GNECB)** + **Revenue Commissioners** as the financial
  intelligence unit — sections 42-46
* Record retention — section 55 (5 years from end of business
  relationship or one-off transaction)
* Risk assessment + internal procedures + Money Laundering Reporting
  Officer (MLRO) — section 54

Supervisory authority: CBI for credit institutions, investment firms,
fund management companies, insurance undertakings; the Department of
Justice and Equality coordinates national AML policy.

### 4.2 Cyrenza contribution to AML compliance

* **Structured CDD/KYC** — `legal-client-onboarding` and
  `finance-client-onboarding` agents produce structured KYC files with
  standard checks (PEP, sanctions, EU + UN + OFAC consolidated lists,
  RBO lookups)
* **Risk assessment** — analytical tools for the customer money-
  laundering risk classification (low / standard / high)
* **Documentation of due diligence** — automatic audit trails for
  every due-diligence action taken
* **Sanctions screening** — optional integration with consolidated
  databases (EU, OFAC, UN); aligned with **Financial Sanctions
  Regulations** in Ireland

**IMPORTANT:** Cyrenza does not replace the judgement of the MLRO /
Compliance Officer regarding the qualification of a situation as
suspicious. The STR to GNECB / Revenue remains an internal decision
of the firm.

### 4.3 AML record retention

Per **section 55 CJA 2010**, designated persons must retain
identification and transaction documents for **5 years** from the end
of the business relationship or from the date of the one-off
transaction.

Cyrenza automatically configures a 5-year retention period for KYC
files + AML due-diligence documents, with locks against premature
deletion.

---

## 5. Takeover regime — Irish Takeover Panel + Irish Takeover Rules

For Cyrenza usage in M&A transactions involving Irish-registered
listed companies:

* **Irish Takeover Panel Act 1997** establishes the Irish Takeover
  Panel as the independent statutory body administering the Irish
  Takeover Rules
* **Irish Takeover Rules (latest edition)** — application to Irish
  registered companies admitted to trading on a regulated market in
  Ireland or other EEA state, plus other prescribed entities
* **Rule 5 — mandatory bid** at 30% of voting rights or on incremental
  acquisitions when between 30%-50%
* **Rule 21 — frustrating actions prohibited** during offer period
  without shareholder approval
* **Rule 9 — concert parties** treated as single shareholder for bid
  thresholds
* **Section 457 Companies Act 2014 — squeeze-out** at 80% acceptance
  (lower than the EU directive's 90% — Ireland-specific)
* **Sell-out** rights for minority shareholders
* The Panel issues rulings that are binding on parties; appeal to the
  Irish High Court is available on points of law

Cyrenza supports takeover workflows through:
* Specialist reviewer (`system-reviewer-finance-ma` with Ireland-
  specific content covering the Irish Takeover Rules)
* Templates for offer documents, Rule 2.4 / Rule 2.5 announcements,
  scheme of arrangement documents, fairness opinions
* Inside-information handling via information barriers

---

## 6. AI Act — Financial-sector specifics

### 6.1 Application to financial-services providers

Regulation (EU) 2024/1689 — depending on the use-case scope:

* **High-risk application (Annex III §5(b))** — AI systems for
  evaluating creditworthiness or establishing credit scores of natural
  persons (excluding fraud-detection systems): **HIGH RISK**
* **High-risk application (Annex III §5(c))** — AI systems for risk
  assessment + pricing in life + health insurance: **HIGH RISK**

For Cyrenza deployment in the financial sector:
* **Cyrenza is a GPAI integrator (Article 25)** — no own high-risk
  classification
* **The deployer of the Cyrenza platform** for credit assessment or
  investment advice may fall within the high-risk classification — in
  that case, additional obligations apply:
  * Fundamental Rights Impact Assessment (FRIA, Article 27)
  * Human oversight (Article 14)
  * Documentation of serious incidents (Article 73)

### 6.2 National AI authority + CBI as sectoral authority

* Ireland is in the process of designating its national coordinating
  authority for the AI Act; the **Department of Enterprise, Trade and
  Employment (DETE)** leads the policy work
* **CBI** is the sectoral authority for AI systems deployed in
  financial services, in coordination with the DPC (data protection)
* **DPC** has explicitly committed to taking responsibility for AI
  Act enforcement where personal data is involved
* Joint communications and sectoral guidelines are in development

---

## 7. Data residency + hosting

### 7.1 Available regions for Irish financial-services providers

* **Dublin** — `eu-west-1` (default for Irish tenants; Ireland is a
  major cloud hub and AWS / Azure / GCP all maintain Dublin data
  centres)
* **Frankfurt** — `eu-central-1` (option)
* **Paris** — `eu-west-3` (option)
* **Amsterdam** — `eu-west-1` AWS or `europe-west4` GCP (option)

### 7.2 Transfers outside the EU

Default: no transfers outside the EU. Options:
* **Cross-border inference** via tenant opt-in
  (`cross_border_inference_consent`) for models not available in EU
  region
* Full Schrems-II compliance (TIA performed; SCCs + supplementary
  technical measures)

### 7.3 Cloud concentration risk

CBI + EBA + ESMA requirements to avoid concentration risk:
* Cyrenza multi-cloud strategy (Google Cloud + AWS + Azure options)
* Exit strategy documented in DPA
* Data portability guaranteed in standard formats (JSON, CSV, DOCX,
  XLSX)

### 7.4 NIS2 + NCSC alignment

* **European Union (Measures for a High Common Level of Cybersecurity)
  Regulations 2024** — Irish NIS2 transposition; financial-services
  providers in scope under the directive
* **National Cyber Security Centre (NCSC)** — provides guidance and
  coordinates national cyber response
* Cyrenza maintains NIS2-alignment roadmap and incident-notification
  capability (24h initial / 72h substantive)

---

## 8. Certifications + audits

* **SOC 2 Type II** — annual audit; report available under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current
* **DORA conformity** (Regulation (EU) 2022/2554; in force January
  2025)
* **EBA GL/2019/02 + ESMA Cloud Outsourcing Guidelines conformity**
* **NIS2 alignment** (Irish Regulations 2024) — incident-notification
  + supply-chain risk management
* **Quarterly pen-test** — by qualified third party
* **Annual ISO 27001 + 27018 audit** — by accredited certification
  body (INAB-accredited where Irish certification is preferred)
* **CBI Innovation Hub engagement** — open channel for novel-
  technology firms supporting Irish financial-services customers

---

## 9. Contractual provisions

In the Master Service Agreement (MSA) for Irish financial-services
providers:

1. **Outsourcing agreement compliant with CBI Cross-Industry Guidance
   on Outsourcing (December 2021) + EBA + ESMA Guidelines** — where
   Cyrenza usage constitutes critical-or-important-function
   outsourcing:
   * CBI notification support
   * CBI + the firm's auditors audit rights
   * Subcontractor-change notification
   * Escalation + emergency procedures
2. **Audit rights** — annual by client + ad-hoc on legitimate grounds
3. **Data localisation** — Dublin default; contractually committed
4. **DORA-compliant contractual provisions** (for financial entities)
5. **Termination rights** + **data portability** + **transition**
   per CBI / EBA / ESMA requirements
6. **Insurance** — professional indemnity + cyber + data breach with
   market-appropriate caps
7. **Section 110 SPV considerations** — where Cyrenza is used by or
   on behalf of section 110 SPVs, additional contractual provisions
   address tax-neutrality preservation, qualifying-investment
   compliance, and noteholder reporting

---

## 10. Verification checklist for outside counsel

| # | Check | Status |
|---|---|---|
| 1 | Accuracy of S.I. references (S.I. 380/2019, S.I. 349/2016, S.I. 375/2017, S.I. 257/2013, S.I. 352/2011) | To verify |
| 2 | Consistency with current MAR implementation practice in Ireland | To verify |
| 3 | Consistency with CBI Cross-Industry Guidance on Outsourcing (December 2021) | To verify |
| 4 | Adequacy of outsourcing-agreement provisions (MiFID firms + ManCos + AIFMs + UCITS ManCos) | To verify |
| 5 | DORA contractual conformity (from January 2025, CBI competent) | To verify |
| 6 | Conformity with EBA + ESMA Guidelines on outsourcing to cloud service providers | To verify |
| 7 | Accuracy of CJA 2010 thresholds + retention periods (5-year retention) | To verify |
| 8 | Adequacy of AI Act conformity (high-risk classification + FRIA) | To verify |
| 9 | Consistency with CBI + DPC AI expectations + DETE coordinating role | To verify |
| 10 | Adequacy of confidentiality provisions (section 33AK Central Bank Act 1942) | To verify |
| 11 | Information-barrier mechanisms for multi-mandate conflicts | To verify |
| 12 | Irish Takeover Rules alignment (Rule 5, Rule 9, Rule 21; section 457 Companies Act 2014 squeeze-out) | To verify |
| 13 | Section 110 SPV contractual considerations (where applicable) | To verify |
| 14 | ICAV / fund-vehicle considerations (fund administration, depositary, transfer agent obligations) | To verify |
| 15 | Fitness & Probity regime alignment for PCF/CF holders deploying AI | To verify |
| 16 | Cross-border data-transfer protections (notably IE-US for US model providers) | To verify |

---

## 11. Annexes

### Annex A — Glossary

* **CBI** — Central Bank of Ireland (single integrated supervisor)
* **DPC** — Data Protection Commission
* **CCPC** — Competition and Consumer Protection Commission
* **CEA** — Corporate Enforcement Authority (formerly ODCE)
* **GNECB** — Garda National Economic Crime Bureau (Irish FIU
  function)
* **DETE** — Department of Enterprise, Trade and Employment
* **NCSC** — National Cyber Security Centre
* **INAB** — Irish National Accreditation Board
* **ICAV** — Irish Collective Asset-management Vehicle (ICAV Act 2015)
* **ManCo** — Management Company (UCITS or AIFMD)
* **AIFM** — Alternative Investment Fund Manager
* **UCITS** — Undertakings for Collective Investment in Transferable
  Securities
* **CJA 2010** — Criminal Justice (Money Laundering and Terrorist
  Financing) Act 2010 (as amended in 2018 + 2021)
* **MLRO** — Money Laundering Reporting Officer
* **STR** — Suspicious Transaction Report
* **RBO** — Central Register of Beneficial Ownership of Companies
* **MAR** — Regulation (EU) 596/2014 (Market Abuse Regulation)
* **MiFID II** — Markets in Financial Instruments Directive II
* **DORA** — Digital Operational Resilience Act (Regulation (EU)
  2022/2554)
* **EBA / ESMA / EIOPA** — European Banking / Securities and Markets /
  Insurance and Occupational Pensions Authority
* **SSM** — Single Supervisory Mechanism (ECB)
* **PCF / CF** — Pre-Approval Controlled Function / Controlled
  Function (Fitness and Probity regime)
* **Section 110** — Taxes Consolidation Act 1997, section 110
  (special-purpose securitisation vehicle regime)
* **DPO** — Data Protection Officer
* **DPA** — Data Processing Agreement
* **TIA** — Transfer Impact Assessment
* **Euronext Dublin** — Irish stock exchange (formerly Irish Stock
  Exchange, ISE; now part of Euronext); major debt-listing venue

### Annex B — Contacts

* **Cyrenza DPO** — communicated in the DPA
* **Cyrenza security team** — communicated in the master agreement
* **Emergency procedure (security incident)** — 24/7 hotline
  communicated in the DPA

---

## English Summary

(This pack is already in English; this summary highlights key
positioning points for fast review.)

This document is the Irish Finance compliance narrative for Cyrenza,
the AI platform serving Irish financial-services firms supervised by
the Central Bank of Ireland (CBI) — Ireland's integrated single
supervisor for credit institutions, investment firms, fund management
companies, insurance undertakings, payment institutions, and markets.
Public takeovers are administered by the Irish Takeover Panel.

**Frameworks addressed:**

1. **Securities + investment-services law** — S.I. 375/2017 (MiFID II);
   S.I. 257/2013 (AIFMD); S.I. 352/2011 (UCITS); Investment Funds,
   Companies and Miscellaneous Provisions Act 2005; ICAV Act 2015;
   Companies Act 2014
2. **Banking + capital requirements** — S.I. 158/2014 (CRD IV / CRR);
   Central Bank Acts 1942-2014
3. **Market conduct** — MAR (EU 596/2014) + S.I. 349/2016 (Irish
   national overlay); MiFID II + MiFIR; insider information; ad-hoc
   disclosure; chinese walls; closed periods
4. **Outsourcing** — CBI Cross-Industry Guidance on Outsourcing
   (December 2021); EBA Guidelines 2019/02; ESMA Guidelines on
   outsourcing to cloud service providers; DORA (in force 17 January
   2025) for digital operational resilience
5. **AML** — CJA 2010 + 2018 + 2021 amendments; STR reporting to
   GNECB / Revenue; 5-year retention; RBO access
6. **Takeovers** — Irish Takeover Panel Act 1997 + Irish Takeover
   Rules; Rule 5 mandatory bid (30%); Rule 21 frustrating actions;
   section 457 Companies Act 2014 squeeze-out (80% — Ireland-specific
   threshold lower than EU 90% norm)
7. **Section 110 SPV regime** — Taxes Consolidation Act 1997 section
   110; major Irish-distinctive vehicle for international structured
   finance (CLOs, RMBS, receivables, debt issuance via Euronext
   Dublin); contractual provisions preserve tax-neutrality and
   qualifying-investment compliance
8. **AI Act compliance** — credit-scoring (Annex III §5(b)) + life-/
   health-insurance pricing (Annex III §5(c)) classified HIGH RISK;
   FRIA + human oversight + serious-incident documentation required
   for deployers; DETE coordinates Irish AI-Act implementation; CBI
   + DPC are sectoral authorities
9. **Fitness & Probity** — CBI's PCF/CF regime; AI deployment is
   part of PCF/CF accountability — Cyrenza supports F&P-aligned
   governance via transparent audit trails
10. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
    NIS2 alignment per Irish Regulations 2024; CBI Innovation Hub
    engagement available

**Ireland-specific notes:**

* CBI is the **integrated single supervisor** — unlike France
  (AMF/ACPR twin-pillars), Netherlands (AFM/DNB twin-peaks), or
  Germany (BaFin + Bundesbank), Ireland concentrates banking,
  markets, funds, and insurance supervision in one body
* **Ireland is a major hub** for international investment funds
  (>EUR 4 trillion AuM domiciled), bond listings (Euronext Dublin),
  securitisation (section 110 SPVs), and ICAV cross-border
  distribution — Cyrenza is positioned for both domestic Irish
  financial-services firms and international structures hosted in
  Ireland
* **Section 110 SPV regime** is a major Irish-distinctive consideration:
  Cyrenza-supported workflows for SPV management preserve tax-
  neutrality, qualifying-investment compliance, and noteholder reporting
* **Irish Takeover Rules** are administered by the independent Irish
  Takeover Panel (not the CBI); Rule 5 (30% mandatory bid), Rule 9
  (concert parties), Rule 21 (frustrating actions), section 457
  Companies Act 2014 squeeze-out at 80% (Ireland-specific lower than
  EU 90% norm)
* **DORA** contractual provisions (Art. 30 — ICT third-party providers,
  subcontractor notification, audit rights, exit right) embedded in
  DPA from January 2025 with CBI as competent authority
* Dublin (`eu-west-1`) is default region for Irish tenants; cross-
  border to US blocked by default; opt-in via tenant parameter
* CBI's Fitness and Probity regime imposes ongoing competence +
  probity standards on PCF/CF holders — AI deployment is part of
  PCF/CF accountability

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls) for
  conflict-of-interest management — critical for sell-side / buy-side /
  underwriter / researcher segregation; also relevant for arranger /
  collateral manager / trustee separation in structured-finance
  workflows
* Default hosting in Dublin (`eu-west-1`); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to source

**Contractual representations:**

* Outsourcing agreement compliant with CBI Cross-Industry Guidance
  on Outsourcing + EBA + ESMA Guidelines
* Hosting commitment in chosen region; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* DORA-compliant contract clauses for ICT-third-party-provider
  obligations
* Annual client right-to-audit + ad-hoc audit rights for CBI + ECB
  (where applicable)
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of
  professional secrecy + personal data breaches
* Section 110 SPV-specific clauses available on request

**Status:** DRAFT — outside Irish financial-services counsel review
pending. Verification checklist (16 items) provided in section 10.

**Date:** May 2026
