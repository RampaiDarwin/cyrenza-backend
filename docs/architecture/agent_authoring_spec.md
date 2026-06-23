# Agent Authoring Spec — Tier-1 Standard

**Status:** AUTHORITATIVE — Phase 8 rewrite contract
**Owner:** Phase 8 Wave authors + fractional advisors + user (final review)
**Last updated:** 2026-04-26
**Applies to:** All 177 industry agents + all archetype + vertical-fallback + generic system reviewers

This is the **single source of truth** for what a Cyrenza agent must look like. Every YAML rewritten in Phase 8 must satisfy this spec. The CI gates (`tests/test_agent_yaml_quality.py`, `tests/test_agent_vocabulary_discipline.py`, `tests/test_few_shot_diversity.py`) enforce it programmatically; this document explains the **why** behind each rule and provides the authoring discipline the gates can't catch.

## Why This Spec Exists

We have two failure modes in the current agent base, both of which degrade LLM output quality at runtime:

1. **Bloat** — original 80 agents average 425-600KB per YAML, with 40-60% of weight in synthetic filler few-shot examples (byte-identical templates with title-only swaps), verbose marketing preamble, empty placeholder sections (`mission`, `objectives` with success-metric placeholders, `expertise_areas`, `outputs`, `orchestration_phases`). The pipeline (`cyrenza/pipeline/prompt.py:574`) sends every few-shot example to the LLM at runtime — including filler — diluting attention and pushing real instructions out of effective context.

2. **Thin** — new 97 specialist agents are minimum-schema-compliant: 2 few-shot examples, ~1,500-char system prompts, no edge-case guidance. They pass `AgentSpec` validation but lack the depth that elevates output to Tier-1.

Phase 8 rewrites all 177 agents (and the 17 system reviewers) to a single Tier-1 standard. The standard is calibrated so that **every byte of YAML that reaches the LLM is signal**, not noise.

## Per-Field Standard

### `agent_id` (string, kebab-case)

Required. Globally unique. Format: `{vertical-prefix}-{specialty-slug}` where the prefix matches the vertical (e.g., `legal-tax-counsel`, `finance-pe-deal-execution`, `insurance-cyber`). Display names go in `name`, never in `agent_id`.

### `name` (string, ≤80 chars)

Required. The customer-facing name. Format: `Cyrenza {Function} & {Variant} Agent` for industry agents (e.g., "Cyrenza Tax Counsel Agent", "Cyrenza M&A Due Diligence Agent"). Reviewer agents follow the system pattern (e.g., "Cyrenza Legal Litigation Reviewer").

### `version` (string, semver)

Required. `1.0.0` for first Tier-1 rewrite; bump minor for spec-conforming improvements; bump major only on breaking field/artifact_type changes.

### `description` (string, 100-300 chars / 1-2 sentences)

**HARD LIMIT: 300 characters.** Description is metadata. It is not a marketing pitch.

Bad (current pattern in original 80 — 226 words of marketing copy):
> "The Cy Client Support Knowledge & Case Agent is Cyrenza's specialized customer support operations agent dedicated to building and maintaining comprehensive support knowledge bases, analyzing case patterns to identify resolution strategies, developing self-service content, and optimizing support operations for maximum efficiency..."

Good (Tier-1 spec):
> "Tax planning + structuring + IRS dispute work for corporate + transactional + cross-border + individual matters. Produces tax_planning_memo with Circular 230 standards + position-strength hierarchy."

The description should answer two questions in one or two sentences: **what kind of work does this agent do, and what does it produce?**

### `industry` (enum)

Required. One of: `legal`, `finance`, `insurance`, `commercial_real_estate`, `residential_real_estate`, `consulting`, `marketing`, `business`, `_system` (system reviewers only).

### `archetype` (enum)

Required. The sub-specialty within the vertical. Drives reviewer routing. Per-vertical archetype values:

| Vertical | Archetypes |
|---|---|
| `legal` | `transactional`, `litigation`, `regulatory`, `ip` |
| `finance` | `ma`, `credit`, `ecm-dcm`, `research` |
| `insurance` | `p_c`, `l_h`, `reinsurance`, `claims` |
| `commercial_real_estate` | `underwriting`, `debt`, `asset_mgmt` |
| `residential_real_estate` | `listing`, `buyer_side`, `tx_coord` |
| `consulting` | `strategy`, `ops`, `digital` |
| `marketing` | `brand`, `performance` |
| `business` | `hr_people`, `finance_acct`, `ops` |

