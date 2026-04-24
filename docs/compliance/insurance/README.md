# Insurance Vertical Compliance Pack

**Status:** DRAFT — awaiting outside counsel review
**Audience:** P&C carriers, L&H carriers, reinsurers, MGAs / MGUs,
brokerages, reinsurance brokers, insurance IT / security teams
**Last updated:** 2026-04

## What's in this pack

1. [`security_questionnaire.md`](security_questionnaire.md) — NAIC
   Model Regulation 670/673 alignment + SIG / CAIQ supplements for
   insurance.
2. [`compliance_narrative.md`](compliance_narrative.md) — NAIC
   cyber regulations + state DOI + HIPAA (L&H) + MGA-specific
   controls + solvency + IFRS 17 / Solvency II / NAIC RBC posture.
3. [`data_handling_commitment.md`](data_handling_commitment.md) —
   PHI-handling (L&H) + personal insurance data + claimant data +
   broker-secondment data commitments.
4. [`incident_response_plan.md`](incident_response_plan.md) —
   State insurance department breach-notification + HIPAA Security
   Rule breach-notification + NAIC cyber reporting.
5. [`model_card.md`](model_card.md) — Insurance model card with
   actuarial / underwriting / claims-specific disclosures.

## Why an insurance-specific pack

- **NAIC Insurance Data Security Model Law (Model #670):** Adopted
  (with variations) by most states. Sets information security
  standards for insurers + licensees.
- **NAIC Cybersecurity Event Notification Model (Model #673):**
  Sets cybersecurity event reporting to state insurance
  commissioners.
- **NY DFS Part 500 (Cybersecurity):** Most-stringent state
  regulation; applies to NY-licensed financial-services entities
  including many insurance carriers.
- **HIPAA Security Rule + Privacy Rule:** Applies to L&H lines +
  any insurance entity that handles PHI.
- **State DOI examinations:** Market-conduct + financial exams.
  Cyber-posture a standard examination topic.
- **Solvency II + NAIC RBC + BCAR + S&P capital models:**
  Vendor-reliance affects solvency and rating-agency capital.
- **Reinsurance-specific (Bermuda BMA, UK PRA, London market):**
  Vendor diligence + operational resilience.
- **TPA / MGA-specific:** Delegated-authority relationships +
  oversight.

## Key insurance-specific controls

| Control | Implementation | Reference |
|---|---|---|
| Policy / claim / treaty scoping | `entity_type='policy'`, `'claim'`, `'treaty'` | migration 066 |
| Firm-knowledge default OFF | Industry default for Insurance | T-AE P0.2 |
| Reviewer archetypes | P&C / L&H / reinsurance / claims specialist reviewers | T-AE P0.7 + Phase 3 |
| PHI handling | HIPAA-BAA available + enhanced controls (L&H tier) | On request |
| NAIC 670/673 alignment | Information security + event reporting aligned | See compliance_narrative.md |
| Actuarial-output disclaimers | Every actuarial artifact includes appointed-actuary-sign-off required language | Artifact renderer |

## Assurance artifacts (under NDA)

- SOC 2 Type II Report
- HIPAA Security Rule Risk Assessment (L&H tier)
- ISO 27001:2022 Certificate + SoA
- Penetration Test Report
- DPA + BAA (for PHI-handling customers)
- State insurance data security program documentation

## Contact

- [`insurance-diligence@cyrenza.com`](mailto:insurance-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- HIPAA BAA:
  [`hipaa@cyrenza.com`](mailto:hipaa@cyrenza.com)
