# Marketing — Security Questionnaire Response Bundle

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

See baseline in
[`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md).
Marketing-specific supplements follow.

## 1. Consumer-data handling

**Q: How does Cyrenza handle consumer PII?**

A: Platform baseline — encryption, tenant isolation, access
control. CCPA / GDPR consumer rights supported via customer's
privacy tooling + our GDPR / CCPA endpoints.

**Q: Is consumer PII used to train AI models?**

A: No. Neither Cyrenza nor LLM providers train foundation
models on customer content.

## 2. AI-generated content disclosure

**Q: Does Cyrenza enforce EU AI Act Article 50 disclosure?**

A: Yes. AI-generated marketing content (creative, copy,
variants) receives Article-50-compliant disclosure where
required. Customer's deployer obligation maintained —
customer labels final distributed content.

**Q: What about generative-AI transparency on the output
itself?**

A: AI-generated content may be used by customer in
marketing; customer is ultimately responsible for consumer-
facing AI disclosure.

## 3. Advertising standards + claims

**Q: Does Cyrenza verify substantiation for performance /
efficacy claims?**

A: Yes. Our brand-audit + creative-brief agents + reviewer
enforce substantiation-ticket requirements for comparative
/ performance / efficacy claims. Claims without substantiation
are flagged as blocking violations in brand audits.

**Q: How does Cyrenza handle FTC endorsement / influencer
disclosure?**

A: Our influencer-strategy agent includes FTC-disclosure
rules (clear + conspicuous + #ad) + platform-specific
disclosure formats. Customer is responsible for ensuring
actual influencer compliance.

## 4. Email + messaging compliance

**Q: Does Cyrenza's email + messaging campaign support
comply with CAN-SPAM / CASL?**

A: Agents + templates include CAN-SPAM / CASL compliance
language (sender identification, opt-out, physical address).
Customer is responsible for actual implementation + list-
hygiene.

## 5. COPPA (children's)

**Q: Does Cyrenza handle COPPA considerations?**

A: For customers processing under-13 data, COPPA verification
+ parental-consent workflows apply. Customer drives; we
support with data-handling controls.

## 6. Platform advertiser compliance

**Q: Meta / Google / LinkedIn / TikTok advertising rules?**

A: Customer's responsibility. Cyrenza supports with
platform-specific rules in templates + prompts.

## 7. Contact

- [`marketing-diligence@cyrenza.com`](mailto:marketing-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
