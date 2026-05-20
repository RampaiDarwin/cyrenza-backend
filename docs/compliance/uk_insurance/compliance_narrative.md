# UK Insurance — Compliance Narrative

**Status:** DRAFT — awaiting outside-counsel review (recommended:
insurance-regulatory firm with PRA + FCA + Lloyd's practice)
**Last updated:** 2026-05
**Scope:** UK PRA + FCA-regulated insurance firms (general insurance,
life insurance, reinsurance, MGAs, brokers, Lloyd's syndicates +
managing agents).

This document narrates Cyrenza's compliance posture for UK
insurance firms operating under PRA prudential supervision + FCA
conduct supervision + (where applicable) Lloyd's market regulation.

US-equivalent pack (for cross-border firms): `docs/compliance/insurance/`.

## 1. Regulatory framework (UK insurance)

### Financial Services and Markets Act 2000 (FSMA)

- **Part IV (Authorisation):** Cyrenza is NOT an FSMA-authorised
  firm; firm-customer remains the regulated entity.
- **Part XII (Change in control):** Approval required for
  acquisition of FCA / PRA-regulated insurance firm.

### PRA Rulebook (prarulebook.co.uk)

For PRA-regulated insurers (underwriters, life offices,
reinsurers, Solvency II firms above thresholds):

- **Insurance Conditions Governing Business** + Threshold
  Conditions.
- **Solvency Capital Requirement (SCR)** + **Minimum Capital
  Requirement (MCR)** — Pillar 1 Solvency II.
- **Own Risk and Solvency Assessment (ORSA)** — Pillar 2
  governance + risk-management.
- **Solvency and Financial Condition Report (SFCR)** + **Regular
  Supervisory Report (RSR)** + **Quantitative Reporting
  Templates (QRTs)** — Pillar 3 disclosure.
- **PRA SS3/19 (Climate change)** — mandatory climate risk
  management for PRA-regulated insurers.
- **PRA SS1/21 + SS2/21 (Operational resilience + outsourcing
  + third-party risk management)** — Cyrenza often a mapped
  third party for Important Business Services.
- **Senior Insurance Managers Regime (SIMR — Solvency II
  firms):** Extended SMCR for insurers since December 2018.

### FCA Handbook (insurance-relevant sourcebooks)

- **PRIN (Principles for Businesses):**
    - Principle 1 (Integrity), Principle 2 (Skill, care,
      diligence), Principle 6 (Treating Customers Fairly —
      pre-Consumer Duty foundational), Principle 7
      (Communications), Principle 8 (Conflicts of interest),
      Principle 12 (Consumer Duty — effective 31 July 2023).
- **ICOBS (Insurance: Conduct of Business Sourcebook):**
    - ICOBS 2 — General matters
    - ICOBS 4 — Information about the firm + its services
    - ICOBS 5 — Identifying client demands + needs
    - ICOBS 6 — Information about insurance contracts
    - ICOBS 7 — Cancellation rights
    - ICOBS 8 — Claims handling for insurers
- **PROD (Product Intervention and Product Governance
  Sourcebook):** Manufacturer + distributor obligations for
  insurance products.
- **SYSC (Senior Management Arrangements, Systems and
  Controls):**
    - SYSC 13 — Operational risk: systems + controls for
      insurers
    - SYSC 28 — Insurance distribution
- **SUP (Supervision Manual):**
    - SUP 11 — Change in control + non-routine notifications
    - SUP 15.3 — Notification rules to FCA + PRA
- **Insurance Distribution Directive (IDD)** — UK retained.
- **Consumer Duty + PRIN 2A** — applies to retail insurance
  customers + retail-market-equivalent.

### Insurance Act 2015

- **Section 3 (Duty of Fair Presentation):** Material reform
  to insured's pre-contract disclosure duty in commercial
  insurance.
- **Section 8 (Proportionate remedies for misrepresentation):**
  Replaced harsh common-law avoidance + non-disclosure
  consequences.
- **Section 10 (Warranties):** Warranty breach now suspends
  insurer's liability rather than discharging the contract.
- **Section 12 (Fraudulent claims):** Codified consequences.
- **Section 13A (Late payment):** Implied term to pay within
  reasonable time + damages on tort principles for breach.
- **Section 16 (Contracting out):** Permitted in B2B subject
  to disadvantageous-term notification + transparency.

### Consumer Insurance (Disclosure and Representations)
Act 2012

- Abolished consumer duty of disclosure in pre-contract
  representations.
- Consumer duty: take reasonable care not to make
  misrepresentations.

### Third Parties (Rights against Insurers) Act 2010

- Third-party direct claim against insurer of insolvent
  insured.
- Cyrenza supports firm's Section 1 + 9 information-disclosure
  obligations via vault retention + audit trail.

### Lloyd's Market Regulation

For Lloyd's syndicates + managing agents:

- **Lloyd's Bye-laws + Requirements:** Lloyd's-specific
  governance framework.
- **Central Fund + Premium Trust Fund (PTF):** Lloyd's
  capital + claims-protection structure.
- **Lloyd's Capital and Risk Centre:** Capital adequacy
  oversight.
- **Lloyd's Bulletin Y5258 (March 2023+):** Cyber war
  exclusion mandatory in cyber wordings.
- **MAPA (Members' Agent Pooling Arrangements):** Member
  spread investment.
- Cyrenza supports Lloyd's-specific governance via vault
  retention + Bulletin-aligned compliance commentary in
  agents (system-reviewer-finance-uk-ecm-dcm /
  system-reviewer-insurance UK CHECKLIST).

### Lloyd's Market Bulletin Y5258 (cyber war exclusion)

For cyber-insurance underwriters + brokers:

- War exclusion mandatory for cyber wordings since March
  2023.
- Carve-back available for non-state-sponsored attacks per
  LMA5400 wording.
- Cyrenza's reviewer agents flag Y5258 compliance in cyber
  policy reviews.

## 2. UK GDPR + DPA 2018 — insurance applications

### Key UK GDPR considerations for insurance

- **Article 9 special category:** Routinely engaged for
  health insurance (medical history), life insurance
  (medical underwriting), motor insurance (criminal-conviction
  data for drivers).
- **Article 22 (automated decision-making):** Material for
  AI-driven underwriting + claims-decisioning. Cyrenza's
  current products do not perform Article 22 automated
  decisions; agents are decision-support, not automated
  decisions.
- **DPA 2018 Schedule 1 Part 2 paragraph 21 (Insurance
  research):** Specific lawful basis for insurance research
  use of special-category data; firm-side determination.
- **Article 28 processor:** Cyrenza acts as processor;
  Article 28-compliant DPA available.
- **International transfers:** UK IDTA from March 2024;
  UK Addendum to EU SCCs alternative.

### ICO sector-specific guidance

- ICO has issued guidance on insurance use of personal data
  + automated underwriting; Cyrenza aligns with ICO
  recommendations.

## 3. AML + financial crime (insurance-specific)

### Money Laundering Regulations 2017

- **Reg 7 + 8 + 9:** Insurance firms in scope for life
  insurance + investment-linked products. Cyrenza supports
  CDD documentation + retention.
- **Reg 28 EDD:** Higher-risk situations.
- **Reg 39 record-keeping:** 5-year retention.
- General insurance (most P&C lines) is OUT of MLR scope
  unless specific high-risk indicators.

### Fraud — Insurance Fraud + Insurance Fraud Bureau (IFB)

- Insurance Fraud Register access (CIFAS) + IFB / IFED
  cooperation — firm-side responsibility.
- Cyrenza supports firm's fraud-detection workflows via
  vault + agent-driven analysis (claims_analytics agents).

## 4. AI + AI-specific guidance

### FCA + PRA + Bank of England Joint Discussion on AI

- October 2022 discussion paper + ongoing engagement.
- For insurers: AI use in underwriting + pricing +
  claims-decisioning particularly scrutinised.
- Cyrenza supports firm's compliance via:
    - SMF-aligned governance
    - Audit trail
    - Transparency (model card published)
    - Human-oversight architecture (agent outputs are
      decision-support, not automated decisions)
    - Bias monitoring (firm-side + Cyrenza-side both
      configurable)

### EU AI Act extraterritoriality

- For insurers with EU offices or EU customers, EU AI Act
  may apply extraterritorially.
- Insurance underwriting + pricing of natural-persons life
  + health is HIGH-RISK under Annex III. Firm-side AI
  systems for these uses require Article 9 risk-management
  system, technical documentation, human oversight, and
  quality-management system.
- Cyrenza's products are GP AI systems (Article 51 where
  applicable) — Cyrenza as provider complies with
  transparency + risk-management requirements; firm-customer
  retains deployer obligations.

### Article 50 (transparency)

- AI-generated content marked as such where required.

## 5. Operational resilience (insurer-specific)

### PRA SS1/21 + SS2/21 — Operational Resilience

- Important Business Services + Impact Tolerance.
- Cyrenza often an "important third party" for IBS delivery.
- Severe-but-plausible scenario testing aligned with PRA
  expectations.

### Lloyd's market resilience expectations

- Aligned with PRA framework but with Lloyd's-specific
  considerations (Central Fund protection, Lloyd's
  Performance Management Directorate).

## 6. Assurance frameworks

- **SOC 2 Type II:** Annual independent CPA attestation.
- **ISO 27001:2022:** ISMS certification.
- **ISO 22301 (BCM):** Business continuity certification.
- **Cyber Essentials Plus:** UK-specific certification.
- **Penetration testing:** Annual external + internal.

## 7. Control domain posture (UK insurance-specific)

### Governance

- Board-level cybersecurity oversight.
- CISO reports to CEO. Dotted line to Board Audit + Risk.
- SIMR / SMCR — Cyrenza-side SMF allocation supported via
  governance documentation.
- Annual risk assessment.

### Identity + access

- SAML SSO + MFA required.
- Tenant admin can require SSO + MFA for firm users.
- Role-based + attribute-based access control.

### Data protection

- AES-256 at rest, TLS 1.2+ in transit.
- PostgreSQL row-level security + Weaviate multi-tenancy.
- **Policy / claim / treaty scoping:** `entity_type='policy'`
  / `'claim'` / `'treaty'` on memories + vault files.
- **UK data residency:** Tenant `data_residency_zone='eu-west-1'`
  forces every component to in-region UK / EU infrastructure.

### Special-category data handling

- DPIA available for high-risk processing.
- Article 9 condition determination — firm-side responsibility.
- Cyrenza supports special-category data with appropriate
  technical + organisational measures.

### Underwriting + claims integrity

- Cyrenza's products are decision-SUPPORT only (no Article
  22 automated decisions).