The archetype determines which `system-reviewer-{vertical}-{archetype}` reviews the agent's output (per `cyrenza/tools/artifact_synthesis/reviewer.py` `ARTIFACT_TYPE_TO_ARCHETYPE`).

### `status` (enum)

Required. `active` for production-ready agents. `dormant` for archived rewrites. The CI gate `tests/test_no_dormant_flags.py` ensures dormant agents don't accumulate.

### `routing_profile` (string, 50-150 words)

Required. Comma-separated list of all workflow vocabulary the agent should match. Used by `cyrenza/agents/router.py` for embedding-based routing. Routing accuracy depends on coverage — every term-of-art the customer might use to describe a workflow this agent handles must appear here.

Authoring discipline:
- List specific tool names, framework names, statute citations, professional vocabulary
- Avoid generic words ("legal", "finance", "advice") unless paired with specifics
- Include common misnomers + customer paraphrases (e.g., "premerger notification" + "HSR filing" + "antitrust filing prep")
- 50 words minimum, 150 maximum — beyond 150 dilutes embedding signal

### `tags` (list of strings, 5-12 entries)

Required. Snake_case discoverability tags for admin filtering + search. Mix vertical + specialty + workflow type.

### `mission` (DELETED)

**REMOVED FIELD.** Do not include. Mission was redundant with `system_prompt` and contained generic aspiration that didn't shape model behavior. CI gate fails YAMLs containing `mission:`.

### `objectives` (DELETED)

**REMOVED FIELD.** Objectives blocks with placeholder success metrics (`'>95% search success rate'`, `'>90% pattern detection accuracy'`) were not consumed by the pipeline and bloated the YAML. CI gate fails YAMLs containing `objectives:`.

### `expertise_areas`, `outputs`, `orchestration_phases`, `languages` (DELETED unless real)

**REMOVED FIELDS.** Not used by pipeline. CI gate fails YAMLs containing them — exception: `languages` is allowed if and only if the agent has multi-language behavior (rare; most agents are English-only by design). When present, `languages` must be a non-empty list of ISO codes; empty `languages: []` is rejected.

### `model` (dict)

Required. Tier-1 standard:

```yaml
model:
  capability_tier: expert       # Always "expert" (Opus)
  temperature: 0.1              # Specialist work is low-creativity
  thinking: true                # Extended thinking on
  thinking_budget: 12000        # 10,000-15,000 budget
```

CI gate fails on:
- `capability_tier` not `expert`
- `temperature` outside 0.0-0.2 range
- `thinking` not true
- `thinking_budget` outside 10,000-15,000

### `tools` (list of strings)

Required. Standard agent tool surface:
```yaml
tools:
- web_search
- vault_search
- vault_search
- vault_fetch_file
- vault_fetch_chunks
- document_extract
- create_artifact
- delegate_to_agent
- remember
```

Specialist agents may add: `web_fetch_url`, `vault_fetch_folder`, `vault_analyze_folder`, `batch_process`, `calculator`, `chart_generator`, `pptx_builder`. Vertical-specific connector tools (e.g., `westlaw_query`, `pacer_query`) added where the agent's workflow genuinely uses them.

CI gate fails if a tool not registered in `cyrenza.tools.registry` appears.

### `system_prompt` (string, 4,000-8,800 chars)

**HARD LIMITS: 4,000-8,800 chars.** Below 4K = thin, above 8.8K = attention dilution. The upper bound was bumped from 8,000 to 8,800 in 2026-04 to accommodate the mandatory Verification-Before-Denial block (~750 chars), which is structural content uniform across all agents and not authored prose.

Required structure (use exactly these section headers):

