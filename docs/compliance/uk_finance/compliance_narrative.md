# UK Finance — Compliance Narrative

**Status:** DRAFT — awaiting outside-counsel review (recommended:
financial-services regulatory firm with FCA + PRA practice)
**Last updated:** 2026-05
**Scope:** UK FCA / PRA-regulated firms (banks, asset managers,
insurers in scope of FCA conduct, broker-dealers, IFAs, mid-cap
corporate-finance houses, City IB, AIM-listed corporates).

This document narrates Cyrenza's compliance posture for UK
financial-services firms operating under FCA + PRA supervision,
plus FCA-regulated AIM-listed corporate clients of those firms.
It is the primary document a firm's CCO / Head of Compliance /
SMF officer / DPO uses to assess whether Cyrenza's controls
support FCA / PRA / UK GDPR obligations.

US-equivalent pack (for cross-border firms): `docs/compliance/finance/`.

## 1. Regulatory framework (UK)

### Financial Services and Markets Act 2000 (FSMA)

- **Part IV (Authorisation):** Cyrenza is NOT a regulated firm
  under FSMA; firm-customer remains the regulated entity.
- **Part XII (Change in control):** Cyrenza supports firm's
  change-in-control notification timeline + documentation
  retention via vault audit trail.
- **Section 21 (Financial promotions):** Communications by
  Cyrenza about FCA-regulated firms / their products are not
  themselves financial promotions; firm-side review required
  before any Cyrenza-generated content is communicated to
  customers.

### FSMA 2023 + Smarter Regulatory Framework Act 2023

- Post-Brexit reform pathway transferring rulemaking from
  retained EU law to FCA + PRA Handbooks.
- Cyrenza monitors evolving framework; current Handbook
  references reflect 2024+ post-reform versions.

### FCA Handbook

Critical sourcebooks engaged by AI-tool procurement:

- **PRIN (Principles for Businesses):**
    - Principle 1 (Integrity), Principle 2 (Skill, care,
      diligence), Principle 3 (Management + control —
      including third-party + technology vendor management),
      Principle 7 (Communications with clients), Principle 8
      (Conflicts of interest), Principle 12 (Consumer Duty —
      effective 31 July 2023 for new + existing products;
      31 July 2024 for closed books).
- **SYSC (Senior Management Arrangements, Systems and
  Controls):**
    - SYSC 4 — General organisational requirements
    - SYSC 6 — Compliance, internal audit + financial crime
    - SYSC 7 — Risk control
    - SYSC 8 — Outsourcing (DIRECTLY APPLICABLE to Cyrenza
      vendor relationship)
    - SYSC 13 — Operational risk: systems + controls for
      insurers
- **SUP (Supervision Manual):**
    - SUP 11 — Change in control + non-routine notifications
- **COBS (Conduct of Business Sourcebook):**
    - Apply where Cyrenza-supported activity is firm's
      regulated business (e.g. preparing financial
      promotions, drafting client communications)
- **Consumer Duty + PRIN 2A:**
    - Effective 31 July 2023 — outcomes-based regulation
      (products + services + price + value + understanding
      + support). Applies to retail customers + retail-
      market-equivalent.
    - Cyrenza's transparency + audit trail support firm's
      Consumer Duty governance + monitoring.
- **MAR (Market Abuse Regulation, UK retained):**
    - Article 7 inside information; Article 14 insider
      dealing; Article 17 ad-hoc disclosure; Article 19
      PDMR notifications. Cyrenza supports firm's MAR
      compliance via vault retention + audit trail; does
      not perform MAR enforcement on the firm's behalf.
- **DEPP (Decision Procedure and Penalties Manual):**
    - FCA enforcement framework reference.

### PRA Rulebook (for prudentially-regulated firms — banks,
investment firms above thresholds, insurers)

- **Conditions Governing Business** + Threshold Conditions —
  ongoing satisfaction; technology vendor management is part
  of effective governance.
- **Internal Capital Adequacy Assessment (ICAAP)** — for
  banks + investment firms.
- **Operational Resilience (SS1/21 + SS2/21):** Important
  Business Services + Impact Tolerance setting; Cyrenza is
  often an "important third party" for IBS delivery and
  must support firm's operational-resilience obligations.
