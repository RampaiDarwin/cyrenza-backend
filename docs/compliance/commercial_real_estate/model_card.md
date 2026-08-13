> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# CRE — Model Card (CRE Vertical Overlay)

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Overlays [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md).

## 1. Cyrenza and internal CRE skills

Cyrenza is the only assistant identity. Internal skill definitions support
document intelligence, diligence, investment analysis, debt and capital,
decision execution, asset operations, transaction lifecycle work and Firm
Intelligence. Skill identities are not exposed as separate professionals.

## 2. Professional output review

One code-owned CRE review service checks visible professional-output quality
using an artifact-specific rubric. It is not an agent and does not authorize
extraction, evidence, calculations, Deal readiness or approvals. Those remain
with deterministic services and recorded professional decisions.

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
