# Assistant result authority

> **Convergence notice — 31 August 2026:** Product composition in this document
> is superseded by
> [`cyrenza_product_constitution.md`](./cyrenza_product_constitution.md).
> In particular, the Assistant and Tabular are not separate working surfaces.
> The evidence, version, staleness and authority requirements below remain
> useful implementation requirements while their ownership is consolidated.

## Product boundary

The professional has one continuous interaction with the Assistant. A direct
answer, recommendation, analysis, memorandum, explanation, document or Tabular
result is one possible form of that interaction. It is not a separate product
called Brief, Professional Work, Workpaper or Tabular.

The backend may persist an internal versioned synthesis record so it can bind a
result to exact evidence, Tabular cells, deterministic calculations, assumptions
and required professional judgment. `ProfessionalBrief*` remains an internal
implementation name while that storage is migrated; it must not appear in the
Assistant tool schema, presentation kinds, visible navigation or customer copy.

## Ownership

The current implementation places durable consequential results beneath a
Professional Work record. That is an observed compatibility state, not the
locked future ownership model. During convergence its necessary evidence,
version, review and acceptance responsibilities must move beneath the
canonical instruction/result lifecycle or remain only as a minimal internal
authority record. Ordinary questions, research and temporary drafts never
create that authority state automatically.

A result may concern a Deal, Property, lease or document set. A Deal is not
required unless the instruction is genuinely transaction-scoped.

## Content

A versioned Assistant result may contain:

- the professional question and current conclusion;
- ordered narrative sections;
- claims classified as evidence, assumption, calculation, precedent or
  professional interpretation;
- selected Tabular ranges and deterministic analysis references;
- material matters, alternatives and recommendations;
- required professional judgment;
- claim-level sources and exact source versions;
- staleness, revision and acceptance state.

It never copies authoritative calculations into prose as a second source of
truth. It references admitted evidence, Tabular cells, deterministic analysis
and governed Firm Intelligence.

## Change and authority

When a referenced source, assumption, calculation or Tabular cell changes, the
dependent result becomes stale. Cyrenza may compose a new version, but never
silently replaces an accepted version.

The following acts remain separate:

1. reviewing a Tabular schedule;
2. accepting the bounded assignment result;
3. accepting a produced XLSX, DOCX or PDF version;
4. exercising investment, credit, transaction or operational authority.

The Assistant may prepare results. It cannot exercise client authority.

## Outputs

Documents and models are outputs produced through the Assistant from the
governed result and its Tabular basis. They retain the exact source and content
snapshot used to produce them. Returning an output does not erase the result;
accepting an output does not approve the underlying assignment or authorize a
Deal.

## Acceptance tests

The system must prove that:

- Home can create and resume a result without a Deal;
- a Deal-scoped result and its Tabular basis remain connected;
- restricted evidence cannot leak through derived content;
- source and Tabular changes make dependent claims stale;
- accepted versions remain immutable through correction;
- outputs identify the exact governed basis used to produce them;
- streamed, recovered and reloaded results render identically;
- Assistant tools and customer-facing contracts do not introduce Brief as a
  separate product surface.
