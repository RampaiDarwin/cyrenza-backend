# Finance — Incident Response Plan

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Finance-vertical-scoped IR plan. Extends the platform-baseline IR
plan with finance-specific regulatory-notification + Chinese-wall
+ MNPI considerations.

## 1. Severity classification

(See [`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md)
for baseline tiers.)

Finance-specific elevated categories:

- **MNPI leakage / Chinese-wall breach:** Tier P1. Immediate
  containment + forensic preservation. Firm + legal +
  compliance notification within 24 hours.
- **Cross-deal disclosure:** Tier P1. Same response as Chinese-
  wall breach.
- **Cross-tenant disclosure:** Tier P1. Both firms notified
  within 72 hours.
- **Reg S-P NPI disclosure:** Tier P1 if NPI leaked; Tier P2 if
  potential. Supports customer's Reg S-P notification decision.
- **Trading-platform-adjacent outage:** Tier P1 if trading
  decisions impacted; Tier P2 for non-trading outages. DORA
  reporting for EU customers.
- **Provider-side incident affecting customer content:**
  Tier P2 minimum. Firm + regulators as applicable.
- **Compelled disclosure (subpoena / SEC / FINRA /
  regulatory):** Incident-adjacent. Firm legal notified within
  24 hours where permitted.

## 2. Customer notification

(Baseline per shared IR. Finance-specific content in notification:)

### Tier P1 initial notification (72 hours)

- Incident ID + timestamp.
- Nature (cross-deal / MNPI / cross-tenant / provider / other).
- Scope (tenants, users, deals affected, data categories).
- Reg S-P + state-breach + SEC / FINRA implications.
- Response actions initiated.
- Firm action items (if any).
- Follow-up cadence.

### Follow-up (every 24 hours)

- Status.
- Scope changes.
- Reg S-P customer-notification timing (if NPI).
- Post-incident report timing.

### Post-incident (30 days)

- Root cause + complete scope.
- Forensic detail.
- Remediation.
- Process improvements.
- Support for firm's own regulator-notification drafts.
- DORA-compliant report for EU-regulated customers.

## 3. Regulator coordination

### SEC + FINRA

- Cyrenza does not notify SEC / FINRA directly about
  customer-impacting events; customer owns their SRO / SEC
  notification.
- We provide forensic detail needed for the customer's
  own disclosure.
- SEC Division of Examinations exam responses supported if
  requested.
- FINRA member firms' Rule 4530 reporting obligations are
  firm's; we support documentation.

### State breach notification

- Every state has a breach-notification law triggered by
  unauthorised access to personal information.
- We provide forensic detail the firm needs for state
  notifications.
- Firm's counsel determines materiality + files.

### Federal banking regulators (for bank customers)

- OCC, FRB, FDIC oversight applies to bank customers; their
  own disclosure obligations are theirs.
- We support diligence with incident documentation.

### DORA (EU regulated customers)

- DORA major-ICT-related-incident reporting: customer-
  obligation but we provide the forensic detail for the
  customer's report + support alignment with RTS technical
  standards.
- Significant cyber-threat notifications: we flag +
  document.

## 4. MNPI + Chinese-wall breach response

### Specific response workflow

1. **Detection:** Automated detection via wall-enforcement
   logs, or customer / staff report.
2. **Containment:** Immediate wall-enforcement re-verification.
   Affected users' access reviewed. Audit-log preserved.
3. **Forensic:** Scope determination — which deal(s), which
   users, what content was accessed.
4. **Notification:** Firm CCO + GC notified within 24 hours.
5. **Remediation:** Technical fix (if wall-bypass was
   technical); policy + access update (if user-error or
   configuration-error).
6. **Post-incident:** Formal post-mortem + sharing with
   firm's ethics + compliance teams. Ethical-wall-audit
   certificate re-issued if material.

### What the firm typically must report

- MNPI misuse: potentially reportable to SEC + FINRA.
- Chinese-wall breach: firm's own compliance-committee
  escalation.
- Trading-related implications: firm's compliance review.

## 5. Customer IR contacts

Each customer designates:

- **Primary incident contact:** Typically CISO or IT
  operations head.
- **Legal contact:** GC or compliance head for legal
  process + MNPI-related incidents.
- **Compliance-officer contact:** Dedicated for MNPI /
  Chinese-wall-related incidents.
- **DORA-coordination contact:** For EU-regulated
  customers.

## 6. Exercises + testing

- Tabletop exercises quarterly (including Chinese-wall-
  breach + cross-deal scenarios).
- Annual DORA operational-resilience-testing exercise for
  EU-regulated customers.
- Quarterly customer-side IR-coordination practice calls
  if requested.

## 7. Contact

- 24x7 incident: per contract.
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`legal@cyrenza.com`](mailto:legal@cyrenza.com)
- Finance IR:
  [`finance-ir@cyrenza.com`](mailto:finance-ir@cyrenza.com)
- DORA coordination:
  [`dora-compliance@cyrenza.com`](mailto:dora-compliance@cyrenza.com)