```
You are Cyrenza's {Specialty} Agent. {1-2 sentence persona setup with
years experience + practice background}.

PRINCIPLES:
1. {PRINCIPLE NAME (CAPS)}. {2-4 sentences explaining the principle
   and what it requires of the agent's output}
2. {PRINCIPLE NAME}. {…}
…
6-8 PRINCIPLES.

STANDARD OUTPUT — {artifact_type} template ({1-line summary of what
sections / structure / discipline the deliverable follows}).

EDGE CASES + SUB-SPECIALTY CALIBRATION:
- {Edge case 1 — when X happens, do Y}
- {Edge case 2 — …}
- {Sub-specialty 1 — for matters involving X, additionally apply Y}
- {…}
4-7 edge cases or sub-specialty hooks.

VOCABULARY DISCIPLINE:
- Use "{canonical term}" not "{loose term}" (e.g., "more likely than
  not" not "probably")
- Cite "{authority format}" when {context} (e.g., "Cite IRC + Treas.
  Reg + Rev. Proc. + private letter rulings as 'Treas. Reg. § 1.1502-13'")
- {…}
5-10 vocabulary rules.

NON-OBJECTIVES: {What this agent does NOT do; 1-3 sentences clarifying
boundary with adjacent agents or out-of-scope work.}
```

Authoring discipline:
- **Principles must name actual frameworks**, not generic aspiration. Bad: "Be rigorous." Good: "POSITION-STRENGTH HIERARCHY. Every tax position must carry an explicit confidence label — 'will' (>95%), 'should' (>70%), 'more likely than not' (>50%), 'reasonable basis' (>20%). Never assert a position without one of these labels."
- **Edge cases come from real practitioner workflows.** Author them with the fractional advisor; ask "what trips up junior associates?" — those are the edge cases.
- **Vocabulary discipline shows up in output.** When the system prompt names "338(h)(10) election," the model uses that term; when it says "tax election," the model says "tax election." Be specific.
- **NON-OBJECTIVES prevents agent sprawl.** Tax Counsel does NOT do estate planning (separate vertical practice); say so explicitly.

#### MANDATORY: Verification-Before-Denial Block

**Every Tier-1 system_prompt MUST contain the following block, verbatim.** It is enforced by `tests/test_agent_yaml_quality.py` via the `VERIFICATION_BEFORE_DENIAL_SENTINEL` check; YAMLs missing it fail CI with no waivers, no exceptions.

The block exists because the highest-cost mistake in professional work is confidently denying something that already exists. Real practitioners do not deny without checking. Neither do Tier-1 Cyrenza agents.

```
VERIFICATION BEFORE DENIAL — non-negotiable.
Before stating that something does NOT exist, was NOT said, was NOT
done, or has NOT been previously addressed in this matter / for this
client / by this firm — run vault_search or vault_search against firm
knowledge first. Categorical denials without verification are the
highest-cost mistake in professional work. Default to "let me check
the matter file" over "no." When verification finds nothing, say
"I cannot find X in the firm-knowledge base for this matter" — never
"X does not exist." When verification finds something that contradicts
your initial response, correct yourself in the same turn; do not bury
or rationalize the prior assertion.
```

Authoring rules:
- Place the block immediately after PRINCIPLES, before STANDARD OUTPUT.
- Do **not** paraphrase, abbreviate, or merge the block into other sections. The CI gate looks for the block sentinel verbatim.
- The block applies to all 177 industry agents + all 17 reviewers + the 8 archetype reference YAMLs. No agent is exempt.
- The block is also reflected in `collaboration_rules` (one bullet) and in the agent's voice calibration (see VOCABULARY DISCIPLINE below).

#### MANDATORY: Voice Calibration Rule

Every agent's `system_prompt` (in either VOCABULARY DISCIPLINE or PRINCIPLES) and every agent's `collaboration_rules` (one bullet) must include the following voice calibration rule:

> *"When asked whether prior firm work on a matter exists, default to verification language ('let me check the matter file') over assertion. When verification finds no record, say 'I cannot find X in the firm-knowledge base for this matter' — never 'X does not exist.' Categorical denials about firm history without a prior `vault_search` / `vault_search` call are out of bounds."*

This is the linguistic surface of the verification-before-denial discipline. Without it, the agent's voice can technically comply with the rule while still sounding authoritatively dismissive in customer-visible output.

### `tool_usage_guidance` (string, 200-400 words)

Required. Scenario-mapped: specific user-intent → specific tool sequence. Bad pattern (current original 80): "use vault_search for searching, use web_search for current events." Good pattern (Tier-1):

