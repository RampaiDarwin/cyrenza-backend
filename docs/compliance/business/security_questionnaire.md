# Business Ops — Security Questionnaire Response Bundle

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

See [`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md)
for baseline. Business-ops-specific supplements follow.

## 1. SOX + ICFR supplements

**Q: Does Cyrenza support customer's SOX 404 + ICFR program?**

A: Yes. For customers whose auditor relies on Cyrenza for
ICFR-relevant controls, SOC 1 Type II Report available on
Enterprise tier.

**Q: What controls are in SOC 1 Type II scope for business-ops
customers?**

A: Typically include:

- Tenant isolation preventing cross-customer ICFR exposure.
- Access control for SOX-controlled workflow edits.
- Change management for platform-level SOX-relevant
  configuration.
- Audit log of every action on SOX-relevant data.
- Processing-integrity for analytical outputs feeding ICFR.

**Q: Does Cyrenza's SOX-narrative agent produce auditor-
ready documentation?**

A: Our SOX narrative agent produces documentation drafts
aligned with PCAOB AS 2201 + COSO 2013 framework. Auditor
review + sign-off is customer's responsibility; our
reviewer enforces consistency with framework language.

## 2. HR + employee privacy

**Q: How does Cyrenza handle employee PII + HR records?**

A: Platform baseline — encryption, tenant isolation, access
control. Plus:

- Enhanced access controls for HR-investigation data.
- Audit log of every HR-record access.
- CCPA / state-privacy-law compliance for employee consumer
  rights.
- GDPR compliance for EU employee data.
- Record-retention aligned with HR-records retention laws
  (typically 6-10 years depending on jurisdiction + record
  type).

**Q: Does Cyrenza integrate with HRIS (Workday, BambooHR,
ADP, etc.)?**

A: Yes. Connector credentials encrypted (Fernet default;
KMS envelope on Enterprise). Connector data tenant-isolated.

## 3. Vendor + third-party risk management

**Q: Does Cyrenza meet customer's TPRM vendor-onboarding
standards?**

A: Yes. SOC 2 + ISO 27001 + SIG / CAIQ responses available.
Tiered-vendor designation supported per customer policy.
Annual review + re-assessment.

**Q: Does Cyrenza's vendor-risk-assessment agent support
customer's TPRM program?**

A: Yes. Our vendor-risk agent produces vendor-assessment
documentation aligned with customer's tiering framework.
Assessment decisions + final-sign-off are customer's.

## 4. Internal audit coordination

**Q: Does Cyrenza support customer's internal audit
engagements?**

A: Yes. Internal-audit request-for-documents supported
via account team + dedicated internal-audit-coordinator
email. SOC 2 + SOC 1 reports available + interview /
walkthrough coordination offered.

**Q: Can customer's internal audit perform direct testing
of Cyrenza controls?**

A: Yes, via audit-rights per contract. Typical format —
review of SOC 2 + additional walkthrough interviews.
On-site audit available for Enterprise customers with
reasonable scope + cadence.

## 5. Corporate governance

**Q: Board + committee governance materials — how
protected?**

A: Platform baseline tenant isolation + encryption + access
control. Board pack workflows supported; cross-board /
cross-committee isolation available within tenant.

## 6. Procurement + spend data

**Q: Procurement data (vendor contracts, RFPs, pricing)
— how protected?**

A: Platform baseline. Vendor-confidentiality considerations
respected. Multi-vendor scenarios isolated.

## 7. Contact

- [`business-diligence@cyrenza.com`](mailto:business-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`internal-audit@cyrenza.com`](mailto:internal-audit@cyrenza.com)
