> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# CRE — Model Card (CRE Vertical Overlay)

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Overlays [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md).

## 1. CRE agent roster

| Agent | Archetype | Tier |
|---|---|---|
| cre-acquisition-pipeline | analysis | advanced |
| cre-asset-intelligence | analysis | advanced |
| cre-capital-markets | analysis | expert |
| cre-investment-memo | draft | expert |
| cre-portfolio-management | analysis | advanced |
| cre-tenant-research | research | advanced |
| cre-underwriting | analysis | expert |
| cre-valuation | analysis | expert |
| cre-zoning-compliance | research | advanced |
| lease-review | review | advanced |
| cre-waterfall-promote | modeling | expert |
| cre-debt-placement | draft | expert |
| cre-tax-abatement | analysis | expert |

## 2. CRE specialist reviewers (T-AE P0.7)

- `system-reviewer-cre-underwriting` — underwriting memos,
  valuation, investment thesis.
- `system-reviewer-cre-debt` — debt placement, financing,
  loan modification, refinance.
- `system-reviewer-cre-asset-mgmt` — asset management,
  leasing, property management, portfolio.
- `system-reviewer-commercial-re` — vertical fallback.
- `system-reviewer` — platform fallback.

## 3. CRE-specific controls

### Asset scoping

- `entity_type='asset'` for per-asset scoping of memories
  + vault files.
- Admin UI for entity-scope management.

### Firm-knowledge default ON

- Per T-AE P0.2, CRE tenants default to
  `firm_knowledge_auto_index=True`.
- Moat-building across portfolio.
- Admin opt-out available.

### LP reporting integrity

- SOC 2 processing-integrity covers LP-facing report
  generation.
- SOC 1 Type II Enterprise for auditor-reliance.

## 4. CRE artifact disclaimers

Every CRE artifact carries:

> This document is a draft produced by the Cyrenza AI platform
> at the direction of a CRE professional. It is not investment
> advice + is not a substitute for professional + IC / LP
> review. Underwriting + valuation assumptions + market
> projections should be independently validated before
> reliance.

Specific artifact types have additional language:

### Underwriting memoranda

> Underwriting pro-forma reflects the Sponsor's view. Actual
> performance may differ. Sensitivity analysis is disclosed.

### Valuation outputs

> Valuation is a professional estimate + not an appraisal for
> financing or legal purposes. Per USPAP standards, only
> licensed appraisers can render formal appraisals.

### Debt placement outputs

> Lender-market read reflects indicative terms as of the date
> hereof. Final loan terms are subject to lender credit
> committee approval + documentation negotiation.

## 5. Citation + accuracy

- Rent-roll + financial numbers cite source file.
- Market comparables cite CoStar / Real Capital Analytics
  / RCA / RCA Direct / other sourced databases.
- Cap rates + market multiples cite transaction source or
  industry survey.

## 6. Known limitations

- **Not a licensed appraiser.** Formal appraisals require
  licensed appraiser per USPAP.
- **Not investment advice.** LP / IC decisions are the
  customer's.
- **Market data currency.** Market-data sources have
  refresh cadences; verify data currency before reliance.
- **Geographic specificity.** Real estate is hyperlocal;
  submarket-specific judgment required.

## 7. EU AI Act posture

- CRE B2B typically not high-risk under Annex III.
- Transparency + Article 50 disclosures.

## Contact

- [`cre-aisafety@cyrenza.com`](mailto:cre-aisafety@cyrenza.com)
- [`aisafety@cyrenza.com`](mailto:aisafety@cyrenza.com)
- Shared:
  [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md)
