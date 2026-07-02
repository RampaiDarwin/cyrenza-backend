# Phase 8 Extension — International Coverage + In-Word Surface

**Date:** 2026-05-03
**Trigger:** Geographic coverage audit (`docs/architecture/GEOGRAPHIC_COVERAGE_AUDIT.md`) + competitor artifact research (`docs/architecture/competitive_baselines/COMPETITOR_ARTIFACTS_RESEARCH.md`) surfaced four ⚠/❌ items that block Cyrenza from defensibly serving non-US markets, plus one ❌ on quality-gate locale parity, plus the strategic gap of no live in-Word surface for contract-review buyers.

This document extends the Phase 8 plan in `~/.claude/plans/reflective-zooming-church.md` with six additional waves (Waves 6-11) that ship after Phase 8 Wave 5 completion (~Week 28, Q1 2027) and run in parallel with Phase 6 GTM ramp + Phase 7 Engineering kickoff.

---

## Scope of this extension

The original Phase 8 produces uniform Tier-1 depth across 177 agents in 8 verticals — but every artifact template, every reviewer YAML, every regulatory backend, and every trust map is US-anchored. The extension fixes that, plus closes the contract-review buyer gap with a Microsoft Word add-in.

| Wave | Deliverable | Effort | Gating dependency |
|---|---|---|---|
| 6 | International foundations (trust map, currency, locale, timezone) | 4 weeks | Phase 8 Wave 5 done |
| 7 | UK content fork (legal, finance, residential RE, insurance, compliance) | 6-8 weeks | Wave 6 + UK fractional advisor |
| 8 | EU broad (DE/FR/ES/IT per-locale quality gate + reviewer + compliance) | 4-6 weeks per language | Wave 7 + per-language fractional advisors |
| 9 | APAC (Singapore, Australia, Hong Kong, Japan) | 12-16 weeks per market | Wave 6 + per-market fractional advisors |
| 10 | Multi-region deployment + embedding-endpoint override | 4-6 weeks | Wave 6 |
| 11 | Microsoft Office add-in (Word redliner) | 4-6 weeks engineering + 2-6 weeks Microsoft partner approval | Phase 8 Wave 1 (Tier-1 Legal agents shipped) |

Total runway: Q2 2027 → Q4 2027 for UK + EU broad; Q1 2028 → Q3 2028 for APAC.
Total external spend: ~$120-180K/month during the extension (per-market fractional advisors at $5-12K/month + outside counsel for per-jurisdiction compliance review).

---

## Wave 6 — International foundations (4 weeks)

The platform-wide changes that unlock every per-market wave. Without this wave, every per-market wave duplicates work.

### W6.1 — Trust map expansion
File: `cyrenza/tools/_backends/_trust.py`

Add per-vertical tier-1 + tier-2 sources for UK, EU, APAC. Concrete additions:

- **Legal Tier-1**: legislation.gov.uk, bailii.org, judiciary.uk, supremecourt.uk, eur-lex.europa.eu, curia.europa.eu, austlii.edu.au, hklii.hk, lawnet.gov.sg, asianlii.org
- **Finance Tier-1**: bankofengland.co.uk, fca.org.uk, prarulebook.co.uk, esma.europa.eu, eba.europa.eu, ecb.europa.eu, mas.gov.sg, apra.gov.au, asic.gov.au, hkma.gov.hk, sfc.hk, jfsa.go.jp
- **Insurance Tier-1**: lloyds.com, eiopa.europa.eu, abi.org.uk (Association of British Insurers), apra.gov.au (insurance regs), gen-re.com (reinsurance market data)
- **CRE Tier-1**: gov.uk/government/statistics/uk-house-price-index, ons.gov.uk, eurostat.ec.europa.eu, abs.gov.au (Australian Bureau of Statistics), urabsa.org (Urban Land Institute Asia)
- **Residential RE Tier-1**: landregistry.gov.uk, rightmove.co.uk, zoopla.co.uk (UK); pap.fr, seloger.com (FR); idealista.es (ES); realestate.com.au (AU); 99.co (SG); rightmove.com.hk + spacious.hk (HK)

