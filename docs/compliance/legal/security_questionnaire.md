# Legal — Security Questionnaire Response Bundle

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

This bundle pre-fills the common security questionnaire formats
law firms send to prospective technology vendors. It references
Cyrenza's SOC 2 Type II report + CAIQ + SIG Core
for line-item answers and supplements with Legal-vertical-specific
controls.

## 1. SIG Lite — Standardized Information Gathering (shared assessments)

### Organization

- **Company name:** Cyrenza Inc.
- **Headquarters:** [Address per operating entity]
- **Primary URL:** <https://cyrenza.com>
- **Privacy URL:** <https://cyrenza.com/privacy>
- **Regulated business lines:** No — Cyrenza is a SaaS provider,
  not itself a regulated financial institution or healthcare
  covered entity.
- **CISO:** [Named]
- **DPO:** [Named]
- **Subprocessors published:** Yes — see DPA subprocessor list.

### Security program

- **ISMS:** ISO 27001:2022 certified.
- **SOC 2 Type II:** Current; annual refresh. Latest report
  available under NDA.
- **NIST CSF mapping:** Documented. Tiered maturity target: Tier 3.
- **Penetration testing:** Annual independent red-team.
- **Vulnerability management:** Continuous scanning.
  Critical vulns patched within 7 days; high within 30.
- **Bug bounty:** Private program (HackerOne).
- **Secure development:** Documented SDLC with threat modeling,
  static analysis, dependency scanning, secret scanning.
- **Security training:** All workforce annually; role-specific
  for engineering + operations.

### Infrastructure

- **Cloud:** Primary GCP; AWS support in Enterprise tier.
  Data-residency in-region.
- **Shared-responsibility model:** Published; customer-side
  responsibilities documented.
- **Network security:** VPC isolation by environment. Private
  Service Connect for database access. WAF at perimeter.
  DDoS mitigation via Cloud CDN.

### Access control

- **Workforce IAM:** Okta SSO + MFA required. Conditional
  access. JIT access for production via ticket-based approval.
- **Customer IAM:** SSO (SAML + OIDC), MFA required for admins.
  Roles + permissions enforced at API level + UI.
- **Privileged access management:** Session-recording, break-
  glass process, quarterly access reviews.

### Data protection

- **Encryption at rest:** AES-256 (KMS-managed keys).
- **Encryption in transit:** TLS 1.2+ (1.3 where supported).
- **Tenant isolation:** Postgres Row-Level Security on every
  tenant-scoped table. Weaviate multi-tenancy. Integrity check
  at startup refuses to serve if RLS policies missing.
- **Connector credentials:** Fernet at rest. Envelope
  encryption with KMS available per tenant.
- **Tokenization:** N/A (no payment processing).

### Operational

- **Logging + monitoring:** Structured logs with tenant context.
  SIEM aggregation. OpenTelemetry distributed tracing.
  Detection rules for privilege escalation + anomaly.
- **Backup:** Daily full + incremental; cross-region replication.
  Backup retention 30 days hot, 12 months cold. Backup-delete
  aligned with production delete.
- **DR / BC:** Multi-region active-active for customer-facing
  tier-1 services. Quarterly DR exercise. Annual full BCP.
  RTO 4h / RPO 15min.

### Incident management

- **IR plan:** Published (see
  [`incident_response_plan.md`](incident_response_plan.md)).
  24x7 on-call rotation.
- **Breach notification:** 72 hours customer notification SLA
  for confirmed Tier-1 incidents + regulator notification per
  applicable law. Legal-specific timelines in IR plan.
- **Post-incident:** Formal post-mortem + shared with affected
  customers. Root-cause + remediation documented.

### Legal + compliance

- **GDPR / UK GDPR:** Yes — SCC + UK IDTA in place.
  EU / UK DPA available. EU-region hosting option.
- **CCPA / CPRA / state-omnibus:** Yes — consumer-rights
  supported via tenant tooling + operator channels.
- **ABA Model Rule 1.6 (legal):** See
  [`compliance_narrative.md`](compliance_narrative.md) for
  law-firm-specific control mapping.
- **Legal hold:** On-demand legal-hold freeze of customer data
  per contractual terms.

### Third-party + supply chain

- **Subprocessors:** Published; notified in advance of new
  subprocessors (30-day notice for material changes).
- **Vendor assessment:** SOC 2 for tier-1 processors. Annual
  reassessment. DPAs in place.
- **LLM providers:** Enterprise terms with Anthropic / OpenAI /
  Google specifying no-model-training + limited retention.
  Full provider disclosure in
  [`model_card.md`](model_card.md).

## 2. CAIQ — Cloud Security Alliance Consensus Assessments Initiative Questionnaire

**Full CAIQ (v4) available under NDA.** Highlights:

- **Application + Interface Security:** SDLC with threat modeling,
  SAST, DAST, dependency + secret scanning. Authenticated API
  with OAuth2 + JWT. Input validation + output encoding.
- **Audit Assurance + Compliance:** SOC 2 Type II, ISO 27001,
  GDPR-ready, third-party audit annually.
- **Business Continuity Management:** Published BCP + DRP.
  Quarterly DR, annual BCP exercise.
- **Change Control + Configuration Management:** Protected
  branches, code review required, CI-gated deploys, IaC for
  infrastructure.
- **Data Security + Information Lifecycle Management:** Customer
  data classification (Restricted default). Tenant isolation
  via RLS. Retention per customer config. Deletion on demand.
- **Datacenter Security:** GCP-managed physical security;
  SOC 2, ISO 27001, FedRAMP High (GCP).