- All agent outputs reviewed by humans before policy
  binding / claim payment / declination.
- Audit trail captures every agent invocation + reviewer
  pass.

### Operational resilience

- 4-region deployment plan (us / eu / apac / sa-east-1
  optional for South Africa anchor).
- 99.9% uptime SLA on enterprise tier.
- RTO < 4 hours; RPO < 1 hour.
- Annual scenario testing aligned with PRA SS1/21.
- BCP + DR plan available under NDA.

### Incident management + breach notification

- 24x7 IR team.
- Tier-1 incident SLA: typically within 72 hours.
- **UK GDPR Article 33:** Cyrenza supports firm's 72-hour
  notification.
- **PRA notification (SUP 15.3.11R material weaknesses):**
  Cyrenza IR team flags qualifying events.
- **FOS (Financial Ombudsman Service) coordination:**
  Where applicable, Cyrenza supports firm's FOS-relevant
  communication retention.
- **Lloyd's notification:** For syndicate-impacting events,
  Cyrenza supports firm's Lloyd's reporting timeline.

### Audit + logging

- Every action logged.
- 7-year audit-log retention (matches MLR 5-year + buffer +
  Solvency II 5-year).

### Shared responsibility

- **Cyrenza:** Platform security, encryption, tenant isolation,
  breach detection + notification, certifications.
