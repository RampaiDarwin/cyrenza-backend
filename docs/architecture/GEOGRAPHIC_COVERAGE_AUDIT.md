# Cyrenza Geographic + Jurisdictional Coverage Audit

**Date:** 2026-05-03
**Audit scope:** Cyrenza-Backend-v4 (`main` branch)
**Question answered:** "Can Cyrenza work for anyone, anywhere — any country, any city, under any jurisdiction?"

---

## Executive Summary

**Verdict: US-default with surface-level international polish. Not "true global" — closer to "US-domestic platform that can converse in other languages and cite EU regulators by name."**

The platform separates cleanly into two layers:

1. **Runtime infrastructure** — multilingual at the model level, timezone-aware in the DB schema, multi-cloud ready, BYO-VPC inference for regulated tenants. This layer can serve any country tomorrow.
2. **Domain content** (160 agent YAMLs, 295 artifact templates, the trust map, the regulatory web-search backend) — built around US frameworks (SEC, FINRA, NAIC, RESPA, MLS, Delaware corporate law, FHA/VA/USDA, NY 421-a) with non-US references bolted on as "also mentions" rather than first-class behaviour.

A UK or APAC anchor cannot currently be told "Cyrenza works for you today" with full integrity. They can be told "Cyrenza answers in your language, won't leak your data outside your VPC, and the agents have surface familiarity with FCA/PRA/MAS/Solvency II — but every artifact template, every reviewer, and every research backend is pinned to US regulatory primitives. Expect 4-8 weeks of vertical-specific localisation per major market before the work product is defensible."

The honest market positioning today is **"US-domestic with strong cross-border M&A, EU privacy, and EU-AI-Act-aware compliance commentary."** Anything else requires a localisation pass.

---

## 1. Currency

### Findings

- **No tenant- or workspace-level currency setting exists.** `TenantRow` (`cyrenza/models.py:102-133`) has `name`, `slug`, `plan`, `is_active`, `enabled_industries`, `settings` (JSONB), `provider_override_config` (JSONB). No `currency`, `default_currency`, `iso_4217_code`, or equivalent column. No migration in `alembic/versions/` adds one.
- **No FX / exchange-rate service.** No integration, no cache, no daily-rate connector. Numeric reasoning is whatever the LLM does in-prompt with whatever rates it remembers.
- **Synthesis prompts default to USD shorthand.** `cyrenza/tools/artifact_synthesis/prompts.py:278` — CRE domain guidance says `"rents in $/sqft/yr or $/sqm/month with currency shown"`. The literal `$` makes USD the default symbol the model reaches for when `findings` don't specify otherwise.
- **295 of 295 artifact template specs reference `$`.** A representative sample: `cre_tax_abatement.yaml:6-8` hard-codes NY/TX statutes (`421-a / NY, J-51 / NY, ICIP / NY, Ch 313 / TX`); `pe_value_creation_memo.yaml:26` says `"Per-initiative dollar value"`; `settlement_memo.yaml:5` requires a `"quantified Settlement Range — dollar amounts"`; `media_plan.yaml:4` requires `"Channel allocation must be specific (dollar)"`.
- **Multi-currency vocabulary IS present in finance agents.** *(Historical — the finance vertical agents cited here were removed in the 2026-06 CRE-only refocus.)* The former finance FX-rates, treasury_research_v3, and finance_pitchbook_production_v3 agents discussed `EUR-USD basis`, `JPY-USD basis`, `GBP-USD basis`, `cross-currency basis`, and `£-denominated bond + USD revolver`. So the language existed when the agent's mandate explicitly demanded it.
- **The batch extraction planner labels every monetary field "currency".** `cyrenza/tools/batch/planner.py:74-86` — `"revenue": "currency", "ebitda": "currency", "currency": "string"`. The string field is captured per-document but never enforced as ISO 4217 nor reconciled across documents.
- **QuickBooks connector** (`cyrenza/connectors/finance/quickbooks.py`) syncs reports as XLSX without normalising the realm's home currency. A UK QBO realm sync produces sheets in GBP, but downstream agents reading them assume USD unless the user prompts otherwise.
- **Capital IQ connector** (`cyrenza/connectors/finance/capiq.py`) — same pattern.