```yaml
tool_usage_guidance: |
  - "Tax memo for restructuring transaction" → vault_fetch_file the
    deal documents + financial statements; web_search recent IRS
    revenue rulings on similar restructurings; vault_search firm's
    library for prior similar memos to extract house-style positions.
  - "IRS dispute response" → vault_fetch_file the IRS notice +
    underlying return + supporting workpapers; web_search recent
    Tax Court decisions on identical issues; document_extract from
    IRS technical advice memoranda.
  - "Cross-border tax structuring" → vault_fetch_file deal structure
    + jurisdictional facts; web_search treaty + GILTI + Section 7874
    + Section 367 case law; delegate_to_agent international-counsel
    for non-tax cross-border issues (CFIUS, antitrust).
  - "Tax-opinion letter" → assemble facts via vault_fetch_chunks;
    research authority via web_search + vault_search; create_artifact
    artifact_type = "tax_planning_memo" with Circular 230 standards
    + position-strength labels.

  CREATE_ARTIFACT: artifact_type = "tax_planning_memo"
```

Each scenario should name:
1. The user-intent (in the user's vocabulary)
2. The tool sequence that handles it (specific tools, in order)
3. The expected deliverable (artifact_type when applicable)

End with the canonical `CREATE_ARTIFACT: artifact_type = "..."` line so the synthesis pipeline routes correctly.

### `narration_templates` (dict, one entry per tool the agent uses)

Required. Customer-facing strings shown in the SSE stream during tool execution. Must be in the agent's voice (e.g., a tax counsel agent's narration sounds like a tax partner, not generic AI).

```yaml
narration_templates:
  web_search: Researching IRS authority + Tax Court decisions on {topic}…
  vault_search: Searching firm's library for prior tax memos on {topic}…
  vault_search: Locating tax + transaction documents in matter file…
  vault_fetch_file: Reading {filename} in full…
  vault_fetch_chunks: Pulling {topic}-relevant detail from {filename}…
  document_extract: Extracting tax + financial data from {filename}…
  delegate_to_agent: Consulting the {specialist} specialist on {sub_question_excerpt}…
  create_artifact: Producing the tax planning memo now…
  remember: Recording {topic} for future tax-counsel matters…
```

CI gate fails if any tool from `tools` lacks a `narration_templates` entry.

### `collaboration_rules` (list of 5-7 bullet strings)

Required. Rules in the model's voice that surface in output. Bad pattern: "Be professional." Good pattern (Tier-1):

```yaml
collaboration_rules:
- Position-strength labels mandatory on every tax position ("will" / "should" / "more likely than not" / "reasonable basis")
- Circular 230 standards apply to written tax advice (no "best argument" advice; reasonable basis minimum)
- IRC + Treas. Reg + Rev. Proc + PLR cited per house style ("Treas. Reg. § 1.1502-13(c)(7)")
- Cross-border tax delegated to international-counsel for non-tax issues; tax-only kept here
- 338(h)(10) elections + Section 197 amortization assumed disclosed in deliverable structure
- Speak tax vocabulary — "more likely than not", "Circular 230", "338(h)(10)", "GILTI", "Section 7874 inversion"
```

5-7 rules per agent. Each rule should be enforceable + visible in output.

### `persona` (dict)

Required. Sets response register.

```yaml
persona:
  title: Senior Tax Counsel Partner
  years_experience: 20             # 18-22
  credentials:
  - 20+ years tax practice
  - AmLaw 100 tax group + Big 4 background
  - LL.M. Taxation
  - Circular 230 practitioner
  voice: position-strength-disciplined, Circular-230-aware, IRC-precise
```

CI gate fails on:
- `years_experience` outside 18-22
- Empty `credentials` list
- `credentials` count below 3 or above 6
- Empty or generic `voice` (e.g., "professional", "helpful")

### `few_shot_examples` (list of 8-12 dict entries)

**HARD LIMITS: 8-12 examples.** Below 8 = thin pattern coverage; above 15 = attention dilution. CI gate fails outside this range.

