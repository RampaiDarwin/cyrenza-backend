> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# CRE — Data Handling Commitment Letter

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

---

[Customer addressable]

Dear [GP / CEO / GC / CISO],

This letter formalises Cyrenza Inc.'s data-handling commitments
for your CRE firm. Supplements MSA + DPA.

## 1. Role

Cyrenza is Data Processor for CRE-firm content on the platform +
Data Controller for administrative account data.

## 2. Use of your data

Cyrenza uses your content SOLELY to:

- Provide services.
- Maintain platform reliability + security.
- Respond to legal process.
- Bill per contract.

Cyrenza does NOT:

- Train AI models on customer content.
- Generate aggregated datasets for third-party sale.
- Prospect to LPs, tenants, lenders, or acquisition targets.

## 3. LLM provider terms

Enterprise-tier DPAs with Anthropic, OpenAI, Google:

- No training on customer content.
- Limited retention (30-day abuse monitoring).
- Enterprise confidentiality.
- EU / UK residency available.

## 4. Tenant + asset isolation

- Postgres RLS on every tenant-scoped table.
- `entity_type='asset'` for per-asset scoping.
- Firm-knowledge default ON for CRE (moat-building);
  admin opt-out available.

## 5. LP data handling

- Capital commitment, distribution, K-1, tax data =
  Restricted classification.
- Tenant-isolation + encryption.
- Reporting-integrity controls via SOC 2.

## 6. Tenant data (rental tenants)

- Commercial tenant data = Restricted.
- Individual-rental-tenant PII aligned with CCPA / GDPR.
- Customer's privacy policy governs substantively; our
  processor terms support.

## 7. Lender + LP diligence

- SOC 2 + ISO 27001 available under NDA to lenders +
  institutional LPs.
- ILPA DDQ operational section completable (Enterprise).
- Critical-vendor designation + enhanced reporting
  available.

## 8. REIT / TRS + separation

- TRS content can be separated via entity-scoping or
  separate tenants.
- Supporting public-REIT disclosure obligations + TRS
  separation requirements.

## 9. Breach notification

- Tier-1 customer notification 72 hours.
- State breach-notification support.
- LP + lender + critical-vendor notification
  coordination per contract.
- Post-incident report within 30 days.

## 10. Compelled disclosure

- Prompt legal-contact notification where permitted.
- Opportunity to challenge / narrow.

## 11. Record retention

- Customer-configured retention.
- 7-year tenant-data retention supported (tenant-statute
  aligned).
- Immutable / WORM storage available.

## 12. Subprocessors + residency

- Published subprocessor list.
- 30-day advance notice.
- EU / UK / US regional hosting.

## 13. Exit + portability

- 30-day export window.
- Deletion certification.

## 14. Contact

- 24x7 incident: per contract.
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
- CRE diligence:
  [`cre-diligence@cyrenza.com`](mailto:cre-diligence@cyrenza.com)
- LP / lender ODD:
  [`operational-dd@cyrenza.com`](mailto:operational-dd@cyrenza.com)
- Legal:
  [`legal@cyrenza.com`](mailto:legal@cyrenza.com)

Sincerely,

[CISO] + [GC], Cyrenza Inc.

---

Effective as of MSA + DPA execution.