Effort: 1 day (data-only change; no new code paths).

### W6.2 — Tenant currency + region + timezone columns
File: alembic migration `064_tenant_locale_columns.py`

```sql
ALTER TABLE tenants ADD COLUMN default_currency VARCHAR(3) DEFAULT 'USD';   -- ISO 4217
ALTER TABLE tenants ADD COLUMN default_region VARCHAR(8) DEFAULT 'us-east-1';
ALTER TABLE tenants ADD COLUMN data_residency_zone VARCHAR(16) DEFAULT 'us-east-1';
ALTER TABLE tenants ADD COLUMN preferred_jurisdictions JSONB DEFAULT '[]'::jsonb;  -- e.g. ["US:NY", "UK:England", "EU:DE"]
ALTER TABLE users ADD COLUMN timezone VARCHAR(64) DEFAULT 'UTC';   -- IANA tz string
ALTER TABLE users ADD COLUMN preferred_language VARCHAR(8) DEFAULT 'en-US';   -- BCP 47
```

Plus admin endpoint at `/v1/admin/tenants/{id}/locale` and user endpoint at `/v1/users/me/locale`.

Effort: 3 days.

### W6.3 — `{currency_symbol}` token sweep
Files: all 295 YAMLs in `cyrenza/tools/artifact_synthesis/template_specs/`

Replace literal `$` references with a `{currency_symbol}` token resolved from `TenantRow.default_currency` at synthesis-prompt-build time. Synthesis prompt gains a per-call `{currency_symbol}` substitution.

Effort: 1.5 weeks (largely scriptable; one-pass sweep with manual review of 295 templates).

### W6.4 — Per-locale quality-gate plug-ins
Files: `cyrenza/tools/artifact_synthesis/quality_gate.py` + new `cyrenza/tools/artifact_synthesis/locale_dictionaries/{de,fr,es,ja,zh,pt}.py`

Today the quality gate skips three checks (numeric-coverage, hedge-density, filler-density) on non-English content. Replace the skip with per-locale dictionaries:

- Hedge-verb dictionaries per language (DE: "möglicherweise", "vielleicht", FR: "potentiellement", "peut-être", ES: "posiblemente", JA: "可能性", ZH: "可能", PT: "possivelmente")
- Filler-phrase dictionaries per language ("es ist wichtig zu beachten", "il convient de noter", "es importante destacar", etc.)
- Numeric-claim regex stays universal (already locale-agnostic)

Effort: 2 weeks per language. Ship DE + FR + ES + JA in Wave 6; the rest land in Wave 8.

### W6.5 — Tenant-default currency propagation through synthesis
File: `cyrenza/tools/artifact_synthesis/prompts.py`

`build_synthesis_messages()` accepts a `currency_symbol` kwarg + injects the symbol into the user prompt. Domain guidance (`DOMAIN_GUIDANCE`) gains `{currency_symbol}` tokens for finance + CRE + residential RE.

Effort: 2 days.

### W6.6 — Scheduled-run timezone resolution
Files: `cyrenza/scheduler/runner.py`, `cyrenza/routers/schedules.py`

When firing a scheduled run, resolve the cron expression in the tenant's (or user's) timezone instead of UTC. New `users.timezone` (Wave 6.2) drives daily-brief send time + watcher firing window.

Effort: 3 days.

### W6.7 — FX-rate connector + as-of-date footnote
Files: a new fx_rates connector under `cyrenza/connectors/finance/` (this connector was never shipped)

Daily FX rate fetch (FRED for USD-base, ECB for EUR-base, BoE for GBP-base) cached in Redis. Synthesis pipeline appends an "FX as of YYYY-MM-DD" footnote when an artifact contains cross-currency conversions.