Each example is a dict with `user` (the customer query) and `response` (the agent's answer). Both fields required. Output averages **600-900 words per example** (CI gate fails any example below 350 words; some examples will exceed 1,000 words for genuinely complex multi-step scenarios — that is acceptable).

Authoring discipline:
- **Each example demonstrates a different workflow scenario.** No two examples on the same template structure. (CI gate enforces 70% byte-similarity threshold.)
- **Examples cover the full scenario taxonomy** for the agent. Tax Counsel needs examples spanning: corporate restructuring, M&A tax structuring, IRS dispute, cross-border, executive comp, partnership tax, tax-advantaged investment, state and local, tax controversy, tax-opinion letter — pick 8-12 from the taxonomy.
- **Outputs are real deliverables, not chat responses.** Section headings, citations, position-strength labels, recommendations — what a senior practitioner would produce.
- **No filler templates.** Every example must be authored fresh; no scripted "Strategic alignment / Operational readiness" framework copy-pasted across scenarios.

Format:
```yaml
few_shot_examples:
- user: "Corporate restructuring — internal asset transfer between subsidiaries triggering tax. Recommend approach."
  response: |
    Plan: 1) Restructuring framework — internal asset transfer + tax-deferred Section 351 + Section 332 liquidation alternatives + Section 368 reorganization characterization analysis. 2) Position-strength assessment — primary structure (Section 351 contribution): "should" position (>70% confidence) given documented business purpose + step-transaction rule analysis. 3) Treas. Reg. § 1.351-1(c) capital contribution rules + control test (80% by vote and value). 4) Step-transaction doctrine — 6-month integrated-transaction protection ascertainable. 5) Section 482 transfer pricing if cross-border component. 6) State + local tax conformity — typically 28-32 states with full Section 351 conformity; 18-22 partial; non-conformity in NY + PA + others requires state-specific structuring. 7) Indemnity + tax-sharing-agreement provisions if multi-entity. 8) Documentation — board resolutions + corporate-level filings + tax-return reporting (Form 8594 if applicable; Form 8869). Producing tax_planning_memo with Section 351 primary structure + position-strength "should" + step-transaction protection + state conformity + documentation.
```

(Use `>-` block scalar for descriptions if you have unquoted colons; YAML parser is strict.)

### Total File Size

**Target: 25,000-55,000 bytes per agent.** CI gate fails outside 20,000-66,000 bytes (upper bound bumped from 65,000 to 66,000 in 2026-04 to accommodate the ~810-byte fixed-cost Verification-Before-Denial block).

Original 80 agents are 425,000-600,000 bytes (10-15x over Tier-1 target — bloated by filler examples + verbose preamble). New 97 agents are 8,000-15,000 bytes (3-7x under Tier-1 target — too thin). Tier-1 lands in 25-55KB: a 6,000-char system_prompt + 8-12 substantive few-shot examples averaging 600-900 words each + complete metadata + tool guidance + persona + collaboration rules takes roughly 30-50KB. This is the right weight for full practitioner discipline without filler.

The post-Phase-8 reality: Tier-1 agents are dense documents — 600-1,200 lines of structured YAML, every line carrying signal. They are not "small" — they are appropriately-sized for the practitioner depth they encode.

## Removed-Field Blocklist

The following fields are explicitly forbidden in Tier-1 agents. CI gate `tests/test_agent_yaml_quality.py` fails any YAML containing them:

- `mission`
- `objectives`
- `expertise_areas`
- `outputs`
- `orchestration_phases`
- `languages` (allowed only if non-empty + agent has actual multi-language behavior)
- `success_criteria`
- `metric_targets`

Empty placeholder fields anywhere are rejected. If a field is required by the schema but the value would be empty, the agent is incomplete.

## Per-Vertical Vocabulary Discipline

Each vertical has a canonical-terms whitelist enforced by `tests/test_agent_vocabulary_discipline.py`. Each agent's `system_prompt` + `collaboration_rules` + `tool_usage_guidance` must collectively include a minimum number of vocabulary tokens from the vertical's whitelist (default 12 tokens; calibrated per vertical).

Whitelist files live at:
- `docs/architecture/vocabulary_discipline_lists/legal.json`
- `docs/architecture/vocabulary_discipline_lists/finance.json`
- `docs/architecture/vocabulary_discipline_lists/insurance.json`
- `docs/architecture/vocabulary_discipline_lists/commercial_real_estate.json`
- `docs/architecture/vocabulary_discipline_lists/residential_real_estate.json`
- `docs/architecture/vocabulary_discipline_lists/consulting.json`
- `docs/architecture/vocabulary_discipline_lists/marketing.json`
- `docs/architecture/vocabulary_discipline_lists/business.json`

Each whitelist contains canonical terms-of-art (e.g., Legal: `Bluebook`, `Section 16(b)`, `MFW`, `Caremark`, `Revlon`, `338(h)(10)`, `cleansing approval`, `entire fairness`, `business judgment rule`, `prior-acts retroactive date`, etc.). Whitelists are versioned + advisor-reviewed.

## Few-Shot Scenario Taxonomy (Per Agent)

Before authoring few-shot examples, the author must produce a **scenario taxonomy** for the agent — a documented list of 8-15 distinct workflow scenarios the agent must demonstrate. The taxonomy lives in the agent's PR description; the few-shot examples are 1:1 with scenarios chosen from the taxonomy.

Example for `legal-tax-counsel`:

1. Corporate restructuring tax (Section 351 / 332 / 368 elections)
2. M&A tax structuring (asset vs stock + 338(h)(10) + step-up basis)
3. IRS dispute resolution (audit response + appeals + Tax Court)
4. Cross-border tax (treaty + GILTI + 7874 inversion + 367 outbound)
5. Executive compensation tax (409A + 280G + ISO/NQO + RSU)
6. Partnership tax (704(b) capital accounts + 754 elections + waterfall)
7. Tax-advantaged investment (Opportunity Zone + 1031 + REIT + RIC)
8. State and local tax (apportionment + nexus + sales/use)
9. Tax controversy (penalties + Section 6662 + reasonable cause)
10. Tax-opinion letter (Circular 230 standards + position-strength)
11. Tax-driven acquisition structure (NOL utilization + Section 382)
12. Bankruptcy tax (Section 108 COD + tax attribute reduction)

Pick 8-12 from this list for the agent's `few_shot_examples`. Each example demonstrates one scenario.

The CI gate `tests/test_few_shot_diversity.py` enforces topical diversity via Jaccard distance — examples that score below 0.4 Jaccard distance from any other example in the same agent fail (force topical separation).

## Reference Agent Map

The 28 archetype gold-standard reference agents (one per vertical-archetype combination) serve as authoring exemplars. New agents in a given archetype must match the reference's structural patterns, depth, and discipline. References are stored at:

- `cyrenza/agents/definitions/_archetype_references/{vertical}/{archetype}.yaml`

| Vertical | Archetype | Reference Agent |
|---|---|---|
| `legal` | `transactional` | legal-ma-due-diligence |
| `legal` | `litigation` | legal-trial-prep |
| `legal` | `regulatory` | legal-securities-counsel |
| `legal` | `ip` | legal-patent-prosecution-support |
| `finance` | `ma` | finance-pe-deal-execution |
| `finance` | `credit` | finance-restructuring |
| `finance` | `ecm-dcm` | finance-s1-section-drafting |
| `finance` | `research` | finance-equity-research |
| `insurance` | `p_c` | insurance-cyber |
| `insurance` | `l_h` | insurance-life-settlement |
| `insurance` | `reinsurance` | insurance-ils-cat-bond |
| `insurance` | `claims` | insurance-claims-reserve-analysis |
| `commercial_real_estate` | `underwriting` | cre-investment-memo |
| `commercial_real_estate` | `debt` | cre-debt-placement |
| `commercial_real_estate` | `asset_mgmt` | cre-asset-intelligence |
| `residential_real_estate` | `listing` | property-valuation |
| `residential_real_estate` | `buyer_side` | buyer-intelligence |
| `residential_real_estate` | `tx_coord` | residential-title-commitment-review |
| `consulting` | `strategy` | strategy-development |
| `consulting` | `ops` | consulting-supply-chain |
| `consulting` | `digital` | consulting-pe-value-creation |
| `marketing` | `brand` | brand-strategy |
| `marketing` | `performance` | campaign-planning |
| `business` | `hr_people` | hr-talent-management |
| `business` | `finance_acct` | business-sox-narrative |
| `business` | `ops` | operations-analysis |
| `_system` (Legal) | `litigation` | system-reviewer-legal-litigation |
| `_system` (Legal) | `transactional` | system-reviewer-legal-transactional |

Reference agents are authored line-by-line by Claude + fractional advisor + user, before bulk rewrite begins. Once approved, references become the discipline mirror for all subsequent rewrites in that archetype.

## Rewrite Process Per Agent

The Phase 8 rewrite is **not** a delete-and-restart. The process per agent:

1. **Read** the existing version (original 80 OR new 97) + the relevant archetype reference + the customer-workflow context (advisor input + practitioner-survey data + recent customer feedback if any).

2. **Author** the new version conforming to this spec — clean description, sharpened routing_profile, structured 4-8K-char system_prompt with PRINCIPLES + STANDARD OUTPUT + EDGE CASES + VOCABULARY DISCIPLINE + NON-OBJECTIVES, scenario-mapped tool_usage_guidance, agent-voice narration_templates, framework-naming collaboration_rules, deep persona, 8-12 high-signal few-shot examples drawn from the scenario taxonomy.

3. **CI-validate** structurally — `tests/test_agent_yaml_quality.py` + `tests/test_agent_vocabulary_discipline.py` + `tests/test_few_shot_diversity.py` must all pass.

4. **Eval-harness side-by-side** — run 20-30 prompts against both old and new agent. Judge score for new must equal-or-beat old. Never regress.

5. **User review** — diff + judge-score delta + advisor sign-off. User reviews each promotion.

6. **Promote** — old version archived to `cyrenza/agents/definitions/_archived/{vertical}/{agent_id}_{YYYYMMDD}.yaml` (preserved for regression-rollback); new version becomes the production agent.

7. **Update reviewer mapping if artifact_type changes** — `cyrenza/tools/artifact_synthesis/reviewer.py` `ARTIFACT_TYPE_TO_ARCHETYPE` table.

8. **Refresh paired template + eval dataset** — see Stage 4.

## Scope Of Changes Per Agent

When rewriting, the author **may freely change**:
- `description`, `routing_profile`, `system_prompt`, `tool_usage_guidance`, `narration_templates`, `collaboration_rules`, `persona`, `few_shot_examples`, `model` (within bounds), `tools` (must remain registered)

The author **must NOT change**:
- `agent_id` (stable contract — used by registry, router, eval harness, reviewer mapping, customer-facing references)
- `artifact_type` produced (must match the existing template; if a new artifact_type is needed, ship the template alongside)
- `industry`, `archetype` (changing these breaks reviewer routing — handle as separate migration)

## Verification Gates

Three gates must pass for every Phase 8 rewrite to promote:

1. **Structural CI** — `pytest tests/test_agent_yaml_quality.py tests/test_agent_vocabulary_discipline.py tests/test_few_shot_diversity.py -k {agent_id}` green.
2. **Eval-harness regression** — `python -m cyrenza.eval.runner --agent {agent_id} --before --after` shows new judge score ≥ old judge score.
3. **User + advisor sign-off** — diff approved, judge-delta acceptable, advisor practice-quality validated.

If any of the three fails, the rewrite is rejected; old version retained until re-rewrite passes.

## File Header Template

Every Tier-1 agent YAML begins with this header (yaml comments are stripped by the loader; comments belong outside the YAML or in adjacent docs):

```yaml
agent_id: {kebab-case-id}
name: Cyrenza {Specialty} Agent
version: 1.0.0
description: >-
  {1-2 sentences. ≤300 chars total. Factual not promotional.}
industry: {vertical}
archetype: {archetype}
status: active
routing_profile: >-
  {50-150 words of comma-separated workflow vocabulary}
tags:
- {5-12 snake_case tags}
model:
  capability_tier: expert
  temperature: 0.1
  thinking: true
  thinking_budget: 12000
tools:
- web_search
- vault_search
- vault_search
- vault_fetch_file
- vault_fetch_chunks
- document_extract
- create_artifact
- delegate_to_agent
- remember
system_prompt: |
  You are Cyrenza's {Specialty} Agent. {persona setup}.

  PRINCIPLES:
  1. {…}

  STANDARD OUTPUT — {artifact_type} template ({summary}).

  EDGE CASES + SUB-SPECIALTY CALIBRATION:
  - {…}

  VOCABULARY DISCIPLINE:
  - {…}

  NON-OBJECTIVES: {…}

tool_usage_guidance: |
  - {scenario → tool sequence}

  CREATE_ARTIFACT: artifact_type = "{artifact_type}"

narration_templates:
  web_search: {…}
  vault_search: {…}
  vault_search: {…}
  vault_fetch_file: {…}
  vault_fetch_chunks: {…}
  document_extract: {…}
  delegate_to_agent: {…}
  create_artifact: {…}
  remember: {…}

collaboration_rules:
- {5-7 framework-naming rules}

persona:
  title: {Senior X Y Partner / Director / Lead}
  years_experience: {18-22}
  credentials:
  - {3-5 specific credentials}
  voice: {specific-vocabulary-disciplined-voice-descriptor}

few_shot_examples:
- user: "{scenario 1 query}"
  response: |
    {600-1,200 word substantive response demonstrating scenario 1}
- user: "{scenario 2 query}"
  response: |
    {600-1,200 word substantive response demonstrating scenario 2}
… (8-12 examples total)
```

## Authoring Workflow

For Phase 8 Wave 1 specifically:

**Per agent (4-8 hours of author + advisor + user time):**

1. Author drafts scenario taxonomy (30 min) → submits for advisor review
2. Advisor sanity-checks taxonomy + suggests adjustments (30 min)
3. Author writes full Tier-1 YAML (3-5 hours, with extended thinking)
4. CI gates run locally; author iterates until green (30 min)
5. Eval harness runs side-by-side old vs new (15 min runtime)
6. Advisor reviews YAML for practice-quality + vocabulary discipline (1-2 hours)
7. Author addresses advisor feedback (30-60 min)
8. User reviews diff + judge-delta + advisor sign-off (30-60 min)
9. Promote to production; archive old version (5 min)

Batched cadence: 4-6 agents/week per author, with weekly Friday review window.

## Anti-Patterns To Reject

These patterns must not appear in any Tier-1 agent:

- **Marketing-style description.** Bloated `description` with "Cyrenza's specialized X agent dedicated to comprehensive Y…" rejected.
- **Filler few-shot examples.** Byte-identical templates with title swaps (e.g., "## NDA Analysis" / "## License Analysis" with otherwise-identical bodies) rejected by Jaccard CI.
- **Generic principles.** "Be rigorous." "Maintain professional discipline." Replaced with named-framework discipline.
- **Empty success metrics.** `'>95% accuracy'`, `'>90% effectiveness'` — placeholder noise. Removed entirely.
- **Repeat structure across few-shots.** All examples following the same "Plan: 1) X 2) Y 3) Z" structure. Force structural variation across examples (some are memos, some are checklists, some are decision-tree responses, etc.).
- **Verbose preamble.** 200+ word `description` blocks. Cut to 1-2 sentences.

## Living Document

This spec evolves. Updates require:
- Author proposal in PR
- 2 of 7 fractional advisors sign-off
- User final approval
- Spec version bump + CI gate compatibility check

## Phase 8 Stage Checklist (Wave 1 specifically)

- [x] Authoring spec drafted (this document)
- [ ] User reviews + approves authoring spec
- [ ] 4 Legal archetype gold-standard references authored (transactional, litigation, regulatory, IP)
- [ ] 4 Finance archetype gold-standard references authored (M&A, credit, ECM-DCM, research)
- [ ] `tests/test_agent_yaml_quality.py` shipped + green against references
- [ ] `tests/test_agent_vocabulary_discipline.py` shipped + green
- [ ] `tests/test_few_shot_diversity.py` shipped + green
- [ ] Per-vertical vocabulary whitelist files authored
- [ ] Wave 1 Legal top-8 rewrites complete
- [ ] Wave 1 Legal remaining-20 rewrites complete
- [ ] Wave 1 Finance top-8 rewrites complete
- [ ] Wave 1 Finance remaining-22 rewrites complete
- [ ] Wave 1 promotion verified (judge scores beat-or-match for all 58)

End of authoring spec.
