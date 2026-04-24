# Consulting Vertical Compliance Pack

**Status:** DRAFT — awaiting outside counsel review
**Audience:** Management consulting firms, strategy boutiques,
specialist-advisory firms, ops consulting, digital transformation,
M&A advisory
**Last updated:** 2026-04

## What's in this pack

1. [`security_questionnaire.md`](security_questionnaire.md) —
   SIG / CAIQ + client-confidentiality + expert-network-partner
   supplements.
2. [`compliance_narrative.md`](compliance_narrative.md) —
   SOC 2 + client-confidentiality + expert-network
   confidentiality + engagement-level segregation.
3. [`data_handling_commitment.md`](data_handling_commitment.md) —
   Client + target-company + expert-network data commitments.
4. [`incident_response_plan.md`](incident_response_plan.md) —
   Client confidentiality + expert-network breach coordination.
5. [`model_card.md`](model_card.md) — Consulting model card
   with engagement-output + expert-synthesis disclaimers.

## Why a consulting-specific pack

- **Client confidentiality:** Consulting engagements depend on
  strict client-confidential-information handling. Breach =
  engagement-ending + reputational crisis.
- **Engagement-level segregation:** Firms handle multiple
  concurrent engagements, sometimes for competitors. Cross-
  engagement segregation is analogous to ethical walls in law
  or Chinese walls in finance.
- **Expert-network confidentiality:** GLG / AlphaSights /
  Third Bridge / Guidepoint impose strict confidentiality on
  expert-interview content. Firms' handling of expert
  transcripts affects expert-network contract compliance.
- **Target-company MNPI (M&A advisory):** Pre-transaction
  diligence on target companies involves MNPI-like material
  non-public information.
- **SOC 2 as table-stakes:** Most consulting firms are
  themselves SOC 2-audited + require vendors to be.
- **Sector-specific overlays:** Healthcare-consulting firms
  may have HIPAA BA requirements; financial-services
  consulting may have MNPI considerations.

## Key controls specific to Consulting

| Control | Implementation | Reference |
|---|---|---|
| Engagement scoping | `entity_type='engagement'` | migration 066 |
| Firm-knowledge default ON | Intra-firm knowledge-building across engagements | T-AE P0.2 |
| Reviewer archetypes | Strategy / ops / digital-M&A specialist reviewers | T-AE P0.7 + Phase 3 |
| Expert-network confidentiality | Redacted-expert-identifier enforcement + no-naming rules | Prompt + reviewer |
| Engagement-to-engagement walls | Ethical-wall mechanism available for client-conflict contexts | `WallRow` model |

## Assurance artifacts (under NDA)

- SOC 2 Type II Report
- ISO 27001:2022 Certificate
- Penetration Test Report
- DPA + supplementary terms for consulting

## Contact

- [`consulting-diligence@cyrenza.com`](mailto:consulting-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
