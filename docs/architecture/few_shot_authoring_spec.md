# Few-shot Authoring Spec — Wave 3 / G4

**Date:** 2026-05-05
**Scope:** Voice + structure spec for `few_shot_examples` across all 160 customer-facing agents. Defines the "grounded few-shot" pattern that teaches the LLM how + when to call `create_artifact` with the right `artifact_type`.

---

## Why this matters

Phase 12 anchor demos succeed when the LLM reliably picks the right `artifact_type` from the 295-value enum at runtime. Today, that picking is reliable in three verticals (Legal, Finance, Insurance — partially) and unreliable in five (CRE, Residential, Consulting, Marketing, Business — 0% grounded). The asymmetry is measurable: agents without grounded few-shots fall back to generic `report` or `analysis` types when a specific type would land better.

**Grounded few-shot = an example where the response explicitly demonstrates the `CREATE_ARTIFACT <artifact_type>` invocation pattern at the end of the agent's turn.** The LLM learns by pattern-matching on these examples that "when I produce a deliverable, I close with this declarative line."

---

## Reference pattern — what good grounding looks like

The two best-grounded references in the codebase today:

### Finance — `finance/finance_pitchbook_production_v3.yaml`
7 of 8 few-shot examples end with a declarative line of shape:

```
CREATE_ARTIFACT pitch_book — full 28-page deck with company overview,
market positioning, transaction rationale, comparable transactions,
DCF + LBO analysis, and recommendations.
```

The line:
- Starts with the literal token `CREATE_ARTIFACT` (uppercase)
- Names the exact `artifact_type` from `template_specs/`
- Adds an em-dash + brief scenario-tailored description (1-2 lines)

### Insurance — `insurance/insurance_reinsurance_treaty_review_v3.yaml`
8 of 8 examples end with:

```
CREATE_ARTIFACT reinsurance_treaty_review_memo — per-risk XOL treaty
analysis with attachment + limits + reinstatement provisions.
```

Same shape. Different vertical-specific `artifact_type`.

---

## Spec — required shape

### Per-agent required count

Every customer-facing agent must have **at least 3 few-shot examples** whose `response` ends with the grounded shape. Agents typically ship 8-12 examples; ~3 with grounding is enough to teach the pattern, and the remaining examples can demonstrate non-artifact-producing scenarios (consultation, batch routing, firm-knowledge verification flows).

### The grounded line — required structure

```
CREATE_ARTIFACT <artifact_type> — <one-or-two-sentence description>
```

- `CREATE_ARTIFACT` uppercase, followed by a space, then the literal `artifact_type` from `template_specs/`. Never invent a type.
- The em-dash (` — `) is preferred over hyphen for readability; either is acceptable.
- The description is 1-2 sentences that specify what the artifact contains for THIS scenario. Avoid generic descriptions; tie it to the scenario.

### What `artifact_type` to use

Each agent has a **primary artifact_type** declared in its `tool_usage_guidance` block (the `CREATE_ARTIFACT: artifact_type = "X"` line). That's the default for the agent's grounded examples.

Some agents legitimately produce multiple artifact types — those few-shots can demonstrate alternatives (e.g. a Finance agent might end with `CREATE_ARTIFACT pitch_book` in some examples and `CREATE_ARTIFACT diligence_summary` in others). The total coverage of `artifact_type` values across the agent's few-shots should reflect the agent's real range.

### Vertical-default artifact_types (for agents lacking explicit guidance)

| Vertical | Default `artifact_type` |
|---|---|
| Legal | `contract_risk_matrix` (or agent-specific: `due_diligence`, `litigation_brief`, `regulatory_compliance_memo`, `patent_prosecution_memo`) |
| Finance | `diligence_summary` (or agent-specific: `pitch_book`, `lbo_model_memo`, `equity_research_memo`, `credit_memo`, `fairness_opinion`) |
| Insurance | `policy_review_matrix` (or agent-specific: `actuarial_modeling_memo`, `claims_reserve_analysis_memo`, `reinsurance_treaty_review_memo`, `coverage_opinion`) |
| Commercial RE | `asset_summary` (or agent-specific: `cre_underwriting_memo`, `cre_debt_placement_memo`, `cre_waterfall_promote_memo`, `cre_acquisition_pipeline_summary`) |
| Residential RE | `comparative_market_analysis` (or agent-specific: `residential_appraisal_narrative`, `residential_inspection_review`, `residential_title_commitment_review`) |
| Consulting | `case_team_brief` (or agent-specific: `consulting_mbb_slide_builder`, `consulting_org_redesign_memo`, `consulting_pricing_strategy_memo`, `consulting_supply_chain_strategy_memo`) |
| Marketing | `brand_audit` (or agent-specific: `marketing_creative_brief`, `marketing_pr_plan`, `marketing_crisis_comms_plan`, `campaign_plan`, `abm_plan`) |
| Business | `cv_shortlist` (or agent-specific: `business_sox_narrative`, `business_change_management_plan`, `business_policy_draft`, `process_improvement_memo`, `vendor_risk_assessment`) |

