# Cyrenza Engineering Architecture

This directory is the authoritative entry point for Cyrenza's product and
technical architecture.

> **Company-category boundary:** Architecture documents define the product and
> its implementation; they do not define the company or its public claims. The
> company constitution and claim authority are
> [`../strategy/cyrenza_company_decisions_2026-08-24.md`](../strategy/cyrenza_company_decisions_2026-08-24.md).

Cyrenza's product is an enterprise commercial real estate production system
powered in part by AI. It is not a generic AI platform with CRE labels. The
product entries are New instruction, Deals, Vault, and Firm Intelligence. The
Assistant is the continuous interaction throughout them; Tabular is one
structured result form of that interaction. The backend may be sophisticated,
but every production capability must directly support that lifecycle, CRE
execution, enterprise administration, or platform security.

## Authority

The documents below distinguish three states:

- **Current**: implemented in production code and covered by identified tests.
- **Target**: an approved architectural destination that still requires work.
- **Claimable**: implemented, operationally exercised, and supported by current
  evidence that can be shown to a customer or auditor.

Target architecture is not a customer claim. Code is not operational evidence.
No security, privacy, residency, availability, or compliance statement is
claimable merely because it appears in a roadmap or design document.

## Authoritative Documents

1. [`../product/cyrenza_product_constitution.md`](../product/cyrenza_product_constitution.md)
   defines the controlling product and implementation boundary.
2. [`enterprise_cre_platform.md`](./enterprise_cre_platform.md) defines the
   product, engineering model, domain boundaries, and end-to-end transaction
   flow.
3. [`subsystem_disposition.md`](./subsystem_disposition.md) classifies major
   backend surfaces as keep, simplify, replace, remove, or investigate.
4. [`security_trust_architecture.md`](./security_trust_architecture.md) defines
   identities, authorization, trust boundaries, privileged access, and the
   security control model.
5. [`context_and_memory.md`](./context_and_memory.md) defines the one Assistant
   context envelope, provider states, private receipt and memory authority.
6. [`document_intelligence.md`](./document_intelligence.md) defines secure
   ingestion, OCR, extraction, review, and evidence requirements.
7. [`retrieval_and_firm_intelligence.md`](./retrieval_and_firm_intelligence.md)
   defines Deal retrieval, Vault search, RAG, and curated Firm Intelligence.
8. [`deployment_and_operations.md`](./deployment_and_operations.md) defines the
   deployable architecture, software supply chain, reliability, and operations.
9. [`database_roles.md`](./database_roles.md) defines schema, runtime, worker,
   and platform database privilege boundaries.
10. [`phase_0_acceptance.md`](./phase_0_acceptance.md) records remaining Phase 0
   decisions and the gate into implementation.
11. [`../product/cyrenza_platform_lifecycle.md`](../product/cyrenza_platform_lifecycle.md)
   defines the firm, person, workspace, context, memory, and institutional
   learning lifecycle.
12. [`../audit/platform_depth_register_2026-08-27.md`](../audit/platform_depth_register_2026-08-27.md)
    records which platform capabilities are code-tested, live-local,
    environment-gated, or still empirical.

The product-facing API boundary remains
[`../api/four_section_contract.md`](../api/four_section_contract.md).

## Superseded Material

Older strategy, compliance, operations, and infrastructure documents remain
useful as historical research. They are not authoritative when they conflict
with this index. In particular:

- `infrastructure_charter.md` records a prior AWS target, not deployed reality.
- `data_residency_and_zdr.md` contains a mixture of current observations and
  unimplemented deployment tiers.
- `docs/compliance/_shared/platform_security_baseline.md` is a target control
  catalogue, not evidence that the controls operate.
- agent consultation, generic batch, corpus, memory, reviewer, and routing
  runbooks are subject to the subsystem disposition review.

These documents must be corrected, archived, or rewritten before being used in
customer, procurement, or compliance material.