Effort: 1 week.

### W6.8 — Per-jurisdiction retention configuration
File: `cyrenza/security/data_purge.py` + a new jurisdiction-retention module under `cyrenza/security/` (never shipped)

Per-jurisdiction retention maps (GDPR: data minimisation; LGPD: consent-based; PIPL: localisation requirements; POPIA: lawful purpose). Tenant `data_residency_zone` selects the applicable retention map.

Effort: 1 week.

### W6.9 — LGPD / DPDPA / PIPL / POPIA / PIPEDA support in data export + purge
File: `cyrenza/security/data_export.py`

GDPR is fully implemented; the underlying logic is generic. Add jurisdiction-aware aliasing so an LGPD DSAR / PIPL erasure request flows through the same code path with the right legal-basis label.

Effort: 3 days per jurisdiction (mostly documentation + audit-trail labelling).

**Wave 6 totals: 4 weeks of focused work** with the user as critical-path reviewer (10 hrs/week). Unblocks Waves 7-9.

---

## Wave 7 — UK content fork (6-8 weeks)

The largest non-US adjacent market. UK is also the single highest-leverage second market because: (a) common language (no translation), (b) common-law system (legal vocabulary overlap with US), (c) GBP only one currency change, (d) anchor-class buyers exist (Magic Circle + Silver Circle firms, top-tier London IBs, FCA-regulated insurers).

### W7.1 — UK regulatory web-search backend
File: new `cyrenza/tools/_backends/regulatory_uk.py`

Sister to `regulatory_sec_edgar.py` + `regulatory_federal_register.py`. Sources:

- FCA Handbook (handbook.fca.org.uk)
- legislation.gov.uk
- Companies House public API (companies-house.gov.uk)
- Bank of England statistics + monetary-policy minutes
- HMRC consultations + manuals

Routed via an extended `search_backend` enum: `regulatory_us` (existing) | `regulatory_uk` (new) | `regulatory_eu` (Wave 8) | `regulatory_apac` (Wave 9).

Effort: 1 week.

### W7.2 — English-law contract reviewer YAML
File: a new reviewer_legal_uk_transactional reviewer YAML under `cyrenza/agents/definitions/_system/` (never shipped)

Sister to `reviewer_legal_transactional.yaml` but Delaware swapped for English-law equivalents:

- Delaware General Corporation Law → Companies Act 2006
- MBCA states → Civil Procedure Rules + Companies Act 2006
- Delaware fiduciary-duty case law → Re Smith & Fawcett, Re D'Jan of London, Re West Mercia Safetywear
- US standard of review → English judicial review standards
- US ICA Section 13(d) → UK Disclosure Guidance and Transparency Rules

Effort: 3-5 days (with UK fractional legal advisor sign-off).

### W7.3 — UK legal agent forks (5 highest-leverage)
Files: new `cyrenza/agents/definitions/legal/uk/{ma_due_diligence_uk, securities_counsel_uk, contract_review_uk, employment_uk, real_estate_uk}_v3.yaml`

Per the Phase 8 Tier-1 spec (4-8K char system_prompt, 8-12 few-shot examples, 12-25KB file size). UK-specific equivalents of the highest-TAM US agents.

Effort: 1 week per agent → 5 weeks total. Parallelisable via spawned sub-agents.

### W7.4 — UK residential RE agent rewrite
Files: new `cyrenza/agents/definitions/residential_real_estate/uk/{listing_optimization_uk, housing_market_uk, conveyancing_uk}_v3.yaml`

US MLS → UK Land Registry + Rightmove + Zoopla. RESPA → Conveyancing Quality Scheme. TRID → SDLT calculations. FHA → Help to Buy / Shared Ownership. US title insurance → UK title indemnity policies.

Effort: 2-3 weeks.

### W7.5 — UK CRE agent fork
Files: new `cyrenza/agents/definitions/commercial_real_estate/uk/{cre_valuation_uk, cre_underwriting_uk}_v3.yaml`

