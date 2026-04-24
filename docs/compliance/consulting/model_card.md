# Consulting — Model Card (Consulting Vertical Overlay)

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Overlays [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md).

## 1. Consulting agent roster

| Agent | Archetype | Tier |
|---|---|---|
| advisory-research | research | advanced |
| benchmark-analysis | analysis | advanced |
| client-proposal | draft | advanced |
| competitor-intelligence | research | advanced |
| industry-intelligence | research | advanced |
| market-research-ops | research | advanced |
| organizational-planning | planning | advanced |
| stakeholder-research | research | advanced |
| strategy-development | analysis | expert |
| transformation-research | research | expert |
| consulting-mbb-slide-builder | draft | expert |
| consulting-case-team-brief | draft | expert |
| consulting-expert-network-synthesis | synthesize | expert |

## 2. Consulting specialist reviewers (T-AE P0.7)

- `system-reviewer-consulting-strategy` — strategy, market
  entry, growth, portfolio, M&A-strategy.
- `system-reviewer-consulting-ops` — operations, operational
  review, target operating model, process redesign.
- `system-reviewer-consulting-digital-ma` — digital
  transformation, M&A integration, carve-out.
- `system-reviewer-consulting` — vertical fallback.
- `system-reviewer` — platform fallback.

## 3. Consulting-specific controls

### Engagement scoping

- `entity_type='engagement'` for per-engagement scoping.

### Firm-knowledge auto-ingest ON

- Per T-AE P0.2, Consulting tenants default to ON.
- Moat-building across engagements.
- Engagement-scope respected.
- Admin opt-out.

### Expert-network confidentiality enforcement

- System prompts: "Experts by redacted ID only."
- Reviewer: rejects artifacts containing expert names.
- Numerical claims: single-source anchor labelling.
- Audit trail.

### Cross-engagement walls

- Available for client-competitor scenarios.

## 4. Consulting artifact disclaimers

Every consulting artifact carries:

> This document is a draft produced by the Cyrenza AI platform
> at the direction of a management consultant. It is not a
> substitute for professional consulting judgment + partner
> review. Hypotheses + recommendations require independent
> validation before presentation to clients.

### MBB-style slides

> This slide is a draft. Title + messages reflect governing
> thought hypothesis + supporting evidence as of the analysis
> date. Final client-facing slides require partner / engagement-
> manager review + sign-off.

### Case team briefs

> This brief orients the case team on engagement structure +
> working hypothesis. Hypothesis is TO TEST, not advocated.
> Week-1 deliverable refines based on team insight.

### Expert network synthesis

> Expert-cited numbers are single-source anchors, not market-
> validated facts. Contradictions between experts are
> surfaced, not averaged. External validation is pending
> before market-fact framing. Experts identified by redacted
> ID only per expert-network contract.

## 5. Expert-network contract compliance

Cyrenza's consulting-expert-network-synthesis agent is
designed to assist — not replace — customer's expert-
network-contract compliance program.

- Redacted-identifier format in all outputs.
- Numerical-claim anchoring (not market-fact framing).
- Audit trail for forensic-review if question arises.
- Customer retains final review + compliance responsibility.

## 6. EU AI Act posture

- Consulting-B2B typically not high-risk.
- HR-decision-making consulting for clients could be
  high-risk under Annex III point 4.
- Transparency + Article 50 disclosures.

## 7. Known limitations

- **Not a licensed professional.** Consulting advice requires
  professional judgment; artifacts are drafts.
- **Hypotheses are hypotheses.** Consulting outputs should
  be labelled as hypothesis / recommendation, subject to
  client validation.
- **Expert transcripts are one-sided.** Expert synthesis
  captures individual-expert perspectives; external
  validation recommended.
- **Industry specifics.** Sector-consulting may require
  sector-specific knowledge beyond general frameworks.

## Contact

- [`consulting-aisafety@cyrenza.com`](mailto:consulting-aisafety@cyrenza.com)
- [`aisafety@cyrenza.com`](mailto:aisafety@cyrenza.com)
- Shared:
  [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md)
