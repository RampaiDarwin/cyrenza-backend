# Finance Vertical Compliance Pack

**Status:** DRAFT — awaiting outside counsel review
**Audience:** Investment banks, PE / VC firms, credit funds, asset
managers, wealth managers
**Last updated:** 2026-04

## What's in this pack

1. [`security_questionnaire.md`](security_questionnaire.md) —
   SIG / CAIQ + bespoke finance-industry questionnaires
   (FINRA cyber expectations, AITEC / Shared Assessments financial-
   services supplements, SEC Division-of-Examinations risk alerts).
2. [`compliance_narrative.md`](compliance_narrative.md) —
   FINRA + SEC + SOC 1 + SOC 2 Type II + MNPI + Reg SCI
   (where applicable) + EU MiFID II (where applicable).
3. [`data_handling_commitment.md`](data_handling_commitment.md) —
   Customer-addressable letter referencing Chinese-wall duties +
   MNPI handling.
4. [`incident_response_plan.md`](incident_response_plan.md) —
   SEC Regulation SCI (for regulated entities) + state breach
   + SEC / FINRA notification.
5. [`model_card.md`](model_card.md) — Finance-vertical model card
   with Chinese-wall configuration + fiduciary-disclosure posture.

## Why a finance-specific pack

Financial-services firms face regulatory + conduct obligations
beyond generic SOC 2:

- **FINRA cybersecurity expectations:** FINRA Rule 3110 +
  2021-2024 cyber risk-alerts establish supervisory obligations
  for broker-dealers. Vendor-management practices documented +
  tested.
- **SEC Regulation SCI:** For self-regulatory organisations + large
  market-participant vendors. Not-directly-applicable to Cyrenza
  but informs our resiliency posture.
- **SEC Reg S-P + Reg S-ID:** Consumer privacy + identity-theft
  red-flags for broker-dealers + investment advisers.
- **SEC Division of Examinations priorities:** Each year's
  exam-priorities letter shapes what examiners look for from
  regulated entities + their vendors.
- **Chinese walls + MNPI handling:** Investment banking + research
  firms + PE funds maintain Chinese walls between private + public
  side (or between funds). Technology vendors must support
  enforcement at the platform level.
- **Fiduciary duty:** Investment advisers + certain fund managers
  owe fiduciary duties to clients. Vendor controls + data handling
  must support not undermine fiduciary diligence.
- **SOC 1 Type II:** Required when customer's auditor relies on
  Cyrenza for ICFR-relevant services. Available on enterprise tier.
- **MiFID II + DORA (EU):** EU financial entities + their vendors
  face MiFID II + DORA obligations. DORA (Digital Operational
  Resilience Act, effective January 2025) imposes cyber-
  operational-resilience requirements.

## Key controls specific to Finance

| Control | Implementation | Reference |
|---|---|---|
| Chinese walls | `WallRow` two-sided exclusion (same mechanism as ethical walls) | migration 067, T-AE P1.2 |
| Deal scoping | `entity_type='deal'` on memories + vault files | migration 066, T-AE P1.1 |
| Firm-knowledge default OFF | Industry default for Finance (MNPI + Chinese-wall risk) | `cyrenza/knowledge/policies.py`, T-AE P0.2 |
| Reviewer archetypes | Finance M&A / PE-credit / ECM-DCM / research specialist reviewers | T-AE P0.7 + Phase 3 |
| SOC 1 Type II | Available on Enterprise tier for ICFR-reliance | On request |
| Audit trail | Every tool invocation with deal-scope + user-role logged | `ToolInvocationAuditRow` |

## Assurance artifacts (under NDA)

- SOC 2 Type II Report
- SOC 1 Type II Report (Enterprise tier, on request)
- ISO 27001:2022 Certificate + SoA
- Penetration Test Report
- DPA + supplementary terms for finance
- Chinese-Wall Enforcement Audit Certificate
- DORA-compliance statement for EU-regulated customers

## Contact for finance diligence

- [`finance-diligence@cyrenza.com`](mailto:finance-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
