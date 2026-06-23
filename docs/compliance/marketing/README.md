# Marketing Vertical Compliance Pack

**Status:** DRAFT — awaiting outside counsel review
**Audience:** Brand / marketing teams, agencies, DTC /
performance-marketing organisations
**Scope:** LIGHT per 7-at-10x plan — Marketing is slacked
**Last updated:** 2026-04

## What's in this pack

1. [`security_questionnaire.md`](security_questionnaire.md) —
   SIG / CAIQ + DTC + agency supplements.
2. [`compliance_narrative.md`](compliance_narrative.md) —
   GDPR + CCPA + FTC + CAN-SPAM + COPPA + EU AI Act Art. 50.
3. [`data_handling_commitment.md`](data_handling_commitment.md) —
   Customer / consumer data + agency-vendor commitments.
4. [`incident_response_plan.md`](incident_response_plan.md) —
   Consumer-PII breach + CAN-SPAM compliance coordination.
5. [`model_card.md`](model_card.md) — Marketing model card
   with AI-generated-content + claims-substantiation
   disclaimers.

## Why a marketing-specific pack (lighter scope)

- **GDPR / CCPA / state omnibus:** Marketing is the most-
  regulated vertical for consumer-privacy laws. Consumer
  rights + consent management are core.
- **FTC (Federal Trade Commission):** Advertising + consumer-
  protection + false-advertising claims.
- **CAN-SPAM + Canada CASL:** Email-marketing regulation.
- **COPPA (children):** Children's privacy for under-13.
- **EU AI Act Article 50:** AI-generated content transparency
  (especially relevant for marketing content).
- **Platform terms:** Meta / Google / LinkedIn / TikTok
  specific advertiser-terms.

Marketing is slacked in the 7-at-10x plan (target 15 agents
total vs 28 for core verticals) because it is a lower-priority
vertical for anchor-customer acquisition. This pack is
proportionally lighter.

## Key controls specific to Marketing

| Control | Implementation | Reference |
|---|---|---|
| Campaign scoping | `entity_type='campaign'` | migration 066 |
| Firm-knowledge default ON | Cross-campaign moat-building | T-AE P0.2 |
| Claims-substantiation reviewer | Every efficacy / performance claim requires substantiation ticket | Reviewer + prompt |
| AI-generated-content disclosure | EU AI Act Article 50 auto-disclosure where applicable | Renderer |
| Fair-housing / anti-discrimination | Residential-marketing + housing-related content screened | Shared with residential |

## Assurance artifacts (under NDA)

- SOC 2 Type II Report
- ISO 27001:2022 Certificate
- DPA + supplementary terms for marketing

## Contact

- [`marketing-diligence@cyrenza.com`](mailto:marketing-diligence@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
- [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
