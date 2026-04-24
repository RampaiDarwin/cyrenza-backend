# Finance — Security Questionnaire Response Bundle

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Pre-filled responses to the security questionnaires + vendor-
diligence templates common across U.S. financial-services
customers.

## 1. Common questionnaires

Refer to [`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md)
for baseline SIG Lite / CAIQ responses. This section covers
finance-industry supplements.

## 2. AITEC — Shared Assessments finance supplement

### Regulatory scope

- **Is Cyrenza regulated?** No. Cyrenza is a SaaS provider
  + is not itself a broker-dealer, investment adviser,
  bank, or other regulated financial-services entity.
- **Does Cyrenza serve regulated customers?** Yes — broker-
  dealers, registered investment advisers, private funds,
  public funds, banks, credit funds.
- **Critical-vendor designation:** Cyrenza can be designated
  critical vendor per customer's internal policies + will
  support enhanced diligence + audit rights.

### Cyber governance

- Board-level cybersecurity oversight via audit committee
  quarterly review.
- CISO reports to CEO; dotted line to Board.
- Annual board education on cyber posture.
- Documented cyber strategy aligned with NIST CSF.

### Third-party + vendor management

- Tiered vendor assessment (tier-1 for processors handling
  customer content — annual SOC 2 review + DPA).
- Subprocessor list published; 30-day notice for material
  changes.
- Customer right to reasonable-audit or rely on SOC 2 /
  ISO 27001.

### Access control + privileged-access management

- SAML SSO + MFA required for workforce + customer admins.
- JIT provisioning for production access.
- Session recording for privileged access.
- Quarterly access reviews for privileged roles.

### Data-loss prevention + content-level controls

- Tenant isolation via Postgres RLS — content cannot cross
  tenant boundaries.
- Chinese-wall enforcement at entity level (`WallRow`).
- Audit-log of every data-access event.
- Break-glass access to customer data requires CISO + GC
  joint approval + post-hoc audit.

### Incident management

- 24x7 IR. 72-hour customer notification for confirmed
  Tier-1 events.
- Regulator-coordination support for Reg S-P + state-
  breach notifications.
- Documented post-incident report within 30 days.

## 3. FINRA cyber questionnaire supplement

FINRA's cybersecurity focus areas (2023-2024 priorities +
Notice 21-18 + 2018 Report on Selected Cybersecurity
Practices):

### Vendor management per FINRA

**Q: Does Cyrenza's posture support FINRA Rule 3110
supervisory requirements on vendor management?**

A: Yes. Our SOC 2 + ISO 27001 programs provide
independent attestation. Tiered vendor model applies to
our own processors. Critical-vendor designation + enhanced
diligence available.

**Q: How does Cyrenza handle MNPI?**

A: Cyrenza supports Chinese-wall enforcement via
`WallRow` two-sided exclusion (same mechanism as ethical
walls). MNPI can be scoped to a deal (`entity_type='deal'`)
+ wall-enforced so that public-side users cannot retrieve
private-side content. Audit logs capture every wall-
relevant retrieval.

**Q: What happens if a broker-dealer employee moves from
IB to Research?**

A: Role + wall configuration updated by admin. Historical
deal scope remains enforced (user remains on side-A of
existing wall despite role-change). Admin can
affirmatively update wall for transition.

### Phishing + social-engineering

- Workforce security training annually.
- Phishing simulations quarterly.
- Email + Slack protections including DMARC, anti-phishing,
  content-filtering.

### Encryption + data protection

- AES-256 at rest. TLS 1.2+ in transit.
- KMS-managed keys. BYOK available on Enterprise tier.
- Tenant isolation via RLS.

### Identity management

- SSO + MFA as baseline. Enterprise customers can
  additionally enforce device + location-based policies.

### Cloud-service oversight

- GCP primary; AWS available Enterprise tier.
- GCP shared-responsibility model + our additional
  customer-facing commitments.
- No un-encrypted customer data at rest in our
  infrastructure or provider infrastructure.

## 4. SEC Division of Examinations risk-alert supplements

SEC Examinations Priorities 2023-2024 emphasises:

- **Cybersecurity:** Governance, vendor management,
  credential management, insider threat. Our program
  addresses each.
- **Regulation S-P + S-ID:** Privacy + identity theft.
  Our DPA + incident response plan support customers'
  Reg S-P notification obligations.
- **Investment adviser operational resilience:**
  Adviser-specific resilience expectations. Our
  multi-region + DR program align with the guidance.
- **Private funds + specialist concerns:** Custody,
  performance, fee disclosure. Our analytical agents
  support — not substitute for — advisers' own
  diligence.

## 5. Chinese-wall + MNPI handling supplement

### How the technology-level wall works

- Two-sided wall model:
  - Wall identifies entity-IDs (deals) on side-A
    vs side-B, + user-IDs on each side.
  - Retrieval + recall operations filter excluded
    entity content.
  - Users on neither side receive no wall-derived
    restriction.
  - Unscoped content (no deal-ID) is not wall-
    blocked.

### What counts as a deal

- Live IB transaction with assigned deal team.
- Restructuring engagement.
- Research-coverage subject (for sell-side research walls).
- PE diligence process.
- Private placement.

### Admin responsibilities

- Configure wall at matter / deal / engagement start.
- Maintain wall until deal-close / engagement-end (or
  longer per firm policy).
- Update wall on personnel change.
- Ensure on-side-A / on-side-B user roster is complete.

### Technology-level audit

- Every wall-relevant retrieval logged.
- Quarterly customer-side audit review.
- Annual Cyrenza-side wall-enforcement audit (certificate
  available under NDA).

## 6. SOC 1 Type II availability

**Q: Is Cyrenza SOC 1 Type II reporting available?**

A: Yes, on Enterprise tier. Where customer's auditor
relies on Cyrenza for ICFR-relevant services (e.g., deal-
pipeline controls, MNPI-handling controls, specific
analytical-output reliance), we provide a SOC 1 Type II
report refreshed annually.

## 7. DORA compliance (EU-regulated customers)

**Q: Does Cyrenza support customer's DORA ICT-third-party-
risk-management obligations?**

A: Yes. We support:

- Register of ICT services + their providers.
- Contractual provisions per DORA Article 30 (reporting,
  sub-outsourcing, exit, audit rights).
- Incident reporting aligned with customer's DORA
  obligations.
- Operational-resilience testing at Cyrenza's own
  platform level.
- Designated DORA contact:
  [`dora-compliance@cyrenza.com`](mailto:dora-compliance@cyrenza.com).

## Contact

- [`finance-diligence@cyrenza.com`](mailto:finance-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- SOC 1 + SOC 2 reports under NDA:
  [`compliance@cyrenza.com`](mailto:compliance@cyrenza.com)
