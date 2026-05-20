# Cyrenza — Compliance Narrative for Singapore Marketing Agencies + In-House Marketing Teams

**Status:** DRAFT (to be reviewed prior to client distribution by Singapore
counsel specialised in advertising / consumer / data-protection law)
**Version date:** May 2026
**Scope:** Cyrenza platform compliance for Singapore marketing agencies,
advertising agencies, PR agencies, performance-marketing agencies,
influencer-marketing agencies, and in-house marketing teams of Singapore
companies — actors subject to ASAS self-regulation, CASE / CCCS
consumer-protection oversight, PDPC privacy enforcement, and IMDA
digital-content oversight
**Audience:** CMO / Head of Marketing / Data Protection Officer (DPO) /
Managing Director / Compliance Officer of the client firm; in-house
counsel evaluating AI solutions for marketing; external auditor;
ASAS / PDPC / IMDA observers

---

## 1. Executive Summary

This document sets out Cyrenza's compliance posture vis-à-vis the
regulatory requirements that apply to Singapore marketing agencies and
in-house marketing teams when using an AI platform to produce
marketing work product — campaign briefs, creative concepts,
performance plans, SEO audits, press releases, influencer briefs,
AI-generated content.

Cyrenza provides a SaaS platform for generative AI with industry-
specific specialisation (Legal, Finance, Insurance, Commercial Real
Estate, Residential Real Estate, Consulting, Marketing, Business
Operations) with 187+ specialist agents. The Marketing vertical
contains 10 specialist agents (Brand, Performance, Content, SEO,
Lifecycle, Influencer, PR, Crisis Communications, Analyst Relations,
Awards) plus two industry-specific reviewers
(`system-reviewer-marketing-brand` and
`system-reviewer-marketing-performance`).

**Regulatory and professional reference frameworks:**

1. **ASAS (Advertising Standards Authority of Singapore)** — under
   the Consumers Association of Singapore (CASE); administers the
   **Singapore Code of Advertising Practice (SCAP)**; self-regulatory
   body
2. **Consumer Protection (Fair Trading) Act 2003 (CPFTA, Cap. 52A)**
   — primary consumer protection statute; CASE + CCCS enforcement;
   Lemon Law amendments; 2016 + 2022 amendments expanded coverage
3. **Personal Data Protection Act 2012 (PDPA)** — Part VIII Direct
   Marketing Obligation; Do Not Call (DNC) framework; enforcement
   by PDPC; significant 2020 amendments (mandatory data-breach
   notification, increased financial penalties to SGD 1M / 10% of
   turnover)
4. **Spam Control Act 2007 (Cap. 311A)** — opt-out regime for
   unsolicited bulk commercial electronic messages (SMS, email);
   sender ID + unsubscribe required
5. **IMDA (Infocomm Media Development Authority)** — codes for
   digital advertising, internet content, and online safety;
   Broadcasting Act + Films Act for broadcast content
6. **HSA (Health Sciences Authority)** — Medicines Act + Health
   Products Act + advertising regulations for pharmaceuticals,
   medical devices, health supplements
7. **Tobacco (Control of Advertisements and Sale) Act 1993 (TCASA,
   Cap. 309)** — comprehensive prohibition on tobacco advertising
8. **Liquor Control Act 2015** — alcohol-advertising restrictions
9. **AI Verify Foundation + IMDA Model AI Governance Framework
   (2024)** — voluntary AI governance for advertising / marketing
   AI; not yet mandatory but enforcement signal

---

## 2. Advertising Self-Regulation Framework

### 2.1 ASAS + Singapore Code of Advertising Practice (SCAP)

Singapore advertising follows a co-regulatory model:

* **ASAS (Advertising Standards Authority of Singapore)** — set up
  in 1973 under CASE; administers SCAP; reviews advertising
  complaints; rulings published; advisory but practically binding
  on industry
* **CASE (Consumers Association of Singapore)** — civil-society arm;
  receives consumer complaints; coordinates with CCCS
* **CCCS (Competition and Consumer Commission of Singapore)** —
  statutory regulator; enforces CPFTA; injunctions, declarations,
  costs; fines + remedies
* **IMDA** — licenses digital media; codes for online advertising
* **AVA (now SFA) for food advertising; HSA for health products**

### 2.2 SCAP Pillars

Key principles relevant to Cyrenza-generated marketing work product:

1. **Legality** — advertising must comply with Singapore law
2. **Decency** — must not contain anything that offends prevailing
   standards of decency
3. **Honesty** — must not exploit consumer credulity, lack of
   experience, or knowledge