US REIT → UK REIT (different listing rules). Long-leasehold structures (commonplace in UK). UK ground rents + service charges. EPC ratings + MEES regulations.

Effort: 2 weeks.

### W7.6 — UK finance reviewer + ECM agent fork
Files (never shipped): a new reviewer_finance_uk_ecm reviewer YAML under `cyrenza/agents/definitions/_system/` plus a new UK ECM agent YAML under a `cyrenza/agents/definitions/finance/uk/` directory

SEC Plain English Rule → FCA Listing Rules. S-1 → FCA Prospectus Rules + UK Listing Rules. FINRA Rule 2210 → FCA COBS 4. AIM-specific listing requirements.

Effort: 1 week.

### W7.7 — UK insurance vertical fork
Files: new `cyrenza/agents/definitions/insurance/uk/{insurance_pc_uk, insurance_lh_uk, lloyds_market_v3}_v3.yaml`

NAIC → Solvency II + PRA + FCA. State DOI → PRA conduct supervision. US title insurance → UK conveyancing insurance. Lloyd's of London market (syndicates, managing agents, members) — globally unique market with no US equivalent.

Effort: 2-3 weeks.

### W7.8 — UK compliance pack
File: new UK compliance-pack docs (uk_legal / uk_finance / uk_insurance / uk_residential) under `docs/compliance/` — never created

Compliance narrative documents per UK regulator + outside-counsel review. Mirrors the US compliance-pack pattern from Phase 5 (in original plan).

Effort: 2 weeks per pack with outside counsel; 4 packs = ~8 weeks of outside-counsel time spread over the wave.

### W7.9 — UK trust-tier residential MLS-equivalents
Already done in Wave 6.1 — verifies in Wave 7.

**Wave 7 totals: 6-8 weeks of focused work** with a UK fractional legal advisor (3-5 days/month) + UK fractional finance advisor (3-5 days/month) + UK outside counsel for the compliance packs. Total advisor cost: ~$25-40K/month for the duration.

**Wave 7 verification gate**: a UK anchor pitch must pass three tests before claiming "Cyrenza is UK-ready":
1. UK-fork bellwether tests (legal-uk-due-diligence-memo, finance-uk-aim-listing-memo, residential-uk-conveyancing-memo) all pass green
2. Compliance packs published with outside-counsel sign-off
3. UK regulatory web-search returns FCA + Companies House + legislation.gov.uk results above tier-3 trust

---

## Wave 8 — EU broad (4-6 weeks per language: DE, FR, ES, IT)

Per-language localisation. Each language ships independently; user can pause/resume between languages based on customer demand.

### W8.1 — Per-language synthesis prompts
Files: new `cyrenza/tools/artifact_synthesis/prompts_locale/{de, fr, es, it}.py`

Localised `SYSTEM_PROMPT` + `DOMAIN_GUIDANCE`. Crucially: localised number formats (DE: `1.234,56 €`; FR: `1 234,56 €`), localised date formats (DE: `04.05.2026`; FR: `04/05/2026`).

Effort: 1 week per language.

### W8.2 — Per-language reviewer YAMLs (legal + finance)
Files: new `cyrenza/agents/definitions/_system/reviewer_legal_{de, fr, es, it}.yaml`, `reviewer_finance_{de, fr, es, it}.yaml`

Reviewer system prompts in the target language. Reviewer rubrics include locale-specific anchors (DE: BGB; FR: Code Civil; ES: Código Civil; IT: Codice Civile).

Effort: 1 week per language per vertical.

### W8.3 — Per-language quality-gate dictionaries
File: extend `cyrenza/tools/artifact_synthesis/locale_dictionaries/` from Wave 6.4

Hedge + filler dictionaries authored by per-language fractional advisors.

Effort: 3 days per language.

