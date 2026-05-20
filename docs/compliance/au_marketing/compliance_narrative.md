# Cyrenza — Compliance Narrative for Australian Marketing Agencies + In-House Marketing Teams

**Status:** DRAFT (to be reviewed prior to client distribution by Australian
legal counsel specialised in advertising / consumer / privacy law)
**Version date:** May 2026
**Scope:** Cyrenza platform compliance for Australian marketing agencies,
advertising agencies, PR agencies, performance-marketing agencies,
influencer-marketing agencies, and in-house marketing teams of Australian
companies — actors subject to AANA self-regulation, ACCC consumer-
protection enforcement, OAIC privacy oversight, and ACMA broadcast /
spam regulation
**Audience:** CMO / Head of Marketing / Privacy Officer / Managing
Director / Compliance Officer of the client firm; in-house counsel
evaluating AI solutions for marketing; external auditor; AANA / ACCC /
OAIC / ACMA observers

---

## 1. Executive Summary

This document sets out Cyrenza's compliance posture vis-à-vis the
regulatory requirements that apply to Australian marketing agencies and
in-house marketing teams when using an AI platform to produce marketing
work product — campaign briefs, creative concepts, performance plans,
SEO audits, press releases, influencer briefs, AI-generated content.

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

1. **AANA (Australian Association of National Advertisers) Code of
   Ethics** — primary self-reg code; supplementary codes for Children
   (Children's Advertising Code), Food & Beverage (Food Marketing Code),
   Environmental Claims, Wagering, Alcohol; complaints adjudicated by
   **Ad Standards Community Panel**
2. **Australian Consumer Law (ACL, Schedule 2 Competition and Consumer
   Act 2010)** — s.18 misleading or deceptive conduct (the central
   provision in Australian advertising law); s.29 false or misleading
   representations; ACCC + State Fair Trading agencies enforce
3. **Privacy Act 1988 (Cth)** — Australian Privacy Principles (APPs);
   APP 7 direct marketing; OAIC enforcement; **major reform 2024-2026**
   introducing direct right of action, expanded "personal information"
   scope, and substantial penalties up to AUD 50M / 30% of adjusted
   turnover (Privacy and Other Legislation Amendment Act 2024)
4. **Spam Act 2003 (Cth)** — opt-in regime for commercial electronic
   messages (email, SMS); ACMA enforcement; civil penalties up to
   AUD 2.5M / day for repeat breaches
5. **Do Not Call Register Act 2006** — opt-out registry for unsolicited
   telemarketing + fax; ACMA enforcement
6. **ACMA codes** — Commercial Television Industry Code of Practice;
   Commercial Radio Code; Online Content Co-Regulation; Anti-Bullying /
   Online Safety codes
7. **AI Ethics Framework (2019, voluntary)** + **proposed Mandatory
   AI Guardrails (2024-2025)** + **Voluntary AI Safety Standard (Sept
   2024)** — emerging regulatory framework for AI systems; not yet
   binding but enforcement signal for advertising AI
8. **Sectoral rules** — Therapeutic Goods Act 1989 (pharma + medical
   devices); Food Standards Code (FSANZ); Tobacco Advertising
   Prohibition Act 1992; Interactive Gambling Act 2001; ASIC + APRA
   marketing rules for financial services

---

## 2. Advertising Self-Regulation Framework

### 2.1 AANA + Ad Standards Community Panel

Australian advertising operates under a co-regulatory model:

* **AANA (Australian Association of National Advertisers)** — develops
  + maintains advertising codes; covers 95%+ of major advertisers
* **Ad Standards Community Panel** — independent complaints adjudicator;
  decisions published; non-compliance flagged to ACCC + media partners
* **ACCC (Australian Competition and Consumer Commission)** — civil +
  criminal enforcement of ACL; injunctions, declarations, costs,
  pecuniary penalties (max greater of AUD 50M, 3x benefit, or 30%
  adjusted turnover); 2024-2025 enforcement priorities include
  greenwashing + influencer compliance + dark-pattern marketing
* **ACMA (Australian Communications and Media Authority)** — broadcast,
  Spam Act, DNC Register; civil penalties + infringement notices

### 2.2 AANA Code of Ethics Pillars

Key principles relevant to Cyrenza-generated marketing work product:

1. **Section 1 — Discrimination + Vilification** — must not discriminate
   against / vilify any section of the community
2. **Section 2 — Exploitation of Sex / Sexuality** — must not employ
   sexual appeal in a manner exploitative or degrading
3. **Section 2.6 — Distinguishable as Advertising** — clearly
   distinguishable as advertising
4. **Section 2.7 — Truth + Accuracy** — must not be misleading or
   deceptive (mirrors ACL s.18)
5. **AANA Children's Advertising Code** — protections for under-15s
6. **AANA Food & Beverage Code** — nutrient + health claims
7. **AANA Environmental Claims Code (2018, revised 2023)** — green-
   wash standards (substantiation, comparison fairness)
8. **AANA Wagering Advertising Code** — bookmaker advertising
9. **AANA Alcohol Beverages Advertising Code** (administered by
   ABAC, the Alcohol Beverages Advertising Code Scheme)

### 2.3 Implications for Cyrenza Use

Cyrenza reviewers (`system-reviewer-marketing-brand` and
`system-reviewer-marketing-performance`) check every marketing output
against the AU Brand Supplement (M-A1..M-A5) and AU Performance
Supplement (P-A1..P-A5):

* **M-A1.** AANA Code compliance check (truth, accuracy, distinction,
  protected-class rules)
* **M-A2.** ACL s.18 + s.29 misleading / false representation check
* **M-A3.** ACMA broadcast code coverage if TV / radio asset
* **M-A4.** Privacy Act 1988 + APP 7 direct marketing
* **M-A5.** Greenwashing-specific check (ACCC Sustainability
  Strategy + AANA Environmental Claims Code)

* **P-A1.** Spam Act 2003 — opt-in for commercial electronic messages
* **P-A2.** Do Not Call Register Act 2006 — telephone marketing
  opt-out
* **P-A3.** Privacy Act 1988 + APP 7 direct marketing
* **P-A4.** ACMA enforcement on Spam Act + DNC
* **P-A5.** Privacy Act reform 2024-2025 — direct right of action;
  expanded penalties

---

## 3. Consumer Protection — Misleading + Unfair Practices

### 3.1 ACL s.18 — Misleading or Deceptive Conduct

Section 18 of the Australian Consumer Law (Schedule 2 of the
Competition and Consumer Act 2010) is the central provision:

> A person must not, in trade or commerce, engage in conduct that is
> misleading or deceptive or is likely to mislead or deceive.

Key features:

* **No intent required** — strict-liability character for civil
  enforcement
* **Conduct, not just statements** — silence, conduct, omissions,
  context all included
* **Likely to mislead** — actual deception not required
* **Consumer-class focus** — assessed against the "ordinary or
  reasonable" member of the relevant class
* **Wide remedies** — injunctions (s.232), damages (s.236),
  compensation orders (s.237), other orders (s.243)

Section 29 prohibits specific false or misleading representations
about: standard / quality / value / grade / composition / style /
model / history; sponsorship / approval / affiliation; price; need
for goods; existence / scope of warranty.

### 3.2 ACL Schedule 2 Schedule 2 — Unfair Practices

Sections 32-50 prohibit specific unfair practices:

* Bait advertising (s.35)
* Wrongly accepting payment (s.36)
* Misleading conduct re. employment (s.31)
* Pyramid schemes (s.44)
* Multiple pricing (s.47)
* Component pricing (s.48)
* Single price displays for accommodation / aviation etc.

### 3.3 ACL Penalties (2022 Reforms)

Significantly increased penalties for body corporates from late 2022:

* **Maximum** — greater of AUD 50M, 3× benefit, or 30% adjusted
  annual turnover (during breach period)
* Per-contravention basis (multiple breaches multiply)
* Director / officer personal liability (s.139A) for accessorial
  involvement

### 3.4 Greenwashing — Active Enforcement Priority

ACCC has made greenwashing a top-3 enforcement priority (2024-2026):

* **ACCC Sustainability Strategy 2023-26**
* **ACCC Greenwashing Guidance (Dec 2023)** — 8 principles for
  trustworthy environmental claims
* **AANA Environmental Claims Code (revised 2023)**
* Recent enforcement: Vanguard (greenwashing in funds, AUD 12.9M,
  2024); Mercer (greenwashing in superannuation, AUD 11.3M, 2024);
  ASIC parallel actions for financial-product greenwashing

Cyrenza reviewer flags unsubstantiated environmental claims as
`blocking`:

* Generic environmental claims without evidence ("eco-friendly",
  "green", "sustainable", "carbon neutral")
* Future environmental commitments without verifiable, time-bound,
  externally-audited milestones
* Carbon-offset claims without offset-scheme + vintage + additionality
  disclosure
* Comparative claims without substantiation

### 3.5 Cyrenza Substantiation Architecture

Cyrenza output must be tied to verifiable sources via `[PROV:...]`,
`[WEB:...]`, or `[FACT:...]` provenance markers. Reviewer agents flag
unsubstantiated claims as `blocking`.

---

## 4. Privacy + Cookie Compliance for Marketing

### 4.1 Privacy Act 1988 + Australian Privacy Principles

The Privacy Act 1988 (Cth) governs personal-information handling by
"APP entities" (most businesses with annual turnover > AUD 3M; the
small-business exemption is being narrowed in 2024-2026 reforms).

Marketing-relevant APPs:

* **APP 1** — open + transparent management (privacy policy)
* **APP 3** — collection of solicited personal information
* **APP 5** — notification of collection
* **APP 6** — use + disclosure
* **APP 7** — direct marketing (the dedicated marketing principle)
* **APP 8** — cross-border disclosure
* **APP 11** — security of personal information

### 4.2 APP 7 — Direct Marketing

APP 7 prohibits direct marketing using personal information unless:

* **Personal information collected from the individual** — and the
  individual would reasonably expect direct marketing, OR consent
  + opt-out provided in each communication, OR opt-out in privacy
  policy
* **Personal information collected from a third party** — consent
  required, plus opt-out in each communication
* **Sensitive information** — consent always required
* **Honour opt-outs** — within reasonable time
* **Source disclosure** — on request

### 4.3 Cookies + Tracking

Cookies that collect personal information (incl. IP addresses where
they identify or can identify an individual) trigger APPs 3 + 5 + 7.

* **OAIC Guidance** — IP addresses are personal information when
  combined with other data
* **Notification (APP 5)** — privacy notice must explain cookie use
* **Consent for sensitive information** — required if cookies process
  sensitive categories
* No statutory cookie-consent requirement equivalent to EU ePrivacy,
  but **2024-2026 reforms may introduce** explicit cookie-consent
  requirement (Privacy Act Review Report Recommendation 19.3)

### 4.4 OAIC Enforcement + 2024-2025 Reform

* **Notifiable Data Breaches scheme (since Feb 2018)** — 30-day
  notification of eligible breaches
* **Privacy and Other Legislation Amendment Act 2024 (Tranche 1,
  passed Dec 2024)** — introduces:
  - **Direct right of action** for individuals (statutory cause)
  - **Statutory tort of serious invasion of privacy**
  - **Significantly expanded civil penalty regime** (mirrors ACL —
    AUD 50M / 30% turnover for serious / repeated breaches)
  - **Children's privacy code** to be developed
* **Tranche 2 (expected 2026)** — further expansions: small-business
  exemption narrowed; political-party exemption narrowed; broader
  cookie / tracking provisions

Cyrenza reviewer flags inadequate privacy notice / opt-out in
marketing plans as `blocking`.

### 4.5 Cyrenza Marketing Data Architecture

* **First-party data** — preferred; APP-aligned consent capture;
  encryption at rest + in transit
* **Second-party data** — APP 6 + 8 contractual frameworks
* **Third-party data brokers** — APP 5 notification + APP 7 consent /
  opt-out

---

## 5. Direct Marketing Rules

### 5.1 Spam Act 2003 — Opt-In Regime

The Spam Act 2003 (Cth) is one of the world's strictest commercial-
electronic-message regimes:

* **Section 16** — must not send unsolicited commercial electronic
  message without consent
* **Express consent** — clear opt-in (not pre-ticked boxes; not
  bundled with other consents)
* **Inferred consent** — narrow: can be inferred from existing business
  relationship + reasonable expectation
* **Sender identification (s.17)** — clear sender identity required
* **Unsubscribe facility (s.18)** — functional, free, low-effort
  opt-out in every message; honoured within 5 business days
* **Penalties** — civil penalty up to AUD 2.5M / day for repeat
  contraventions; ACMA + court enforcement
* **Address-harvesting prohibition (s.20)** — automated address
  collection illegal

### 5.2 Do Not Call Register Act 2006

Do Not Call Register Act 2006 (Cth) governs unsolicited telemarketing
+ marketing fax:

* **Default opt-out** — businesses must check the DNCR before
  contacting Australian numbers
* **DNCR carve-outs** — charities, political parties, research, social
  surveys (but not commercial marketing)
* **Existing-customer carve-out** — narrow; pre-existing relationship
  with reasonable expectation
* **Enforcement** — ACMA; civil penalties + infringement notices

### 5.3 Postal Marketing

Less heavily regulated; APP 7 still applies to personal-information
processing. ADMA (Australian Direct Marketing Association — now
ADMA / ADM Australia) maintains "Do Not Mail" preference services.

### 5.4 Cyrenza Compliance

Cyrenza generates direct-marketing plans with:

* Express opt-in defaults for email + SMS
* Inferred-consent carve-out only with explicit fact-pattern
* Sender ID + unsubscribe in every email / SMS template
* DNCR check requirement embedded in telephone / fax templates
* Reviewer flags plans without consent capture or unsubscribe as
  `blocking`

---

## 6. Influencer + Endorsement Disclosure

### 6.1 Legal Framework

Influencer marketing in Australia is regulated by overlapping rules:

* **ACL s.18 + s.29** — failure to identify marketing as such is
  misleading
* **AANA Code of Ethics s.2.7** + **AANA Distinguishable Advertising
  Best Practice Guideline (2021, revised 2023)**
* **TGA Therapeutic Goods Advertising Code** — for health-product
  endorsements
* **AICD + AFSA codes** — for finance influencers
* **ACCC + ASIC enforcement** — finance influencer warning notices
  (2022); broader influencer sweep (ACCC 2023, action against
  influencers + brands for #ad failures)

### 6.2 Disclosure Standards

AANA Distinguishable Advertising Guideline requires:

* **Up-front + prominent** — at the start of the post / story / video
* **Clear language** — `#ad`, `#sponsored`, `#paid partnership with X`,
  "Paid Partnership"; vague terms (`#sp`, `#partner`, `#thanks`,
  `#gifted` alone) insufficient
* **Cash + free product / service** — both must be disclosed
* **Affiliate links** — disclosure required
* **Platform tools** — Instagram "Paid Partnership", TikTok Branded
  Content, YouTube paid promotion disclosure
* **AI-generated content** — disclosure under AANA + AI Safety
  Standard recommendations

### 6.3 Cyrenza Influencer Templates

Cyrenza influencer-brief templates include by default:

* `#ad` or `#sponsored` disclosure requirement
* Disclosure position rules (start of post)
* Platform-specific tools (Instagram Paid Partnership)
* Sign-off step by marketing lead before publication
* Audit log of brief + influencer agreement for ACCC / ASIC defence

---

## 7. Sectoral Advertising Restrictions

### 7.1 Pharmaceutical + Medical (TGA)

* **Therapeutic Goods Act 1989 + Therapeutic Goods Advertising Code
  2021** — comprehensive code for pharma + medical-device + supplement
  advertising
* **Prescription medicines** — direct-to-consumer advertising
  prohibited (s.42DL)
* **OTC medicines + listed medicines** — permitted with restrictions
  (no testimonials from health professionals; substantiated claims;
  mandatory warnings)
* **Restricted Representations** — claims about cancer, paralysis,
  serious diseases require pre-approval
* **TGA enforcement** — infringement notices, civil penalties up to
  AUD 1.5M (companies), AUD 300k (individuals); criminal sanctions

Cyrenza reviewer flags TGA-relevant claims as `major` for external
counsel review.

### 7.2 Alcohol — ABAC Scheme

* **ABAC (Alcohol Beverages Advertising Code Scheme)** — voluntary
  industry code; Pre-Vetting Service for major alcohol advertising
* **AANA Alcohol Beverages Advertising Code** — companion
* **Drug, Poisons and Controlled Substances Act (state-by-state)** —
  alcohol-promotion restrictions
* No comprehensive statutory advertising ban, but:
  - Children-targeted alcohol advertising prohibited
  - Sport-sponsorship restrictions
  - Alcohol advertising not allowed during children's TV programmes

### 7.3 Tobacco

Tobacco Advertising Prohibition Act 1992:

* Comprehensive ban on tobacco advertising (print, broadcast,
  outdoor, digital, sponsorship)
* World-first plain packaging since 2012
* E-cigarette / vape products: prescription-only since Oct 2024
  (TGA reforms); advertising prohibited

Cyrenza does not support creation of tobacco-marketing content for
the Australian market.

### 7.4 Financial Services (ASIC + APRA)

Marketing of financial products subject to:

* **Corporations Act 2001 ss. 1041E-1041H** — misleading + deceptive
  conduct in connection with financial products
* **ASIC Regulatory Guides** — RG 234 (advertising financial
  products); RG 175 (financial services); RG 271 (internal dispute
  resolution)
* **National Consumer Credit Protection Act 2009** — credit advertising
* **AFCA + ASIC enforcement** — sector-specific advertising oversight
* **Crypto / digital assets** — ASIC INFO 225 + ongoing review

See AU Finance Compliance Pack for details.

### 7.5 Gambling

* **Interactive Gambling Act 2001** — comprehensive online-gambling
  rules; NSW + state regulators add sub-rules
* **Wagering advertising** — AANA Wagering Code + state-by-state
  rules (e.g., NSW Liquor & Gaming; VIC VGCCC)
* **Live-odds advertising** prohibited during sports broadcasts
  (since 2018)

---

## 8. AI Governance for Marketing

### 8.1 Voluntary AI Safety Standard (Sept 2024)

Australia's AI governance approach is currently voluntary but
tightening:

* **AI Ethics Framework (2019)** — 8 principles: human, social, env
  wellbeing; human-centred values; fairness; privacy; reliability;
  transparency; contestability; accountability
* **Voluntary AI Safety Standard (Sept 2024)** — 10 guardrails for
  high-risk AI; companion to forthcoming mandatory regime
* **Mandatory AI Guardrails (proposed, Sept 2024 consultation)** —
  binding rules for high-risk AI; expected legislation 2026
* **Privacy Act AI provisions** — emerging (Tranche 2 reform)

### 8.2 Programmatic + Creative AI Implications

* **AI-generated content** — Voluntary AI Safety Standard recommends
  provenance markers; Cyrenza implements via metadata + visible
  labelling
* **AI-personalised advertising** — programmatic bidding with AI
  targeting subject to APP 7 + emerging AI guardrails for
  high-impact decisions
* **Synthetic influencers (CGI / deepfake)** — heightened disclosure
  expected; Cyrenza enforces via reviewer
* **Deepfake provisions** — Online Safety Act 2021 + Criminal Code
  provisions on deepfake intimate images; advertising deepfakes
  must comply with ACL s.18 (no deception)

### 8.3 Privacy Impact Assessment (PIA)

Required / recommended for high-risk marketing activities:

* Profiling with significant effects
* Biometric processing
* Sensitive-information processing for marketing

Cyrenza ships PIA templates + risk-assessment workflows aligned
with OAIC + AI Safety Standard.

---

## 9. Data Residency + Hosting

### 9.1 Available Regions for Australian Marketing Clients

* **Sydney** — `ap-southeast-2` (default for Australian tenants)
* **Melbourne** — `ap-southeast-4` (option)
* **Singapore** — `ap-southeast-1` (option)
* **Sydney + multi-region backup** — high-availability option

### 9.2 Data Transfer Outside Australia

APP 8 governs cross-border disclosure:

* **Default** — disclosing entity remains accountable for overseas
  recipient's compliance
* **Reasonable steps** — required to ensure overseas recipient
  doesn't breach APPs
* **Tenant opt-in via `cross_border_inference_consent`** for AI
  inference at international model providers (US LLM providers in
  particular); contractual clauses + transfer-impact assessment

### 9.3 Marketing Tracking Data — Heightened Sensitivity

Marketing tracking data typically includes:

* IP addresses (OAIC: personal information when combined)
* Device IDs / cookie IDs
* Browsing histories + click paths
* Conversion data linked to user IDs
* CRM data

Cyrenza marketing architecture provides:

* APP-aligned storage location (Sydney default)
* Pseudonymisation where feasible
* Documentation of collection bases
* Automated retention windows (90-day default for tracking;
  configurable per tenant)

---

## 10. Certifications + Audits

* **SOC 2 Type II** — annual audit; report under NDA
* **ISO 27001:2022** — current
* **ISO 27018:2019** — current (cloud personal-data protection)
* **IRAP (Information Security Registered Assessors Program)** —
  Australian Government cybersecurity assessment; PROTECTED level
  target Q4 2026
* **Hosting Certification Framework (HCF)** — DTA framework for
  certified cloud providers; pursuing 2026
* **APP 11 + Notifiable Data Breaches alignment** — current

---

## 11. Contractual Provisions

In the Master Service Agreement (MSA) for Australian marketing clients:

1. **Privacy Act 1988 Data Processing Addendum**
   * Cyrenza as APP entity / processor
   * Sub-processors (LLM providers) approved + documented
   * APP 8 cross-border disclosure safeguards
   * Annual audit right
2. **Spam Act + DNC compliance** — implementation in client's
   responsibility; Cyrenza provides templates
3. **ACL indemnity** — client retains responsibility for advertising
   substance; Cyrenza liability limited to platform faults
4. **AI governance distribution** — Cyrenza as model integrator;
   client as deployer; Voluntary AI Safety Standard split accordingly
5. **Liability cap** — 12 months of fees; uncapped for Privacy Act
   breach + confidentiality breach
6. **Termination + portability + handover** — under Privacy Act +
   market norms
7. **Insurance** — professional indemnity + cyber + data breach
   with market-appropriate limits

---

## 12. Verification Checklist for External Counsel

| # | Verification Point | Status |
|---|---|---|
| 1 | Accuracy of AANA Code of Ethics references (current edition) | To verify |
| 2 | Consistency with ACL s.18 + s.29 misleading-conduct framework | To verify |
| 3 | Reflection of ACCC penalty regime (AUD 50M / 30% turnover post-2022) | To verify |
| 4 | Coverage of Spam Act 2003 opt-in standards | To verify |
| 5 | Coverage of Do Not Call Register Act 2006 + ACMA enforcement | To verify |
| 6 | Privacy Act 2024 reform reflection (direct right of action, penalties) | To verify |
| 7 | Adequacy of AANA influencer disclosure standards | To verify |
| 8 | Therapeutic Goods Act 1989 + TGA Code accuracy | To verify |
| 9 | AI governance posture vs Voluntary AI Safety Standard 2024 | To verify |
| 10 | Greenwashing posture vs ACCC Sustainability Strategy 2023-26 | To verify |
| 11 | Sectoral coverage (alcohol, tobacco, gambling, financial services) | To verify |
| 12 | MSA contractual provisions (liability cap, insurance, indemnity) | To verify |
| 13 | APP 8 cross-border disclosure protections for marketing tracking | To verify |
| 14 | Reversibility procedures (90-day tracking deletion) | To verify |
| 15 | PIA templates + risk-assessment workflows for profiling | To verify |

---

## 13. Annexes

### Annex A — Glossary

* **AANA** — Australian Association of National Advertisers
* **ACCC** — Australian Competition and Consumer Commission
* **ACL** — Australian Consumer Law (Schedule 2 CCA 2010)
* **ACMA** — Australian Communications and Media Authority
* **OAIC** — Office of the Australian Information Commissioner
* **APP** — Australian Privacy Principles
* **TGA** — Therapeutic Goods Administration
* **ABAC** — Alcohol Beverages Advertising Code Scheme
* **DNCR** — Do Not Call Register
* **ASIC** — Australian Securities and Investments Commission
* **APRA** — Australian Prudential Regulation Authority
* **AFCA** — Australian Financial Complaints Authority
* **IRAP** — Information Security Registered Assessors Program
* **HCF** — Hosting Certification Framework
* **DTA** — Digital Transformation Agency
* **PIA** — Privacy Impact Assessment

### Annex B — Contacts

* **Cyrenza Privacy Officer** — communicated in DPA
* **Cyrenza security team** — communicated in MSA
* **Incident response (security event)** — 24/7 hotline communicated
  in DPA

---

**Status:** DRAFT — pending external Australian legal counsel review.
Verification checklist (15 items) provided in section 12.

**Date:** May 2026
