# Residential — Incident Response Plan

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Residential IR plan. Extends platform baseline with consumer-PII
+ mortgage-NPI + MLS + state real estate commission considerations.

## 1. Residential-specific severity categories

- **GLBA NPI disclosure (mortgage data):** Tier P1. State
  breach-notification + CFPB + GLBA notifications.
- **Consumer PII disclosure (buyer / seller):** Tier P1.
  CCPA / state-omnibus + state breach-notification.
- **MLS-data misuse / display violation:** Tier P2. MLS
  license + association rules.
- **Fair-housing-violation output (AI-generated):** Tier P2.
  Customer's fair-housing compliance program notified;
  remediation + retraining.
- **Cross-tenant disclosure:** Tier P1. Both customers
  notified within 72 hours.

## 2. Notification coordination

### State breach-notification laws

- Consumer-PII breach triggers state-law notification
  (customer's obligation).
- Cyrenza supports with forensic detail.

### GLBA Safeguards Rule

- Mortgage / NPI breach: GLBA notification + state real
  estate + mortgage-licensing + CFPB obligations.
- Customer drives; Cyrenza supports.

### CCPA / CPRA

- Individual-PI exposure: supervisory authority notification.
- CA Attorney General notification for >500 CA residents.

### CFPB

- Not a direct regulator of Cyrenza. Customer's settlement-
  service provider obligations to CFPB (if applicable).

### State real estate commission

- Typically not directly reporting obligated by SaaS vendor
  events unless customer's licensed real estate practice
  affected.
- Customer handles.

### MLS licensing

- MLS-data exposure triggers MLS license-provider notification
  by customer.
- Cyrenza supports with forensic detail.

## 3. Fair-housing incident handling

Special category: AI-generated output containing fair-housing-
violating language.

- Immediate content-quarantine.
- Reviewer + prompt-engineering investigation.
- Customer notification with recommendation.
- Process improvement to prevent recurrence.
- Quarterly fair-housing-output review (proactive, not
  reactive).

## 4. Customer contacts

- Primary incident: brokerage owner / IT operations head.
- Legal + compliance: for NPI / consumer-rights incidents.
- Fair-housing officer: for fair-housing-related incidents.
- MLS compliance coordinator: for MLS license matters.

## 5. Tabletops

- Consumer-PII disclosure.
- Mortgage-NPI disclosure.
- MLS-license violation scenario.
- Fair-housing-violating output scenario.
- Cross-tenant exposure.

## 6. Contact

- 24x7 incident: per contract.
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- Residential IR:
  [`residential-ir@cyrenza.com`](mailto:residential-ir@cyrenza.com)
- Fair-housing IR:
  [`fair-housing@cyrenza.com`](mailto:fair-housing@cyrenza.com)
