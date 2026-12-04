# Security and Trust Architecture

**Status:** Target architecture and current gap register

## Trust Principles

- Customer content is Restricted by default.
- Authentication does not imply authorization.
- Tenant administrators are not Cyrenza platform operators.
- Firm identity administration does not grant automatic Deal or Vault access.
- AI instructions never grant permissions.
- Every sensitive operation is authorized against current internal state.
- Every material read, mutation, approval, export, and privileged action is
  attributable and auditable.
- No target control becomes a customer claim without operational evidence.

## Identity Architecture

Auth0 will own authentication:

- Universal Login and secure session handling
- Organizations and verified organization membership
- enterprise OIDC/SAML connections
- MFA and phishing-resistant methods where available
- invitation and provisioning signals
- SCIM lifecycle integration where contracted

Cyrenza remains authoritative for:

- active internal user status
- firm and workspace membership
- Deal membership
- Vault permissions and confidentiality
- ethical walls
- role and approval authority
- API service identities
- privileged support access

Each request validates Auth0 signature, issuer, audience, expiry, and
organization binding, then resolves the subject to an active Cyrenza user.
External role claims never directly authorize Deal data.

## Canonical Actors

- **Platform operator**: Cyrenza workforce identity in a separate control plane.
- **Firm identity administrator**: provisions firm users and authentication.
- **Firm security administrator**: manages policies, walls, retention and audit access.
- **Deal administrator**: controls a Deal and its participant access.
- **Deal editor**: changes Deal data within assigned Deals.
- **Deal reviewer/approver**: reviews or approves explicitly assigned stages.
- **Deal viewer**: reads assigned Deal content.
- **Service identity**: scoped machine access with expiry and rotation.
- **Auditor**: read-only access to explicitly scoped audit evidence.

Roles are capabilities, not a single hierarchy. Administrative identity does
not imply content access.

## Privileged Access

Platform support access must be:

- authenticated through a separate workforce organization
- protected by strong MFA
- just-in-time and time limited
- bound to a ticket, reason, tenant and permitted action
- approved where required
- visible to the customer where contracted
- written to an immutable audit sink

There is no standing cross-tenant application administrator.

## Trust Boundaries

1. Browser to public API
2. Public API to application services
3. Application to PostgreSQL, Redis, object storage and vector search
4. Application to model and embedding providers
5. Application to customer-authorized connectors
6. Untrusted uploaded documents to parsing and extraction
7. Tenant administration to platform operations
8. CI/CD to production runtime

Each boundary requires authenticated identity, explicit authorization, limited
egress, encrypted transport, redacted telemetry, and a named audit policy.

## Immediate Blocking Controls

- deny SSRF to private, link-local, metadata and prohibited destinations on
  every redirect and resolution
- require controlled outbound egress in production
- separate schema owner, migration role and runtime database role
- remove general-purpose RLS bypass from runtime application code
- use native vector-store tenant isolation
- enforce API-key scopes and maximum lifetimes
- add upload quarantine and hostile-document handling
- separate tenant and platform administration
- build a non-root minimal container with an explicit `.dockerignore`
- replace mutable application audit rows with a durable append-only pipeline

## Assurance

The control register will map implementation and evidence to OWASP ASVS 5,
NIST CSF 2.0, NIST SSDF, SOC 2 Trust Services Criteria, and applicable privacy
requirements. Framework alignment is not certification or attestation.