- **Encryption + Key Management:** AES-256 at rest, TLS 1.2+
  in transit. KMS-managed keys with documented rotation.
  BYOK / BYO VPC available.
- **Governance + Risk Management:** Board-level oversight,
  annual risk assessment, documented policies.
- **Human Resources:** Background checks for workforce.
  Confidentiality agreements. Security training.
- **Identity + Access Management:** SAML + OIDC SSO. MFA
  required. Least-privilege + JIT.
- **Infrastructure + Virtualisation Security:** Segmented
  VPCs. Security groups + firewall rules reviewed quarterly.
- **Interoperability + Portability:** API-first. Export
  on demand.
- **Mobile Security:** Workforce MDM. Customer mobile app
  (if applicable) with MDM-compatible controls.
- **Security Incident Management:** 24x7 IR team.
  24-hour response SLA. Customer notification per
  contractual terms + law.
- **Supply Chain Management:** Documented vendor management
  program. Tier-based assessment cadence.
- **Threat + Vulnerability Management:** Continuous scanning.
  SLA-based patching. External penetration testing.

## 3. AmLaw-standards questionnaire responses

Legal-industry-specific questions that go beyond generic
security questionnaires. Typical AmLaw, ILTA, or LegalTech
Hub questions + responses:

### Ethical walls + adversarial-matter isolation

**Q: How does the system prevent a lawyer on Matter A from
accessing materials related to adversarial Matter B when the
firm maintains an ethical wall?**

A: Cyrenza implements two-sided ethical-wall enforcement via
`WallRow` (migration 067). A wall identifies Matter A
entity-IDs, Matter B entity-IDs, Side-A users, Side-B users.
RAG retrieval + memory recall both filter excluded entity
content. Admin endpoints at `/v1/admin/walls/*` manage wall
lifecycle. Audit log captures every wall-relevant recall.

**Q: Can a single firm configure multiple simultaneous walls?**

A: Yes. A firm may have many active walls concurrently;
each wall is scoped by entity-type (matter, deal, etc.) +
entity-IDs + user-IDs. Walls stack — a user on multiple
walls is subject to all exclusions.

**Q: Are walls audit-testable?**

A: Yes. Every wall-filter operation writes an
`ActivityLogRow`. Our ethical-wall audit certificate
attests to the implementation of wall-enforcement during
retrieval + recall. Available on request.

### Matter management + client confidentiality

**Q: Can data be segregated at the matter level?**

A: Yes. Vault files, memories, and artifacts carry an
optional (`entity_type='matter'`, `entity_id=<matter-id>`)
scope. Recall operations filter by entity scope. See
T-AE Phase 1 P1.1 documentation.

**Q: Is client data used to train underlying AI models?**

A: No. Enterprise DPAs with Anthropic, OpenAI, Google
contractually prohibit training on customer content.
Provider-side retention limited to brief abuse-monitoring
window (typically 30 days) and data is not retained beyond
that.

**Q: Can a firm elect to route inference to its own VPC?**

A: Yes. The BYO-Inference configuration (T-AE P1.6) lets
Enterprise tenants route inference to customer Azure
OpenAI / Vertex AI endpoints. Inference happens in
customer VPC. Documentation at
`docs/enterprise/byo-inference.md`.

### Bar association posture

**Q: Has the system been reviewed against ABA Model Rule 1.6
guidance + relevant ABA Formal Opinions?**

A: We have designed to the ABA Formal Opinion 498 (2021)
guidance on cloud + outsourced technology for lawyers.
Our compliance narrative maps controls to Model Rule 1.6
duties. Firms' own Rule 1.6 obligations are theirs to
satisfy; our controls support + do not substitute for
that judgment. See
[`compliance_narrative.md`](compliance_narrative.md).

**Q: Does the tool provide legal advice?**

A: No. Cyrenza is a professional-work-product tool used by
attorneys. Every artifact carries a prominent disclaimer
that it is an attorney draft requiring professional
review. Cyrenza does not practice law; attorneys practising
law use Cyrenza as a tool.

### Privilege + work-product

**Q: Are communications + content subject to attorney-client
privilege preserved through the system?**

A: Our tenant-isolation + encryption-in-transit + encryption-at-
rest controls support preservation of privilege. Attorney-
client privilege preservation ultimately depends on the
firm's practices + jurisdiction-specific case law. Firms
concerned about privilege preservation in cloud systems
should review their jurisdiction's case law on work-product
doctrine + cloud-vendor communications — courts have
generally held that properly-structured vendor relationships
do not waive privilege.

### Lateral + conflicts

**Q: How does the system handle a new lateral hire + associated
conflicts checks?**

A: Lateral-hire workflow is supported via user-role transitions
+ wall-configuration updates by firm admin. Admin can
configure both proactive conflict screens (entity-scoping
+ walls) at the point of hire. Historical-matter access
controls persist until the admin removes them. Cyrenza
does not itself run conflicts checks against a firm's
client database — that is the firm's pre-engagement
diligence + our system supports conformance to the firm's
established conflicts policy.

### Advisory + diligence support

- Cyrenza provides, under NDA:
  - Cyrenza SOC 2 Type II report + ISO 27001 certificate.
  - Ethical-wall implementation technical white paper.
  - DPIA + supplementary disclosures for EU / UK-based
    law firms.
  - Data-residency + EU-region-hosting options.
  - Customer reference calls (subject to reference-customer
    consent).

## Contact

- `security@cyrenza.com` — security posture questions
- `legal-diligence@cyrenza.com` — legal-specific diligence
- Under-NDA document sharing: request through your Cyrenza
  account team.