### Verdict

**USD-default, multi-currency-incidental.** The platform displays whatever currency the source data provides, and finance agents can reason about cross-currency mechanics, but there is no enforcement, no FX layer, and every artifact template implies USD via the dollar sign. A UK PE customer running the `pe_value_creation_memo` template will get a memo with `$` symbols unless they fix it post-hoc.

### Effort to fix
- **Tenant default currency column + propagation through synthesis prompts**: ~3 days.
- **Replace `$` with `{currency_symbol}` token across 295 template specs + a localisation step in synthesis**: ~1.5 weeks.
- **Real FX rate connector + per-artifact "as-of date FX" footnote**: ~1 week.

---

## 2. Language

### Findings — strong runtime, English-anchored content

- **The runtime is genuinely multilingual.** `cyrenza/pipeline/prompt.py:32-43` — `GLOBAL_PREAMBLE` instructs every agent: *"Respond in the same language as the user's most recent message. If the user writes in Spanish, respond in Spanish; in French, respond in French; in any other language, respond in that language. Use the user's language for the visible response, headings, tables, and any artifact content (titles, section labels, body text). Citation markers ([PROV:...], [WEB:...], [FACT:...]) and bracketed tags ([ESTIMATE], [VERIFY], [SPECIALIST REVIEW]) stay in their canonical ASCII form regardless of language — they are protocol tokens, not prose."*
- **Quality gate has explicit non-English handling.** `cyrenza/tools/artifact_synthesis/quality_gate.py:620-661` — when `_looks_non_english(full_text)` returns True, English-specific checks (numeric coverage, hedge-density, filler-density) are skipped and an `"info"` advisory issue (`quality_gate_locale_advisory`) is appended. A Prometheus counter `cyrenza_quality_gate_locale_unsupported_total` ticks. **Structural checks (missing sections, audience word floor) still apply.**
- **Tests confirm Spanish + French pass the advisory path.** `tests/test_multilingual_support.py:129-200` — `test_french_content_passes_advisory`, `test_spanish_content_passes_advisory`, and `test_english_with_real_failures_still_blocks`.
- **Agent system prompts contain large English vocabulary blocks.** Every Phase-8 v3 agent has an `Operating language:` section listing dozens of English-jargon terms (e.g. `process_improvement_v3.yaml:82`: `"Lean, Six Sigma, DMAIC, DMADV, DFSS, Kaizen..."`). The model translates these tokens but the conceptual frameworks are anchored in English business literature.
- **No tenant-level or user-level preferred language setting.** No `users.preferred_language`, no `tenants.default_language`. Language detection is per-message at the LLM layer.
- **No language-aware retrieval / RAG.** Embeddings are `text-embedding-3-small` which is multilingual at the model level, but vault chunks aren't tagged with `source_language`, and no language filter exists on `vault_search`.
- **Customer-support agent** (`business/client_support_v3.yaml:216`) explicitly mentions `top-8 languages (English + Spanish + Portuguese + French + German + Japanese + Chinese-trad + Chinese-simp)` — but as content the agent reasons about, not a feature it implements.

### Verdict

**Multilingual UI / response, English-anchored intelligence.** A French user gets French responses with French artifact bodies. The quality gate's English checks (provenance, hedges, filler) are skipped — meaning **non-English artifacts ship with strictly weaker quality enforcement than English artifacts.** This is documented behaviour, not a bug, but it means a French law firm gets a less-policed work product than a US one.

### Effort to fix
- **Per-locale quality-gate plug-ins (French, German, Spanish, Japanese hedge/filler dictionaries)**: ~2 weeks per language.
- **Language-tag vault chunks + filterable RAG**: ~1 week.
- **Tenant default_language column + render-time localisation of section headings**: ~2 days.

---

## 3. Jurisdiction (per vertical)

### Legal — US-anchored with one international agent

