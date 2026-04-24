# Legal Vertical Compliance Pack

**Status:** DRAFT — awaiting outside counsel review
**Audience:** Law firms (AmLaw 200, mid-law, boutique, in-house)
**Last updated:** 2026-04

## What's in this pack

Five documents forming the Cyrenza Legal compliance posture for
law-firm customers:

1. [`security_questionnaire.md`](security_questionnaire.md) —
   Pre-filled responses to SIG Lite, SIG Core, CAIQ, + bespoke
   AmLaw-standards questionnaires (AmLaw 200 cyber practice
   template, ILTA-aligned questionnaires).
2. [`compliance_narrative.md`](compliance_narrative.md) —
   ABA Model Rule 1.6 + state rule-equivalents +
   SOC 2 Type II + ISO 27001 + EU AI Act disclosure posture.
3. [`data_handling_commitment.md`](data_handling_commitment.md) —
   Customer-addressable commitment letter referencing bar-specific
   confidentiality duties + client-confidence protection.
4. [`incident_response_plan.md`](incident_response_plan.md) —
   Incident response scoped to bar reporting obligations + state
   AG breach-notification laws + ABA Formal Opinions.
5. [`model_card.md`](model_card.md) — Legal-vertical model + data
   handling disclosure including ethical-wall / Chinese-wall
   configuration for law firm use.

## Why a legal-specific pack

Law firms face unique compliance obligations beyond generic SOC 2:

- **ABA Model Rule 1.6 (Confidentiality of Information):**
  Attorneys have an ethical duty to protect client confidences,
  with reasonable efforts required to prevent unauthorised
  disclosure. Technology vendors serving law firms must
  demonstrate how their controls support the firm's Rule 1.6
  compliance.
- **State rules of professional conduct:** Every state has
  equivalent or enhanced confidentiality rules (NY RPC 1.6,
  CA B&PC § 6068(e), TX Disciplinary Rule 1.05, etc.).
- **Ethical walls:** Adversarial-matter representation requires
  technical + operational controls ensuring side-A matter
  teams cannot access side-B matter content
  (`WallRow` model, migration 067).
- **Client consent:** ABA Formal Opinion 498 (2021) clarifies
  that cloud + outsourced technology requires reasonable
  vendor diligence but does not require per-client consent
  absent material change. Legal customers may still elect
  client-consent workflows.
- **Privilege protection:** Attorney-client privilege + work-
  product doctrine require that third-party systems do not
  waive privilege through inadequate confidentiality controls.
- **Advertising + advisory restrictions:** Some state bars
  restrict AI-tool advertising claims; this pack does not
  directly address lawyer-advertising but notes the boundary.

## Key controls specific to Legal

| Control | Implementation | Reference |
|---|---|---|
| Ethical walls | `WallRow` two-sided exclusion model | migration 067, T-AE P1.2 |
| Matter scoping | `entity_type='matter'` on memories + vault files | migration 066, T-AE P1.1 |
| Firm-knowledge default OFF | Industry default for Legal | `cyrenza/knowledge/policies.py`, T-AE P0.2 |
| Reviewer archetypes | Legal litigation / transactional / regulatory / IP specialist reviewers | T-AE P0.7 + Phase 3 |
| Provenance citation | Every numeric claim has source marker | `artifact_synthesis/provenance.py` |

## Assurance artifacts (under NDA)

- SOC 2 Type II Report
- ISO 27001:2022 Certificate + SoA
- Penetration Test Report (annual red team)
- Data Processing Addendum + supplementary terms for legal
- Ethical-Wall Audit Certificate (periodic internal + external)

## Contact for legal diligence

- `legal-diligence@cyrenza.com` — pack requests + diligence calls
- `security@cyrenza.com` — technical security questions
- `privacy@cyrenza.com` — data handling + DPA questions
