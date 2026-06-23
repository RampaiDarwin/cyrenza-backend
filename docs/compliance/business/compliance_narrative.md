# Business Ops — Compliance Narrative

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

## 1. Regulatory framework

### SOX + financial-reporting

- **Sarbanes-Oxley Act (SOX 2002):** Section 302 (CEO / CFO
  certification), Section 404 (internal control over
  financial reporting - ICFR), Section 906 (criminal
  penalties for false certifications).
- **PCAOB Auditing Standards (especially AS 2201):**
  Integrated audit of ICFR with financial statements.
- **COSO 2013 Internal Control - Integrated Framework:**
  Referenced by PCAOB.
- **COSO 2017 Enterprise Risk Management:** ERM framework.
- **SEC Rules + Regulations:** Public-company reporting
  (10-K, 10-Q, 8-K).

### HR + employment

- **Title VII, ADA, ADEA, FMLA, FLSA:** Federal employment
  law.
- **State equivalents:** State EEO, leave, wage-hour.
- **NLRA:** National Labor Relations Act.
- **OSHA:** Workplace safety.

### Privacy

- **GDPR / UK GDPR (EU employee data).**
- **CCPA + state-omnibus for employee consumer rights.**
- **HIPAA for employer-sponsored group health plans.**

### Third-party risk + vendor

- **OCC 2013-29:** Bank third-party risk management
  (for bank customers).
- **FFIEC IT Exam Handbook:** Third-party risk.
- **ISO 27036-2:** Information security for supplier
  relationships.
- **NIST 800-161:** Cybersecurity supply-chain risk.

### Industry + associations

- **IIA (Institute of Internal Auditors) Standards.**
- **ACFE (Association of Certified Fraud Examiners)
  standards.**
- **SHRM (Society for Human Resource Management)
  guidance.**

### International

- **UK Corporate Governance Code.**
- **Australian ASX Corporate Governance Principles.**
- **SOX-equivalent regulations globally (Japan J-SOX,
  China Enterprise Internal Control, etc.).**

### Assurance

- SOC 2 Type II (annual).
- SOC 1 Type II (Enterprise; ICFR-reliance).
- ISO 27001:2022.

## 2. Core control posture

### Tenant isolation + workflow scoping

- Postgres RLS on every tenant-scoped table.
- `entity_type='workflow'` for per-workflow scoping.

### Firm-knowledge auto-ingest ON

- Per T-AE P0.2, Business Ops tenants default to ON.
- Cross-workflow knowledge building.
- Admin opt-out.

### SOX narrative integrity

- Specialist reviewer for SOX narrative + audit memo.
- COSO + PCAOB framework language enforcement.
- Provenance markers for every control reference.

### HR data enhanced controls

- Access control to HR-investigation data.
- Enhanced audit log.
- Record-retention per HR-records law.

### Vendor-data isolation

- Multi-vendor scenarios isolated.
- Procurement-data protection.

## 3. SOX specifics

### Control-owner-role pattern

- Cyrenza's SOX-narrative agent uses roles, not individuals.
- Reviewer rejects artifacts with named-individual control
  owners.
- Supports sustainability + HR-system linkability.

### SOC 1 Type II for ICFR-reliance

- Available Enterprise tier.
- Control scope customer-specific.
- Annual attestation.

### Material-weakness vs significant-deficiency analysis

- Specialist reviewer applies AS 2201 framework to deficiency
  classification.
- Customer's management + auditor-concurrence drives final
  classification.
- Cyrenza's reviewer produces drafts; classification is
  customer's.

## 4. HR specifics

### Investigation-confidentiality

- Enhanced access controls for HR-investigation artifacts.
- Audit log of every access.
- Privilege-consideration if external counsel involved.

### Anti-retaliation

- HR-investigation workflow includes retaliation-prevention
  reminders + monitoring.

### CCPA / CPRA employee-rights

- California employees have consumer-rights (access, deletion,
  etc.) in CA employer context.
- Supported via CCPA endpoints + customer tooling.

## 5. Vendor + third-party risk

### TPRM program support

- Vendor-risk-assessment agent produces customer-usable
  documentation.
- Tiered-vendor classification support.
- Annual-review cadence.

### OCC 2013-29 (bank customers)

- Third-party risk management standard for banks.
- Cyrenza meets bank vendor-standards via SOC 2 + ISO
  + enhanced-diligence.

## 6. Corporate governance

### Board-pack integrity

- Board-pack workflows supported.
- Cross-board / cross-committee isolation.
- Record retention aligned with corporate-records law
  (typically permanent for corporate minutes).

### Audit-committee coordination

- Specific support for audit-committee deliverables.
- Integration with external-audit diligence.

## 7. Internal audit

### Audit-coordination support

- Internal-audit request-for-documents workflow.
- Walkthrough + interview availability.
- SOC 2 + SOC 1 + pen-test reports under NDA.

### Customer-audit rights

- Per contract, reasonable-audit rights.
- On-site available Enterprise tier.
- Remote audit standard.

## 8. EU AI Act posture

- Business-ops-B2B typically not high-risk.
- HR-decision-making could be high-risk under Annex III
  point 4.
- Transparency + Article 50 disclosures.

## 9. Representations + warranties

Standard Business Ops tier terms include:

- SOC 2 Type II + (Enterprise) SOC 1 Type II.
- SOX / ICFR awareness controls.
- HR-data enhanced controls.
- TPRM support.
- Subprocessor transparency + 30-day notice.
- Incident notification SLA.

## 10. Ongoing program

- Annual: SOC 2, SOC 1 (Enterprise), ISO 27001 surveillance,
  risk assessment, BCP test.
- Quarterly: access review, vendor re-assessment, tabletop.
- Continuous: SIEM, vulnerability scanning.

## Contact

- [`business-diligence@cyrenza.com`](mailto:business-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
- [`internal-audit@cyrenza.com`](mailto:internal-audit@cyrenza.com)
