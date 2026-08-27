# Security Control Register

**Status:** Current engineering control state as of 27 August 2026
**Authority:** Engineering evidence only; not a certification, attestation or
customer assurance report.

Cyrenza tracks security across four deliberately separate states:

- **Code-tested:** implemented in the application and covered by a repeatable
  automated test.
- **Environment validation required:** implemented, but the selected production
  environment or external provider has not been exercised.
- **Operational evidence required:** the control depends on people, policy,
  recurring operation or an exercise rather than source code alone.
- **Independent assurance required:** only an authorized external assessor can
  issue the report or certificate.

These distinctions follow the actual nature of the relevant frameworks. AICPA
describes SOC 2 as an examination of service-organization controls relevant to
security, availability, processing integrity, confidentiality or privacy. ISO
describes ISO/IEC 27001:2022 as requirements for establishing, operating and
continually improving an information security management system. NIST CSF 2.0
organizes cybersecurity outcomes across Govern, Identify, Protect, Detect,
Respond and Recover. Application tests are important evidence, but they are
not a substitute for an operating security program or independent assurance.

Authoritative references:

- [AICPA SOC suite](https://www.aicpa-cima.com/resources/landing/system-and-organization-controls-soc-suite-of-services)
- [AICPA Trust Services Criteria](https://www.aicpa-cima.com/resources/download/2017-trust-services-criteria-with-revised-points-of-focus-2022)
- [ISO/IEC 27001:2022](https://www.iso.org/standard/27001)
- [NIST Cybersecurity Framework 2.0](https://www.nist.gov/publications/nist-cybersecurity-framework-csf-20)

## Current register

| ID | Control objective | Current state | Current evidence | Remaining evidence or work |
|---|---|---|---|---|
| SEC-001 | Prevent server-side requests to prohibited networks | Code-tested; environment validation required | redirect-aware IPv4/IPv6 validation, prohibited-host tests, production egress startup guard | provision and test the selected cloud egress proxy and network policy |
| SEC-002 | Separate customer, firm-admin and Cyrenza platform authority | Code-tested; environment validation required | distinct Auth0 organization/platform contracts, separate route trees, internal role resolution, negative authorization tests | exercise real workforce and customer organization provisioning with MFA and review the resulting Auth0 policies |
| SEC-003 | Keep secrets and development material out of runtime artifacts | Code-tested; environment validation required | secret guard, `.dockerignore`, non-root multi-stage image invariants, container-security tests, repository secret-pattern gates | scan the release image and deployment manifest; prove secrets come from the selected managed secret store |
| SEC-004 | Enforce least-privilege PostgreSQL identities and tenant RLS | Code-tested on real PostgreSQL | one migration owner plus runtime, identity, worker and platform identities; 232 RLS policies; clean-baseline parity; cross-tenant read/write/delete denial; dedicated-role live test and CI job | retain CI evidence per release and exercise the exact hosted database configuration |
| SEC-005 | Enforce tenant and permission isolation in vector retrieval | Code-tested; environment validation required | native Weaviate tenancy, authorized source-ID filtering, cross-tenant and ethical-wall negative tests | exercise the selected hosted Weaviate deployment and recovery process |
| SEC-006 | Use enterprise authentication with internal authorization | Code-tested; environment validation required | RS256 issuer/audience/organization validation, invitation-only firm binding, one-firm account boundary, one personal workspace, explicit shared memberships, suspension/deprovisioning tests | authenticated browser acceptance with real Auth0 users, MFA policy, SSO/SCIM only when commercially required |
| SEC-007 | Keep personal conversations, context and memory private | Code-tested | conversation-owner checks across detail, messages, tool results and citations; automatic corrections restricted to the current conversation; explicit personal preferences separated from Firm Intelligence | define customer-facing retention controls for private conversation history |
| SEC-008 | Enforce machine credential scope and lifecycle | Code-tested; operational evidence required | closed API-key route scopes, expiry, hashing, revocation and negative authorization tests | define issuance/rotation/review procedure and exercise revocation in the hosted environment |
| SEC-009 | Quarantine and inspect hostile uploads | Code-tested; Linux environment validation required | logical quarantine, MIME/size/path checks, ClamAV gate, active-content rejection, isolated parser process, explicit failed states, blocked reads before promotion | prove bubblewrap/seccomp and separate quarantine/trusted object storage on the selected Linux runtime |
| SEC-010 | Preserve attributable and tamper-evident security history | Code-tested; operational evidence required | immutable security audit rows, integrity chain, sensitive-operation activity records, tool audit, retention tests | export to an append-only centralized sink, restrict access, alert on delivery failure and retain evidence |
| SEC-011 | Detect and respond to security events | Partial implementation; operational evidence required | structured logs/metrics, security events, health redaction, several technical incident runbooks | assign incident roles, complete the incident catalogue and communications plan, configure alerts/SIEM, run and retain a tabletop plus technical exercise |
| SEC-012 | Protect the software supply chain | Substantial code-tested foundation; release controls incomplete | `uv.lock`, Ruff, Mypy, Bandit medium/high gate, dependency audit, full tests, real PostgreSQL/Redis/Vault jobs, weekly chaos job | add secret scanning at the hosting boundary, license policy, container and IaC scan, SBOM, signed provenance, immutable digest promotion and protected deployment approval |
| SEC-013 | Deploy reproducible least-privilege infrastructure | Target; blocks real-customer production | Terraform modules and deployment architecture exist but no cloud is selected or validated | choose one authoritative cloud root, review the plan, enforce policy checks, deploy privately and retain smoke/rollback evidence |
| SEC-014 | Protect data sent to AI and retrieval providers | Code-tested policy boundary; contractual evidence required | provider allowlist, evidence/context authorization, prompt-injection defenses, marker validation, no silent Firm-policy promotion | execute DPAs/enterprise terms, validate provider retention/training settings, map regional flows and approve subprocessors |
| SEC-015 | Enforce retention, deletion, export and legal authority | Code-tested foundation; operational evidence required | Vault trash/restore, retention jobs, data export/purge services, deprovisioning, archived professional records and deletion guards | approve retention schedule, legal-hold process and privacy request procedure; prove deletion/restoration behavior across backups |
| SEC-016 | Control consequential AI actions | Code-tested | reserved approvals cannot be executed by the model; durable authenticated user actions, idempotency, assignment authority, independent approval and decision separation | validate representative customer role matrices and acceptance procedures |
| SEC-017 | Recover customer data and service | Target; blocks availability and DR claims | durable application state, retry/idempotency contracts and infrastructure backup configuration targets | set approved RTO/RPO, enable PITR/versioned storage, test database/object/vector restoration, run failover and retain exercise evidence |
| SEC-018 | Govern connector authorization and credentials | Code-tested; provider validation required | OAuth state/PKCE/callback signing, tenant binding, encrypted credential envelopes, KEK rotation, explicit connector registry, durable import lifecycle | run Gmail, Outlook, Google Drive and OneDrive with real tenant policies; retain revoke/rotation evidence |
| SEC-019 | Govern vulnerabilities and secure change | Code-tested foundation; operational evidence required | PR CI, static analysis, dependency audit, regression suites and reviewed contract locks | establish severity SLAs, triage ownership, exception expiry, branch protection evidence and a recurring penetration test |
| SEC-020 | Govern security risk, vendors, workforce and access | Operational program missing | repository architecture defines target boundaries only | appoint accountable owners, approve policy set, create asset/data/vendor/risk registers, workforce onboarding/offboarding, recurring access reviews, security training and management review |

## Verified engineering evidence — 27 August 2026

- 1,467 selected application-security tests passed.
- 134 assistant conversation, context, correction and streaming tests passed.
- 39 focused private-conversation and memory-boundary tests passed.
- 14 real-PostgreSQL tests passed and one unrelated environment-dependent test
  skipped in that combined run; the dedicated five-role PostgreSQL test was
  then run independently and passed.
- The clean baseline created 109 application tables plus Alembic's bookkeeping
  table, with 232 PostgreSQL RLS policies; the private-correction scope
  database constraint was present.
- Ruff passed across application, scripts and tests.
- Mypy passed across 354 application source files.
- Bandit reported zero medium/high findings.
- `pip-audit` reported no known vulnerabilities in installed non-editable
  dependencies.
- Frontend OpenAPI generation and lock checks passed; TypeScript passed; 152
  workspace tests passed.

The evidence above proves current source and local integration behavior. It
does not prove uptime, backup recovery, alert response, vendor commitments,
workforce practice or sustained control operation in production.

## Assurance status

- **SOC 2:** not audited; no SOC 2 report exists.
- **ISO/IEC 27001:** no implemented ISMS has been independently certified.
- **Penetration test:** no independent production penetration-test report is
  recorded here.
- **Hosted production:** not yet authorized, deployed and operationally
  validated for real customer data.

Cyrenza may accurately say that it is building toward these requirements and
has implemented substantial application-security controls. It must not say
that it is SOC 2 compliant, SOC 2 certified, ISO 27001 certified,
independently penetration tested, production proven, or disaster-recovery
validated until the corresponding evidence exists.

## Release rule

No real customer data may enter a hosted production environment while
SEC-013 or SEC-017 remains unaccepted, or while any other material gap lacks a
written owner, scope, expiry, compensating control and remediation date. Risk
acceptance is a governed decision; silence is not acceptance.