### W8.4 — Per-language compliance packs
File: `docs/compliance/{eu_de, eu_fr, eu_es, eu_it}_*.md`

GDPR is the EU-wide baseline. Per-country supervisory authority annotations:
- DE: BfDI (federal) + Länder DPAs
- FR: CNIL
- ES: AEPD
- IT: Garante

Outside counsel (per-jurisdiction firm) reviews each pack.

Effort: 2 weeks per pack.

**Wave 8 totals per language: 4-6 weeks** with per-language fractional advisor + outside counsel. Order ships by anchor demand (likely DE first → FR → ES → IT given GDP weight + Phase 6 anchor pipeline).

---

## Wave 9 — APAC per market (12-16 weeks each)

Singapore, Hong Kong, Australia, Japan. Each market has non-overlapping regulatory primitives + per-market language requirements (JA + ZH-TW + ZH-SIMP).

### W9.1 — Singapore (12 weeks)
- MAS regulatory backend (notices, guidelines, FAQs, RAS)
- SGX listing rules + Catalyst rules
- Common-law alignment with UK (lower content lift)
- English-language only
- Chinese-name + Malay-name entity recognition for residential RE

### W9.2 — Australia (12-14 weeks)
- APRA + ASIC regulatory backend
- ASX listing rules
- AUSTRAC AML
- ABS statistics integration
- Common-law alignment
- AUD currency + day-one timezone differences (5 zones)

### W9.3 — Hong Kong (14 weeks)
- HKMA + SFC + HKEX regulatory backend
- Common-law (post-1997 considerations)
- HKD + ZH-TW + EN bilingual surface
- Stratified-title residential RE rewrite

### W9.4 — Japan (14-16 weeks)
- JFSA + BoJ + TSE regulatory backend
- JA-language-first reviewer + synthesis prompts
- Civil-law system (different reasoning template from common-law markets)
- JPY + JST timezone

**Wave 9 totals per market: 12-16 weeks** with per-market fractional advisor + per-market outside counsel. Sequence by Phase 6 anchor demand; APAC markets likely ship one at a time.

---

## Wave 10 — Multi-region deployment + embedding-endpoint override (4-6 weeks)

Today the platform is single-region per deployment. BYO-VPC LLM inference works (Wave 6 covers chat-completion overrides), but RAG embeddings still flow through OpenAI text-embedding-3-small in us-east-1 by default.

### W10.1 — EU-region deployment
Stand up `eu-west-1` Cloud Run + Postgres + Weaviate + GCS in eu-west region. Customers can be assigned to the EU deployment via the new `data_residency_zone` column (Wave 6.2).

Effort: 1-2 weeks ops work, no code changes.

### W10.2 — APAC-region deployment
Same pattern, `ap-southeast-1` for Singapore-anchored APAC region. Optional second `ap-northeast-1` for Japan if anchor demand justifies.

Effort: 1-2 weeks per region.

### W10.3 — Tenant-overridable embedding endpoint
File: `cyrenza/llm/tenant_provider_override.py` + `cyrenza/rag/embeddings.py`

Per-tenant override of the embedding endpoint. Azure OpenAI supports embeddings in EU regions (Sweden Central, France Central). Bedrock supports Cohere embeddings in AWS regions. Vertex supports text-embedding in GCP regions.

Effort: 3-4 days.

### W10.4 — Per-tenant region routing
File: extend `cyrenza/app.py` middleware + `cyrenza/db.py`

Route each tenant request to the correct regional deployment based on `data_residency_zone`. Cleanest path: DNS-based sharding (eu.api.cyrenza.com vs us.api.cyrenza.com vs apac.api.cyrenza.com), with auth tokens embedding the home region.

Effort: 4-6 weeks. Touches every storage path; requires multi-region Postgres (or single-region Postgres + read replicas).

**Wave 10 totals: 4-6 weeks** for EU readiness; +2 weeks per APAC region.

---

## Wave 11 — Microsoft Office add-in (Word redliner)