- **Firm:** User account management, role assignment,
  policy / claim / treaty scoping, special-category data
  determination, Article 22 / human-oversight decisions,
  Solvency II + SIMR documentation, Lloyd's-specific
  governance, MAR + MLR + sanctions compliance.

## 8. Lloyd's syndicate / managing agent considerations

For Lloyd's-specific use:

- Cyrenza supports Lloyd's-specific entity scoping (syndicate
  + managing agent + member relationships).
- Agent vocabulary recognises Lloyd's structures (LMA forms,
  LIRMA / IUA wordings, RITC, Premium Trust Fund, Central
  Fund) — surfaced via system-reviewer-insurance UK CHECKLIST.
- Bulletin Y5258 cyber war exclusion compliance built into
  reviewer cyber-policy checks.

## 9. Cross-border insurers

- Cyrenza supports per-tenant jurisdiction settings.
- UK insurer with EU branches operates under both UK PRA /
  FCA + EU local-supervisory regimes.
- Cross-border data flows governed by UK IDTA / EU SCCs.

## 10. Representations + warranties (UK insurance enterprise terms)

- No use of customer content to train underlying models.
- Notification of material subprocessor changes with 30-day
  notice.
- Breach notification SLA per UK GDPR Article 33 + PRA SUP
  15.3.11R.
