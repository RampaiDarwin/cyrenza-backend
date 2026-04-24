# Marketing — Model Card (Marketing Vertical Overlay)

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Overlays [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md).

## 1. Marketing agent roster

| Agent | Archetype | Tier |
|---|---|---|
| brand-strategy | advisory | advanced |
| campaign-planning | planning | advanced |
| content-analysis | analysis | advanced |
| customer-journey | analysis | advanced |
| growth-intelligence | analysis | advanced |
| media-spend | analysis | advanced |
| performance-insights | analysis | advanced |
| positioning-analysis | analysis | advanced |
| segmentation-research | research | advanced |
| trend-intelligence | research | advanced |
| marketing-brand-audit | review | advanced |
| marketing-creative-brief | draft | advanced |

## 2. Marketing specialist reviewers (T-AE P0.7)

- `system-reviewer-marketing-brand` — brand audit, creative
  brief, brand strategy.
- `system-reviewer-marketing-performance` — campaign planning,
  performance insights, SEO + paid.
- `system-reviewer-marketing` — vertical fallback.
- `system-reviewer` — platform fallback.

## 3. Marketing-specific controls

### Campaign scoping

- `entity_type='campaign'` for per-campaign scoping.

### Firm-knowledge auto-ingest ON

- Cross-campaign moat-building.
- Admin opt-out.

### Claims substantiation enforcement

- Reviewer flags unsubstantiated performance / efficacy
  claims as blocking.
- Creative-brief agent requires substantiation ticket
  for comparative claims.

### AI-generated content transparency

- Article 50 disclosure auto-labelled where applicable.
- Customer-deployer maintains distribution-labelling.

## 4. Marketing artifact disclaimers

Every marketing artifact carries:

> This document is a draft produced by the Cyrenza AI platform
> at the direction of a marketing professional. It is
> marketing content + is not a substitute for brand + legal
> + compliance review. Performance + efficacy claims require
> substantiation before public launch.

### Creative brief

> This creative brief is creative-team input. One-page
> discipline applies. Revisions require formal re-approval.

### Brand audit

> This audit reflects a point-in-time review of content
> against the cited brand guide version. Remediation
> priorities are recommended; disposition requires brand-
> director sign-off + legal review of claims-substantiation
> items.

### Campaign plan

> This plan reflects the team's current thinking. Campaign
> performance will be monitored against named KPIs; in-
> flight optimisation is expected.

### Influencer / creator content

> Influencer partnerships require FTC endorsement-disclosure
> (#ad) + platform-specific Paid-Partnership labelling.
> Compliance is the customer's responsibility.

## 5. FTC + advertising standards

- System prompts include anti-deception rules.
- Reviewer flags hyperbolic claims without substantiation.
- Comparative claims require substantiation tickets.
- Endorsement disclosures required.

## 6. EU AI Act Article 50

- AI-generated marketing content labelled where applicable.
- Customer-deployer manages distributed-content labelling.
- Documented architecture for AI-content detection.

## 7. Fair housing (marketing in housing contexts)

- Cross-vertical fair-housing compliance.
- Reviewer screens for protected-class references.
- Customer's fair-housing compliance program owns final
  review.

## 8. Known limitations

- **Generative AI bias.** Training data may reflect biases;
  customer review essential.
- **Performance claims require substantiation.** Reviewer
  gates but customer owns substantiation ticket.
- **Platform-advertiser compliance.** Meta / Google / etc.
  advertiser rules are customer's to maintain.
- **Influencer-contract compliance.** Cyrenza's influencer-
  strategy agent supports; customer executes.

## Contact

- [`marketing-aisafety@cyrenza.com`](mailto:marketing-aisafety@cyrenza.com)
- [`aisafety@cyrenza.com`](mailto:aisafety@cyrenza.com)
- Shared:
  [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md)
