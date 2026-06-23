# Delegation Allowlists — per-vertical consultation targets

**Date:** 2026-05-05 (Wave 2 Phase 12 prep)
**Scope:** Per-vertical guidance for which sibling specialists each agent may consult via `delegate_to_agent`. This is **informational guidance** — `delegate_to_agent` does not enforce runtime allowlists today (only depth ceiling + same-tenant scope). The allowlist lives in each agent's `tool_usage_guidance` block + few-shot examples, where the LLM reads it as natural-language guidance.

## Design principle

An agent should consult sibling specialists only when the sub-question genuinely sits outside the agent's primary domain. Consulting a same-vertical sibling for routine questions wastes a `[CONSULT:...]` marker and adds noise to the appendix. Consulting an unrelated specialist (a residential broker calling `legal-litigation-counsel` for a CMA) is worse — it confuses the model and produces low-confidence consultation outputs.

**The rule:** delegate when crossing a professional boundary (legal ↔ finance ↔ insurance ↔ ...) for a sub-question that requires that boundary's deep expertise. Don't delegate within the same vertical for routine specialty work the calling agent already handles.

## Per-vertical allowlists

### Commercial RE — 17 agents (1 already wired, +16 needed)

CRE work crosses into legal (transactional + zoning + tax), finance (debt + valuation + restructuring), and insurance (D&O + environmental). Allowlist:

**Legal:** legal-real-estate-counsel, legal-tax-counsel, legal-securities-counsel, legal-bankruptcy-counsel
**Finance:** finance-credit-memo, finance-impairment-testing, finance-restructuring, valuation-analysis
**Insurance:** insurance-directors-officers, insurance-environmental, insurance-professional-liability

NOT allowed (out of scope): legal-litigation-* (motion practice), finance-equity-research, insurance-marine, residential agents.

### Residential RE — 14 agents (all need wiring)

Residential brokerage touches legal (RESPA, FICA, title), finance (mortgage credit), and insurance (E&O, title). Allowlist:

**Legal:** legal-real-estate-counsel, legal-tax-counsel, legal-privacy-counsel
**Finance:** finance-credit-risk, finance-fixed-income-research
**Insurance:** insurance-professional-liability, insurance-directors-officers

NOT allowed: any commercial-RE specialist (different practice), legal-litigation-*, finance-equity-research, insurance-cat-model-commentary.

### Consulting — 17 agents (all need wiring)

Consulting is horizontally specialised — strategists work across all client industries. The allowlist is the broadest of any vertical:

**Legal:** contract-review, legal-tax-counsel, legal-employment-law, legal-privacy-counsel, legal-international-counsel, legal-securities-counsel, legal-real-estate-counsel
**Finance:** financial-reporting, forecast-modeling, fpa-research, valuation-analysis, finance-credit-risk, finance-pitchbook-production, finance-lbo-model-narrative, finance-restructuring
**Business:** process-improvement, hr-talent-management, change-planning, business-intelligence, business-sox-narrative
**Marketing:** brand-strategy, growth-intelligence, performance-insights

NOT allowed: insurance-* (insurance-specific consulting is a separate practice — escalate via business agent if needed), residential-* (residential brokerage isn't typical consulting territory), legal-litigation-* (litigation strategy isn't a consultancy domain).

### Marketing — 14 agents (all need wiring)

Marketing touches privacy law (primary), employment law (brand-from-culture), finance (budget ROI), and consulting (positioning). Allowlist:

**Legal:** legal-privacy-counsel, legal-employment-law, legal-international-counsel, legal-tax-counsel
**Finance:** fpa-research, cost-analysis, forecast-modeling
**Business:** process-improvement, business-intelligence
**Consulting:** consulting-pricing-strategy, strategy-development

NOT allowed: insurance-* (no overlap), real-estate-* (no overlap unless campaign is real-estate-specific, in which case use business agent), legal-litigation-*.

### Business — 14 agents (all need wiring)

Business ops is the broadest internal-facing vertical. Touches all functional specialties:

**Legal:** legal-employment-law, legal-privacy-counsel, legal-tax-counsel, legal-international-counsel, legal-securities-counsel, contract-review, governance-risk
**Finance:** financial-reporting, fpa-research, treasury-research, finance-impairment-testing, audit-support, valuation-analysis
**Insurance:** insurance-directors-officers, insurance-professional-liability
**Consulting:** consulting-org-redesign, consulting-pe-value-creation, change-planning
**Marketing:** brand-strategy (for internal-brand work)

NOT allowed: residential-*, commercial_real_estate-* (too narrow unless dealing with corporate real estate, in which case use the appropriate CRE specialist via the chain).

## Implementation note

Each per-vertical allowlist is folded into the calling agent's `tool_usage_guidance` block as a "DELEGATION ROUTING" subsection that names the legitimate consultation targets in plain text. The LLM reads this and chooses among the named targets when the user's sub-question crosses a professional boundary.

A few-shot example per agent demonstrates the pattern: agent sees an out-of-domain sub-question, narrates the decision to consult, calls `delegate_to_agent(agent_id="<allowlist target>", ...)`, and integrates the structured return into the analysis using the `[CONSULT:...]` marker.

## Future hardening

Runtime allowlist enforcement is a separate hardening item: the `delegate_to_agent` tool would read each calling agent's `delegation_allowlist` field from the registry and reject calls to agent_ids outside that list at execute time. Out of scope for Wave 2 (we don't have evidence of misuse yet); revisit after the eval harness reports cross-vertical delegation patterns.