- **Outsourcing + Third Party Risk Management (SS2/21):**
  Replaces retained EBA Outsourcing Guidelines; PRA + FCA
  joint approach. Cyrenza-side documentation aligns with
  PRA expectations.

### Senior Managers and Certification Regime (SMCR)

For SMCR-regulated firms (Banking + Solo + Limited Scope):

- **Senior Manager Functions (SMFs):** Specific SMFs hold
  individual responsibility for technology + outsourcing.
  Common assignments: SMF24 (Chief Operations) for tech
  governance; SMF18 (Other Overall Responsibility) for
  function-specific oversight.
- **Statements of Responsibilities (SoR):** Firm must allocate
  technology + AI-vendor oversight to a named SMF. Cyrenza
  supports SoR documentation via vault + Q&A handover docs.
- **Conduct Rules (Tier 1 + Tier 2):** Apply to all
  certified + Senior Manager staff using Cyrenza on behalf
  of regulated business.
- **Certification Regime:** Annual fit-and-proper
  certification of staff who could pose significant harm.

### Operational Resilience (PS6/21 + SS1/21 + SS2/21)

- Important Business Services (IBS) defined + impact
  tolerances set. AI tooling supporting IBS must align with
  firm's resilience requirements.
- Severe-but-plausible scenario testing required at least
  annually. Cyrenza's BCP + DR posture supports firm scenarios.
- Mapping of resources (people, processes, technology,
  facilities, third parties) to IBS — Cyrenza often a
  mapped third party.

### FCA Operational Resilience for Important Third Parties
(Critical Third Party regime — Financial Services and
Markets Act 2023 ss.78-80)

- HM Treasury + FCA + PRA + BoE oversight powers over
  designated CTPs that provide services to multiple
  financial-services firms.
- Cyrenza monitors potential CTP designation thresholds;
  current scale below designation but maintains posture
  consistent with CTP principles.

## 2. UK GDPR + DPA 2018 — financial-services applications

### Key UK GDPR considerations for finance

- **Article 6 lawful basis:** Typically legitimate interests
  for B2B processing; explicit consent for direct-marketing
  of regulated products.
- **Article 9 special category:** May apply for KYC / AML
  records (criminal-conviction data); firm must ensure
  Article 9 condition + DPIA.
- **Article 22 (automated decision-making):** Material for
  AI-driven credit decisions / KYC scoring. Cyrenza's
  current products do not perform Article 22 automated
  decisions; agent outputs are decision-support, not
  automated decisions. Firm-side application may engage
  Article 22.
- **Article 28 processor:** Cyrenza acts as processor;
  Article 28-compliant DPA available.
- **International transfers:** UK IDTA from March 2024;
  UK Addendum to EU SCCs alternative.

### ICO + ICO AI guidance

- ICO is the supervisory authority; max fines £17.5m / 4%
  global turnover for higher-tier breaches.
- ICO AI Toolkit + ICO Guidance on AI and Data Protection —
  Cyrenza aligns with ICO recommendations on:
    - Lawful basis identification
    - Transparency to data subjects
    - Accuracy + bias mitigation
    - Human oversight
    - Data minimisation + storage limitation in AI training
      (N/A — Cyrenza does not train on customer data)

## 3. Anti-Financial Crime obligations

### Money Laundering Regulations 2017 (MLR 2017)

- **Reg 7 + 28 CDD + EDD:** Firm-side obligation; Cyrenza
  does not perform CDD on firm's clients but supports
  firm's CDD documentation via vault storage.
- **Reg 19 (PEP screening):** Firm-side obligation; PEP
  screening tools integrate via firm's existing platforms.
- **Reg 39 (Record-keeping):** 5-year retention of CDD
  materials. Cyrenza vault supports tenant-controlled
  retention.
- **Reg 45 (Reliance):** Firms relying on third parties
  for CDD must comply with reliance framework; Cyrenza
  is not a reliance party.

### Sanctions

- **OFSI (Office of Financial Sanctions Implementation —
  HM Treasury):** UK financial-sanctions enforcement.
  Strict-liability regime for UK persons; firms must screen
  counterparties + transactions.
- Cyrenza's processing of personal data in support of
  firm sanctions screening complies with UK GDPR; firm
  remains controller for sanctions decisions.

### Bribery Act 2010 + Failure to Prevent Fraud Offence
(Economic Crime and Corporate Transparency Act 2023)