4. **Truthful Presentation** — claims must be capable of substantiation
   before publication; prohibition of misleading / deceptive content
5. **Fair Comparison** — comparisons must be fair and based on facts
   capable of substantiation
6. **Sectoral Annexes** — specific rules for medical / dental /
   pharmaceutical / financial / weight-management / hair / skin
   advertising

### 2.3 Implications for Cyrenza Use

Cyrenza reviewers (`system-reviewer-marketing-brand` and
`system-reviewer-marketing-performance`) check every marketing output
against the SG Brand Supplement (M-G1..M-G5) and SG Performance
Supplement (P-G1..P-G5):

* **M-G1.** SCAP compliance check (truthful presentation, comparison)
* **M-G2.** CPFTA + CASE enforcement risk
* **M-G3.** Sectoral rules: HSA pharma; TCASA tobacco; Liquor Control
  Act alcohol
* **M-G4.** PDPC alignment for direct-marketing data
* **M-G5.** IMDA codes for digital advertising

* **P-G1.** PDPA Direct Marketing Obligation (s.36) + check-the-box
  consent
* **P-G2.** DNC Registry — telephone, SMS, fax; check-the-DNC-before-
  call obligation
* **P-G3.** Spam Control Act 2007 — opt-out for unsolicited bulk
  electronic messages
* **P-G4.** PDPC enforcement track record
* **P-G5.** IMDA Code of Practice for Mobile Direct Marketing

---

## 3. Consumer Protection — Misleading + Unfair Practices

### 3.1 Consumer Protection (Fair Trading) Act 2003

The CPFTA prohibits unfair practices. Section 4:

* **s.4(a)** — false claims that goods / services have characteristics
  they do not have
* **s.4(b)** — false claims of approval, sponsorship, certification
* **s.4(c)** — taking advantage of consumers unable to protect their
  interests
* **s.4(d)** — exerting undue pressure or influence
* **s.4(e)** — taking advantage of language, illiteracy, or
  inexperience
* **s.4(f)** — misleading conduct generally

Schedule 2 lists 26 specific unfair practices (Singapore's blacklist
analogue):

* Bait and switch
* Misleading product origin / characteristics
* Pressuring children
* Hiding material conditions
* False claims of scarcity / urgency
* False endorsement / testimonial
* Misleading warranty claims

CASE + CCCS enforcement:

* Civil claims (s.6) by consumers
* Injunctions (s.9)
* Class-action mechanism via CCCS undertakings
* Statutory remedies: rescission, damages, costs

### 3.2 Lemon Law (CPFTA Part III)

Sections 12A-12F cover defective consumer products:

* Repair / replacement / refund / price reduction
* Reverse burden of proof for defects within 6 months of delivery

### 3.3 Greenwashing — Emerging Focus

CCCS + ASAS have signalled greenwashing scrutiny:

* **ASAS Guideline on Environmental Claims (2021)** — claims must
  be substantiated; vague terms ("eco-friendly", "natural") need
  context; "carbon neutral" claims require disclosure of offset
  schemes
* **CPFTA s.4** — applies to misleading environmental claims
* **MAS Climate Risk Disclosure** (financial sector) — interfaces
  with greenwashing in financial-product marketing

Cyrenza reviewer flags unsubstantiated environmental claims as
`blocking`.

### 3.4 Cyrenza Substantiation Architecture

Cyrenza output must be tied to verifiable sources via `[PROV:...]`,
`[WEB:...]`, or `[FACT:...]` provenance markers. Reviewer agents flag
unsubstantiated claims as `blocking`.

---

## 4. Privacy + Cookie Compliance for Marketing

### 4.1 PDPA Framework

The PDPA (2012, amended 2020 + 2024) governs personal-data processing
in Singapore. Key obligations relevant to marketing:

* **Consent Obligation (s.13)** — consent required for collection,
  use, or disclosure of personal data; deemed consent permitted in
  limited cases
* **Notification Obligation (s.20)** — purposes must be notified
* **Purpose Limitation Obligation (s.18)** — only purposes a
  reasonable person would consider appropriate
* **Access + Correction (ss.21-22)** — data subject rights
* **Accuracy (s.23)** — reasonable accuracy required
* **Protection Obligation (s.24)** — reasonable security
* **Retention Limitation (s.25)** — only as long as needed
* **Transfer Limitation (s.26)** — overseas transfers must ensure
  comparable protection

### 4.2 Cookies Under PDPA

Cookies that collect personal data (incl. IP address — confirmed by
PDPC Advisory Guidelines) require notification + consent (deemed
consent permitted via clear notice + continued use). PDPC guidance:

