# Residential — Security Questionnaire Response Bundle

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

See baseline in
[`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md).
Residential-specific supplements follow.

## 1. MLS + Listing Data Handling

**Q: How does Cyrenza handle MLS data?**

A: MLS-integration data (via RESO Web API) is stored in
tenant-isolated vault + indexed in tenant-isolated RAG.
Encryption + access controls per platform baseline.
MLS-license compliance is customer responsibility;
Cyrenza processes data per customer's license.

**Q: Does Cyrenza enforce MLS display rules?**

A: Cyrenza's agent outputs include MLS citations + respect
customer-configured display rules. Customer's MLS license
governs; Cyrenza supports compliance.

## 2. RESPA + CFPB compliance

**Q: Does Cyrenza's workflow support RESPA compliance on
vendor referrals + affiliated-business arrangements?**

A: Yes. Referral + AfBA workflows support required RESPA
disclosures. Settlement-service referral tracking with
disclosure-audit trail supported on Enterprise tier.
Cyrenza is not a direct RESPA-regulated settlement service
provider; we support customer's RESPA compliance.

**Q: Does Cyrenza handle TILA-RESPA Integrated Disclosure
(TRID) workflows?**

A: Cyrenza's residential agents support TRID-related
workflows (Loan Estimate, Closing Disclosure preparation
support). TRID compliance responsibility remains with
customer settlement-service provider; Cyrenza is not a
TRID-regulated entity.

## 3. CFPB supervisory considerations

**Q: Is Cyrenza subject to CFPB jurisdiction?**

A: Not as a regulated entity. CFPB regulates financial-
services + certain settlement-service providers; Cyrenza
is a SaaS vendor. Our customers' CFPB compliance may
include vendor-management obligations; we support with
SOC 2 + attestation materials.

**Q: Does Cyrenza support customer's CFPB examination readiness?**

A: Yes. SOC 2 Type II, ISO 27001, vendor-management + data-
handling documentation available under NDA.

## 4. GLBA Safeguards Rule

**Q: Does Cyrenza handle Gramm-Leach-Bliley NPI?**

A: Yes, when customer uses Cyrenza for mortgage + financial
settlement workflows. NPI receives platform-baseline
encryption + tenant isolation + access control. Customer-
configured retention + CCPA / GDPR consumer-rights support.

## 5. Fair Housing + anti-discrimination

**Q: How does Cyrenza mitigate fair-housing risk in AI-
generated content?**

A: Cyrenza's prompt engineering + reviewer enforces fair-
housing compliance:

- System prompts include fair-housing + non-discrimination
  rules.
- Reviewer screens for protected-class references in
  listing copy, marketing, buyer / seller letters.
- Steering + redlining patterns flagged.
- "Non-discriminatory by design" documentation available
  under NDA.

## 6. MLS + listing-data use

**Q: Where is MLS data stored + processed?**

A: In tenant-isolated vault + RAG. Subject to customer's MLS
license + data-use agreement. Not cross-customer accessible.

**Q: Can MLS data be used to train AI models?**

A: No. Neither Cyrenza nor LLM providers use MLS data (or
any customer content) to train foundation models.

## 7. Buyer / seller / applicant data

**Q: How is buyer / seller PII handled?**

A: CCPA + state-omnibus privacy protection. Tenant isolation.
Encryption + access controls. Consumer rights supported via
customer's privacy tooling + Cyrenza's GDPR / CCPA endpoints.

**Q: Mortgage applicant NPI?**

A: GLBA Safeguards Rule + state equivalents. Same isolation
+ encryption + access controls.

## 8. Mortgage + settlement integration

**Q: Cyrenza integrates with Encompass / zipForm / Dotloop —
how is that data handled?**

A: Connector data receives same tenant-isolation + encryption.
Connector credentials encrypted (Fernet; KMS envelope on
Enterprise).

## 9. State real estate commission compliance

**Q: State real estate commission regulations vary by state.
How does Cyrenza support compliance?**

A: Cyrenza is not licensed as a real estate service provider;
agents are licensed. Cyrenza's outputs carry disclaimers
noting that agents must review + sign-off before reliance.
State-specific language is customer-configurable.

## 10. Contact

- [`residential-diligence@cyrenza.com`](mailto:residential-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- Fair-housing inquiries:
  [`fair-housing@cyrenza.com`](mailto:fair-housing@cyrenza.com)