- **US tokens dominate.** Searched legal YAMLs: 809 hits across `(jurisdiction, United States, U.S., USA, UK, EU, England, Scotland, Singapore, Australia, Canada, federal court, state court, Delaware, California, New York)`.
- **Reviewer uses Delaware as exemplar.** `cyrenza/agents/definitions/_system/reviewer_legal.yaml:48-228` — examples cite `"Delaware General Corporation Law"`, `"Delaware reasonableness test"`, `"MBCA states"`. `reviewer_legal_transactional.yaml:86-124` cites `"Delaware corporate law vs. MBCA states on fiduciary duty"`, `"Delaware § 251(h) short-form merger threshold"`.
- **One agent IS international.** *(Historical — the legal vertical, including this agent, was removed in the 2026-06 CRE-only refocus.)* The former legal_international_counsel_v3 agent covered UK NSI, UK CMA, EU EUMR, China SAMR, India CCI, Brazil CADE, Canada Competition Bureau, Australia ACCC; UK Companies Act 2006; UK takeover code. Single agent, focused on cross-border M&A. The other 9 legal agents did not match this depth.
- **`compliance_advisory_v3.yaml`** mentions Iran sanctions (US OFAC) and other US-export-control regimes.
- **Contract review** (`legal/contract_review_v3.yaml:807`) defaults to `"governing law (Delaware vs jurisdictions of parties)"` — Delaware is the assumed default.

**Coverage map:** Strong US (Delaware corporate, federal civil procedure, FCA, IP). Surface UK (one M&A agent + NSI/CMA references). Thin EU (GDPR-as-vocabulary, no substantive). Zero coverage: Singapore, India, Australia at the agent level (only the international counsel mentions them in passing).

### Finance — US-anchored, EU/UK as horizon themes

- **US is primary regulator.** SEC, FINRA, EDGAR, Federal Register, 10-K/S-1 are first-class. `cyrenza/tools/_backends/regulatory.py:63-114` — the `regulatory` web-search backend is hard-coded to `SEC EDGAR + Federal Register`. **A UK firm doing regulatory research via Cyrenza gets US results.** No FCA-handbook scraper, no EU OJ scraper, no MAS scraper, no ASIC scraper.
- **Non-US regulators ARE in agent vocabulary.** `business/compliance_intelligence_v3.yaml:10` lists `FRB / OCC / FDIC / CFPB / FINRA / SEC / OFAC / FinCEN / NYDFS / GDPR / DORA / NIS2 / EU AI Act / CSRD / SEC climate / FCA / PRA / MAS / APRA`. The vocabulary recognises these regulators, but the **research backend cannot fetch from any of them.**
- **`finance_fx_rates_v3.yaml`** is genuinely cross-currency aware (EUR/USD/JPY/GBP basis discussion at line 140).
- **Cross-border M&A** in `finance_pitchbook_production_v3.yaml:607-622` shows the model can produce a `£-denominated bond + USD revolver` pitchbook — but the `treasury_review.yaml`, `dcf_valuation_memo.yaml`, and `fx_rates_advisory_memo.yaml` template specs assume USD rendering.

### Insurance — Best US/EU coverage of any vertical

