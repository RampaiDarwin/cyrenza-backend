> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# Platform Security Baseline

**Status:** TARGET CONTROL CATALOGUE — NOT CURRENT ASSURANCE EVIDENCE
**Owner:** CISO + General Counsel
**Last updated:** 2026-04
**Review cadence:** 12 months maximum; re-review on material control change.

> **Do not provide this document to customers as evidence that the listed
> controls operate.** The repository does not currently substantiate every
> statement below, and some statements conflict with deployable
> infrastructure. Each control must be rewritten as implemented, target, or
> not applicable and linked to an owner, test or operational evidence ID
> before it becomes claimable. See
> `docs/architecture/README.md` and
> `docs/architecture/security_trust_architecture.md`.

This document describes the baseline security controls that apply
across every vertical + every tenant on the Cyrenza platform.
Per-vertical packs layer vertical-specific controls and regulatory
posture on top of this baseline — the controls here are the common
denominator.

## Scope

- Cyrenza Platform backend + frontend
- Tenant data in Cyrenza Vault + RAG indexes
- Tenant chat transcripts + artifact products
- Connector-ingested data (QuickBooks, HubSpot, etc.)
- Model interactions with Anthropic / OpenAI / Google APIs
- Administrative + audit logs

## Assurance framework

Cyrenza's controls are designed against the following recognised
frameworks. Attestation documents + certificates are listed in the
`README.md` "Referenced assurance artifacts" section.

- **SOC 2 Type II** — Trust Services Criteria (Security, Availability,
  Confidentiality, Processing Integrity, Privacy).
- **ISO 27001:2022** — Information Security Management System.
- **CSA STAR CAIQ** — Cloud Security Alliance baseline.
- **NIST Cybersecurity Framework 2.0** — referenced for governance
  + tiered maturity.

## Control domains

### 1. Governance + risk management

- Board-level cybersecurity oversight via the audit committee.
- CISO reports to CEO with dotted line to Board audit committee.
- Annual risk assessment covering product, infrastructure, vendor,
  and human risks.
- Documented information-security policy set reviewed annually
  (access control, acceptable use, data classification, incident
  response, vendor risk, encryption, change management, physical
  security, remote work, data retention + disposal).

### 2. Identity + access management

- Workforce identity: SAML SSO required for all administrative
  access. MFA enforced on all workforce accounts. Conditional
  access policies (device compliance, geographic, risk-score).
- Customer identity: SSO (SAML / OIDC) available on all plans;
  MFA required for administrative roles.
- Least-privilege + just-in-time: production access gated by
  ticket-based approval with time-bound grants.
- Segregation of duties: developers have no standing production
  access; production deploys go through protected CI pipelines.
- Access review: quarterly for administrative roles, semi-annual
  for standard roles.

### 3. Data protection

- **Encryption at rest:** AES-256 on all persisted data (Postgres,
  Weaviate, GCS / S3 vault storage, Redis). Keys managed in
  KMS (Google KMS on GCP deployments); key rotation on vendor-
  default cadence with documented key-rotation runbook.
- **Encryption in transit:** TLS 1.2+ for all customer + internal
  traffic. TLS 1.3 where supported. Certificate management via
  managed CAs (Let's Encrypt for web, Google-managed for GCP-
  internal).
- **Connector credential encryption:** Fernet (symmetric AES-128
  in CBC mode with HMAC-SHA256) for OAuth tokens + API keys at
  rest (`cyrenza.connectors.crypto`). Envelope encryption with KMS
  available for enterprise tenants (`cyrenza.connectors.
  crypto_envelope_kms`).
- **Tenant isolation:** PostgreSQL Row-Level Security (RLS) on
  every `tenant_id`-bearing table. `SET LOCAL app.current_tenant_id`
  via parameter binding (no f-string interpolation).
  Startup-time integrity check in `security/rls_audit.py` refuses
  to serve traffic if any expected policy is missing. Weaviate
  tenant isolation via multi-tenancy feature.

### 4. Application security

- **Secure SDLC:** Threat modeling for new features. Static
  analysis (Ruff + custom security linters) on every PR.
  Dependency scanning (Dependabot). Secret scanning (GitHub
  push protection + custom guard in CI).
- **Input validation:** Prompt-injection detection
  (`security/prompt_guard.py`). File-upload sanitization
  (type, size, content, path-traversal). Tenant-id format
  validation on every auth path. Raw-SQL use baselined +
  CI-gated per router.
- **Authenticated endpoints:** CI gate
  (`test_protected_routers_have_auth.py`) enforces
  `Depends(get_current_user)` on every `/v1/` route.
- **Session security:** JWT access tokens + Redis-backed refresh
  token rotation. Refresh tokens stored with TTL + bound to
  user + tenant.
- **Rate limiting:** Per-tenant + per-user rate limits via Redis
  counters.

### 5. Infrastructure security

- **Cloud platform:** Primary GCP; secondary AWS support in
  enterprise tier. Shared-responsibility model.
- **Network:** VPC segmentation (production / staging / dev
  isolated). Private-service-connect for database + caching.
  WAF at perimeter. DDoS mitigation via Cloud CDN.
