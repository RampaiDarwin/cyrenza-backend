# Finance — Compliance Narrative

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

## 1. Regulatory framework

### U.S. broker-dealer + investment-adviser

- **FINRA Rule 3110 (Supervision):** Broker-dealers must
  supervise activities including vendor use. Cyrenza's
  controls + attestations support supervisory diligence.
- **FINRA Rule 2010 (Standards of Commercial Honor):**
  General standard of commercial honor + just-and-equitable
  trade practices. Applies to how firms use vendor technology.
- **FINRA Rule 2111 (Suitability) + 2010 (Business
  Conduct):** Agent outputs that touch customer-facing
  recommendations remain the firm's + RR's responsibility
  — agents support diligence, not substitute.
- **FINRA Notice 21-18 (Cyber):** Guidance on remote-
  workforce cyber, cloud-vendor governance, MFA, privileged-
  access management. Cyrenza designed to these.
- **FINRA 2018 Report on Selected Cybersecurity Practices:**
  Reference framework for reasonableness-evaluation.

### SEC — Investment Advisers

- **Advisers Act Rule 206(4)-7 (Compliance Program):**
  Advisers must have written policies + procedures + annual
  review. Cyrenza as vendor supports policies; does not
  replace adviser's compliance program.
- **Regulation S-P (Privacy):** Advisers + broker-dealers
  must protect nonpublic personal information. Cyrenza's
  encryption + tenant isolation support Reg S-P compliance.
- **Regulation S-ID (Identity Theft):** Red-flags rule.
  Cyrenza's fraud-detection + anomaly monitoring support
  detection.
- **Book-and-record requirements (17a-4 / 204-2):**
  Record-retention obligations. Cyrenza supports customer-
  controlled retention aligned with Rule 17a-4(b)(4) (3
  years, first 2 in easily-accessible place).

### MNPI + Chinese walls

- **Insider Trading Prohibition (Exchange Act Rule 10b-5 +
  Section 14(e)):** MNPI misuse is federal securities
  fraud. Firms maintain Chinese walls to prevent MNPI
  leakage across business lines.
- **SEC Rule 10b5-1 plans:** Plan-holder insiders have
  specific trading rules; vendor systems handling plans
  must support integrity.
- **ITSA (Insider Trading Sanctions Act):** Private + SEC
  enforcement for MNPI misuse.

### Bank-regulated customers

- **OCC Bulletin 2013-29 (Third-Party Risk Management):**
  Banks performing vendor diligence against federal bank
  supervisors' expectations.
- **FFIEC IT Examination Handbook:** Comprehensive
  framework; our controls align with Information Security +
  Business Continuity Planning booklets.
- **FRB / FDIC / OCC Joint Statement on Risk Management
  (2023):** Emphasises risk-based approach; our tiered
  controls support this.

### EU + UK

- **MiFID II + MiFIR:** EU financial-firm organisational +
  conduct requirements. Cyrenza supports customer record-
  retention + transaction-reporting diligence.
- **DORA (Digital Operational Resilience Act):** Effective
  January 2025. ICT third-party-risk requirements. Cyrenza
  supports customer DORA diligence + inclusion in ICT-
  service register.
- **UK SMCR (Senior Managers + Certification Regime):**
  Senior managers at UK regulated firms owe personal
  obligations. Cyrenza's attestations support SMCR-holder
  diligence.
- **FCA finalised Rule 2023/25 (cloud outsourcing +
  critical third parties):** UK-specific requirements.
  Cyrenza designed to these.

### Assurance frameworks

- SOC 2 Type II (annual).
- SOC 1 Type II (Enterprise tier; supports ICFR reliance).
- ISO 27001:2022 (3-year cert cycle + annual surveillance).

## 2. Core controls mapped to finance obligations

### Supervision + vendor-management support

Cyrenza's attestations + contractual terms support customer's
FINRA Rule 3110 supervisory diligence:

- SOC 2 Type II report (annual, independent CPA attestation).
- Critical-vendor designation per customer policy.
- Audit rights + SOC-report reliance per contract.
- 30-day advance notice for material subprocessor changes.
- Incident notification per customer notification obligations.

### MNPI + Chinese-wall enforcement

- `WallRow` two-sided exclusion model (migration 067).
- `entity_type='deal'` on memories + vault files
  (migration 066).
- Pre-configured deal-scoping + wall-enforcement on deal
  engagement start.
