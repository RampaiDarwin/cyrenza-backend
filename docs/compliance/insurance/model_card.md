# Insurance — Model Card (Insurance Vertical Overlay)

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Overlays [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md).

## 1. Insurance-vertical agent roster

Insurance agents in production (24 at plan-target):

| Agent | Archetype | Tier | Description |
|---|---|---|---|
| actuarial-modeling | modeling | expert | Actuarial modeling support |
| claims-analytics | analysis | advanced | Claims analytics |
| claims-review | review | advanced | Individual-claim review |
| coverage-advisory | advisory | expert | Coverage opinion |
| fraud-insights | analysis | advanced | Fraud detection analytics |
| insurance-risk | analysis | expert | Risk analysis |
| policy-renewal | draft | advanced | Renewal underwriting |
| policy-review | review | advanced | Policy wording review |
| reinsurance-research | research | expert | Reinsurance research |
| underwriting-research | research | advanced | Underwriting research |
| insurance-reinsurance-treaty-review | review | expert | Treaty review |
| insurance-claims-reserve-analysis | review | expert | Book-level reserves |
| insurance-cat-model-commentary | review | expert | Cat model output interpretation |

## 2. Insurance-specialist reviewers (T-AE P0.7)

- `system-reviewer-insurance-p-c` — P&C underwriting, claims,
  coverage opinions.
- `system-reviewer-insurance-l-h` — L&H, actuarial, medical.
- `system-reviewer-insurance-reinsurance` — treaty, retro, fac,
  ILS.
- `system-reviewer-insurance-claims` — book-level claims,
  reserves, adjustment.
- `system-reviewer-insurance` — vertical fallback.
- `system-reviewer` — platform fallback.

## 3. Insurance-specific controls

### Scoping

- `entity_type='policy'` for per-policy scoping.
- `entity_type='claim'` for per-claim scoping.
- `entity_type='treaty'` for reinsurance treaty scoping.
- Admin UI for entity-scope management.

### Firm-knowledge default OFF

- Per T-AE P0.2, Insurance tenants default to
  `firm_knowledge_auto_index=False`.
- Prevents cross-claim, cross-policy, cross-treaty content
  leakage.
- Admin may opt in.

### PHI handling (L&H tier)

- BAA-executable for L&H customers.
- Encryption + access control + audit meeting HIPAA
  Security Rule.
- Minimum-necessary access enforced.
- Risk assessment annual per 45 CFR §164.308(a)(1).

### Actuarial-output integrity

- Reviewer architecture flags actuarial outputs for
  appointed-actuary sign-off.
- Methodology transparency via provenance markers.
- Artifact disclaimer: actuarial outputs require
  appointed-actuary review before reliance.

## 4. Actuarial + underwriting-specific disclaimers

Every insurance artifact carries appropriate disclaimer:

### Actuarial / reserving outputs

> This analysis is a draft produced by the Cyrenza AI platform
> at the direction of an appointed actuary or qualified
> actuarial professional. It is not an Actuarial Opinion +
> does not substitute for appointed-actuary review + sign-off.
> Reserve estimates are subject to actuarial judgment +
> actual results will differ. Methodology + assumptions must
> be validated per firm's actuarial standards.

### Coverage opinions

> This opinion is a draft produced by the Cyrenza AI platform
> at the direction of a licensed insurance coverage attorney
> or equivalent professional. It is not legal advice + does
> not substitute for licensed counsel's opinion. Coverage
> determinations are reservation-of-rights subject to further
> factual development; this opinion is not a waiver of any
> rights or defenses.

### Underwriting memoranda

> This memorandum is a draft produced by the Cyrenza AI
> platform at the direction of an underwriter or broker.
> Rate-adequacy + coverage determinations require
> professional underwriter sign-off. Market-read is based on
> currently-available information + is subject to market
> conditions that may change.

## 5. Citation + accuracy

- Policy provisions cite section + article.
- Treaty provisions cite article + section.
- Regulatory references cite statute / regulation + section.
- Historical claims-data cite source (triangle, study, report).

## 6. EU AI Act posture

- Underwriting (certain contexts) high-risk under Annex III
  point 5(c).
- Technical documentation available.
- Conformity assessment supported for high-risk deployments.

## 7. Known limitations

- **Not appointed actuary.** Actuarial outputs require
  appointed-actuary review.
- **Not licensed coverage counsel.** Coverage opinions
  require licensed counsel review.
- **Not licensed underwriter.** Underwriting decisions
  require licensed underwriter sign-off.
- **Methodology transparency.** Agents explain methodology
  + assumptions to enable professional validation.
- **Regulatory cadence.** State insurance regulation
  changes frequently; web-search augmentation recommended
  for rate + form filings.
- **MGA / delegated-authority considerations.** Carrier
  oversight responsibilities remain with principal carrier.

## Contact

- [`insurance-aisafety@cyrenza.com`](mailto:insurance-aisafety@cyrenza.com)
- [`aisafety@cyrenza.com`](mailto:aisafety@cyrenza.com)
- Shared model card:
  [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md)
