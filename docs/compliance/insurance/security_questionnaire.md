# Insurance — Security Questionnaire Response Bundle

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

See [`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md)
for baseline SIG / CAIQ responses. This document supplements with
insurance-vertical specifics.

## 1. NAIC Model Regulation 670 alignment

**Q: Does Cyrenza's security program align with NAIC Insurance
Data Security Model Law (Model #670)?**

A: Yes. Our program includes:

- Written information security program (WISP).
- Risk assessment annually.
- Risk-management program (governance, policies, procedures,
  training, testing).
- Incident response plan + oversight.
- Board-level cybersecurity reporting.
- Third-party + service-provider oversight.
- Encryption controls for NPI at rest + in transit.
- Access-control + identity management.
- Security monitoring + vulnerability management.
- Audit trails.
- Secure development.
- Physical security (via GCP shared responsibility).

State-by-state variations supported (e.g., NY DFS Part 500
stricter requirements met for NY-licensed customers).

## 2. NAIC Model Regulation 673 (Cybersecurity Event Notification)

**Q: Does Cyrenza support customer's NAIC 673 obligations?**

A: Yes. Cyrenza does not notify state insurance commissioners
directly for customer-impacting events; customer owns
state-regulator notification. We provide forensic detail needed
for customer's 72-hour commissioner notification + support
customer's 3-business-day licensee/producer notifications.

## 3. NY DFS 23 NYCRR Part 500

**Q: Does Cyrenza support NY DFS Part 500 obligations?**

A: Yes, for NY-regulated customers. Our controls map to:

- §500.03 Cybersecurity Program — our WISP aligns.
- §500.04 Chief Information Security Officer — our CISO.
- §500.06 Audit Trail — audit logs + 6-year retention
  supported.
- §500.07 Access Privileges — RBAC + JIT + access reviews.
- §500.08 Application Security — secure SDLC documented.
- §500.09 Risk Assessment — annual.
- §500.10 Cybersecurity Personnel + Intelligence —
  dedicated security team + threat intel.
- §500.11 Third-Party Service Providers — vendor mgmt
  program.
- §500.12 Multi-Factor Authentication — MFA required.
- §500.13 Limitations on Data Retention — aligned with
  customer-controlled retention.
- §500.14 Training + Monitoring — annual training; SIEM.
- §500.15 Encryption — AES-256 at rest, TLS 1.2+ in
  transit.
- §500.16 Incident Response Plan — documented.
- §500.17 Notices to Superintendent — customer obligation;
  we support.
- §500.19 Exemptions — supported for smaller customers.

## 4. HIPAA Security + Privacy (L&H tier)

For L&H carriers, MGAs handling PHI, and other covered-entity
or business-associate customers:

- Cyrenza can execute Business Associate Agreements (BAA)
  on Enterprise tier.
- PHI-handling tenants receive:
  - Encryption-verification certificate.
  - Access-control certification (minimum-necessary
    principle).
  - Breach-notification workflow aligned with HIPAA
    Breach Notification Rule (60-day individual, 60-day
    HHS if ≥500 affected, annual if <500).
  - Risk assessment per 45 CFR §164.308(a)(1).

## 5. SOC 2 Type II — Insurance supplements

Baseline SOC 2 Type II report covers TSC (Security, Availability,
Confidentiality, Processing Integrity, Privacy). Insurance-
specific supplements include:

- Policy / claim / treaty scope validation.
- Claim-data integrity + availability.
- Actuarial-model-output integrity (processing integrity).
- Broker + producer data handling.
- TPA / MGA-specific controls where applicable.

## 6. MGA + TPA-specific

**Q: Can Cyrenza support a delegated-authority MGA's oversight
obligations by the principal carrier?**

A: Yes. Delegated-authority structures require the carrier to
maintain audit rights + oversight over the MGA's controls.
Cyrenza provides:

- Principal carrier audit rights per contract.
- SOC 2 Type II report available to carrier on request.
- Data-sharing + confidentiality commitments aligning with
  carrier's downstream obligations.

## 7. Reinsurance-specific

**Q: For reinsurance broker + reinsurance carrier use, does
Cyrenza support London + Bermuda + EU regulatory context?**

A: Yes:

- Data residency: EU-region + UK-region hosting available.
- Bermuda BMA posture: cooperation with BMA cyber
  expectations.
- UK PRA posture: FG21/3 cloud outsourcing guidance
  cooperation.
- London market integration: support for Lloyd's business +
  market-centric data flows.

## 8. Solvency II / NAIC RBC vendor considerations

- Cyrenza not a direct component of customer's solvency
  capital calculation.
- Where customer relies on Cyrenza for analytical outputs
  feeding regulatory capital, SOC 1 Type II attestation
  available (Enterprise tier).
- Rating-agency vendor questions supported.

## Contact

- [`insurance-diligence@cyrenza.com`](mailto:insurance-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- HIPAA BAA: [`hipaa@cyrenza.com`](mailto:hipaa@cyrenza.com)