- Right to audit or rely on certifications.
- Data-processing terms aligned with UK GDPR Article 28
  + ICO insurance-sector guidance.
- Operational-resilience disclosures aligned with PRA SS2/21.
- Solvency II reporting support (where applicable).

## 11. Ongoing program

- **Quarterly:** Access reviews, RLS policy audit, vendor
  re-assessment, scenario test.
- **Semi-annual:** Penetration testing.
- **Annual:** Risk assessment, SOC 2 Type II audit, ISO
  27001 + ISO 22301 surveillance, Cyber Essentials Plus
  renewal, BCP test.
- **Continuous:** Vulnerability scanning, patch management,
  SIEM monitoring.

## Contact

- `insurance-diligence@cyrenza.com` — insurance vertical
  compliance
- `privacy@cyrenza.com` — UK GDPR + DPA 2018 questions
- `security@cyrenza.com` — technical security
- `legal@cyrenza.com` — contract review

## References

- Shared baseline: [`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md)
- US-equivalent insurance pack: [`../insurance/`](../insurance/)
- Multi-region deployment: [`../../operations/multi_region_deployment.md`](../../operations/multi_region_deployment.md)

---

**Outside-counsel review checklist** (insurance-regulatory firm
performing the review):

- [ ] PRA Rulebook citations accurate (Insurance Conditions
  Governing Business + Solvency II Pillars)
- [ ] FCA Handbook ICOBS citations accurate
- [ ] Insurance Act 2015 sections accurate
- [ ] Consumer Insurance Act 2012 framing accurate
- [ ] Third Parties Act 2010 framing accurate
- [ ] Lloyd's bye-laws + requirements references accurate
- [ ] Bulletin Y5258 cyber war exclusion framing accurate
- [ ] SIMR / SMCR framing accurate
- [ ] PRA SS1/21 + SS2/21 operational resilience framing accurate
- [ ] PRA SS3/19 climate framing accurate
- [ ] UK GDPR Article 9 + 22 framing accurate for insurance
  underwriting + claims contexts
- [ ] EU AI Act extraterritoriality framing accurate (Annex III
  high-risk for life + health underwriting / pricing)
- [ ] ICO insurance-sector guidance references current
- [ ] MLR 2017 framing accurate (life + investment insurance)
- [ ] Firm-specific addendum (P&C vs L&H vs Reinsurance vs
  Lloyd's) addressed