- Firm-side compliance obligations; Cyrenza maintains internal
  anti-bribery + anti-fraud controls.
- ECCTA 2023 introduced Failure to Prevent Fraud offence —
  firms above thresholds must implement prevention procedures.

## 4. Market conduct + market abuse

### UK MAR (Market Abuse Regulation, UK retained)

- **Article 14 insider dealing** + **Article 16 market
  manipulation** — strict liability framework.
- **Article 17 ad-hoc disclosure** — issuer obligation to
  disclose inside information as soon as possible. Cyrenza's
  audit trail + matter scoping supports firm's MAR
  documentation.
- **Article 18 insider lists** — firm-side obligation to
  maintain. Cyrenza supports via vault + workflow templates.
- **Article 19 PDMR notifications** — 3-business-day window;
  closed periods 30 days before annual + half-year results.

### FCA enforcement

- **EG (Enforcement Guide):** Reference for firm-side
  understanding of FCA enforcement process.
- **DEPP (Decision Procedure and Penalties Manual):** Penalty
  framework; financial penalties unlimited under Step 5.

## 5. AI-specific guidance

### FCA Discussion Paper DP5/22 + Engagement on AI

- FCA + PRA + Bank of England published joint discussion
  paper on "Artificial Intelligence and Machine Learning"
  (October 2022) + ongoing engagement.
- Five high-level expectations:
    1. Senior Manager accountability for AI use
    2. Robust governance + oversight
    3. Risk management + monitoring
    4. Customer outcomes (Consumer Duty alignment)
    5. Operational resilience
- Cyrenza supports all five via SMF-aligned governance,
  audit trail, model card, transparency reporting, BCP/DR.

### EU AI Act extraterritoriality

- For firms with EU offices or EU customers, EU AI Act may
  apply extraterritorially.
- Cyrenza's products are GP AI systems (Article 51 where
  applicable) — Cyrenza as provider complies with
  transparency + risk-management requirements; firm-customers
  retain deployer obligations.

## 6. Assurance frameworks

- **SOC 2 Type II:** Annual independent CPA attestation.
- **SOC 1 Type II:** Available where customer has financial-
  reporting impact use cases (non-default).
- **ISO 27001:2022:** ISMS certification.
- **Cyber Essentials Plus:** UK-specific certification.
- **ISO 22301 (BCM):** Business continuity certification.
- **Penetration testing:** Annual external + annual internal.
- **CSA STAR Level 1 (self-assessment) + Level 2 (third-
  party):** Cloud Security Alliance baseline.

## 7. Control domain posture (UK finance-specific)

### Governance

- Board-level cybersecurity oversight.
- CISO reports to CEO. Dotted line to Board Audit + Risk
  Committee.
- Documented information-security policy annually reviewed.
- Annual risk assessment covering finance-specific risks
  (MNPI handling, Chinese-wall implementation, MAR
  compliance, customer outcomes governance).
- DPO appointed (where required by UK GDPR Article 37).

### Identity + access

- SAML SSO + MFA required for all workforce.
- Tenant admin can require SSO + MFA for firm users.
- Role-based + attribute-based access control within tenant.
- **Chinese walls / MNPI segregation** — `WallRow` two-sided
  model supports separation between (e.g.) M&A advisory team
  + equity research team for the same issuer.

### Data protection

- **Encryption at rest:** AES-256, KMS-managed keys.
- **Encryption in transit:** TLS 1.2+.
- **Tenant isolation:** PostgreSQL row-level security;
  Weaviate multi-tenancy.
- **Deal scoping:** `entity_type='deal'` on memories +
  vault files.
- **Firm-knowledge handling:** For Finance tenants,
  firm-knowledge auto-ingest is **DEFAULT OFF** because of
  MNPI sensitivity.
- **UK data residency:** Tenant `data_residency_zone='eu-west-1'`
  forces every component to in-region UK / EU infrastructure.
  Cross-region requests rejected at routing-layer (HTTP 421
  / 307).

### MNPI + Chinese walls

- `WallRow` model supports multiple concurrent walls.
- Side-A (e.g. M&A team) and Side-B (e.g. research team)
  configured per matter/deal.
- Audit log captures every wall-relevant recall + retrieval.
- Implementation white paper available under NDA.

### Operational resilience

- 4-region deployment: us-east-1, eu-west-1 (planned),
  ap-southeast-1 (planned), tenant-pinned per
  `data_residency_zone`.
