# Bedrock — Anthropic model-access use-case form (historical draft)

> **Do not submit this historical draft as written.** Provider use-case forms
> must be checked against the current system configuration, corporate facts,
> and the external-claim boundary in
> [`../strategy/cyrenza_company_decisions_2026-08-24.md`](../strategy/cyrenza_company_decisions_2026-08-24.md).

This was prepared for the one-time submission required before an initial Claude
invocation on Bedrock. Every operational and corporate answer must be
revalidated before a future submission.
Company facts mirror `aws_activate_application.md`.

## Short fields

| Field | Answer |
|---|---|
| Company name | Cyrenza, Inc |
| Company website | https://www.cyrenza.com |
| Industry | B2B software for commercial real estate (CRE) |
| Anthropic models requested | Claude (Sonnet + Opus, current generation) |
| Are end users the general public? | No — business users at the customer firm |
| Automated decisions with legal/significant effects on individuals? | No — human-reviewed decision support (see below) |

## Primary use-case description (free-text — ~120 words)

> Cyrenza, Inc. is building software-delivered professional-production
> capacity for commercial real estate firms. Its software uses AI to interpret
> customer-provided Deal documents and coordinate bounded production work such
> as rent-roll review, underwriting schedules, and draft decision materials.
> Material facts remain connected to source evidence, calculations are owned by
> deterministic CRE services, and unsupported or conflicting evidence is
> exposed for resolution. Authenticated professionals at the customer firm
> review the work, provide institutional judgment, approve it, and retain all
> lending, credit, and investment authority. The software does not autonomously
> make or approve those decisions.

## Short variant (~50 words, for char-limited boxes)

> Cyrenza is building a professional-production system for CRE firms. AI helps
> interpret Deal evidence and coordinate bounded work; source evidence,
> deterministic calculations, customer professional review, and human decision
> authority remain controlled. The software does not make or approve lending,
> credit, or investment decisions.

## If asked: "consequential decisions for individuals"

> No. Cyrenza produces reviewable analytical work that authorized professionals
> at the customer firm review, correct, and approve before use. The software
> does not make or automate lending, credit, tenancy, or investment decisions
> and does not take autonomous action affecting any individual. Material facts
> remain connected to source evidence for professional verification.

## If asked: "how are outputs shown to end users / misuse safeguards"

> Outputs are shown to authenticated staff at the customer firm inside a
> multi-tenant workspace with row-level tenant isolation. Generated
> documents carry source citations and a verification gate that flips an
> artifact to a failed review state when a citation cannot be resolved to
> real source content, so fabricated references are caught before
> delivery rather than reaching a user unflagged.

## If asked: expected volume / pattern

> Low initial volume — pilot stage, a small number of design-partner
> firms. Bursty per-document synthesis (long-form memo generation), not
> high-QPS consumer traffic.

---
Notes: confirm Cyrenza, Inc.'s registered jurisdiction and operating location
from current corporate records before answering either field. Do not infer the
company's legal identity or market positioning from the founder's location.
Submit in the same AWS account + region where you requested Claude model
access; approval is typically minutes to a few hours.