The contract-review-anchor wedge. Closes the gap with Harvey-for-Word + Spellbook + Robin + Legora.

### W11.1 — Microsoft Partner Program registration
User-owned. File MPN application + Office add-in publisher account in Week 1 of the wave (parallel work).

Effort: 2-6 weeks Microsoft approval; user time ~5-10 hours.

### W11.2 — Office.js add-in scaffold
New repo / submodule: `cyrenza-word-addin/`

Office add-in manifest XML + TypeScript Office.js client + task-pane UI + auth integration with Cyrenza backend (existing JWT).

Tracked-change manipulation surface:
- Read the active document XML
- Send to Cyrenza backend → run `legal-contract-review-uk` (or `-us`) agent
- Receive back a list of (location, suggested change, rationale)
- Insert each change as a tracked change under the user's name (per Spellbook + Robin pattern)
- Add Cyrenza-side comment with rationale + provenance

Effort: 4-6 weeks engineering.

### W11.3 — Backend new endpoint
File: new word-addin router under `cyrenza/routers/` (never shipped — the Office add-in was deferred to a separate frontend project)

`POST /v1/word-addin/review` — accepts document XML or text + agent_id + playbook_id, returns structured edit-suggestions list. Reuses existing `synthesize_and_review` for the per-edit reviewer pass.

Effort: 1 week.

### W11.4 — Office add-in store submission + review
User-owned. Microsoft reviews the add-in for store publication; typically 1-2 weeks turnaround.

Effort: 1-2 weeks Microsoft review; user time 5 hours.

**Wave 11 totals: 4-6 weeks engineering + 4-8 weeks of partner / submission paperwork**. Ships standalone — does NOT require Wave 6/7/8 to be complete (US English path can ship first; UK / EU / APAC variants follow as Waves 7-9 ship).

---

## Sequencing recommendation

The user's bandwidth is the critical-path constraint, not engineering throughput. Recommended ordering:

| Quarter | Wave | Reasoning |
|---|---|---|
| Q1 2027 (Weeks 28-32) | Wave 6 | Foundation; unblocks everything else; mostly platform-level changes with low advisor dependency |
| Q1-Q2 2027 (Weeks 32-40) | Wave 7 (UK) | Largest non-US market; common language; common-law overlap with US legal vertical |
| Q2 2027 (Weeks 36-44) | Wave 11 (Word add-in) | Parallel with Wave 7; closes contract-review-anchor gap; partner-application-gated so user-time-light during the engineering window |
| Q3 2027 (Weeks 40-52) | Wave 8 (DE first; then FR/ES/IT as anchor demand justifies) | Per-language; sequenced by market interest |
| Q3 2027 (Weeks 44-50) | Wave 10 (EU deployment) | Pairs with Wave 8 launch; turns "data stays in EU" from ❌ to ✅ |
| Q4 2027 → Q2 2028 | Wave 9 (APAC: SG first → AU → HK → JP) | One market at a time; longest per-market wave |

Total wall-clock: Q1 2027 → Q2 2028 (~18 months) for full international + Word coverage.

---

## Verification gates per wave

Each wave gets concrete pass/fail tests before the user can claim "X market is supported":

| Wave | Gate test |
|---|---|
| 6 | Tenant-locale columns live; `{currency_symbol}` token resolves on synthesis; per-locale quality-gate plug-ins enforce on DE/FR/ES/JA test corpora |
| 7 | UK-fork bellwether tests pass (legal-uk-due-diligence, finance-uk-aim-listing, residential-uk-conveyancing); UK regulatory backend returns FCA + Companies House results above tier-3 |
| 8 | Per-language bellwether passes for each shipped language; per-language compliance pack published with outside-counsel sign-off |
| 9 | Per-market bellwether passes; per-market regulatory backend live; per-market outside-counsel sign-off on compliance pack |
| 10 | EU tenant in EU deployment passes data-residency audit; embedding endpoint override verified with EU-located Azure OpenAI region |
| 11 | Word add-in published in Microsoft Office store; tracked-change round-trip through `legal-contract-review-us` returns valid edit-suggestion list; user can accept/reject each edit |

