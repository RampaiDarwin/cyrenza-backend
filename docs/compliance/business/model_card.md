# Business Ops — Model Card (Business Ops Vertical Overlay)

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

Overlays [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md).

## 1. Business Ops agent roster

| Agent | Archetype | Tier |
|---|---|---|
| business-intelligence | analysis | advanced |
| business-research | research | advanced |
| change-planning | planning | advanced |
| client-support | support | standard |
| compliance-intelligence | analysis | advanced |
| hr-talent-management | advisory | advanced |
| operations-analysis | analysis | advanced |
| process-improvement | planning | advanced |
| procurement-research | research | advanced |
| vendor-risk | analysis | advanced |
| business-sox-narrative | draft | expert |
| business-policy-draft | draft | advanced |

## 2. Business Ops specialist reviewers (T-AE P0.7)

- `system-reviewer-business-finance-acct` — SOX narrative,
  audit memo, ICFR documentation.
- `system-reviewer-business-hr-people` — HR policy, HR
  investigation.
- `system-reviewer-business-ops` — operations + policies +
  vendor risk + business continuity.
- `system-reviewer-business` — vertical fallback.
- `system-reviewer` — platform fallback.

## 3. Business Ops-specific controls

### Workflow scoping

- `entity_type='workflow'` for per-workflow scoping.

### Firm-knowledge auto-ingest ON

- Moat-building across operational workflows.
- Admin opt-out.

### SOX narrative specialist reviewer

- COSO + PCAOB AS 2201 framework enforcement.
- Role-based ownership (never named individuals).
- Material-weakness / significant-deficiency classification
  support.

### HR-investigation access control

- Enhanced RBAC for HR-investigation data.
- Audit log preservation.
- Privilege-consideration support.

### SOC 1 Type II (Enterprise)

- For ICFR-reliance customers.
- Annual attestation.
- Control scope customer-specific.

## 4. Business Ops artifact disclaimers

### SOX narrative

> This SOX ICFR process narrative is a draft produced by the
> Cyrenza AI platform at the direction of a SOX / internal-
> audit / compliance professional. Material-weakness /
> significant-deficiency classifications are management's +
> auditor's responsibility, not this document. The narrative
> is documentation; it does not substitute for control
> design + operating-effectiveness testing.

### Policy drafts

> This policy is a draft requiring review + approval. Action-
> verb language (MUST / MAY) is enforceable; soft language
> (should generally / where possible) is ambiguous — prefer
> former. Role-based ownership preserves policies through
> personnel change.

### HR policy / investigation

> HR-related artifacts are confidential. Investigation
> conclusions are management's with auditor / counsel
> concurrence. Retention + privilege-preservation per
> customer's legal-hold + HR-records program.

### Vendor risk assessment

> Vendor-assessment recommendations support customer's TPRM
> program. Final vendor approval + tier assignment +
> contractual requirements are customer's responsibility.

## 5. SOX-specific architecture

- Role-ownership pattern enforced.
- COSO framework language enforced.
- Evidence + assertion linkage enforced.
- Deficiency-classification framework supported.
- Deficiency remediation workflow.

## 6. EU AI Act posture

- Most business-ops use not high-risk under Annex III.
- HR-decision-making could be high-risk (Annex III point 4):
  employment, promotion, termination decisions + evaluation.
- Transparency + Article 50 disclosures.

## 7. Known limitations

- **Not a licensed CPA / auditor.** SOX documentation is
  drafts; CPA sign-off + external auditor opinion are
  customer's.
- **Not an attorney.** Policy + HR-investigation artifacts
  are drafts; legal review required.
- **Not a CHRO.** HR policies + investigations require
  HR-professional judgment.
- **Framework currency.** COSO / PCAOB / IIA frameworks
  evolve; verify current-version references.

## Contact

- [`business-aisafety@cyrenza.com`](mailto:business-aisafety@cyrenza.com)
- [`aisafety@cyrenza.com`](mailto:aisafety@cyrenza.com)
- Shared:
  [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md)