* **Advisory Guidelines on Key Concepts in the PDPA** — IP addresses
  are personal data when combined with other data
* **Advisory Guidelines for Selected Topics — Online Activities** —
  cookie notification requirements
* **Reject-as-easy** — increasingly expected by PDPC, though not
  yet codified

### 4.3 PDPC Enforcement

Active enforcement profile:

* **Increased financial penalties (Oct 2022)** — up to SGD 1M or 10%
  of annual Singapore turnover (whichever higher)
* Recent fines against logistics, healthcare, telecom firms for
  data-breach + direct-marketing violations
* **Mandatory Data Breach Notification (since Feb 2021)** — 72-hour
  notification of significant breaches

Cyrenza reviewer flags inadequate cookie-banner implementation in
marketing plans as `blocking`.

### 4.4 Cyrenza Marketing Data Architecture

* **First-party data** — preferred architecture; PDPA-compliant
  consent capture; encryption at rest + in transit
* **Second-party data** — contractual sharing under PDPA Part VIA
  (data-portability) or processor frameworks
* **Third-party data** — source documentation + consent provenance

---

## 5. Direct Marketing Rules

### 5.1 PDPA Part VIII — Do Not Call (DNC) Framework

Sections 36-44 PDPA establish a strict opt-out framework for
telephone-based marketing:

* **s.36** — definitions: specified messages = telephone calls / SMS /
  fax for marketing
* **s.37** — sender must check DNC Registry before sending; SGD 200
  fine per violation (up to SGD 1M aggregate)
* **DNC Registers** — separate registers for voice calls, SMS, fax;
  consumers register Singapore phone numbers for free
* **Consent override** — written / recorded consent permits sending
  despite DNC registration; consent must be clear, specific, and
  withdrawable
* **Sender ID requirement** — SMS must show sender's name or trade
  name; voice must identify
* **Opt-out facility** — every message must include opt-out option

### 5.2 Spam Control Act 2007

The Spam Control Act regulates unsolicited bulk commercial
electronic messages (SMS, email; not telephone calls):

* **Opt-out regime** — sender must include unsubscribe facility
* **Sender identification** — accurate sender + return-address
  required
* **No address-harvesting** — automated email-address collection
  prohibited
* **No dictionary attacks** — automated address-generation prohibited
* **Civil + criminal liability** — recipient remedies; corporate
  fines

### 5.3 PDPA Direct Marketing Obligation Interaction

Where the message contains personal data of the recipient processed
by the sender:

* **Email + SMS** — both Spam Control Act AND PDPA Consent +
  Notification + Purpose Limitation apply
* **Existing-customer carve-out** — PDPC Advisory Guidelines permit
  marketing similar products to existing customers under reasonable
  expectations; opt-out always required

### 5.4 Postal Marketing

Not subject to DNC; PDPA Consent / Notification still applies to
personal data. Singapore Post offers opt-out registers for unaddressed
mail.

### 5.5 Cyrenza Compliance

Cyrenza generates direct-marketing plans with:

* DNC check requirement embedded in telephone / SMS templates
* Sender ID + opt-out language in every email / SMS template
* PDPA consent provenance documentation
* Reviewer flags plans without DNC check or unsubscribe as
  `blocking`

---

## 6. Influencer + Endorsement Disclosure

### 6.1 Legal Framework

Influencer marketing in Singapore is regulated by:

* **CPFTA s.4** — failure to identify marketing as such is misleading
* **ASAS Guidelines on Interactive Marketing Communication +
  Social Media (2016, revised 2020)** — disclosure requirements
* **PDPA** — for processing influencer + audience personal data
* **AI Act analogue (IMDA Model AI Governance Framework)** — for
  synthetic / AI-generated influencer content

### 6.2 Disclosure Standards

ASAS Guidelines require:

* **Up-front + prominent** — at the start of the post / story
* **Clear language** — "#ad", "#sponsored", "Paid Partnership with
  X", "Gifted by X"; vague terms ("#sp", "#partner") insufficient
* **Cash + free product** — both must be disclosed
* **Affiliate links** — disclosure required
* **Platform tools** — Instagram "Paid Partnership", TikTok Branded
  Content, YouTube paid promotion disclosure

### 6.3 Cyrenza Influencer Templates

Cyrenza influencer-brief templates include by default:

* "#ad" or "#sponsored" disclosure requirement
* Disclosure position rules (start of post)
* Platform-specific tools (Instagram Paid Partnership)
* Sign-off step by marketing lead before publication
* Audit log of brief + influencer agreement