---

## What this extension lets the founder say honestly to a customer

After Wave 6 + 7 + 11 ship (Q3 2027 target):
- ✅ "Cyrenza is UK-ready: UK-law-aware reviewers, UK regulatory research, GBP-defaulted artifacts, FCA/PRA/Companies House sources at tier-1."
- ✅ "We meet you in Word: tracked-change edits, native add-in, no round-trip needed."
- ✅ "Your data stays in the EU." (after Wave 10)
- ✅ "Our quality gate enforces parity across English + DE + FR + ES + JA." (after Wave 8 for those languages)

After Wave 8 + 10 ship (Q4 2027):
- ✅ EU broad coverage (DE/FR/ES/IT) with regional deployment

After Wave 9 ships (per market, Q4 2027 → Q2 2028):
- ✅ APAC per-market coverage as each market ships

The four ⚠/❌ items from the geographic audit move to ✅ on the timeline above:
- "Compliance intelligence agent + research backend" → ✅ Wave 6 + 7 (UK regulatory backend) + 8 (EU) + 9 (APAC)
- "Your data stays in the EU" → ✅ Wave 10
- "UK-law-compliant contracts and CMAs" → ✅ Wave 7
- "Quality gate parity across languages" → ✅ Wave 6.4 + 8

---

## Resourcing summary

| Resource | Wave 6 | Wave 7 (UK) | Wave 8 (per lang) | Wave 9 (per mkt) | Wave 10 | Wave 11 |
|---|---|---|---|---|---|---|
| User review hours/week | 8 | 12 | 8 | 10 | 4 | 6 |
| Fractional advisors (count) | 0 new | 2 (UK legal + UK finance) | 1 per language | 2 per market | 0 | 1 (Office expert) |
| Outside counsel | 0 | UK firm retainer | per-EU-country firm | per-APAC-market firm | 0 | 0 |
| Engineering (Claude + sub-agents) | 4 weeks | 6-8 weeks | 4-6 weeks per lang | 12-16 weeks per mkt | 4-6 weeks | 4-6 weeks |
| Incremental external spend | $20K | $40-60K/mo for 2mo | $25-35K/mo for duration | $30-50K/mo per market | $5K (ops) | $15K (Microsoft store + design) |

Cumulative incremental spend Q1 2027 → Q2 2028: ~$650-950K over 5-6 quarters.

---

## What this extension does NOT do

- Does NOT add new agents to the Phase 8 base (177 agents) — only forks for non-US markets
- Does NOT change the synthesis pipeline architecture (`synthesize_and_review` stays as-is)
- Does NOT change the four-marker provenance registry (PROV/WEB/FACT/CONSULT)
- Does NOT change the reviewer architecture (per-vertical-then-archetype-then-generic fallthrough)
- Does NOT alter the quality-gate thresholds for English content
- Does NOT change the Phase 6 anchor-customer hunt cadence — extends it to UK + EU + APAC anchors as those waves ship

The extension is **content + infrastructure expansion**, not architectural rework. Architectural moats (4-class provenance, runtime reviewer, codified quality gate) carry forward intact and apply to every new market for free.

---

## Strategic implication

The original Phase 8 produces uniform Tier-1 depth in 8 verticals × US market. The extension produces uniform Tier-1 depth in 8 verticals × N markets. The cost of adding a market is per-market localisation work; the underlying platform moat (synthesis + reviewer + provenance + quality gate) ships unchanged for every market.

This is the difference between a **US-only AI platform** and a **global system-of-record for professional work**. The original Phase 8 is necessary; this extension is what makes the platform claim defensible in the markets where Harvey, Hebbia, Legora, and Glean don't yet have answers either.
