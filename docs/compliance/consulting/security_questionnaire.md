# Consulting — Security Questionnaire Response Bundle

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

See baseline in
[`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md).
Consulting-specific supplements follow.

## 1. Client-confidentiality handling

**Q: How does Cyrenza support strict client-confidentiality?**

A: Platform baseline — tenant isolation, encryption,
access control, audit. Consulting-specific:

- Engagement-level scoping (`entity_type='engagement'`).
- Ethical-wall-style segregation available for client-
  competitor scenarios.
- Firm-knowledge auto-ingest ON (moat-building across
  engagements) but with engagement-scope respected.
- Audit log of every engagement-content access.

**Q: Can concurrent engagements for competing clients be
segregated?**

A: Yes. `WallRow` two-sided walls (same mechanism as ethical
walls / Chinese walls) can segregate side-A engagement from
side-B engagement + enforce that side-A users cannot access
side-B engagement content.

## 2. Expert-network confidentiality

**Q: Cyrenza's expert-network-synthesis agent handles expert-
interview transcripts. How is confidentiality preserved?**

A: Multiple layers:

- Transcripts stored in tenant-isolated vault.
- Per-engagement scoping.
- Agent's system prompts enforce redacted-expert identifiers
  (Expert #N, role, tenure, company-tier — NEVER names).
- Reviewer enforces redaction in output artifacts.
- Numerical claims labelled as single-source anchors.
- Customer's expert-network contract compliance supported.

**Q: Does Cyrenza's system prompt or reviewer prevent
naming experts in artifacts?**

A: Yes. Prompts explicitly instruct no naming. Reviewer
screens artifacts for expert-name patterns + rejects
artifacts containing them. Audit trail of any expert-name
exposure.

## 3. Target-company MNPI (M&A advisory)

**Q: For M&A advisory engagements, does Cyrenza support MNPI
handling?**

A: Yes. Target-company data scoped to engagement with
ethical-wall enforcement. Principal firm's MNPI policies
apply; Cyrenza enforces at platform level.

## 4. Engagement-level reporting integrity

**Q: Does Cyrenza's processing-integrity preserve engagement-
output accuracy?**

A: Yes. SOC 2 Type II covers processing integrity. Reviewer
architecture enforces citation + analytical-integrity.
Provenance markers trace every claim.

## 5. Multi-engagement customer scenarios

**Q: Can Cyrenza support a firm with 50+ concurrent
engagements simultaneously?**

A: Yes. Multi-engagement scoping + workflow isolation
+ team-based access controls. Performance + scalability
design for high-volume engagement throughput.

## 6. Sector-specific customer contexts

**Q: Healthcare-consulting firm handling PHI?**

A: HIPAA BAA-executable on Enterprise tier. L&H-equivalent
PHI controls available.

**Q: Financial-services consulting handling MNPI?**

A: Same MNPI + Chinese-wall enforcement as Finance vertical.

**Q: Government consulting (FedRAMP-adjacent)?**

A: Cyrenza does not currently hold FedRAMP authorization.
For federal customers with FedRAMP requirements,
BYO-VPC-inference + on-prem deployment options
discussable on Enterprise tier.

## 7. Contact

- [`consulting-diligence@cyrenza.com`](mailto:consulting-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
