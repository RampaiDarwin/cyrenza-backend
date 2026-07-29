# Security Control Register

**Status:** Initial Phase 0 register

`Evidence` identifies current repository proof only. It does not establish
production operation or independent assurance.

| ID | Control objective | Current state | Required acceptance evidence |
|---|---|---|---|
| SEC-001 | Prevent server-side requests to prohibited networks | Partial | redirect-aware IPv4/IPv6 validation and deployed-environment proxy guard implemented; provision and test the network egress policy |
| SEC-002 | Separate tenant and platform administration | Partial | distinct principal contract, route trees and negative tests implemented; replace the remaining database GUC bridge and exercise workforce provisioning |
| SEC-003 | Keep secrets and development material out of images | Partial | `.dockerignore`, multi-stage non-root image and static invariants implemented; image-content test and scanner remain |
| SEC-004 | Enforce least-privilege database identities | Partial | runtime no longer performs migrations or RLS DDL; provision roles, remove the GUC compatibility grant, and run privilege tests on real PostgreSQL |
| SEC-005 | Enforce tenant isolation in vector retrieval | Partial | native tenancy configuration and real cross-tenant negative tests |
| SEC-006 | Use enterprise identity with internal authorization | Partial | RS256 issuer/audience validation, required Organization binding, internal role resolution and workforce permission contract implemented; provisioning and live Auth0 integration remain |
| SEC-007 | Enforce machine credential scope and lifecycle | Partial | closed route scopes, mandatory expiry, soft revocation, service-principal identity and negative tests implemented; rotation workflow remains |
| SEC-008 | Quarantine and inspect hostile uploads | Partial | durable logical quarantine, structural/ClamAV gate, blocked reads and blocked CRE extraction implemented; streaming intake, separate storage boundary and hostile parser sandbox remain |
| SEC-009 | Produce complete tamper-evident audit history | Partial | event coverage map, durable append-only sink, integrity and delivery tests |
| SEC-010 | Detect and respond to security events | Target | detection catalogue, routed alerts, exercised incident runbook and retained exercise evidence |
| SEC-011 | Protect software supply chain | Blocked | lock file, SAST, secret/dependency/container/IaC scans, SBOM and signed image |
| SEC-012 | Deploy reproducible least-privilege infrastructure | Blocked | one approved Terraform root, plan review, policy checks and deployment smoke evidence |
| SEC-013 | Protect customer data sent to AI providers | Partial | data-class/provider policy, contractual retention evidence, redaction policy and tenant controls |
| SEC-014 | Enforce retention, deletion and legal hold | Partial | data inventory, lifecycle tests, backup treatment and legal-hold conflict procedure |
| SEC-015 | Control consequential AI actions | Partial | tool capability policy, authorization, confirmation, idempotency and prompt-injection tests |
| SEC-016 | Recover customer data and service | Target | approved RTO/RPO, restoration tests and incident exercise evidence |
| SEC-017 | Minimize diagnostic and error exposure | Partial | internal metrics/docs, safe health response, central error mapping and redaction tests |
| SEC-018 | Govern connector authorization and credentials | Partial | atomic OAuth state, PKCE where applicable, tenant binding, revoke/rotate audit and KMS root |

## Release Rule

`Blocked` means the control has a known material deficiency. A production
release containing real customer data requires an explicit security decision
for every blocked item. Risk acceptance must name the owner, scope, expiration,
compensating control, and remediation date; silence is not acceptance.