---

## 7. Sectoral Advertising Restrictions

### 7.1 Pharmaceutical + Medical (HSA)

* **Medicines Act 1975 + Health Products Act 2007** — advertising
  of medicines and health products requires approval / certification
* **HSA Guidelines** — Medical Advertisement Regulations 1978; ban
  on advertising prescription medicines to general public; OTC
  products permitted with restrictions
* **Healthcare Services Act 2020** — medical-clinic advertising
  rules (no testimonials; no comparative claims; no cure / guarantee
  claims)

Cyrenza reviewer flags HSA-relevant claims as `major` for external
counsel review.

### 7.2 Tobacco (TCASA)

Tobacco (Control of Advertisements and Sale) Act 1993 + 2017 amendments:

* Comprehensive ban on tobacco advertising (print, broadcast,
  sponsorship, OOH, digital, social media)
* Standardised packaging since July 2020
* E-cigarettes / vapes prohibited entirely (sale + use)
* Heated tobacco products prohibited

Cyrenza does not support creation of tobacco-marketing content
intended for the Singapore market.

### 7.3 Alcohol (Liquor Control Act 2015)

* Restrictions on public consumption (10:30 PM - 7 AM in public
  places)
* Industry-self-reg via Singapore Beverage Industry Association
* No statutory advertising ban analogous to tobacco
* IMDA codes apply to broadcast / online alcohol advertising

### 7.4 Financial Services (MAS)

Marketing of financial products subject to:

* **Financial Advisers Act 2001** — advisory communications
* **Securities and Futures Act 2001** — investment-product offerings
* **Insurance Act 1966** — insurance advertising
* **MAS Notice 745, 1109, FAA-N03, etc.** — sector-specific rules
* **Stablecoin / crypto advertising** — DPSP guidelines (Jan 2022,
  updated 2024) restrict retail crypto promotion

See SG Finance Compliance Pack for details.

### 7.5 Gambling

* **Casino Control Act 2006** + **Gambling Control Act 2022** —
  comprehensive licensing + advertising restrictions
* GRA (Gambling Regulatory Authority) enforcement

---

## 8. AI Governance for Marketing

### 8.1 IMDA Model AI Governance Framework

Singapore's approach to AI governance is voluntary + risk-based:

* **Model AI Governance Framework v2 (2020)** — internal governance,
  human-AI decision-making, operations management, stakeholder
  interaction
* **AI Verify (2022)** — testing framework for AI systems
* **Model AI Governance Framework for Generative AI (May 2024)** —
  specifically addresses GenAI: provenance, content authenticity,
  testing, security
* **AI Verify Foundation (2023)** — open-source toolkit for AI
  testing

### 8.2 Programmatic + Creative AI Implications

* **AI-generated content** — Model AI Governance Framework for
  GenAI recommends provenance markers (e.g., C2PA standard) for
  AI-generated images / videos; Cyrenza implements provenance via
  metadata + visible labelling
* **AI-personalised advertising** — programmatic bidding with AI
  targeting subject to PDPA Consent + Purpose Limitation
* **Synthetic influencers** — heightened disclosure under ASAS
  Interactive Marketing Guidelines

### 8.3 PDPA + AI Interaction

PDPC's **Advisory Guidelines on Use of Personal Data in AI
Recommendation and Decision Systems (March 2024)** clarifies:

* Consent required for personal-data use in AI training
* Business-improvement exception (s.13(1)(b) PDPA) may apply if
  reasonable
* Notification + transparency expected

Cyrenza supports DPIA-equivalent risk-assessment workflows aligned
with PDPC + IMDA frameworks.

---

## 9. Data Residency + Hosting

### 9.1 Available Regions for Singapore Marketing Clients

* **Singapore** — `ap-southeast-1` (default for Singapore tenants;
  PDPA-aligned, in-region)
* **Tokyo** — `ap-northeast-1` (option, JP-residency)
* **Sydney** — `ap-southeast-2` (option, AU-residency)
* **Singapore + multi-region backup** — high-availability option

### 9.2 Data Transfer Outside Singapore

PDPA s.26 + Personal Data Protection Regulations 2014 require
overseas transfer to ensure comparable protection standards.

* **Default** — no transfer outside region without explicit consent
* **Tenant opt-in via `cross_border_inference_consent`** for AI
  inference at international model providers (US LLM providers in
  particular); contractual clauses + transfer-impact assessment
* **APEC CBPR Certification** — Cyrenza monitors APEC Cross-Border
  Privacy Rules certification status

