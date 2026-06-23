# Legal — Incident Response Plan

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Legal-vertical-scoped incident-response plan. Extends the
platform-baseline IR plan with law-firm-specific considerations —
bar-reporting triggers, state AG + regulator notification for
client-data events, + coordination with the firm's ethics counsel.

## 1. Severity classification

| Tier | Description | Examples | Customer notification SLA |
|---|---|---|---|
| P1 (Critical) | Confirmed unauthorised access to customer content; significant availability outage > 4h | Data breach, ransomware, privilege-preservation failure | 72 hours from confirmation (often sooner) |
| P2 (High) | Potential unauthorised access; partial outage; ethical-wall breach | Misconfiguration creating cross-tenant risk, partial outage, wall-bypass | 5 business days |
| P3 (Medium) | Service degradation; operational issue with low customer impact | Performance degradation, non-critical feature failure | Next status report |
| P4 (Low) | Internal or infrastructure; no customer impact | Failed backup, monitoring gap | Not directly notified; visible on status page |

## 2. Legal-vertical-specific incident categories

Beyond platform categories, these categories have elevated
handling:

- **Cross-matter disclosure via wall-bypass.** If a technical
  fault enabled side-A user to access side-B entity content:
  Tier P1. Immediate wall-enforcement review + audit-trail
  preservation for forensic review. Firm + counsel
  notification within 24 hours. Explicit ethical-wall-integrity
  summary in post-incident report.
- **Cross-tenant disclosure.** Any incident where Firm A's
  content is visible to Firm B: Tier P1. Immediate rollback +
  forensic investigation. Both firms notified within 72 hours.
- **Privilege-preservation concern.** Incident that could be
  used to argue waiver of attorney-client privilege or work-
  product protection: Tier P1. Firm's ethics counsel is brought
  into Cyrenza's post-incident analysis to preserve the firm's
  defensibility argument.
- **Provider-side incident affecting customer content.** LLM
  provider incident (Anthropic / OpenAI / Google) materially
  affecting tenant content: Tier P2 minimum. Firm notified +
  Cyrenza engages with provider IR.
- **Compelled disclosure (subpoena / warrant).** Receipt of
  legal process for customer content: treated as incident-
  adjacent. Firm legal contact notified within 24 hours where
  legally permitted.

## 3. Response phases

### Phase 0 — Detection + triage (minutes to hours)

- Automated detection via SIEM, anomaly-detection, log-analysis,
  or customer / staff report.
- On-call engineer triages severity + confirms incident category.
- Incident commander assigned (Head of Platform, CISO, or
  delegate based on severity).
- Tier-1 triggers immediate incident-response team activation.

### Phase 1 — Containment (hours)

- Immediate containment actions to stop ongoing damage —
  credential revocation, service isolation, configuration
  rollback, rate limiting.
- Forensic-preservation mode activated — audit logs +
  system state preserved for later analysis.
- Decision whether to use break-glass access for deeper
  investigation.

### Phase 2 — Investigation + eradication (hours to days)

- Full root-cause investigation.
- Scope determination — which tenants, which users, which
  content categories, what was accessed / modified / exfiltrated.
- Remediation — patching, reconfiguration, policy tightening.
- Customer evidence gathering for notifications.

### Phase 3 — Notification (per SLA)

- Customer notification (see Section 4).
- Regulator notification where required (see Section 5).
- Partner / subprocessor coordination.

### Phase 4 — Post-incident (30 days)

- Post-incident report to affected customers within 30 days.
- Board + executive briefing.
- Process improvements + control hardening.
- Updated training materials + runbooks.

## 4. Customer notification

### Tier P1 content

Initial notification (within 72 hours):

- Incident ID + timestamp.
- Nature of incident (what happened).
- Scope (which tenants, which data categories).
- Response actions initiated.
- Next communication cadence.
- Incident-commander contact for firm's follow-up questions.

Follow-up communications (every 24 hours until resolved):

- Incident status.
- Additional scope discoveries (if any).
- Remediation progress.
- Customer action items (if any).

Post-incident report (within 30 days):

- Full root cause.
- Complete scope (including what was NOT affected).
- Customer-specific forensic detail.
- Remediation complete.
- Process improvements.
- Coordination support for customer's regulator reporting.

### Tier P2 content

Initial notification (within 5 business days):

- Nature + scope.
- Response actions.
- Expected timeline to resolution.

Post-incident summary (within 30 days).

## 5. Regulator + bar-reporting coordination

Cyrenza supports — but does not substitute for — the firm's
obligation to notify regulators + bar associations.

### State breach-notification laws

- Every state has a breach-notification law triggered by
  unauthorised access to personal information.
- Triggering event, notification timeline, + content
  requirements vary by state.
- Cyrenza provides the forensic detail needed for the firm
  to prepare its own notifications.
- Firm's own counsel determines materiality + files
  notifications.

### Bar association ethics reporting

- Firms in most jurisdictions have no hard obligation to
  report technology-vendor incidents to their state bar
  unless the incident constitutes a Model Rule 8.3
  reporting obligation (other lawyer's violation) or a
  firm's own Rule 1.6 failure.
- Cyrenza will provide documentation supporting firm's
  decision-making + firm's own ethics counsel drives
  reporting decisions.

### Federal sector-specific

- **DOJ / FBI:** If incident involves nation-state actor or
  criminal activity, Cyrenza will coordinate with federal
  law enforcement + inform affected firms of that coordination
  as legally permitted.
- **HHS OCR:** If incident involves firm's handling of PHI
  (firm as business associate of healthcare covered entity),
  HHS OCR breach-notification obligations apply — firm as
  business associate has direct obligation.

### GDPR

- EU-originated content breach: 72-hour regulator
  notification by controller. Firm (as controller) notifies
  their supervisory authority; Cyrenza (as processor) notifies
  firm without undue delay.

## 6. Law firm contact integration

Each law-firm customer designates:

- **Primary incident contact** — usually firm CISO or CIO.
- **Legal contact** — typically General Counsel or Practice
  Group Leader. Separate address for legal process receipt.
- **Privilege-review contact** — if firm wishes to coordinate
  privilege-review on post-incident documentation.
- **Ethics-counsel contact** — optional; for firms wanting
  ethics-counsel coordination on bar-reporting decisions.

## 7. Runbooks

Detailed runbooks (not public) cover:

- Ethical-wall-breach response.
- Cross-tenant-disclosure response.
- Provider-side-incident response (Anthropic / OpenAI / Google).
- Credential-compromise response.
- DDoS / availability-incident response.
- Ransomware / destructive-malware response.
- Insider-threat response.
- Subpoena / compelled-disclosure response.

Runbook-summary available to customer security contacts on
request.

## 8. Testing + exercises

- **Tabletop exercises:** Quarterly, including legal-vertical-
  specific scenarios (wall-bypass, cross-tenant, privilege-
  preservation).
- **Partial system tests:** Semi-annual.
- **Full DR exercise:** Annual.
- **Lessons-learned:** Incorporated into runbooks + training.

## 9. Contact

- 24x7 incident hotline: per engagement contract
- Security: [`security@cyrenza.com`](mailto:security@cyrenza.com)
- Legal: [`legal@cyrenza.com`](mailto:legal@cyrenza.com)
- Incident coordination for law firms:
  [`legal-ir@cyrenza.com`](mailto:legal-ir@cyrenza.com)