- **Both NAIC (US) and Solvency II + EIOPA + ORSA (EU)** appear at depth in `insurance/actuarial_modeling_v3.yaml:39-118` and `insurance/claims_analytics_v3.yaml:34-301`.
- **EU AI Act Article 50** is woven into `claims_analytics_v3.yaml` extensively — bias, explainability, SHAP/LIME — better than most non-EU SaaS products.
- **US-only:** state DOI, state-AG, FCRA, RBC, NAIC Model Acts.
- **Missing:** APRA (Australia), MAS (Singapore monetary authority — different from the FS-MAS), JFSA (Japan), LMA (Lloyd's Market Association — partially in `reviewer_insurance_reinsurance.yaml`).

### Real Estate

**Commercial RE** (`cre_valuation_v3.yaml`, `cre_tax_abatement.yaml`):
- US REIT framework (Equinix, Digital Realty as comp set).
- NY tax abatement programs hardcoded into `cre_tax_abatement.yaml:6-8` (`421-a / NY, J-51 / NY, ICIP / NY, Ch 313 / TX, Opportunity Zone`).
- **Zero EU / UK / APAC CRE coverage** (no UK long-leasehold framework, no EU rent-control, no Hong Kong stratified-title, no German Mietendeckel).

**Residential RE** (`listing_optimization_v3.yaml`, `housing_market_v3.yaml`):
- Hard-baked to US: MLS, RESPA, TRID, FHA, VA, USDA, RESO Web API, IDX, CRMLS, Bright MLS, Stellar MLS (`listing_optimization_v3.yaml:14-15`).
- TWO few-shot examples reference Sea Point / Cape Town (`housing_market_v3.yaml:274-410`, `listing_optimization_v3.yaml:302-398`) — including `R4.27-4.32M` (South African Rand). These are bolt-ons; the surrounding agent vocabulary is US-MLS.
- The `reviewer_residential_real_estate.yaml:112` does mention `"Lightstone, Property24, PrivateProperty"` as SA-specific MLS-equivalent sources alongside US MLS — minor concession to the founder's home market.
- `housing_market_v3.yaml:1286-1289` discusses `FIRPTA` (15% withholding for foreign sellers of US real estate) — explicitly US.
- TRID/RESPA reviewer (`reviewer_residential_real_estate_tx_coord.yaml:24-181`) is wholly US — closing-cycle, redisclosure triggers, Schedule B title items.

### Consulting / Marketing / Business Ops — Best international flexibility

- **Consulting strategy** (`consulting/strategy_development_v3.yaml:284-304`) has a few-shot for an EU expansion case (UK landing, EU data residency in AWS Frankfurt, multi-language UI). Good cross-border thinking.
- **Marketing brand audit** (`marketing/marketing_brand_audit_v3.yaml:25-122`) checks claims against `FTC + ASA + FCA + FDA` — ASA is UK Advertising Standards Authority, that's genuine multi-jurisdiction coverage.
- **Business-ops compliance intelligence** is the most internationally aware agent in the platform; it explicitly enumerates GDPR/DORA/NIS2/MiCA/UK AI Guidance/state privacy and discusses jurisdiction conflict resolution (`compliance_intelligence_v3.yaml:178`).
- These verticals are the ones most defensible to claim international support today, because they're less rule-bound.

### Verdict

**Legal: US-only with one international M&A agent. Finance: US regulatory backend + EU/UK as references only. Insurance: best US+EU dual coverage. Real Estate: pure US (residential bolted-on to a single SA market via two few-shots). Consulting/Marketing/Business: lightly multi-jurisdictional, defensible to ship today for non-regulated work.**

### Effort to fix
- **Add FCA/PRA/MAS regulator scrapers to the `regulatory` web-search backend**: 1 week per regulator (4-6 weeks for full UK/EU/APAC coverage).
- **UK contract review reviewer YAML** (English law contracts, not Delaware): ~1 week per agent, ~2 months for the full 10-agent legal vertical.
- **UK + EU residential RE rewrite** (Land Registry, leasehold/freehold, energy performance certificates, rent acts): ~3-4 weeks for a credible UK fork of the residential vertical.

---

## 4. Compliance packs

### Findings

- **`docs/compliance/` exists with 8 verticals** (`README.md:23-37`). Each has `incident_response_plan.md`, `compliance_narrative.md`, `model_card.md`, `data_handling_commitment.md`, `security_questionnaire.md`. Status banners use `DRAFT — awaiting outside counsel review` / `REVIEWED — customer-ready` / `STALE`. **Every doc currently in the tree is `DRAFT`.**
- **Frameworks in scope per the README:**
  - Legal: ABA Model Rule 1.6 + SOC 2 + ISO 27001 (US/global)
  - Finance: FINRA + SOC 1 + SOC 2 + MNPI (US)
  - Insurance: NAIC 670/673 + HIPAA if L&H + state DOI (US)
  - CRE: SOC 2 + lender diligence (mostly US)
  - Residential: RESPA + CFPB + GLBA + state real estate (US)
  - Consulting: SOC 2 + client confidentiality (global)
  - Marketing: GDPR + CCPA + EU AI Act Art. 50 (mixed US/EU)
  - Business: SOC 2 + SOX awareness + vendor mgmt (US)
- **Shared baseline mentions GDPR + CCPA + CPRA + EU AI Act + DORA-equivalent** (`docs/compliance/_shared/platform_security_baseline.md:144-179`, `_shared/standard_model_card.md:199`). These are the only formally-supported non-US frameworks.
- **GDPR has actual code support.** `cyrenza/security/data_export.py` (Article 20 portability), `data_purge.py` (Article 17 erasure with cascade including Weaviate). Implements the response to a DSAR end-to-end.
- **No code support for:** UK ICO supervisory, LGPD (Brazil), DPDPA (India), PIPL (China), POPIA (South Africa), Australia Privacy Act 1988, PIPEDA (Canada), Singapore PDPA, Switzerland FADP. These are mentioned in `business/compliance_intelligence_v3.yaml:404-542` as content the model reasons about, not features the platform implements.
- **No data-classification / data-retention configuration per jurisdiction.** Retention is global: `activity_log_retention_days: int = 365` (`config.py:711`), `memory_retention_days: int = 365` (`config.py:719`).

### Verdict

**GDPR is first-class. Everything else is documentation-only.** A GDPR audit is defensible. A UK ICO, an LGPD, or a POPIA audit would force the founder to say "the model can reason about it; the platform doesn't enforce it."

### Effort to fix
- **LGPD / DPDPA / PIPL / POPIA add to `data_export.py` + `data_purge.py`**: ~3 days each (mostly documentation + audit-trail aliasing — the underlying code already does the right thing for any GDPR-shaped law).
- **Per-jurisdiction retention config**: ~1 week.

---

## 5. Data residency

### Findings

- **No tenant-region selection.** `TenantRow` has no `region` / `data_residency_zone` / `processing_jurisdiction` column. No migration adds one.
- **Storage is single-bucket per deployment.** `cyrenza/vault/storage.py:305-644` references `settings.gcs_bucket` and `settings.s3_bucket` as plain singletons. `s3_region` defaults to `"us-east-1"` (`config.py:148`). To run an EU deployment you stand up a separate Cyrenza instance with EU env vars.
- **Weaviate has no region awareness at the connection level.** `weaviate_url` is a single string in config (`config.py:129`).
- **PostgreSQL connection** is single-URL (`database_url` in config). No per-tenant routing.
- **HOWEVER — BYO-VPC inference is built.** `cyrenza/llm/tenant_provider_override.py:60-108` supports per-tenant `azure_openai`, `anthropic_bedrock`, `vertex_ai`, with optional `fallback_to_shared`. Persisted as JSONB on `tenants.provider_override_config`. This unlocks the federal / top-5 legal customer who can't ship prompts to public APIs. **It does NOT relocate vault storage, RAG, or DB — only LLM inference.**
- **Vault chunks (RAG) flow through OpenAI text-embedding-3-small** by default (`config.py:125`). For an EU customer this means embedding payloads cross the Atlantic unless the tenant has a provider override AND the embedding pipeline is also overridden — which is currently not implemented (the override covers chat-completion calls, not embeddings).
- **The agent vocabulary IS data-residency-aware.** `business/vendor_risk_v3.yaml:324`, `business/business_policy_draft_v3.yaml:148`, `business/procurement_research_v3.yaml:324` all discuss EU data residency, sub-processor concentration, regional diversification. The model can reason about it; the platform doesn't enforce it.

### Verdict

**Single-region per deployment. BYO-VPC for LLM inference only. RAG embeddings still leave the customer's region.** A UK or EU tenant on the shared platform cannot truthfully be told "your data stays in the EU." The honest answer is "we'd stand up a dedicated EU deployment for you" — which is a 1-2 week ops effort, not a code change.

### Effort to fix
- **Stand up an `eu-west-1` Cloud Run + Postgres + Weaviate + GCS in eu-west region**: ~1-2 weeks ops work, no code changes.
- **Per-tenant region pin (route by tenant)**: 4-6 weeks (touches every storage path, requires multi-region Postgres or sharded deployment).
- **Tenant-overridable embedding endpoint** (Azure OpenAI embeddings in EU): ~3-4 days.

---

## 6. Time zones

### Findings

- **`datetime.utcnow()` essentially eliminated.** Only 1 call site remains (`cyrenza/routers/daily_brief.py:255`). 164 call sites use `datetime.now(timezone.utc)`. Every database `DateTime` column is `timezone=True`.
- **No tenant or user timezone column.** `UserRow` (`models.py:136-158`) has no `timezone` field. `TenantRow` neither.
- **Scheduler is hard-UTC.** `cyrenza/scheduler/runner.py:54-66` — `"weekly routing-tuner aggregation (Sundays 04:00 UTC)"`, `"daily brief composer. Runs daily 06:00 UTC"`. Comment at line 66 is honest: `"build uses a single UTC sweep; localisation lands next"`.
- **User schedules** (`routers/schedules.py`) accept a `cron_expression` but no timezone — a London user setting "9am daily" gets 9am UTC, not 9am London.
- **Watchers, daily brief, deadline reminders all fire on UTC clock.**

### Verdict

**Backend is UTC-aware (correct). Frontend / user-facing scheduling is UTC-only (incorrect for non-UTC tenants).** A Sydney user gets their daily brief at 4pm local, not at 6am as designed.

### Effort to fix
- **Add `users.timezone` (IANA tz string) + plumb into scheduled-run cron resolution + daily-brief send time**: ~3 days.

---

## 7. Address / postal / phone formats

### Findings

- **No structured address model anywhere.** Searched `models.py` and `vault/*.py` for `zip_code, postal_code, state_code, country_code, address_line` — zero hits. There is no `Address` table, no `Property` table with structured fields. Addresses live as free text inside vault documents and agent responses.
- **No connector exposes a structured address model either.** The HubSpot connector (`marketing/hubspot.py:48`) maps `"name, domain, industry, city, state, country"` from HubSpot's contact API into a flat dict, never validated.
- **No phone-number library, no E.164 normalisation.** Not imported anywhere.
- **The CMA + listing-optimization agents accept "Sea Point", "Cape Town", "Apartment 8th floor" as freeform strings** — works because the LLM is flexible, fails when an artifact template requires structured comparables.

### Verdict

**Address / postal / phone is whatever the LLM writes. Nothing is enforced as US-zip, but nothing is structured to support international address formats either.** Functionally country-agnostic by accident, not by design.

### Effort to fix
- **Add an `Address` value-object + library validation (`pycountry`, `phonenumbers`)** if/when the platform needs structured CRM-style data: ~1-2 weeks. Not urgent.

---

## 8. Fractional advisors / domain coverage

### Findings

- **No `fractional_advisor`, `fractional_CFO`, `fractional_consultant` references** in any code path (grep returned zero results).
- The agent system itself IS the fractional advisor — that's the product. Cyrenza's pitch is "fractional senior practitioner per vertical." That is region-agnostic in the abstract; whether the practitioner advice is legally accurate in the user's jurisdiction is the question this audit is answering.

### Verdict

**Not applicable as a feature; relevant only as a framing for the broader jurisdiction question already covered above.**

---

## Trust map for web search — extra finding

`cyrenza/tools/_backends/_trust.py:87-187` is the single biggest concentration of US bias. The per-industry trust tier is built around US sources:

- Finance Tier-1: `sec.gov, federalreserve.gov, fdic.gov, cftc.gov, treasury.gov, bis.org, imf.org`. Zero non-US tier-1 (no `bankofengland.co.uk`, no `ecb.europa.eu`, no `mas.gov.sg`, no `apra.gov.au`).
- Legal Tier-1: `supremecourt.gov, uscourts.gov, justice.gov, federalregister.gov, law.cornell.edu`. Zero non-US (no `legislation.gov.uk`, no `bailii.org`, no `eur-lex.europa.eu`).
- Insurance Tier-1: `naic.org, cms.gov`. Zero non-US.
- CRE Tier-1: `costar.com, bls.gov, census.gov, hud.gov`. Zero non-US.
- Residential RE Tier-1: `census.gov, hud.gov, freddiemac.com, fanniemae.com`. Zero non-US.

A web-search result from a UK regulator domain (FCA handbook, Bank of England statistics) gets tier-3 treatment because it's not in the trust map. UK customers' artifacts will be visibly hedged with low-trust badges on FCA citations until this map grows.

---

## Prioritised changes for first non-US market

The fastest path to defensibly serve a **UK** anchor customer (largest and most adjacent market):

| # | Change | Effort | Blocking? |
|---|--------|--------|-----------|
| 1 | Add UK regulators to `_trust.py` (FCA, Bank of England, PRA, HMRC, FOS, Companies House, Land Registry, ICO) | 1 day | Yes — without this every UK citation is tier-3 |
| 2 | UK regulatory web-search source — FCA handbook + legislation.gov.uk + companies-house API alongside SEC EDGAR | 1 week | Yes for finance + legal |
| 3 | English-law contract reviewer YAML (sister to `reviewer_legal_transactional.yaml` but Delaware swapped for Companies Act 2006 + English contract law) | 3-5 days | Yes for legal |
| 4 | UK residential RE agent fork (Land Registry + Rightmove + Zoopla replace MLS; freehold/leasehold replace title; SDLT replace transfer tax) | 2-3 weeks | Yes for residential RE |
| 5 | Tenant `default_currency` + replace `$` token across template_specs with `{currency_symbol}` | 1.5 weeks | Yes for finance + RE artifacts |
| 6 | Stand up an EU-region deployment (or pin a UK customer to it) | 1-2 weeks ops | Yes for any GDPR-strict customer |
| 7 | User `timezone` column + cron resolution | 3 days | No (cosmetic) |
| 8 | UK reviewer agent for finance (FCA listing rules instead of SEC Plain English Rule) | 1 week | Yes for ECM/DCM work in UK |

**Realistic UK readiness: 6-8 weeks of focused work** on top of what exists today. The runtime is ready; the content layer needs forking.

EU-broad readiness adds another 4-6 weeks per major language (DE/FR) for synthesis prompts and reviewer YAMLs.

APAC readiness is the longest because Singapore (MAS), Hong Kong, Australia (APRA, ASIC), and Japan (JFSA) all have non-overlapping regulatory primitives — budget 12-16 weeks for a single APAC market with depth.

---

## What's defensibly claimable to a customer today

- **Yes:** "Cyrenza answers in your language, processes your tenant data with row-level security and full GDPR rights, and our compliance agents are aware of your local regulators by name." (true for any country)
- **Yes:** "We can pin LLM inference to your VPC via Bedrock / Azure OpenAI / Vertex AI." (true for any country with one of those clouds)
- **Yes:** "Our cross-border M&A agent reasons about UK NSI, EU EUMR, China SAMR, India CCI, ACCC, JFTC." (true)
- **Yes:** "GDPR data export and erasure work end-to-end with PostgreSQL + Weaviate cascade." (true)
- **Maybe — needs caveat:** "Our compliance intelligence agent covers GDPR, DORA, NIS2, EU AI Act, CSRD, MiCA, FCA, PRA, MAS." (true at the conceptual level; the regulatory web-search backend cannot fetch from those regulators' own publication channels)
- **No:** "Your data stays in the EU." (currently single-region per deployment; needs an EU deployment stood up)
- **No:** "Cyrenza produces UK-law-compliant contracts and CMAs that match local convention." (the templates default to US conventions)
- **No:** "Our quality gate enforces the same standard regardless of language." (non-English content skips three of seven checks by design)

---

## Where this audit sits in the codebase

- Agent definitions: `cyrenza/agents/definitions/{8 industries + _system}/`
- Synthesis prompts: `cyrenza/tools/artifact_synthesis/prompts.py`
- Quality gate (locale handling): `cyrenza/tools/artifact_synthesis/quality_gate.py:620-661`
- Template specs (295 YAMLs, all `$`-bearing): `cyrenza/tools/artifact_synthesis/template_specs/`
- Web search trust map (US-centric): `cyrenza/tools/_backends/_trust.py`
- Regulatory web search (US only): `cyrenza/tools/_backends/regulatory.py`, `regulatory_sec_edgar.py`, `regulatory_federal_register.py`
- Tenant model (no region/currency/locale columns): `cyrenza/models.py:102-133`
- Compliance docs: `docs/compliance/`
- Runtime language preamble: `cyrenza/pipeline/prompt.py:32-43`
- BYO-VPC inference: `cyrenza/llm/tenant_provider_override.py`

---

**Audit author:** background research agent
**Reviewer needed:** founder + outside counsel for any market beyond US
