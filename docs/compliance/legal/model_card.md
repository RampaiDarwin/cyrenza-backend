# Legal — Model Card (Legal Vertical Overlay)

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

This model card overlays the shared
[`../_shared/standard_model_card.md`](../_shared/standard_model_card.md)
with legal-vertical-specific disclosures + controls. Everything in
the shared model card applies; this document adds legal-specific
considerations.

## 1. Legal-vertical agent roster

Cyrenza ships the following legal agents (28 at plan-target):

| Agent | Archetype | Tier | Description |
|---|---|---|---|
| contract-review | review | advanced | Contract review (9-dimension framework) |
| case-law-research | research | advanced | Case law research |
| compliance-advisory | advisory | expert | Compliance advisory |
| contract-tracking | tracking | standard | Contract lifecycle tracking |
| discovery-research | research | advanced | Discovery + document production |
| governance-risk | advisory | advanced | Governance + risk advisory |
| legal-document | draft | advanced | Legal document drafting |
| legal-knowledge | knowledge | standard | Legal knowledge base |
| litigation-support | support | advanced | Litigation support |
| regulatory-research | research | expert | Regulatory research |
| legal-ma-due-diligence | review | expert | M&A legal due diligence |
| legal-cap-table-maintenance | support | advanced | Cap table maintenance |
| legal-hsr-filing | draft | expert | HSR filing prep |
| legal-board-pack | draft | advanced | Board pack preparation |
| legal-investigation-timeline | synthesize | expert | Investigation timeline construction |
| legal-patent-prosecution-support | support | advanced | Patent prosecution support |

(Full list in `cyrenza/agents/definitions/legal/*.yaml`.)

## 2. Legal-specific reviewer architecture

Per T-AE P0.7, every legal artifact is reviewed by an industry +
archetype-specialist reviewer:

- `system-reviewer-legal-litigation` — litigation briefs, discovery,
  motions, witness prep, trial materials.
- `system-reviewer-legal-transactional` — M&A, SPA / APA, closing
  checklists, opinion letters, corporate governance.
- `system-reviewer-legal-regulatory` — regulatory memos, compliance
  advisories, HSR, antitrust.
- `system-reviewer-legal-ip` — patent, trademark, trade secret,
  copyright.
- `system-reviewer-legal` — generic legal fall-through.
- `system-reviewer` — platform fall-through.

Graceful fallback — if archetype reviewer is unavailable, vertical
reviewer runs; if that's unavailable, generic runs. Reviewer failure
always fails open to `review_status='not_reviewed'` (never blocks
delivery).

## 3. Legal-specific controls on top of platform

### Ethical walls + adversarial-matter isolation

- `WallRow` two-sided model (migration 067) prevents side-A users
  from retrieving side-B matter content.
- Admin UI at `/v1/admin/walls/*` for lifecycle management.
- Audit log captures every wall-relevant retrieval.

### Matter scoping

- `entity_type='matter'` supported on memories + vault files.
- `entity_id=<matter-id>` for fine-grained scoping.
- Retrieval operations filter by entity scope.

### Firm-knowledge default OFF

- Per T-AE P0.2, Legal tenants default to
  `firm_knowledge_auto_index=False`.
- Admin may opt in with explicit awareness of cross-matter
  implications.
- Rationale — ethical wall + adversarial matter risk outweighs
  firm-knowledge moat for Legal.

### Enhanced provenance requirement

- Every case-law citation required in citeable form (Bluebook).
- Every statutory reference requires section number.
- Provenance coverage minimum 80% with per-vertical calibration
  allowing hedge-verb density up to 0.45 for legal (matches
  practitioner style).

## 4. Legal-specific model considerations

### Legal-knowledge currency

- Underlying foundation models have knowledge cutoffs.
- Web-search + vault-retrieval augment with current sources.
- Agents are instructed to cite with specificity + flag
  jurisdictional + temporal uncertainty.

### Citation accuracy risk

- Generative AI has historically been prone to citation
  fabrication (Mata v. Avianca, Matter of Dolan, etc.).
- Cyrenza's `[WEB:]` + `[PROV:]` marker system + vault-grounding
  mitigate but do not eliminate risk.
- All legal-artifact citations should be verified before filing
  or reliance.
- Reviewer agent flags uncited citations as issues.

### Jurisdictional sensitivity

- Agents instructed to tag jurisdiction explicitly when
  drafting (governing law, courts, choice-of-law).
- Firms handling multi-state or international matters should
  verify jurisdictional accuracy per matter.

### Privilege-preservation architecture

- Cyrenza's tenant-isolation + encryption support privilege
  preservation.
- Cyrenza staff do not read customer content except under
  documented break-glass.
- Audit logs demonstrate non-access.

## 5. Human-in-the-loop requirements

Every legal artifact carries a disclaimer:

> This document is a draft produced by the Cyrenza AI platform
> at the direction of a licensed attorney. It is not legal
> advice + is not a substitute for attorney review. Review
> every factual + legal assertion. Verify every citation
> before filing or reliance.

Firms should enforce internal review + sign-off before any
Cyrenza-produced artifact is filed, sent, or relied upon.

## 6. Training + evaluation data

- Cyrenza's eval datasets (`cyrenza/eval/datasets/`) drive
  weekly offline evaluation.
- Per-agent datasets include legal-specific adversarial
  prompts (incomplete data room, scope-creep, advocacy-
  hypothesis challenge).
- Judge scoring via Opus-tier judge with per-agent rubrics.

## 7. Known limitations

- **Not a licensed attorney.** Cyrenza agents are tools; they
  do not practice law. Attorneys practising law use Cyrenza.
- **Training-data cutoffs.** Underlying models have cutoffs;
  recent case law + statutes may require web-search augmentation.
- **Citation fabrication risk.** Despite controls, generative
  AI can fabricate citations. Verify every citation.
- **Jurisdictional specificity.** Agents handle common-law
  jurisdictions well; civil-law + some specialty jurisdictions
  may require more attorney adjustment.
- **Adversarial complexity.** Adversarial-matter representation
  requires walls + careful access control; configuration errors
  can create ethical exposure.

## 8. Transparency

- This model card updated every 6 months.
- Material changes (new model version, new provider, material
  control change) disclosed within 30 days.
- Firms retain full audit trail access + can independently
  verify model-usage via audit logs.

## Contact

- Legal-specific model inquiries:
  [`legal-aisafety@cyrenza.com`](mailto:legal-aisafety@cyrenza.com)
- Platform AI safety:
  [`aisafety@cyrenza.com`](mailto:aisafety@cyrenza.com)
- Shared model card:
  [`../_shared/standard_model_card.md`](../_shared/standard_model_card.md)
