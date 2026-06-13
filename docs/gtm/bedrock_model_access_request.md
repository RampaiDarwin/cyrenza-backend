# Bedrock — Anthropic model-access use-case form (paste-ready)

One-time submission per AWS account (or org management account) before
first Claude invocation on Bedrock. Every answer below is true; the
decision-support framing is accurate AND the right answer for approval.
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

> Cyrenza is a B2B platform for commercial real estate firms (investment
> teams, REITs, and property-finance lenders). Our AI agents draft
> professional work product — investment committee memos, credit memos,
> lease abstracts, and rent-roll analyses — grounded in each customer
> firm's own deal documents. Every figure carries an inline citation to
> its source document, and a verification step rejects any citation that
> cannot be traced, so outputs are auditable rather than free-form
> generation. The work product is reviewed and owned by licensed CRE and
> finance professionals before any use; Cyrenza does not make automated
> lending, credit, or investment decisions and does not act
> autonomously. Users are authenticated staff at the customer firm
> operating within a multi-tenant, access-controlled workspace.

## Short variant (~50 words, for char-limited boxes)

> B2B platform for commercial real estate firms. AI agents draft cited,
> source-grounded investment and credit memos from each firm's own deal
> documents, with a verification step that rejects untraceable citations.
> Outputs are human-reviewed decision support for licensed professionals
> — not automated lending or investment decisions.

## If asked: "consequential decisions for individuals"

> No. Cyrenza produces analytical work product (memos and analyses) that
> licensed professionals review, edit, and sign off on before use. The
> platform does not make or automate lending, credit, tenancy, or
> investment decisions, and does not take autonomous action affecting any
> individual. Every quantitative claim is cited to a source document for
> human verification.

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
Notes: confirm Cyrenza, Inc's registered jurisdiction before any field
that demands the entity's legal country (HQ/operations is South Africa).
Submit in the same AWS account + region where you requested Claude model
access; approval is typically minutes to a few hours.