### 9.3 Marketing Tracking Data — Heightened Sensitivity

Marketing tracking data typically includes:

* IP addresses (PDPC: personal data when combined with other data)
* Device IDs / cookie IDs
* Browsing histories + click paths
* Conversion data linked to user IDs
* CRM data

Cyrenza marketing architecture provides:

* PDPA-compliant storage location (Singapore default)
* Pseudonymisation where feasible
* Documentation of collection bases
* Automated retention windows (90-day default for tracking;
  configurable per tenant)

---

## 10. Certifications + Audits

* **SOC 2 Type II** — annual audit; report under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current (cloud personal-data protection)
* **MTCS (Multi-Tier Cloud Security) SS 584** — Singapore standard;
  Level 3 target Q4 2026
* **APEC CBPR / PRP** — monitoring; pursuing certification 2026-2027
* **Data Protection Trustmark (DPTM)** — Singapore PDPA mark;
  pursuing certification

---

## 11. Contractual Provisions

In the Master Service Agreement (MSA) for Singapore marketing clients:

1. **PDPA Data Processing Addendum (DPA)**
   * Cyrenza as data intermediary
   * Sub-processors (LLM providers) approved + documented
   * Transfer Limitation Obligation safeguards
   * Annual audit right (controller)
2. **PDPA-aligned cookie + DNC provisions** — implementation in
   client's responsibility; Cyrenza provides templates
3. **CPFTA indemnity** — client retains responsibility for advertising
   substance; Cyrenza liability limited to platform faults
4. **AI governance distribution** — Cyrenza as model integrator;
   client as deployer; IMDA Model Framework split accordingly
5. **Liability cap** — 12 months of fees; uncapped for PDPA breach +
   confidentiality breach
6. **Termination + portability + handover** — under PDPA Part VIA +
   market norms
7. **Insurance** — professional indemnity + cyber + data breach
   with market-appropriate limits

---

## 12. Verification Checklist for External Counsel

| # | Verification Point | Status |
|---|---|---|
| 1 | Accuracy of SCAP references (current edition) | To verify |
| 2 | Consistency with CPFTA + CASE / CCCS enforcement | To verify |
| 3 | Consistency with PDPC cookie + advertising guidance | To verify |
| 4 | Reflection of 2020 + 2022 PDPA amendments + financial penalty regime | To verify |
| 5 | Accuracy of HSA pharma / health-product advertising rules | To verify |
| 6 | Coverage of TCASA tobacco advertising ban | To verify |
| 7 | Adequacy of influencer disclosure standards (ASAS Interactive Guidelines) | To verify |
| 8 | Coverage of IMDA codes for digital advertising | To verify |
| 9 | DNC + Spam Control Act compliance accuracy | To verify |
| 10 | Greenwashing posture vs ASAS environmental-claims guideline | To verify |
| 11 | Sectoral coverage (alcohol, gambling, financial services) | To verify |
| 12 | MSA contractual provisions (liability cap, insurance, indemnity) | To verify |
| 13 | Cross-border transfer protections under PDPA s.26 | To verify |
| 14 | Reversibility procedures (90-day tracking deletion) | To verify |
| 15 | DPIA-equivalent templates for profiling per PDPC GenAI guidance | To verify |

---

## 13. Annexes

### Annex A — Glossary

* **ASAS** — Advertising Standards Authority of Singapore
* **CASE** — Consumers Association of Singapore
* **CCCS** — Competition and Consumer Commission of Singapore
* **CPFTA** — Consumer Protection (Fair Trading) Act 2003
* **PDPA** — Personal Data Protection Act 2012
* **PDPC** — Personal Data Protection Commission
* **DNC** — Do Not Call Registry
* **IMDA** — Infocomm Media Development Authority
* **HSA** — Health Sciences Authority
* **TCASA** — Tobacco (Control of Advertisements and Sale) Act 1993
* **MAS** — Monetary Authority of Singapore
* **GRA** — Gambling Regulatory Authority
* **DPTM** — Data Protection Trustmark
* **MTCS** — Multi-Tier Cloud Security Standard SS 584
* **CBPR** — APEC Cross-Border Privacy Rules
* **DPO** — Data Protection Officer
* **DPIA** — Data Protection Impact Assessment

### Annex B — Contacts

* **Cyrenza DPO** — communicated in DPA
* **Cyrenza security team** — communicated in MSA
* **Incident response (security event)** — 24/7 hotline communicated
  in DPA

---

**Status:** DRAFT — pending external Singapore counsel review.
Verification checklist (15 items) provided in section 12.

**Date:** May 2026