- **Secrets management:** All application secrets in GCP Secret
  Manager / AWS Secrets Manager. No secrets in code, config,
  or environment files in source control. Secret rotation
  cadences per type (see key management runbook).
- **Logging + monitoring:** Structured logs (structlog) with
  tenant-context binding. OpenTelemetry distributed tracing.
  Prometheus metrics with tenant-cardinality cap
  (`observability/cardinality.py`). Centralised log aggregation.
- **Endpoint security:** Workforce devices enrolled in MDM.
  Disk encryption (FileVault / BitLocker). Anti-malware + EDR.
  Patching within 30 days (critical within 7).

### 6. Third-party + supply chain

- **LLM providers:** Anthropic, OpenAI, Google. Business-associate /
  enterprise-grade agreements in place. Data processing terms
  address no-model-training on customer data. Data residency
  per tenant geography.
- **Connectors:** OAuth2 + API key flows. Provider credentials
  encrypted with Fernet at rest. Connector-level data minimization.
  Credential rotation support.
- **Vendor risk management:** Pre-engagement security review for
  all processors. Annual SOC 2 review for tier-1 vendors. DPAs
  with all processors handling personal data.

### 7. Incident response + business continuity

- **IR plan:** Documented IR plan with 24x7 on-call rotation.
  Severity taxonomy (P1 tier-1 customer-impacting / P2
  tier-2 availability / P3 internal / P4 low). Runbooks per
  common incident type.
- **Breach notification:** Customer notification commitments
  aligned with applicable laws (GDPR 72h, CCPA 45-day, state
  breach-notification laws, sector-specific). Contractual
  commitments may be stricter than law.
- **Business continuity:** Multi-region active-active for
  primary customer-facing services. Daily backups with
  cross-region replication. Quarterly DR exercise. Annual
  full BCP test.
- **RTO / RPO:** Target RTO 4 hours / RPO 15 minutes for
  tier-1 services.

### 8. Data classification + retention

- **Classification scheme:** Public / Internal / Confidential /
  Restricted. Customer content is Restricted by default.
- **Retention:** Customer chat + vault content retained per
  tenant's admin-configured retention policy. Operational logs
  90 days in hot, 13 months cold. Audit logs 7 years.
  Deletion via tenant-initiated API + GDPR / CCPA-driven
  purge endpoints.
- **Backup retention:** Daily 30 days, weekly 12 weeks,
  monthly 12 months. Backup-delete aligned with production
  delete for privacy compliance.

### 9. Privacy + regulatory

- **Privacy program:** DPO appointed. Privacy-impact assessments
  on new features processing personal data. DPIA published for
  material processing.
- **Cross-border transfers:** Standard Contractual Clauses for
  EU→third-country transfers. UK IDTA for UK→third-country.
  Data-localization-respecting deployment for EU + UK tenants
  (EU-region hosting available).
- **Consumer rights:** GDPR + CCPA + CPRA + state-omnibus-law
  rights supported via tenant admin tooling + Cyrenza-operated
  request channel (`/v1/gdpr/*` endpoints).
- **AI-specific:** EU AI Act Article 50 disclosure (AI system
  interacting with natural persons). Model-card publication.
  Human-in-the-loop disclosures in agent products.

### 10. Audit + monitoring

- **Audit logs:** Every tenant-scoped action + administrative
  action logged with actor, action, target, timestamp, and
  source. `ActivityLogRow` + `ToolInvocationAuditRow`.
- **Security monitoring:** SIEM aggregation of platform +
  infrastructure logs. Detection rules for privilege escalation,
  unusual data-access patterns, failed authentication clustering,
  known-IOC detection.
- **Continuous monitoring:** Vulnerability scanning (daily
  weekly / monthly by asset tier), configuration drift detection,
  compliance posture monitoring.

## Shared-responsibility model

Customers are responsible for:

- User account management within their tenant (provisioning,
  deprovisioning, role assignment, MFA enforcement).
- Workspace + project access control inside the tenant.
- Content hygiene (content uploaded to the platform is
  subject to Cyrenza's processing terms but governed by
  customer's underlying record-retention + handling policies).
- Connector credential lifecycle (customers authorise +
  revoke).
- BYO-inference configuration if electing the VPC-locked
  inference option.
- Incident reporting cooperation under the contract's
  incident-notification clause.

Cyrenza is responsible for:

- Platform infrastructure + application security.
- Encryption key management (unless customer elects
  BYOK option).
- Platform-level availability.
- Breach detection + notification per contractual commitment.
- SOC 2 / ISO 27001 program maintenance.
- Vendor + supply-chain risk management for platform
  dependencies.

## Requesting detailed documentation

Customers can request the following under NDA through their
account team or directly via
[`security@cyrenza.com`](mailto:security@cyrenza.com):

- SOC 2 Type II report (most recent)
- ISO 27001 certificate + Statement of Applicability
- Penetration test summary report
- CAIQ (completed)
- SIG Lite or SIG Core (completed)
- Incident response plan details (executive summary
  available without NDA)
- DR exercise summary

## Contact

- Security team: [`security@cyrenza.com`](mailto:security@cyrenza.com)
- Privacy team: [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
- Legal: [`legal@cyrenza.com`](mailto:legal@cyrenza.com)
- 24x7 incident hotline: (see engagement contract)
