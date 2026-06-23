# Business Operations Vertical Compliance Pack

**Status:** DRAFT — awaiting outside counsel review
**Audience:** Mid-market + enterprise corporate ops, HR, finance,
compliance, procurement, risk, + internal audit teams
**Last updated:** 2026-04

## What's in this pack

1. [`security_questionnaire.md`](security_questionnaire.md) —
   SIG / CAIQ + SOX / ICFR + HR + procurement supplements.
2. [`compliance_narrative.md`](compliance_narrative.md) —
   SOX + SOC 2 + internal audit + vendor / third-party risk.
3. [`data_handling_commitment.md`](data_handling_commitment.md) —
   HR + financial + SOX-relevant + vendor data commitments.
4. [`incident_response_plan.md`](incident_response_plan.md) —
   SOX breach + HR PII + vendor-disclosure incident handling.
5. [`model_card.md`](model_card.md) — Business Ops model card
   with SOX / audit / policy drafting disclaimers.

## Why a Business Ops-specific pack

- **SOX + ICFR:** Business ops often owns internal-controls
  narratives + documentation. Vendor-integration with SOX-
  relevant systems requires SOC 1 + ICFR-aware controls.
- **HR privacy:** Employee PII (compensation, investigations,
  HR records) is sensitive + subject to privacy laws.
- **Vendor + third-party risk management:** Business ops
  often owns vendor management; Cyrenza as vendor must meet
  their own standards.
- **Corporate governance:** Board + committee governance
  materials require integrity.
- **Internal audit:** Customer's internal audit review of
  Cyrenza's controls.
- **SOC 1 for ICFR:** Where Cyrenza outputs affect customer
  ICFR-reliance, SOC 1 Type II available (Enterprise tier).

## Key controls specific to Business Ops

| Control | Implementation | Reference |
|---|---|---|
| Workflow scoping | `entity_type='workflow'` | migration 066 |
| Firm-knowledge default ON | Cross-workflow knowledge-building | T-AE P0.2 |
| Reviewer archetypes | HR / finance-acct / ops specialist reviewers | T-AE P0.7 + Phase 3 |
| SOX narrative integrity | Specialist reviewer for SOX narrative + audit memo | Phase 3 Batch 4 |
| HR-investigation confidentiality | Enhanced access controls + audit trail | Platform baseline |
| Vendor-data isolation | Tenant + workflow-scope | Platform baseline |

## Assurance artifacts (under NDA)

- SOC 2 Type II Report
- SOC 1 Type II (Enterprise; for customer ICFR-reliance)
- ISO 27001:2022 Certificate
- Penetration Test Report
- DPA + supplementary terms for business operations

## Contact

- [`business-diligence@cyrenza.com`](mailto:business-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- Internal-audit coordination:
  [`internal-audit@cyrenza.com`](mailto:internal-audit@cyrenza.com)
