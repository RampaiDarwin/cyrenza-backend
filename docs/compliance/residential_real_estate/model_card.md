# Residential — Model Card (Residential Vertical Overlay)

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Overlays [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md).

## 1. Residential agent roster

| Agent | Archetype | Tier |
|---|---|---|
| buyer-intelligence | analysis | advanced |
| client-advisory | advisory | standard |
| deal-evaluation | analysis | advanced |
| housing-market | research | advanced |
| listing-optimization | draft | advanced |
| mortgage-research | research | advanced |
| property-research | research | advanced |
| property-valuation | analysis | advanced |
| rental-yield | analysis | advanced |
| transaction-research | research | standard |
| residential-appraisal-narrative | draft | expert |
| residential-inspection-review | review | expert |
| residential-title-commitment-review | review | expert |

## 2. Residential specialist reviewers (T-AE P0.7)

- `system-reviewer-residential-listing` — listing presentations,
  marketing, CMA.
- `system-reviewer-residential-buyer-side` — buyer advisory,
  offer strategy, negotiation.
- `system-reviewer-residential-tx-coord` — transaction
  coordination, closing, title.
- `system-reviewer-residential-real-estate` — vertical
  fallback.
- `system-reviewer` — platform fallback.

## 3. Residential-specific controls

### Scoping

- `entity_type='listing'` for per-listing scoping.
- `entity_type='transaction'` for transaction-level scoping.

### Firm-knowledge default ON

- Per T-AE P0.2, Residential tenants default to ON.
- Brokerage-wide moat-building.
- Admin can opt out.

### Fair housing compliance

- System prompts include anti-discrimination rules.
- Reviewer screens listing + marketing + buyer / seller
  communications for protected-class references.
- Steering + redlining pattern detection.

### RESPA / referral-tracking

- Referral workflows support RESPA-disclosure requirements.
- AfBA documentation.

## 4. Residential artifact disclaimers

### CMA (Comparative Market Analysis)

> This Comparative Market Analysis is a professional estimate
> based on comparable sales data available on the date hereof.
> It is not an appraisal + should not be used in lieu of an
> appraisal for financing or legal purposes. Per USPAP, only
> licensed appraisers can render formal appraisals.

### Listing presentation

> This listing presentation is prepared by a licensed real
> estate professional. Listing-price recommendations + market
> analysis reflect professional judgment. Final pricing
> decisions rest with the seller.

### Inspection review

> This review summarises the inspector's findings + categorises
> them for negotiation purposes. It is not an independent
> inspection; material decisions should rely on the underlying
> inspection report + specialist follow-up inspections.

### Title commitment review

> This review summarises the title commitment's findings +
> recommends curative actions. It is not a legal opinion on
> title; curative actions should be directed to admitted real-
> estate counsel.

### Appraisal rebuttal

> This rebuttal is prepared by a licensed real estate agent
> for the appraiser's review. It is not an independent
> appraisal. Material decisions on appraisal disputes should
> involve licensed counsel.

## 5. Fair housing at AI level

### Training + guardrails

- Foundation models' biases acknowledged.
- Cyrenza-specific guardrails via system prompts + reviewer.
- Reviewer rejects protected-class references.
- Reviewer rejects steering language ("good neighborhood for
  X" patterns).
- Quarterly compliance review of fair-housing-output
  quality.

### Customer obligation

- Final fair-housing compliance is the customer's.
- Review AI-generated content before sending.
- Maintain fair-housing training program for agents using
  Cyrenza.
- Document compliance program per NAR + state requirements.

## 6. Known limitations

- **Not a licensed appraiser.** Formal appraisals require
  licensed appraiser per USPAP.
- **Not an attorney.** Title, legal disputes, contract
  reviews require licensed counsel.
- **Not a licensed mortgage broker.** Mortgage advice
  requires licensed professional.
- **Fair-housing bias risk.** Training data biases may be
  reflected; customer review is essential.
- **MLS data currency.** MLS refresh cadences vary; verify
  recent comparables.

## 7. EU AI Act posture

- Residential real estate is B2C-facing in consumer
  jurisdictions.
- Certain credit + tenant-screening functionality could be
  high-risk under Annex III.
- Transparency + Article 50 disclosures on AI-generated
  content.
- Fair-housing-compliance architecture serves EU AI Act
  + US FHA obligations.

## Contact

- [`residential-aisafety@cyrenza.com`](mailto:residential-aisafety@cyrenza.com)
- [`aisafety@cyrenza.com`](mailto:aisafety@cyrenza.com)
- [`fair-housing@cyrenza.com`](mailto:fair-housing@cyrenza.com)
- Shared:
  [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md)
