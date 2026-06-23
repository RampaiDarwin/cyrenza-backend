# Insurance — Data Handling Commitment Letter

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

---

[Customer addressable]

Dear [Carrier / MGA / Broker CEO + GC + CISO],

This letter formalises Cyrenza Inc.'s data-handling commitments
for your insurance entity. Supplements MSA + DPA + BAA (if
applicable).

## 1. Role

Cyrenza is Data Processor (+ Business Associate where HIPAA
applies) for insurance content on the platform. Data Controller
for administrative account data.

## 2. Use of your data

Cyrenza uses your content SOLELY to:

- Provide the Cyrenza services.
- Maintain platform reliability + security.
- Respond to valid legal process.
- Bill per contract.

Cyrenza does NOT:

- Train AI models on customer content.
- Generate aggregated datasets for third-party sale.
- Prospect to your policyholders.

## 3. LLM provider terms

Primary providers (Anthropic, OpenAI, Google) contractually
committed (enterprise tier):

- No training on customer content.
- Limited retention (30-day abuse monitoring).
- Enterprise confidentiality.
- EU / UK residency available.

BYO-VPC inference available.

## 4. Insurance-specific scoping + isolation

- **Policy / Claim / Treaty scoping:** `entity_type='policy'`,
  `'claim'`, `'treaty'` for fine-grained data separation.
- **Firm-knowledge default OFF:** Insurance tenants default
  to firm-knowledge-auto-ingest OFF for MNPI-equivalent
  privacy of claim + policy + treaty content.
- **Tenant isolation:** Postgres RLS on every tenant-scoped
  table.

## 5. PHI handling (L&H tier — BAA customers)

For L&H + health-adjacent customers:

- HIPAA Business Associate Agreement executable.
- Encryption-verification for PHI at rest + in transit.
- Minimum-necessary access via RBAC.
- Audit-log preservation for 6+ years.
- Breach notification aligned with HIPAA Breach Notification
  Rule (60 days, HHS ≥500 affected, annual < 500).
- De-identification support for analytics use-cases.

## 6. NPI handling per GLBA Safeguards

- Encryption + tenant isolation + access control.
- Reg S-P-adjacent framework support.
- Breach-notification support for state + federal.

## 7. NAIC #670 + #673 support

- WISP alignment visible via SOC 2.
- Cybersecurity event notification within 72 hours of
  confirmed impact on customer data.
- Annual cybersecurity program certification available.

## 8. NY DFS 23 NYCRR Part 500 (NY-licensed)

- CISO-certified. Board-reporting. Annual cybersecurity
  certification. 6-year audit trail. Encryption of NPI.
  Incident response plan documented + tested. Third-party
  service provider policy.

## 9. Delegated-authority + carrier oversight

For MGA / TPA / broker customers:

- Principal carrier audit rights preserved.
- Cyrenza's SOC 2 Type II + ISO 27001 provided to principal
  carrier on request.
- Data-sharing + confidentiality commitments aligned with
  carrier's downstream obligations.

## 10. Claim + policyholder data

- Claim data + policyholder data receive same tenant-
  isolation + encryption as other customer content.
- No cross-customer exposure.
- No cross-entity exposure within a carrier unless
  explicitly configured.

## 11. Actuarial + solvency-input integrity

- Where Cyrenza outputs feed regulatory capital or rating-
  agency capital, SOC 1 Type II Report (Enterprise)
  supports auditor reliance.
- Methodology transparency through artifact provenance.
- Appointed-actuary sign-off remains customer
  responsibility.

## 12. Breach notification

- Tier-1 incident: 72-hour customer notification (often
  sooner).
- NAIC #673 + state cybersecurity event reporting support.
- HIPAA Breach Notification Rule support.
- Post-incident report within 30 days.

## 13. Subpoenas + regulator requests

- Prompt notification to customer's legal contact where
  legally permitted.
- Opportunity to challenge / narrow before response.
- Documented response.

## 14. Record retention

- Customer-configured retention.
- Regulatory-retention periods (NAIC book-and-record, state-
  specific, HIPAA 6-year) supported.
- Immutable / WORM storage available (Enterprise).

## 15. Subprocessors + residency

- Published subprocessor list.
- 30-day advance notice for material changes.
- EU / UK / US regional hosting.
- SCCs + UK IDTA for cross-border transfers.

## 16. Contract termination + export

- 30-day export window.
- Deletion certification.
- Formats: API + bulk archive.

## 17. Contact

- 24x7 incident: per contract.
- Security: [`security@cyrenza.com`](mailto:security@cyrenza.com)
- Privacy: [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
- Insurance diligence:
  [`insurance-diligence@cyrenza.com`](mailto:insurance-diligence@cyrenza.com)
- HIPAA + BAA:
  [`hipaa@cyrenza.com`](mailto:hipaa@cyrenza.com)
- Legal:
  [`legal@cyrenza.com`](mailto:legal@cyrenza.com)

Sincerely,

[CISO] + [GC], Cyrenza Inc.

---

Effective as of MSA + DPA + BAA execution. Material changes
with 30-day advance notice.
