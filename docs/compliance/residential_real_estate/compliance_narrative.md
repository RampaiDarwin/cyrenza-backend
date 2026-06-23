# Residential — Compliance Narrative

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

## 1. Regulatory framework

### U.S. federal

- **RESPA (12 U.S.C. §2601 et seq.):** Real Estate Settlement
  Procedures Act. Governs kickbacks + disclosures on
  federally-related mortgage transactions.
- **CFPB (Dodd-Frank Title X):** Consumer Financial Protection
  Bureau supervisory + enforcement authority.
- **GLBA (15 U.S.C. §6801 et seq.) + Safeguards Rule:**
  NPI-handling obligations for financial institutions.
- **TILA + TRID (Truth in Lending + TILA-RESPA Integrated
  Disclosure):** Mortgage-disclosure + APR + finance-charge
  rules.
- **Fair Housing Act (42 U.S.C. §3601 et seq.):** Anti-
  discrimination in housing.
- **ECOA (Equal Credit Opportunity Act):** Anti-discrimination
  in credit.

### State regulation

- **State real estate commission rules:** 50 state licensing
  + practice rules for agents, brokers, teams.
- **State fair-housing + consumer-protection statutes:**
  State-specific obligations beyond federal FHA.
- **State mortgage-licensing:** NMLS + state mortgage
  lender / broker licensing.
- **State privacy:** CCPA / CPRA + VA + CO + CT + UT + TX +
  state-omnibus.

### Industry standards

- **NAR Code of Ethics (REALTOR):** Member-facing; not law
  but widely adopted.
- **MLS rules:** NAR + local MLS bylaws govern listing-data
  use + display + access.
- **ALTA (American Land Title Association):** Title-industry
  standards + ALTA Best Practices.

### Assurance

- SOC 2 Type II (annual).
- ISO 27001:2022.

## 2. Core controls

### Tenant isolation + listing-transaction scoping

- Postgres RLS.
- `entity_type='listing'` or `'transaction'` for fine-
  grained scoping.
- Team / brokerage-level isolation supported.

### Fair housing compliance at platform level

- System prompts include fair-housing + non-discrimination
  rules.
- Reviewer screens CMA copy + listing descriptions + buyer-
  letters for protected-class references.
- Steering / redlining detection.
- Accessibility-compliance in marketing materials.

### RESPA + CFPB support

- Referral-workflow + affiliated-business-arrangement
  disclosure support.
- TRID-workflow support (Loan Estimate, Closing Disclosure
  preparation).
- Cyrenza itself is SaaS, not a RESPA-regulated settlement-
  service provider.

### GLBA Safeguards Rule

- NPI receives platform-baseline encryption + isolation.
- Mortgage + settlement data treated as Restricted.
- Retention aligned with CFPB + state mortgage-licensing
  rules.

### MLS license-compliance

- MLS data stored per customer's MLS license.
- No cross-customer sharing.
- Display-rules configurable per customer.

## 3. Consumer rights support

- **CCPA / CPRA + state omnibus:** Access, delete, correct,
  opt-out-of-sale / sharing, limit-use-of-sensitive-PI.
- **GDPR:** Where EU data subjects involved.
- **State real estate commission complaints:** Customer-
  handled; Cyrenza supports with data-access.

## 4. Specialty areas

### Teams + brokerage levels

- Team-level vs brokerage-level isolation configurable.
- Splits + commission-reporting support (customer-
  configurable).

### Transaction coordinators

- Transaction-coordinator workflows + checklists.
- Multi-party coordination (buyer agent, listing agent,
  lender, escrow, title, attorneys).

### Property management (single-family rentals)

- Tenant screening + PII handling per FCRA + state laws.
- Fair-housing compliance in tenant-screening decisions.

## 5. Fair-housing compliance

### System-level safeguards

- Prompt engineering includes explicit anti-discrimination
  rules.
- Reviewer rejects protected-class references in marketing
  + buyer-seller communications.
- "Non-discriminatory by design" architecture documented
  under NDA.

### Known limitations

- AI systems may unintentionally reflect training-data
  biases.
- Human review of AI-generated marketing + buyer-letter
  content REQUIRED before sending.
- Customer's fair-housing compliance program owns final
  review.

## 6. EU AI Act posture

- Residential-use typically not high-risk under Annex III.
- Certain credit-related functionality could be high-risk
  (credit-scoring aspects of tenant screening).
- Transparency + Article 50 disclosures.

## 7. Representations + warranties

Standard residential-tier terms include:

- No training on customer content.
- Fair-housing-compliant prompt + reviewer architecture.
- RESPA-referral-disclosure support.
- GLBA Safeguards Rule alignment.
- Subprocessor transparency + 30-day notice.
- Incident notification SLA per state breach-notification
  laws.

## 8. Ongoing program

- Annual: SOC 2, ISO 27001 surveillance, fair-housing-
  compliance review + audit, risk assessment.
- Quarterly: access review, tabletop, fair-housing-output
  review.
- Continuous: SIEM, content monitoring for fair-housing
  compliance.

## Contact

- [`residential-diligence@cyrenza.com`](mailto:residential-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
- [`fair-housing@cyrenza.com`](mailto:fair-housing@cyrenza.com)
