> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# CRE — Security Questionnaire Response Bundle

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

See baseline in
[`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md).
CRE-specific supplements follow.

## 1. Lender diligence supplements

### Construction + permanent lender security review

**Q: What attestation documents are available to support
lender diligence?**

A: SOC 2 Type II annual. ISO 27001 certificate. Penetration
test summary. All under NDA through account team.

**Q: How is customer's rent-roll + financial data protected?**

A: AES-256 at rest. Tenant-isolation via Postgres RLS.
Access-control via SSO + MFA + RBAC. Audit log of every
access.

**Q: How are construction-loan draws + supporting-documentation
protected?**

A: Construction-loan drafts, invoices, supporting documentation
receive same tenant-isolation + encryption controls.

### Construction lender vendor management

**Q: Does Cyrenza support the lender's third-party-risk-
management expectations?**

A: Yes. SOC 2 + ISO 27001 available for lender review.
Vendor-questionnaire (SIG Lite / full SIG / custom)
completable on request.

## 2. Institutional LP diligence (ILPA standards)

### ILPA Due Diligence Questionnaire (DDQ) supplements

**Q: Can Cyrenza's operational-DD responses be provided in
ILPA DDQ format?**

A: Yes. ILPA DDQ operational section responses available on
request (Enterprise tier).

**Q: Is Cyrenza categorised as critical vendor for LP ODD
purposes?**

A: Where GP designates Cyrenza as critical vendor, enhanced
diligence + reporting available. Annual SOC 2 + ISO 27001 +
incident-history included in ILPA reporting cycle.

**Q: What data-handling commitments support LP confidentiality
expectations?**

A: Tenant isolation prevents cross-customer data exposure.
LP-side data (capital commitments, distributions, K-1 info)
receives same tenant-isolation + encryption as other customer
content.

## 3. REIT-specific

**Q: Does Cyrenza's posture support SEC-reporting obligations
of public REITs?**

A: Yes. No direct SEC-reporting obligation on Cyrenza.
Supports REIT's supplemental-schedule reporting +
property-level disclosures. SOC 1 Type II (Enterprise) if
REIT auditor relies on Cyrenza ICFR-relevant controls.

**Q: Does Cyrenza support operational separation between
REIT + TRS (taxable REIT subsidiary)?**

A: Yes. TRS content can be tenant-isolated from REIT content
via separate tenants or entity-scoping within tenant.

## 4. Syndicated investment structures

**Q: For TIC / DST / Reg D offerings, does Cyrenza support
investor-communication + offering-document workflows?**

A: Yes. Offering documents + investor correspondence flow
through standard tenant-isolation + encryption controls.
Customer's compliance + counsel drive the offering-document
substance; Cyrenza is workflow-support.

## 5. Commercial tenant data

**Q: How is commercial-tenant data (rent roll, credit
profile, lease terms) protected?**

A: Tenant isolation. Encryption at rest + in transit.
RBAC-controlled access. Audit log of every access. No
cross-customer exposure.

**Q: Does tenant data (e.g., rental tenant PII) receive
CCPA / GDPR protection?**

A: Yes. Rental-tenant PII treated as Restricted data.
Customer's own privacy policy governs handling of tenant
PII; Cyrenza processor terms align.

## 6. TPR / TPM / lease-management integration

**Q: Cyrenza integrates with Yardi / Argus / CoStar — how
is that data handled?**

A: Connectors pull data into Vault + RAG. Same tenant-
isolation + encryption as native-uploaded content.
Connector credentials encrypted with Fernet (or KMS envelope).

## 7. Contact

- [`cre-diligence@cyrenza.com`](mailto:cre-diligence@cyrenza.com)
- [`operational-dd@cyrenza.com`](mailto:operational-dd@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
