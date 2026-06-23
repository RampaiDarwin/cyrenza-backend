# Multilingual support — partially shipped (Plan-3 override Item B)

**Status**: Meta-instruction strategy SHIPPED; per-locale quality slices remain deferred.
**Shipped via**: Plan-3 override
- `GLOBAL_PREAMBLE` in [cyrenza/pipeline/prompt.py](../../cyrenza/pipeline/prompt.py) carries the language meta-instruction
- [cyrenza/tools/artifact_synthesis/quality_gate.py](../../cyrenza/tools/artifact_synthesis/quality_gate.py) flips locale-unsupported from blocking to advisory; structural checks still apply
- [tests/test_multilingual_support.py](../../tests/test_multilingual_support.py) — 8 tests pinning the contract

**What this means**: Cyrenza now responds in the user's language end-to-end (Anthropic-style — let the model handle locale natively). The English-only quality checks (numeric coverage, hedge density, filler density) are skipped for non-English content; structural checks (missing sections, audience word floor, per-section floor, narrative ratio, empty sections) still apply. The visibility metric `cyrenza_quality_gate_locale_unsupported_total` continues to tick so ops sees organic non-English adoption.

**What's still deferred (per the original spec, scope unchanged)**: per-locale quality-gate variants (locale-aware filler/hedge regexes, per-locale numeric-claim grammars), per-(industry × locale) reviewer YAMLs annotated with locale-domain knowledge, native-speaker-translated eval datasets per locale. The trigger conditions below now name when to invest in a (locale × industry) **quality slice** rather than "no multilingual at all".

This spec records what shipped + the residual scope.

---

## What we have today

Cyrenza is, by every visible artifact, an English-only platform:

- **Quality gate** ([cyrenza/tools/artifact_synthesis/quality_gate.py](../../cyrenza/tools/artifact_synthesis/quality_gate.py)) uses regex-based filler/hedge/numeric-claim detection that only matches English. Non-English content causes the English-specific patterns to vacuously pass — PR4.E4 catches this by detecting non-English content and emitting a `quality_gate_locale_unsupported` major issue. The reviewer treats it as blocking, the engine retries once at escalated tier, and a second failure flips `review_status='failed'`.
- **All system prompts** in [cyrenza/agents/definitions/](../../cyrenza/agents/definitions/) are English-only.
- **All industry reviewer YAMLs** ([cyrenza/agents/definitions/_system/](../../cyrenza/agents/definitions/_system/)) are English-only.
- **LLM providers** handle non-English input/output natively (Claude, GPT, Gemini are all multilingual), but the QC layer above them rejects vacuously.
- **Eval datasets** ([cyrenza/eval/datasets/](../../cyrenza/eval/datasets/)) are English-only.

**Net result**: a non-English customer can use Cyrenza, but every artifact they produce will be flagged by the quality gate and surfaced with `review_status='failed'`. This is by design — we deliberately surface the limitation rather than ship silent vacuous passes.

---

## What "multilingual support" means concretely

This is bigger than translating the prompts. To support a single new locale end-to-end:

### 1. Quality gate per locale

Filler patterns, hedge verbs, professional-vocabulary heuristics, and numeric-claim regexes differ per language. The gate needs a locale-keyed dispatch:
- French: filler set `{"en effet", "il convient de noter", ...}`, hedge verbs `{"semble", "pourrait", "il est possible que", ...}`
- Spanish: equivalent sets in Spanish
- ...etc.

Per-industry filler caps (currently a single English number per industry) need per-locale variants.

### 2. System prompt translations

Two viable strategies:

**(a) Meta-instruction**: prepend "Respond in the user's language. Detect from the most recent user message." to every system prompt. Cheapest path; relies on the LLM's multilingual capability. Risk: model occasionally drops to English mid-response on edge cases.

**(b) Per-locale prompt copies**: maintain `system_prompt` + `system_prompt_es` + `system_prompt_fr` etc. in each YAML. Higher quality, much higher maintenance — every prompt change has to be ported.

Recommend (a) for the first locale slice; only escalate to (b) if (a) shows quality issues.

### 3. Reviewer YAMLs per (industry × locale)

8 industries × N locales. With per-locale prompt copies (strategy b), this is `80 agents × N locales` total YAML files. With meta-instruction (strategy a), it's `80 agents × 1 YAML` (no per-locale copy needed) — *much* more tractable.

The industry reviewer's domain knowledge (e.g., "Texas property law", "GAAP requirements") is itself partially locale-bound. A French legal reviewer reviewing French civil-law deliverables needs different domain anchoring than a US legal reviewer reviewing US common-law deliverables.

**Implication**: even the cheapest strategy requires the reviewer YAML to acknowledge locale and adjust its domain vocabulary. This is non-trivial.

### 4. Date/number/currency parsing per locale

Tools that extract structured data from documents (`document_extract`, `batch_process`) currently assume:
- US date format (`MM/DD/YYYY`)
- US number format (`1,234.56`)
- USD as default currency
- Imperial measurements

A non-US-English customer (UK, AU) already breaks the date format. A non-English customer breaks all four.

### 5. Eval datasets per locale

The eval harness ([cyrenza/eval/runner.py](../../cyrenza/eval/runner.py)) reads YAML datasets. To measure quality in a new locale, we need at minimum 5-10 prompts per agent in that locale, with a reference answer the judge can ground against.

Cost: ~200 prompts × $X per judge call × N locales = real money, ~10x the current English-only eval cost per locale.

### 6. Citation marker semantics

