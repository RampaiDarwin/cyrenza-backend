# Phase 0 Architecture Acceptance

**Status:** In progress

## Current release boundary — 8 October 2026

This file records architecture preparation, not a declaration that the product
or a customer environment is ready. The current first-release gate is section 6
of the [fundraising readiness definition](../strategy/cyrenza_fundraising_readiness_definition_2026-08-22.md).
It requires two complete Assistant journeys: financing comparison/recommendation
and non-Deal actual-versus-budget analysis, each through source correction and
revised outputs. Actual-model completion, application intake, browser continuity,
firm/source authorization, bounded recovery and a reproducible frozen version
are required together. The current product constitution governs their UI and
ownership; architecture completion does not replace these acceptance results.

The local fundraising candidate and a real-firm pilot have separate gates.
Hosted identity/provider approval, customer retention rules, operational
restoration and permissioned independent professional acceptance apply before
the relevant customer operation. They do not require inventing more visible
product modules or delaying every truthful local demonstration. No deployment
is authorized by either document. Existing open architecture obligations below
remain open until their own recorded proof; older checkmarks do not certify a
current release.

Phase 0 is complete only when the target architecture is coherent enough to
govern implementation and contradictory legacy material cannot be mistaken for
current capability.

## Completed

- [x] Canonical Assistant interaction and optional Collection continuity defined
- [x] Modular-monolith engineering model
- [x] Authoritative CRE domain and state-ownership principles
- [x] Initial subsystem disposition register
- [x] Identity, authorization and privileged-access target
- [x] Trust-boundary and immediate security-blocker definition
- [x] Secure document-intelligence lifecycle
- [x] OCR, extraction and evidence quality specification
- [x] Retrieval and Firm Intelligence architecture
- [x] RAG benchmark and complexity policy
- [x] Deployment, durable-work and software-supply-chain requirements

## Open Decisions

- [ ] Select and approve one production cloud and primary region
- [ ] Decide the production model and embedding provider posture by data class
- [x] Select native Weaviate tenant isolation as the code-level vector contract
- [x] Approve Auth0 Organizations and code-level identity contract
- [ ] Approve Auth0 enterprise connection and provisioning operations
- [ ] Verify the first-release transaction and non-Deal assignment boundaries
- [x] Select ClamAV as the deployed malware decision service
- [ ] Select the hostile-document parser sandbox
- [ ] Define initial customer data classes, retention defaults and legal holds
- [ ] Define pilot SLO, RTO and RPO
- [ ] Assign owners for security, privacy, infrastructure and incident response
- [ ] Build the threat and control register with implementation evidence IDs
- [ ] Reconcile or archive contradictory infrastructure and compliance documents
- [ ] Verify the reviewed OpenAPI contract on the frozen backend/frontend candidate

## Phase 1 Entry Gate

Implementation may begin on an item before every commercial decision closes
only when:

1. its target architecture is settled,
2. the change does not pre-empt an open cloud or vendor decision,
3. current behavior and migration impact are tested,
4. security and tenant-isolation acceptance criteria are explicit, and
5. the work removes or reduces complexity rather than adding a parallel path.

The first eligible implementation slice is cloud-independent:

1. remove unsupported compliance claims from customer-facing material,
2. close the container build-context leak,
3. enforce application-level SSRF controls,
4. separate tenant administration from platform operations,
5. define and enforce API-key scopes,
6. prepare the database role separation without selecting a cloud.

## Implementation Started

- [x] Added an explicit Docker build-context allow boundary.
- [x] Replaced the root, build-tool-bearing image with a multi-stage,
  unprivileged runtime image.
- [x] Added static container security invariants.
- [x] Added application-side IPv4/IPv6 destination validation before the
  initial web fetch and every redirect.
- [x] Enforced a controlled outbound proxy as a deployed-environment startup
  requirement.
- [x] Enforced the response-size limit while streaming.
- [x] Separated tenant administration from platform operations.
- [x] Added closed API-key scopes, service-principal identity, expiry and
  revocation.
- [x] Removed runtime schema mutation and separated migration configuration.
- [x] Quarantined every unsupported customer-facing compliance pack.
- [x] Locked Auth0 RS256, audience, issuer, Organization and internal-role
  resolution contracts.
- [x] Added a fail-closed Vault quarantine and malware promotion gate.
- [x] Added a local CRE OCR, extraction, evidence and permission-aware
  retrieval quality corpus.
- [x] Required native Weaviate tenant collections for documents and memories.
- [x] Applied Vault ACL, Deal, workspace and ethical-wall scope before vector
  retrieval.
- [x] Applied Firm Intelligence class and visibility filters before vector
  retrieval.
- [ ] Build and scan the resulting image in the release pipeline.
- [ ] Provision and verify the deny-by-default production egress proxy.
- [x] Validate native tenant creation, isolated query/write behavior and
  deletion against live Weaviate using a temporary collection.
- [x] Rebuild the current local shared collections side by side and verify
  tenant sets, UUIDs, properties, vectors and application-level isolation.
- [ ] Validate vector backup and restore.