- Audit log of every wall-relevant retrieval.
- Firm-knowledge auto-ingest DEFAULT OFF for Finance
  tenants (T-AE P0.2) specifically to prevent cross-deal
  + cross-wall leakage.

### Reg S-P + S-ID support

- Encryption at rest + in transit for all customer content.
- Tenant isolation via RLS.
- Breach notification SLA supports customer Reg S-P
  obligations.
- Identity-theft red-flags: unusual-access detection +
  anomaly monitoring flag potential identity events.

### Record retention

- Customer-configured retention aligned with 17a-4 / 204-2
  requirements.
- Immutable backup available (WORM-capable storage for
  Enterprise).
- 30-day export window on contract termination.
- Deletion support + certification.

### Operational resilience

- Multi-region active-active for Tier-1 services.
- RTO 4h / RPO 15min for Tier-1.
- Quarterly DR exercise.
- Annual full BCP exercise.
- DORA-aligned operational-resilience testing.

## 3. Fund-specific considerations

### Private funds (Form PF, Form ADV)

- Fund-manager adviser Form ADV Part 2 disclosures — vendor
  relationships need disclosure where material. Cyrenza
  supports disclosure with relationship overview.
- Form PF reporting — performance, positions, leverage.
  Cyrenza's analytical agents support — not replace —
  fund's own reporting diligence.

### Public funds ('40 Act funds)

- Rule 38a-1 compliance program — fund-side. Cyrenza as
  vendor supports.
- Shareholder disclosure — not vendor-specific.

### BDCs + interval funds

- Regulation + reporting specific. Cyrenza supports analysis;
  fund executes reporting.

## 4. EU AI Act posture

- Cyrenza is AI system provider per Article 3(68).
- Financial-services use may be high-risk under Annex III
  point 5(b) (credit-scoring) or 5(c) (risk pricing).
- Transparency + risk-management requirements per Articles
  10-12 implemented.
- Article 50 disclosures for AI-interactions.
- Technical documentation + conformity assessment available
  for high-risk contexts.

## 5. Fiduciary-duty posture

- Investment advisers + certain fund managers owe fiduciary
  duties (best-interest + loyalty).
- Cyrenza's tools are analytical supports; fiduciary-
  judgment is the adviser's non-delegable responsibility.
- Reviewer architecture ensures outputs are reviewable
  before reliance.
- Audit trail enables after-the-fact verification of
  diligence diligence process.

## 6. Key controls in production

| Control area | Implementation | Reference |
|---|---|---|
| Chinese walls | `WallRow` two-sided | migration 067 |
| Deal scoping | `entity_type='deal'` | migration 066 |
| Firm-knowledge opt-in (OFF default) | Per-industry setting | `cyrenza/knowledge/policies.py`, T-AE P0.2 |
| Reviewer archetypes | M&A / PE-credit / ECM-DCM / research specialists | T-AE P0.7 |
| Audit trail | Every tool call logged with tenant + deal scope | `ToolInvocationAuditRow` |
| Encryption | AES-256 at rest + TLS 1.2+ in transit | Shared baseline |
| BYO VPC inference | Enterprise tier | T-AE P1.6 |
| SOC 1 Type II | Enterprise tier, on request | External attestation |
| SOC 2 Type II | All tiers | External attestation |

## 7. Representations + warranties

Cyrenza's standard finance-tier terms include:

- No use of customer content to train underlying models.
- Chinese-wall enforcement at platform level.
- MNPI handling via `entity_type='deal'` scoping +
  `WallRow` walls.
- 30-day advance subprocessor notice.
- Incident notification SLA aligned with customer's
  Reg S-P + state-law + SEC / FINRA obligations.
- SOC 1 Type II for Enterprise (ICFR-reliance support).
- DORA ICT-contract provisions in EU-customer contracts.

## 8. Ongoing program

- **Quarterly:** Access reviews, wall-audit, vendor review.
- **Semi-annual:** Pen test.
- **Annual:** Risk assessment, SOC 2 + (where elected)
  SOC 1 Type II, ISO 27001 surveillance, BCP test,
  DORA operational-resilience testing.
- **Continuous:** SIEM, vulnerability scanning, patch mgmt.

## Contact

- [`finance-diligence@cyrenza.com`](mailto:finance-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
- DORA contact:
  [`dora-compliance@cyrenza.com`](mailto:dora-compliance@cyrenza.com)
