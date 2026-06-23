# Insurance — Incident Response Plan

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Insurance-vertical-scoped IR plan. Extends platform baseline with
NAIC + state-insurance-department + HIPAA-specific considerations.

## 1. Insurance-specific severity categories

- **PHI disclosure (HIPAA):** Tier P1. Triggers BA's
  notification to CE + 60-day HIPAA individual notification +
  HHS OCR notification (as applicable).
- **NPI disclosure (GLBA + NAIC #670):** Tier P1. Triggers
  NAIC #673 event notification to state insurance commissioner
  (typically 72 hours).
- **Cross-tenant disclosure:** Tier P1. Both customers
  notified within 72 hours.
- **Policy / claim / treaty scoping breach:** Tier P1 or P2
  depending on data exposed.
- **Actuarial-output integrity failure:** Tier P2. If feeds
  regulatory capital, customer's auditor + appointed-actuary
  notification supported.
- **MGA / carrier-delegation exposure:** Tier P1. Principal
  carrier notified in parallel with MGA.

## 2. Regulator coordination

### NAIC Model #673 (Cybersecurity Event Notification)

- Customer's obligation to notify state insurance
  commissioner (typically 72 hours).
- Cyrenza provides forensic detail needed for customer's
  notification.
- State-by-state variation supported.

### State insurance departments

- Every state regulates + expects notification per its
  variation of NAIC #670/#673.
- State-market-conduct examiners review cyber-incident
  history.

### NY DFS (NY-licensed)

- Part 500 §500.17 notice to superintendent:
  customer-obligation; we support.

### HIPAA (L&H)

- HIPAA Breach Notification Rule triggers:
  - Individual notification within 60 days of discovery.
  - HHS OCR notification within 60 days (≥500 affected) or
    annual (<500 affected).
  - Media notification (≥500 affected in a state / jurisdiction).
- Customer's obligation; we support with forensic detail.
- Business-associate obligations flow through BAA.

### Federal

- FTC if consumer deceptive practices or affecting
  individuals.
- DOJ / FBI if national-security or criminal element.

## 3. Response phases

See shared baseline IR plan. Insurance-specific additions:

### Phase 0 — Detection + triage

- Automated + user-reported detection.
- Classification — is PHI involved? NPI? What state
  jurisdictions + what volumes?

### Phase 1 — Containment

- Standard containment.
- For PHI events, BAA terms activate; CE must be notified
  "without unreasonable delay."

### Phase 2 — Investigation

- Forensic detail needed for NAIC #673 notification
  (event description, systems involved, data categories +
  volumes, response actions).
- Preserve audit trails for 6+ years post-incident.

### Phase 3 — Notification

- Customer notification within 72 hours.
- Support customer's NAIC + state commissioner + HIPAA
  HHS notifications.
- Support customer's individual notifications (with
  templates if requested).

### Phase 4 — Post-incident

- Post-incident report within 30 days.
- NAIC-regulator follow-up support.
- Board + executive briefing.

## 4. MGA / TPA / carrier coordination

- For MGA / TPA customers: principal carrier notified in
  parallel with MGA.
- Carrier-level escalation path documented.
- BAA flows preserved.

## 5. Customer IR contacts

- Primary incident: typically CISO.
- Legal: GC or compliance head (NAIC + HIPAA notification).
- Claims + actuarial: for claim / actuarial integrity
  events.
- Principal carrier: for MGA / TPA customers.
- Chief Compliance Officer: for state-commissioner
  coordination.

## 6. Runbooks (not public)

- PHI disclosure response.
- NPI disclosure response.
- NAIC #673 notification-support.
- HIPAA Breach Notification Rule workflow.
- Carrier-oversight escalation for MGA.

## 7. Testing

- Quarterly tabletops (including NAIC #673 + HIPAA breach-
  response scenarios).
- Annual full DR test.
- HIPAA Security Rule risk assessment annual.

## 8. Contact

- 24x7 incident: per contract.
- Security: [`security@cyrenza.com`](mailto:security@cyrenza.com)
- Insurance IR:
  [`insurance-ir@cyrenza.com`](mailto:insurance-ir@cyrenza.com)
- HIPAA IR: [`hipaa-ir@cyrenza.com`](mailto:hipaa-ir@cyrenza.com)
