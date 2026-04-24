# Finance — Model Card (Finance Vertical Overlay)

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Overlays the shared
[`../_shared/standard_model_card.md`](../_shared/standard_model_card.md)
with finance-specific disclosures + controls.

## 1. Finance-vertical agent roster

Finance agents in production (28 at plan-target):

| Agent | Archetype | Tier | Description |
|---|---|---|---|
| audit-support | support | advanced | Audit support + PBC preparation |
| cost-analysis | analysis | advanced | Cost breakdown analysis |
| credit-risk | analysis | expert | Credit risk analysis |
| deal-diligence | review | expert | M&A + deal diligence |
| financial-reporting | reporting | advanced | Financial reporting support |
| forecast-modeling | modeling | expert | Forecast + projection modeling |
| fpa-research | research | advanced | FP&A research + analysis |
| portfolio-intelligence | analysis | expert | Portfolio analytics |
| treasury-research | research | advanced | Treasury + cash management |
| valuation-analysis | analysis | expert | DCF + comps + precedents |
| finance-pitchbook-production | draft | expert | Pitchbook production |
| finance-lp-letter | draft | advanced | LP quarterly letter |
| finance-credit-memo | draft | expert | Senior-debt credit memo |
| finance-lbo-model-narrative | draft | expert | LBO model narrative |
| finance-s1-section-drafting | draft | expert | S-1 section drafting |

## 2. Finance-vertical specialist reviewers (T-AE P0.7)

- `system-reviewer-finance-ma` — M&A, SPA/APA, valuation,
  sellside + buyside diligence.
- `system-reviewer-finance-pe-credit` — PE / VC credit memos,
  fund strategy, LP letters, capital allocation.
- `system-reviewer-finance-ecm-dcm` — ECM, DCM, roadshow,
  pitchbook, S-1 / S-4 / 10-K sections, underwriting.
- `system-reviewer-finance-research` — sell-side + buy-side
  research, equity analysis, credit research.
- `system-reviewer-finance` — generic finance fallback.
- `system-reviewer` — platform fallback.

## 3. Finance-specific controls

### Chinese walls + MNPI

- `WallRow` two-sided wall model (migration 067).
- Deal scoping via `entity_type='deal'` on memories + vault
  files (migration 066).
- Admin UI at `/v1/admin/walls/*` for lifecycle management.
- Audit log captures every wall-relevant retrieval.

### Firm-knowledge default OFF

- Per T-AE P0.2, Finance tenants default to
  `firm_knowledge_auto_index=False`.
- Admin may opt in with explicit awareness of cross-deal
  + Chinese-wall implications.
- Rationale: MNPI + Chinese-wall risk outweighs firm-
  knowledge moat for Finance.

### Enhanced provenance

- Every number in finance artifacts cites source.
- Financial model references traceable.
- Market-data + benchmark sources cited explicitly.

### SOC 1 Type II (Enterprise)

- Available on Enterprise tier.
- Supports customer's auditor reliance for ICFR-relevant
  Cyrenza controls.
- Annual report refreshed.

## 4. Fiduciary-posture disclosures

- **Not a fiduciary.** Cyrenza is a tool used by financial
  professionals; fiduciary duties remain with the customer
  adviser / fund manager.
- **Not investment advice.** Agent outputs are analytical
  support + not personalised investment advice.
- **Artifact disclaimers.** Every finance artifact carries:

> This document is a draft produced by the Cyrenza AI
> platform at the direction of a financial professional. It
> is not investment advice + is not a substitute for
> professional + supervisory review. Verify assumptions,
> data sources, + conclusions before reliance. MNPI
> considerations are the firm's responsibility.

## 5. Citation + accuracy

- `[PROV:]` markers for vault-sourced content.
- `[WEB:]` markers for web-sourced content with trust-tier.
- `[FACT:]` markers for structured facts (knowledge-graph,
  answer-box, aggregates).
- Every market-data number requires source.
- Reviewer enforces citation coverage (80% minimum).

## 6. EU AI Act posture

- Financial-services use may be high-risk under Annex III
  (credit-scoring, risk-pricing for individuals).
- B2B institutional use typically lower-risk.
- Per-use-case assessment supported.
- Article 50 disclosures on AI-generated content.
- Technical documentation available for high-risk
  deployments.

## 7. DORA alignment (EU customers)

- Cyrenza categorised as ICT Service Provider per
  customer's registry.
- Contractual terms per DORA Article 30.
- Incident reporting aligned.
- Operational-resilience testing at platform level.

## 8. Known limitations

- **Financial markets are dynamic.** Training-data cutoffs
  mean recent market events require web-search + firm-
  knowledge augmentation.
- **Accuracy is critical.** Numerical errors in finance
  have material consequences. Reviewer + quality-gate
  mitigate but humans must verify.
- **MNPI is sensitive.** Misclassification or wall-bypass
  creates securities law exposure. Configuration quality
  is customer responsibility.
- **Jurisdictional complexity.** Cross-border transactions
  require jurisdictional specificity — verify with
  counsel.

## 9. Transparency

- Model card updated 6 months.
- Material changes disclosed within 30 days.
- Customer audit rights preserved.

## Contact

- Finance AI / model inquiries:
  [`finance-aisafety@cyrenza.com`](mailto:finance-aisafety@cyrenza.com)
- Platform AI safety:
  [`aisafety@cyrenza.com`](mailto:aisafety@cyrenza.com)
- Shared model card:
  [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md)
