# Insurance — Compliance Narrative

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

## 1. Regulatory framework

### U.S. state regulation

- **NAIC Model #670 (Insurance Data Security Model Law):**
  Adopted (with variations) by 25+ states. Information-security
  program standard.
- **NAIC Model #673 (Insurance Data Security Model Law /
  Cybersecurity Event Notification):** Event-notification
  standard (typically 72 hours to commissioner).
- **NY DFS 23 NYCRR Part 500:** Cybersecurity regulation for
  NY-licensed financial-services, including many insurers.
  Most-stringent state requirement.
- **Other state variations:** SC, OH, MI, MS, RI, AL, LA, IA,
  others have analogous requirements. State DOI market-
  conduct examinations review cyber.

### Federal + specialty

- **HIPAA Security + Privacy + Breach Notification Rules:**
  L&H lines + health-related P&C. Covered entity (CE) or
  business associate (BA) analysis per line.
- **GLBA Safeguards Rule:** Insurance is financial institution
  under GLBA; Safeguards Rule applies to NPI handling.
- **Fair Credit Reporting Act (FCRA):** Where insurance pulls
  credit or uses credit-based insurance scoring.
- **MLCA (Medicare Loss Ratio):** For health insurers.
- **McCarran-Ferguson Act:** State-based regulation primacy.

### International

- **Solvency II (EU):** EU insurer capital + operational
  requirements; vendor diligence per DORA.
- **DORA:** Insurance entities + vendors.
- **UK PRA + FCA:** FG21/3 cloud outsourcing + operational
  resilience.
- **Bermuda BMA:** BMA cyber risk code for regulated entities.
- **GDPR:** Where EU data subjects.

### Rating-agency / solvency

- **A.M. Best BCAR:** Vendor-risk factors considered in
  BCAR scoring.
- **S&P capital adequacy:** Similar.
- **Moody's + Fitch:** Ditto.

### Specialty areas

- **Reinsurance:** Treaties, retro, ILS, Bermuda, London.
- **MGAs / MGUs / programs:** Delegated-authority relationships;
  carrier oversight required.
- **TPAs:** Third-party administration of claims / billing.
- **Brokers + agents:** Producer licensing, ACORD, commission.

## 2. Core controls mapped to insurance obligations

### NAIC #670 compliance

| NAIC 670 requirement | Cyrenza support |
|---|---|
| Written Information Security Program (WISP) | Documented WISP covering all required elements |
| Risk Assessment | Annual; covers threats to NPI + operational risks |
| Risk-Management Program | Formal program with named CISO + DPO |
| Incident Response Plan | Documented + tested |
| Oversight by Board of Directors | Quarterly board cyber reports |
| Oversight of Third Parties | Vendor-management program + SOC 2 reviews |
| Training + Awareness | Annual workforce training + role-specific |
| Testing | Penetration testing, tabletops, DR exercises |
| Security of Electronic NPI | AES-256 at rest, TLS 1.2+ in transit, tenant isolation |
| Audit Trails | Per-row audit via `ActivityLogRow` + `ToolInvocationAuditRow`, 7-year retention |

### NY DFS Part 500 compliance

Full mapping of §500.03 through §500.19 in
[`security_questionnaire.md`](security_questionnaire.md). Key
features:

- CISO + Board reporting.
- MFA required.
- 6-year audit trail (supported).
- Encryption of NPI.
- Incident response plan.
- Annual cybersecurity-program certification.
- Third-party service provider policy.

### HIPAA Security + Privacy (L&H tier)

- Encryption (addressable) — implemented.
- Access controls — RBAC + JIT + audit.
- Audit controls — per-row logging.
- Integrity — data integrity controls.
- Transmission security — TLS 1.2+.
- Risk assessment — annual.
- Workforce training — annual.
- Incident response — documented.
- Data-disposal procedures — documented.
- Contingency plan — BCP + DRP.
- BAA executable for business-associate relationships.

### GLBA Safeguards

- Risk assessment.
- Information security program.
- Employee training.
- Service-provider oversight (carrier + its vendors).
- Secure design in products.
- Testing + monitoring.
- Incident response.

## 3. Line-of-business considerations

### Property + Casualty

- Claim data including injury reports, repair estimates,
  police reports.
- Not-typically-PHI unless health-related (workers comp,
  no-fault auto).
- Scoping: `entity_type='policy'` + `'claim'`.

### Life + Health

- PHI handling is central. HIPAA BAA required.
- Enhanced encryption + audit controls.
- Minimum-necessary access principle enforced via RBAC.
- Deid + pseudonym support where appropriate.

### Reinsurance

- Treaty-level scoping: `entity_type='treaty'`.
- Retrocession considerations.
- Cross-border + cross-jurisdiction regulatory alignment.

### MGA / MGU / TPA

- Delegated-authority relationships: carrier retains
  overall responsibility.
- Audit rights + oversight support.
- SOC 2 Type II report to carrier.

### Brokers + producer

- Commission + compensation data.
- Producer-license-status tracking.
- State-by-state rules.

## 4. Solvency + capital-model considerations

- Cyrenza is not a direct component of customer's RBC or
  Solvency II capital calculation.
- Where Cyrenza outputs feed regulatory capital (e.g.,
  cat-model commentary feeding AIR / RMS output used in
  capital), SOC 1 Type II Report supports ICFR-style
  reliance.
- Appointed Actuary sign-off is customer's responsibility;
  Cyrenza supports with transparent methodology + reviewer
  architecture.

## 5. EU AI Act posture

- Insurance underwriting (certain contexts) categorised as
  high-risk under Annex III point 5(c) (risk assessment +
  pricing of natural persons) for L&H.
- Technical documentation + conformity assessment available
  for high-risk deployments.
- Article 50 AI-interaction disclosures.
- Human oversight architecture.

## 6. Rating-agency considerations

- A.M. Best + S&P + Moody's + Fitch vendor diligence:
  annual SOC 2 + ISO 27001 audit materials available.
- DORA-compliance attestation for EU-regulated customers.
- Critical-vendor designation supported.

## 7. Representations + warranties

Cyrenza's insurance-tier terms include:

- NAIC #670 alignment.
- NAIC #673 notification-support.
- NY DFS Part 500 alignment (for NY-licensed customers).
- HIPAA BAA (L&H tier).
- SOC 1 + SOC 2 Type II (Enterprise tier).
- 30-day subprocessor-change notice.
- Incident notification SLA.
- Carrier audit rights for MGA / TPA customers.

## 8. Ongoing program

- Annual: risk assessment, SOC 2 Type II, HIPAA risk
  assessment (L&H), ISO surveillance, BCP test.
- Semi-annual: pen test.
- Quarterly: access review, vendor assessment, tabletop
  exercise.
- Continuous: SIEM, vulnerability scanning, patch mgmt.

## Contact

- [`insurance-diligence@cyrenza.com`](mailto:insurance-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
- HIPAA BAA: [`hipaa@cyrenza.com`](mailto:hipaa@cyrenza.com)
