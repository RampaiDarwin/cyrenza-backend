> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# Commercial Real Estate Vertical Compliance Pack

**Status:** DRAFT — awaiting outside counsel review
**Audience:** CRE funds, owners / operators, REITs, CRE lenders,
CRE advisory firms
**Last updated:** 2026-04

## What's in this pack

1. [`security_questionnaire.md`](security_questionnaire.md) —
   SIG / CAIQ + lender-diligence + LP-diligence supplements.
2. [`compliance_narrative.md`](compliance_narrative.md) —
   SOC 2 + ILPA + lender-diligence + tenant-data handling.
3. [`data_handling_commitment.md`](data_handling_commitment.md) —
   Tenant data + LP commitments.
4. [`incident_response_plan.md`](incident_response_plan.md) —
   Breach notification + LP + lender coordination.
5. [`model_card.md`](model_card.md) — CRE-specific model card
   with appraisal / underwriting disclaimers.

## Why a CRE-specific pack

CRE is less-regulated than financial services but has
distinctive diligence patterns:

- **Lender diligence:** Construction + permanent lenders review
  vendor-use as part of loan underwriting.
- **LP diligence:** Institutional LPs (pension funds, sovereign,
  insurance capital) perform operational due diligence (ODD) on
  GP vendor programs.
- **ILPA standards:** Institutional Limited Partners Association
  operational due diligence questionnaire + reporting guidelines.
- **GDPR / CCPA tenant-data exposure:** Tenant rent rolls contain
  PII (individual rental tenants); enterprise + retail tenant
  data may be commercially sensitive.
- **REIT SEC reporting:** Public REITs face SEC reporting
  obligations; vendor-related disclosures where material.
- **TIC + DST + Reg D:** Syndicated-investment structures have
  investor-facing + SEC compliance considerations.

## Key controls specific to CRE

| Control | Implementation | Reference |
|---|---|---|
| Asset scoping | `entity_type='asset'` on memories + vault files | migration 066 |
| Firm-knowledge default ON | Moat-building across portfolio | T-AE P0.2 |
| Reviewer archetypes | Underwriting / debt / asset-management specialist reviewers | T-AE P0.7 + Phase 3 |
| LP reporting integrity | SOC 2 Type II + (Enterprise) SOC 1 Type II | External attestation |
| Lender-diligence package | SOC 2 + security narrative + IR plan | This pack |

## Assurance artifacts (under NDA)

- SOC 2 Type II Report
- ISO 27001:2022 Certificate
- Penetration Test Report
- DPA + supplementary terms for CRE
- ILPA ODD responses (Enterprise tier)

## Contact

- [`cre-diligence@cyrenza.com`](mailto:cre-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- LP / lender diligence:
  [`operational-dd@cyrenza.com`](mailto:operational-dd@cyrenza.com)
