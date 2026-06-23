# Residential Real Estate Vertical Compliance Pack

**Status:** DRAFT — awaiting outside counsel review
**Audience:** Residential brokerages, teams, agents, transaction
coordinators, mortgage brokers, escrow + title companies
**Last updated:** 2026-04

## What's in this pack

1. [`security_questionnaire.md`](security_questionnaire.md) —
   SIG / CAIQ + NAR + state real-estate regulatory supplements.
2. [`compliance_narrative.md`](compliance_narrative.md) —
   RESPA + CFPB + GLBA Safeguards Rule + NAR Code of Ethics +
   state real estate commission rules.
3. [`data_handling_commitment.md`](data_handling_commitment.md) —
   Buyer / seller / mortgage-applicant + MLS data commitments.
4. [`incident_response_plan.md`](incident_response_plan.md) —
   State breach + CFPB + state real estate commission coordination.
5. [`model_card.md`](model_card.md) — Residential model card with
   CMA / appraisal / fair-housing disclaimers.

## Why a residential-specific pack

- **RESPA (Real Estate Settlement Procedures Act):** Governs
  kickbacks + disclosure on federally-related mortgage
  transactions.
- **CFPB (Consumer Financial Protection Bureau):** Supervises
  mortgage + settlement-related entities + actionable
  consumer-protection authority.
- **GLBA Safeguards Rule:** Customer NPI handled by mortgage
  brokers + settlement-service providers.
- **TRID (TILA-RESPA Integrated Disclosure):** Mortgage-
  disclosure requirements.
- **Fair Housing Act + state FHA:** Anti-discrimination
  obligations in housing.
- **Steering, redlining, blockbusting:** Specific prohibited
  practices.
- **MLS rules:** NAR + local MLS bylaws govern listing-data
  use + display.
- **State real estate commissions:** 50 state licensing + rule
  variations.
- **State consumer-protection + unfair-trade-practice acts:**
  Applicable to brokerages + teams.

## Key controls specific to Residential

| Control | Implementation | Reference |
|---|---|---|
| Listing / transaction scoping | `entity_type='listing'` / `'transaction'` | migration 066 |
| Firm-knowledge default ON | Brokerage-wide knowledge building | T-AE P0.2 |
| Reviewer archetypes | Listing / buyer-rep / tx-coord specialist reviewers | T-AE P0.7 + Phase 3 |
| Fair-housing compliance language | Every CMA + listing + buyer / seller letter + marketing content includes FHA compliance review | Prompt + reviewer |
| RESPA-compliant referral tracking | Vendor-referral workflows include RESPA-disclosure support | Workflow templates |
| GLBA NPI handling | Mortgage-integration data receives NPI classification | Shared baseline |

## Assurance artifacts (under NDA)

- SOC 2 Type II Report
- ISO 27001:2022 Certificate
- Penetration Test Report
- DPA + supplementary terms for residential

## Contact

- [`residential-diligence@cyrenza.com`](mailto:residential-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