Markers like `[PROV:chunk_id:source_file_id:page]` are ASCII and locale-independent. The text rendered in their place (`[1]`) is also locale-independent. The `## Sources` / `## Web Sources` / `## Key Facts` headings (CLAUDE.md "## Artifact Synthesis Pipeline") would need translation per locale.

---

## Trigger conditions

Fire the multilingual work when **any** of the following becomes true:

### T1. Customer asks for it in writing

Sales / Customer Success hands over a written request — RFP language, signed deal contingent on a specific locale, etc. This is the gold-standard trigger because it specifies the locale to start with and (often) the industry.

### T2. Organic non-English usage exceeds threshold

Watch:
```
sum(rate(cyrenza_quality_gate_locale_unsupported_total[7d])) by (locale)
```

When any single locale's rate exceeds **100 events/week**, that's organic adoption — customers are routing non-English content through Cyrenza, hitting the locale-unsupported wall, and the volume signals demand.

The metric is in [cyrenza/observability/metrics.py:1061](../../cyrenza/observability/metrics.py:1061) (currently no `locale` label — extend the metric to add a locale label when this trigger is wired up). Tick site: [cyrenza/tools/artifact_synthesis/quality_gate.py:473](../../cyrenza/tools/artifact_synthesis/quality_gate.py:473).

### T3. Regulatory blocker

A regulatory requirement (e.g., EU data residency + local-language deliverables under GDPR Article 12, or French legal requirement that consumer documents be in French) blocks a deal. This typically arrives via legal/compliance, often with a hard deadline.

---

## Scope when fired — start narrow

Do **not** attempt to build all 8 industries × all locales at once. The pattern that matches Cyrenza's vertical-by-vertical GTM is:

### Phase A — pick ONE (locale, industry) slice

Pick based on the trigger:
- T1 fires → use the customer's locale + their industry
- T2 fires → use the locale with the highest rate + the industry that's hitting it most
- T3 fires → use whatever the regulator demands

Most likely first slice: **(Spanish, finance)** or **(French, legal)** — these are the markets where regulatory + commercial demand most often co-occur in our space.

### Phase B — build the slice end-to-end

For the chosen `(locale, industry)`:

1. Quality gate variant (filler/hedge/numeric patterns for the locale)
2. System prompt strategy: start with **meta-instruction** (strategy a above)
3. Industry reviewer YAML annotated with locale-domain knowledge
4. Eval dataset of 10 prompts in the target locale, with reference answers
5. End-to-end test: send 5 prompts → measure judge composite vs. English baseline

Ship default-on for the requesting tenant only (use a tenant-feature flag — this is one of the rare cases where a flag is justified because it gates behavior already PROVEN absent for other tenants). Note: this is NOT a dormant flag because the new locale ships TURNED ON for the requesting tenant.

### Phase C — measure for 4-6 weeks

Use the eval harness + customer feedback. The gate metrics:
- `quality_gate_locale_unsupported_total{locale=<target>}` should drop to ~0
- Eval judge composite for the (locale × industry) slice should be within 0.5 of the English baseline
- Customer feedback positive

### Phase D — expand or roll back

If Phase C metrics meet the bar, expand to other industries within the same locale (one industry at a time). If not, roll back the slice and reassess strategy.

---

## What NOT to do

### Don't try strategy (b) on the first slice

Per-locale prompt copies multiply maintenance cost by N forever. Prove the meta-instruction works first.

### Don't translate eval reference answers via LLM

Eval ground-truth quality is the harness's whole foundation. Use human native-speaker translators (or hire native-speaker subject-matter experts) for reference answers. ~$X per prompt; ~$2K-5K per (locale × industry) slice.

### Don't ship multiple locales simultaneously

Each locale slice is its own scope. Phase A → D for each one. Bundling locales doubles risk without doubling speed.

### Don't dilute the English experience

Adding multilingual support must not regress English quality. Every change above must be locale-conditional — English path stays byte-for-byte the same when no locale flag fires.

---

## Estimate when fired

| Phase | Effort |
|-------|--------|
| Phase A — locale + industry pick | < 1 day (mostly stakeholder alignment) |
| Phase B — build the slice | ~3-4 weeks for one engineer + ~1 week of native-speaker translator time |
| Phase C — measure | 4-6 weeks of calendar time, ~2 days of engineer time during the window |
| Phase D — expand | ~1 week per additional industry within the proven locale |

So: **first slice ~5-6 weeks calendar**, **subsequent slices ~1-2 weeks each** once the pattern is proven.

---

## Why we're not doing this now

Customer demand signals are absent (no T1 in the pipeline, T2 metric is at zero or close to it). The English market is large and the GTM motion is vertical-by-vertical within English first. Building multilingual ahead of demand would dilute focus from the high-leverage path.

The visibility we DO have today (PR4.E4 surfaces the limitation rather than hides it) is sufficient for the current state.

---

## File locations to revisit when triggered

- [cyrenza/tools/artifact_synthesis/quality_gate.py](../../cyrenza/tools/artifact_synthesis/quality_gate.py) — `_looks_non_english` heuristic + the locale-detection block at line 447
- [cyrenza/observability/metrics.py:1061](../../cyrenza/observability/metrics.py:1061) — the `quality_gate_locale_unsupported_total` counter (will need a `locale` label added)
- [cyrenza/agents/definitions/](../../cyrenza/agents/definitions/) — 89 YAML files (80 industry + 9 system)
- [cyrenza/eval/datasets/](../../cyrenza/eval/datasets/) — per-agent YAML prompt files
- [cyrenza/tools/artifact_synthesis/templates.py](../../cyrenza/tools/artifact_synthesis/templates.py) — section template registry; sections may need locale variants
