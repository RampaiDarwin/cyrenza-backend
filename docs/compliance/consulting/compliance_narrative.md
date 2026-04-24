# Consulting — Compliance Narrative

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

## 1. Regulatory + industry framework

### Industry standards

- **SOC 2 Type II:** Essentially table-stakes for consulting
  firm vendors.
- **ISO 27001:** International ISMS baseline.
- **Expert-network contracts (GLG, AlphaSights, Third Bridge,
  Guidepoint):** Confidentiality + non-disclosure
  requirements for expert interviews.
- **ACCA, IFAC, IIA professional standards:** For audit +
  assurance consulting engagements.

### Regulatory

- **GDPR / CCPA:** Where engagement-data includes personal
  data.
- **HIPAA:** Healthcare-consulting + business-associate
  arrangements.
- **MNPI (securities):** For M&A-advisory + financial-
  services consulting engagements.
- **Government-contractor compliance:** For federal-
  consulting engagements (FAR, DFARS).

### No industry-specific regulator

Unlike law or finance or insurance, consulting is not a
licensed + regulated industry per se. SOC 2 + ISO 27001 +
contractual obligations to clients govern.

## 2. Core control posture

### Tenant isolation + engagement scoping

- Postgres RLS baseline.
- `entity_type='engagement'` for per-engagement scoping.
- `WallRow` two-sided walls for client-competitor scenarios.

### Firm-knowledge auto-ingest ON

- Per T-AE P0.2, Consulting tenants default to
  `firm_knowledge_auto_index=True`.
- Moat-building across engagements for the firm.
- Admin can opt out.
- Engagement-scope respected within firm-knowledge
  retrieval.

### Expert-network confidentiality

- System prompts enforce redacted-expert identifiers.
- Reviewer screens for expert naming.
- Numerical claims treated as single-source anchors.
- Audit trail for any expert-name-adjacent content.

### Client-confidential-data handling

- Standard tenant isolation.
- Engagement-level scoping.
- Cross-engagement walls.
- Customer-controlled retention.

## 3. Sector-specific overlays

### Healthcare consulting (HIPAA BA)

- HIPAA Business Associate Agreement executable.
- PHI receives enhanced encryption + access controls.
- Customer-side CE-BA relationship maintained.

### Financial-services consulting (MNPI)

- Chinese-wall-style segregation.
- `entity_type='deal'` supported for deal-advisory
  engagements.
- Audit log preservation per customer's compliance program.

### Legal consulting (privilege-preservation)

- For consulting firms that support legal work (e-discovery,
  litigation consulting), attorney-client-privilege
  preservation controls apply.

### Government consulting

- FedRAMP authorization not currently held; pursuing
  for relevant customers.
- BYO-VPC + on-prem options discussable.
- FAR + DFARS supplementary terms on request.

## 4. Engagement lifecycle

### Engagement start

- Ethical-wall configuration (if client-competitor).
- Engagement team access provisioning.
- Client-confidential-data onboarding.
- RACI + access-control setup.

### During engagement

- Engagement-scope-respected retrieval + recall.
- Expert-interview transcripts tenant-isolated + engagement-
  scoped.
- Client-confidential-data handled per tenant-isolation.
- Audit log of every access.

### Engagement end

- Client-confidential-data archived per firm's retention
  policy.
- Expert-interview transcripts retained per expert-network
  contract.
- Cross-engagement wall-restrictions persist unless
  explicitly lifted.

### Post-engagement

- Firm-knowledge ingestion supports cross-engagement
  knowledge-building.
- Client-identifying content respected per client's
  contractual terms.

## 5. EU AI Act posture

- Consulting-B2B use typically not high-risk under Annex III.
- Certain specific applications (HR-decision-making for
  client) could be high-risk.
- Transparency + Article 50 disclosures.

## 6. Representations + warranties

Standard consulting-tier terms include:

- No training on customer content.
- Engagement-level segregation available.
- Expert-network-contract compliance support.
- Subprocessor transparency + 30-day notice.
- Incident notification SLA.
- HIPAA BAA executable for healthcare-consulting (Enterprise).

## 7. Ongoing program

- Annual: SOC 2, ISO 27001, BCP test, risk assessment.
- Quarterly: access reviews, tabletops including expert-
  naming breach scenarios.
- Continuous: SIEM, vulnerability scanning.

## Contact

- [`consulting-diligence@cyrenza.com`](mailto:consulting-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