Always verify the chosen `artifact_type` exists as a YAML file in `cyrenza/tools/artifact_synthesis/template_specs/` before using it.

---

## Voice + register

The scenario response itself (not the grounded line) should match the existing register:

- **Length:** 2,500-4,000 chars per response (this is the established pattern in Legal/Finance — match it for the unwired verticals)
- **Structure:** "Plan: 1) [Step] 2) [Step] 3) [Step] ..." numbered enumeration. Each step is 2-4 sentences.
- **Voice:** Specialist register. Use technical vocabulary, named frameworks, named regulations, real numbers.
- **User input:** 100-225 chars — concise scenario setup with deal/matter context. Realistic.
- **Specificity:** Real numbers, specific thresholds, named regulations (DGCL § 251, HSR Act, RESPA, GDPR Art. 25, etc.), named frameworks (SoX 404, IFRS 16, AASB 17, Basel III, etc.).

---

## What this spec does NOT mandate

- **Per-example human polish.** The Wave 3 / G4 implementation pass uses programmatic appending of minimal grounded lines (`CREATE_ARTIFACT <type> — [agent-derived description]`) to existing few-shots that lack them. Future work can replace these uniform appends with scenario-specific tailored descriptions through an eval-driven iteration loop.
- **Total rewrites.** The existing 56 partially-grounded agents already have substantive few-shot content; the work is to extend grounding, not replace examples.
- **Cross-vertical voice harmonization.** Each vertical's voice should remain distinct — Legal sounds like Legal, Finance sounds like Finance, etc. Don't homogenize.

---

## Acceptance criteria

After Wave 3 / G4 ships:

1. Every customer-facing agent (160/160) has ≥3 few-shot examples ending with `CREATE_ARTIFACT <type> — <description>`.
2. Every `artifact_type` referenced exists in `template_specs/`.
3. Aggregate grounded-example count rises from 414/1,347 (31%) to ≥80% (~1,080+).
4. Per-vertical agent grounding rate rises from current asymmetry (Legal 64% / Finance 87% / Insurance 46% / others 0%) to 100% across all 8 verticals.
5. The CREATE_ARTIFACT line in every grounded example uses an `artifact_type` that exists in `template_specs/` and matches the agent's primary deliverable.
6. No regressions: registry loads 195/195, all existing routing + artifact + reviewer tests pass.

---

## Implementation pass — programmatic

Wave 3 / G4 ships a Python script (uses `ruamel.yaml` for formatting-preserving edits) that:

1. Loads each customer-facing agent YAML
2. Detects each agent's primary `artifact_type` (from `tool_usage_guidance` `CREATE_ARTIFACT: artifact_type = "X"` line, falling back to vertical default)
3. For each `few_shot_example` in the agent whose `response` does NOT contain `CREATE_ARTIFACT` or `artifact_type=`:
   a. Determine if the example is a "produces deliverable" scenario (heuristic: response > 1,000 chars + is the only response in the example + no batch/consultation routing markers in response)
   b. If yes, append `\n\nCREATE_ARTIFACT <agent_primary_type> — <agent-name-derived description>` to the response
   c. If no (consultation / batch / firm-knowledge-check scenarios), leave the example untouched
4. Saves the updated YAML

Agent-name-derived description template: extract the agent's deliverable noun from `agent.name` (e.g. "Cyrenza M&A Due Diligence Agent" → "M&A due diligence memo"). Append a stock continuation: "with the analysis above" or "covering the items above" etc.

This produces uniform but minimal grounding. Future polish (per-example tailored descriptions matching the scenario's specificity) is an eval-driven iteration.
