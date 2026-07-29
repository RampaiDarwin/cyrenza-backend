> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# CRE — Compliance Narrative

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

## 1. Regulatory + industry framework

### U.S.

- **SEC (public REITs + registered funds):** Public REITs
  have SEC reporting obligations. Investment adviser REIT
  sponsors have Advisers Act duties.
- **FINCEN AML:** CRE transactions face anti-money-laundering
  considerations. Geographic Targeting Orders + FBAR
  reporting for specific markets.
- **CCPA / CPRA + state omnibus:** Tenant PII (rental
  tenants) covered by consumer-privacy laws.
- **Fair Housing Act + state analogs:** Non-CCPA-specific
  but affects leasing + marketing.
- **ADA (Title III):** Commercial building accessibility.

### International

- **GDPR / UK GDPR:** Where tenants or data subjects are in
  EU / UK.
- **Various real-estate regulation:** Market-specific
  (Australia FIRB, Canada, Mexico, etc.).

### Industry standards

- **ILPA DDQ:** Institutional LP Association operational due-
  diligence standard.
- **NAREIT:** National Association of Real Estate Investment
  Trusts industry practices.
- **IREM:** Institute of Real Estate Management property-
  management standards.
- **BOMA BEST:** Building Owners + Managers Association
  operational standards.

### Assurance frameworks

- SOC 2 Type II (annual).
- SOC 1 Type II (Enterprise; ICFR-reliance).
- ISO 27001:2022.

## 2. Core control posture

### Tenant isolation + asset scoping

- Postgres RLS on every tenant-scoped table.
- `entity_type='asset'` available for per-asset scoping.
- Admin UI for entity-scope management.

### Firm-knowledge default ON

- Per T-AE P0.2, CRE tenants default to
  `firm_knowledge_auto_index=True`.
- Moat-building rationale — portfolio-level knowledge
  aggregation benefits GP + asset manager.
- Admin can opt out if preferred.

### Encryption + access

- AES-256 at rest + TLS 1.2+ in transit.
- SSO + MFA for workforce + customer admins.
- RBAC + JIT production access.

### LP reporting integrity

- SOC 2 Type II covers processing-integrity for LP-
  reporting-touching systems.
- SOC 1 Type II (Enterprise) for ICFR-reliance.

### Lender diligence support

- SOC 2 + ISO 27001 provided on request.
- Penetration test summary.
- Incident history (internal only by default; sharable
  under customer consent).

## 3. Investor-side posture

### Accredited investor + Reg D

- Offering-document support doesn't replace customer's
  suitability + accreditation diligence.
- Investor-communication workflows isolated per tenant.

### LP data handling

- LP commitment, distribution, K-1 + tax data receives
  same tenant-isolation + encryption as other customer
  content.
- GP-maintained LP portal data connections + outputs
  aligned.

### ILPA ODD responses

- Annual ILPA DDQ operational section completable for
  Enterprise customers.
- Cover: business-continuity, cyber, vendor, compliance,
  IT infrastructure, third-party risk, DR.

## 4. Rent-roll + tenant data

- Commercial tenant data (rent roll, credit info, lease)
  = Restricted classification.
- Individual-rental-tenant PII = sensitive personal data
  under CCPA / GDPR.
- Retention: customer-controlled + aligned with tenant-data-
  retention statutes (typically 7 years post-tenancy).
- Tenant consumer-rights (GDPR / CCPA) supported via
  customer's privacy tooling + Cyrenza's GDPR / CCPA
  endpoints.

## 5. Connector + integration posture

Integrations with Yardi, Argus, CoStar, Reonomy receive:

- Connector credentials encrypted (Fernet default, KMS
  envelope on Enterprise).
- Ingested data under same tenant-isolation.
- Customer-initiated credential lifecycle (customers
  authorise + revoke).

## 6. AML + KYC considerations

- CRE transactions subject to BSA / AML rules in certain
  contexts (Title transfer to non-US, Geographic Targeting
  Orders).
- Cyrenza does not perform KYC checks; customer handles.
- Transaction-summary memos + due-diligence deliverables
  reference AML requirements where applicable.

## 7. EU AI Act posture

- CRE-use AI typically not high-risk under Annex III.
- General transparency + Article 50 disclosures.
- Human oversight architecture.

## 8. Representations + warranties

Standard CRE-tier terms include:

- No training on customer content.
- Tenant-isolation enforcement.
- Subprocessor transparency + 30-day notice.
- SOC 2 + (Enterprise) SOC 1 Type II.
- Incident notification SLA.
- LP / lender audit-support.

## 9. Ongoing program

- Annual: SOC 2, ISO 27001 surveillance, risk assessment,
  BCP test.
- Quarterly: access review, tabletop.
- Continuous: SIEM, vulnerability scanning.

## Contact

- [`cre-diligence@cyrenza.com`](mailto:cre-diligence@cyrenza.com)
- [`operational-dd@cyrenza.com`](mailto:operational-dd@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