- 99.9% uptime SLA on enterprise tier.
- Recovery Time Objective (RTO) < 4 hours.
- Recovery Point Objective (RPO) < 1 hour.
- Annual scenario testing (severe-but-plausible) aligned
  with PRA SS1/21 expectations.
- BCP + DR plan available under NDA.

### Incident management + breach notification

- 24x7 IR team.
- Tier-1 incident notification SLA: typically within 72
  hours, often sooner.
- **UK GDPR Article 33 (controller's notification):**
  Cyrenza supports firm's 72-hour obligation.
- **PRA + FCA notification (SUP 15.3.11R material
  weaknesses):** Cyrenza IR team flags events qualifying
  for firm's notification to FCA + PRA.
- **CMA / OFSI notification:** Where applicable, Cyrenza
  supports firm's notification process.

### Audit + logging

- Every action logged to `ActivityLogRow` or
  `ToolInvocationAuditRow`.
- Tenant-scoped audit-log export on demand.
- 7-year audit-log retention (matches FCA + AML 5-year
  baseline + buffer).

### Shared responsibility

- **Cyrenza:** Platform security, encryption, tenant
  isolation, breach detection + notification, SOC 2 / ISO
  / Cyber Essentials Plus / ISO 22301 program maintenance.
- **Firm:** User account management, role assignment,
  Chinese-wall configuration, deal-scope configuration,
  firm-knowledge opt-in decision, MNPI handling, MAR
  compliance, Consumer Duty governance, SMCR documentation.

## 8. Cross-border firms

- Cyrenza supports per-tenant jurisdiction settings.
- A London firm with NY + Hong Kong offices can operate
  multiple Cyrenza tenants, each pinned to its home
  jurisdiction.
- Cross-border data flows governed by UK IDTA / EU SCCs /
  UK Addendum / Adequacy Decisions as appropriate.

## 9. Representations + warranties (UK enterprise terms)

- No use of customer content to train underlying models.
- Notification of material subprocessor changes with 30-day
  notice.
- Breach notification SLA per UK GDPR Article 33 (72 hours)
  + contract.
- Right to audit (reasonable scope + cadence) or rely on
  SOC 2 + Cyber Essentials Plus + ISO 22301 reports.
- Data-processing terms aligned with UK GDPR Article 28.
- Operational-resilience disclosures aligned with PRA SS2/21.
- Exit + data-portability provisions.
- UK governing law + English jurisdiction.

## 10. Ongoing program

- **Quarterly:** Access reviews, RLS policy audit, vendor
  re-assessment, operational-resilience scenario test.
- **Semi-annual:** Penetration testing.
- **Annual:** Risk assessment, SOC 2 Type II audit, ISO
  27001 surveillance, Cyber Essentials Plus renewal,
  ISO 22301 surveillance, severe-but-plausible scenario
  testing, BCP test.
- **Continuous:** Vulnerability scanning, patch management,
  SIEM monitoring, MAR-relevant audit-trail monitoring.

## Contact

- `finance-diligence@cyrenza.com` — finance vertical compliance
- `privacy@cyrenza.com` — UK GDPR + DPA 2018 questions
- `security@cyrenza.com` — technical security
- `legal@cyrenza.com` — contract review

## References

- Shared baseline: [`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md)
- US-equivalent finance pack: [`../finance/`](../finance/)
- Multi-region deployment: [`../../operations/multi_region_deployment.md`](../../operations/multi_region_deployment.md)

---

**Outside-counsel review checklist** (financial-services regulatory
firm performing the review):

- [ ] FCA Handbook citations accurate to current Handbook version
- [ ] PRA Rulebook citations accurate
- [ ] SMCR + Statement-of-Responsibilities framing accurate
- [ ] Consumer Duty + PRIN 12 framing accurate
- [ ] Operational Resilience SS1/21 + SS2/21 framing accurate
- [ ] CTP regime threshold framing accurate
- [ ] UK GDPR + DPA 2018 sections accurate
- [ ] MLR 2017 framing accurate
- [ ] OFSI sanctions framing accurate
- [ ] UK MAR Articles 7/14/17/19 accurate
- [ ] FCA + PRA notification SLAs accurate
- [ ] Firm-specific addendum (banking vs investment vs insurance)
  addressed
