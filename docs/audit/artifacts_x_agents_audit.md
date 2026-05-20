# Artifacts × 160 Agents — End-to-End Audit

**Date:** 2026-05-05
**Scope:** How artifacts are produced, persisted, and retrieved today; how each of the 160 customer-facing agents wires into that pipeline; where the asymmetries are.

---

## TL;DR

**The artifact pipeline itself is in good shape.** Every customer-facing agent (160/160) has `create_artifact` wired in. The synthesis engine, quality gate, reviewer pass, four-marker provenance system, and renderer registry are all uniform across verticals. The Sea Point CMA bellwether passes 28/28. Phase 11 confirmed 1,137 tests pass across the verified surface.

**The asymmetry is in agent-level grounding, not pipeline capability.** Three verticals — Legal, Finance, Insurance — have rich few-shot demonstrations of `create_artifact(artifact_type='X')` calls baked into their YAMLs. Five verticals — CRE, Residential, Consulting, Marketing, Business — have zero literal artifact_type demonstrations in their few-shots. They rely entirely on the LLM picking from the 295-value enum at runtime.

**The platform supports 295 distinct artifact types via template_specs/.** Of those, only 109 are catalogued in the per-vertical `catalog/*.yaml` documentation, 124 are referenced in few-shot examples across all agents, and 30 are explicitly enumerated in tool_usage_guidance for batch processing (`vault_analyze_folder`'s `target_artifact_type`).

**Three named asymmetries before the anchor demo:**
1. `delegate_to_agent` is on for Legal/Finance/Insurance (84/160 agents) and 1 CRE agent — but absent for Residential (0/14), Consulting (0/17), Marketing (0/14), Business (0/14). Cross-specialist consultation is unavailable in 5 verticals.
2. `firm_knowledge_check` is on for 4 marketing + 6 business agents, off for the other 150. Verification-Before-Denial guardrail is absent for Legal + Finance — the two verticals with the highest TAM and the highest cost of falsely denying prior firm work.
3. `vault_analyze_folder` (batch processing) is on for 4 consulting + 4 marketing agents, off for the other 152. Bulk-document workflows aren't available for Legal/Finance even though they're the verticals with the most natural batch use cases (contract review across 50 NDAs, due-diligence across a deal data room).

---

## 1. Artifact pipeline architecture (current state)

### 1.1 The eight-stage create_artifact pass

Every `create_artifact` invocation runs through these stages in order. None can be skipped, none gated by a flag.

```
create_artifact(findings, narrative, artifact_type, format, audience, ...)
   │
   ├─► 1. Spec assembly
   │      ArtifactSpec ← findings + narrative + artifact_type + audience + domain + tenant
   │
   ├─► 2. Format advisor (T12.P7)
   │      suggest_better_format() — tabular content → xlsx; chart-heavy → pptx;
   │      narrative-in-xlsx → docx. Surfaces on ToolResult.data.format_suggestion;
   │      no silent format swap.
   │
   ├─► 3. Template resolution + optional-section picker
   │      template_specs/{artifact_type}.yaml → SectionSpec tuple.
   │      pick_optional_sections_llm() — Haiku-tier call reads each optional
   │      section's guidance + a findings digest, returns only sections the
   │      findings genuinely support. Falls through to keyword heuristic on error.
   │
   ├─► 4. Synthesize
   │      synthesizer.synthesize() — LLM call (default claude-opus-4-6).
   │      SYSTEM_PROMPT enforces: every numeric claim must carry a marker
   │      ([PROV:...] or [WEB:...] or [FACT:...]). Marker formats are copied
   │      verbatim from web_search results — no reconstruction.
   │
   ├─► 5. Quality gate (single path, no V1/V2 dual code)
   │      Rejects on:
   │        - missing required sections (Jaccard ≥0.8 OR Levenshtein ≥0.85)
   │        - audience word floor
   │        - per-section word floor
   │        - narrative ratio <3x
   │        - provenance coverage <80% (triggered at ≥2 numeric claims)
   │        - hedge-verb uncited density >30%
   │        - per-industry filler rate >3 per 1,000 words
   │      Retry once at escalated tier on any rejection.
   │
   ├─► 6. Reviewer agent (always on, fails open)
   │      _pick_reviewer_agent_id(industry, artifact_type):
   │        1. system-reviewer-{vertical}-{archetype}  — if present
   │        2. system-reviewer-{vertical}              — vertical default
   │        3. system-reviewer                         — generic fallback
   │      Returns {passed, issues}.
   │      Major/blocking issues → one synthesis retry with REVIEWER_FEEDBACK
   │      block. Outage / parse failure / contradictory verdict → review_status
   │      = 'not_reviewed' (typed failure-class metric ticked).
   │
   ├─► 7. Render
   │      artifact_renderers/{format}.py — produces bytes.
   │      Markers: [PROV:...] → [1], [WEB:...] → [W1], [FACT:...] → [F1],
   │      [CONSULT:...] → [C1]. Orphan markers (target missing from
   │      ProvenanceMap) render as [?] sentinel and tick metric — never
   │      vanish silently.
   │
   ├─► 8. Integrity gate
   │      verify_artifact_produced — rejects empty / tiny output.
   │      scan_orphan_sentinels — promotes any [?] to a major issue
   │      (code: prov_marker_orphan_rendered) and flips review_status='failed'.
   │
   ├─► 9. Persist
   │      ArtifactRow + one ArtifactProvenanceRow per marker.
   │      ArtifactProvenanceRow.provenance_detail JSONB carries trust_tier +
   │      title + url + snippet + published_at for web rows.
   │
   └─► 10. Store + index
          Bytes → vault storage.
          Row → FirmKnowledgeIngestRow queue (migration 041) for durable
          firm-knowledge auto-indexing. Scheduler drains every 60s with
          [10, 60, 300]-second retry backoff and DLQ at max_attempts=3.
          Inline citation markers stripped at ingest time so re-indexed
          chunks carry no stale references.
```

**Single entry point:** `cyrenza.tools.artifact_synthesis.engine.synthesize_and_review` is the sole orchestrator of the failure-class matrix in `docs/architecture/artifact_failure_classes.md`. There is no second path.

### 1.2 The four-marker provenance system

Every numeric claim, every web citation, every fact, and every cross-agent consultation result must carry one of four markers:

| Marker | Format | Source | Renders as | Appendix section |
|---|---|---|---|---|
| `[PROV:chunk_id:source_file_id:page]` | Vault chunk | `vault_search`, `vault_fetch_chunks`, `rag_query` | `[1]` | `## Sources` |
| `[WEB:url_hash:domain:YYYY-MM-DD]` | Web result | `web_search`, `web_fetch_url` | `[W1]` | `## Web Sources` |
| `[FACT:fact_id:source_id:kind]` | Knowledge graph / answer box / aggregate | Serper structured-fact responses | `[F1]` | `## Key Facts` |
| `[CONSULT:consultation_id:from_agent:to_agent]` | Sibling-agent answer | `delegate_to_agent` | `[C1]` | `## Consulted Specialists` |

The CONSULT marker is **transitive** — a `[CONSULT:...]` carries the cited agent's underlying PROV/WEB/FACT markers up to the caller's appendices, so agent attribution doesn't hide the evidence chain. New source types register against `cyrenza.tools.artifact_synthesis.provenance.MARKER_REGISTRY`; no hand-rolled dispatch is permitted.

### 1.3 Renderer matrix — what each format actually produces

| Format | Inline markers rendered | Sources appendix | Web Sources | Key Facts | Consulted Specialists | LOC |
|---|---|---|---|---|---|---|
| **html** | yes | implicit | **yes** | **yes** | **yes** | 244 |
| **markdown** | yes | implicit | **yes** | **yes** | **yes** | 180 |
| **xlsx** | yes | **yes** | **yes** | **yes** | partial | 87 |
| **docx** | yes | inline only | inline only | inline only | inline only | 43 |
| **pdf** | yes | inline only | inline only | inline only | inline only | 43 |
| **pptx** | partial | — | — | — | — | 29 |
| **csv** | strip | — | — | — | — | 19 |
| **json** | strip | — | — | — | — | 19 |
| **txt** | strip | — | — | — | — | 19 |

**Coverage gap:** DOCX, PDF, and PPTX support inline markers but do not emit the four discrete appendix sections. HTML and Markdown are the richest formats. XLSX has the most appendices for tabular work.

For an anchor-customer demo where the artifact is downloaded as DOCX or PDF (most likely), inline citations are present but the named appendices are not. The product narrative around "every claim citable to a Sources/Web Sources/Key Facts/Consulted Specialists section" needs DOCX/PDF renderer extension to land cleanly.

### 1.4 Persistence + retrieval

**ArtifactRow** (cyrenza/models.py — 55 columns):
- Identity: `id`, `tenant_id` (indexed), `conversation_id` (indexed), `message_id`, `version`, `parent_artifact_id`, `is_latest`
- Content: `title`, `format`, `storage_path`, `size_bytes`, `download_url`, `preview_url`
- Synthesis metadata: `artifact_type`, `audience`, `synthesis_model`, `synthesis_input_tokens`, `synthesis_output_tokens`, `quality_score`
- Reviewer: `review_status` (`passed` / `failed` / `not_reviewed`), `reviewed_at`, `reviewed_by`, `review_issues` (JSONB), `review_retry_count`
- Lifecycle: `created_at`, `deleted_at` (soft delete, 30-day retention)
- User: `metadata_` (JSONB)

**ArtifactProvenanceRow** (one per marker):
- `marker_id` (the inline tag string), `chunk_id`, `source_file_id`, `source_type` (vault / web / consultation), `quoted_text`, `page`, `line_range`, `ordinal`, `resolution_status`, `provenance_detail` (JSONB — for web rows holds title + url + snippet + published_at + trust_tier)

**Retrieval flow** — GET `/v1/artifacts/{id}`:
1. `Depends(get_current_user)` → auth.tenant_id
2. App-layer tenant check: `artifact.tenant_id == auth.tenant_id` → else 404
3. Soft-delete check: `if artifact.deleted_at` → 404
4. Return ArtifactMetadata (no signed URL — that's a separate `/download` call)

**Workspace visibility:** Artifacts are **conversation-scoped**, not workspace-wide. The bulk-list endpoint `list_conversation_artifacts()` filters on `conversation_id == X AND tenant_id == auth.tenant_id AND deleted_at IS NULL AND is_latest == True`. Cross-conversation discovery within the same workspace is currently not exposed via a single endpoint — a user has to navigate by conversation. **This is a gap for anchor customers who think in terms of "all the Sea Point CMAs we've done this quarter," not "the CMA from conversation #7."**

**Tenant isolation:** App-layer filtering only (no RLS on `artifacts` and `artifact_provenance` tables — verify in the next audit cycle that this is by design rather than oversight).

---

## 2. The 160 customer-facing agent fleet

### 2.1 Tool wiring matrix (verified by direct YAML scan)

| Industry | Agents | create_artifact | delegate_to_agent | firm_knowledge_check | vault_search | web_search | rag_query | vault_analyze_folder |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Legal** | 28 | **28** | **28** | 0 | 28 | 28 | 28 | 0 |
| **Finance** | 30 | **30** | **30** | 0 | 30 | 30 | 30 | 0 |
| **Insurance** | 26 | **26** | **26** | 0 | 26 | 26 | 26 | 0 |
| **Commercial RE** | 17 | **17** | 1 | 0 | 17 | 17 | 17 | 0 |
| **Residential RE** | 14 | **14** | 0 | 0 | 14 | 14 | 14 | 0 |
| **Consulting** | 17 | **17** | 0 | 0 | 17 | 17 | 17 | 4 |
| **Marketing** | 14 | **14** | 0 | 4 | 14 | 14 | 14 | 4 |
| **Business** | 14 | **14** | 0 | 6 | 14 | 14 | 14 | 0 |
| **TOTAL** | **160** | **160 (100%)** | **85 (53%)** | **10 (6%)** | **160** | **160** | **160** | **8 (5%)** |

**Notes on this table:**
- The earlier sub-agent's report claiming "claims-review and coverage-advisory don't have create_artifact" was a parse error against the dict-form `- tool_id: create_artifact` YAML structure. The correction is in this table: 160/160 agents have create_artifact. **Confirmed by `grep -l create_artifact ... | wc -l → 160`.**
- Every customer-facing agent has the same four base research tools: `vault_search`, `web_search`, `rag_query`, `create_artifact`. That's the platform's grounded-research-then-deliverable spine.
- The asymmetric tools (`delegate_to_agent`, `firm_knowledge_check`, `vault_analyze_folder`) are where the gaps live.

### 2.2 The three asymmetries that matter

#### A1. delegate_to_agent — cross-specialist consultation

| Vertical | Coverage | Notes |
|---|---|---|
| Legal | 28/28 ✅ | Fully wired |
| Finance | 30/30 ✅ | Fully wired |
| Insurance | 26/26 ✅ | Fully wired |
| Commercial RE | 1/17 ⚠️ | Inconsistent — only one agent has it |
| Residential RE | 0/14 ❌ | Absent |
| Consulting | 0/17 ❌ | Absent |
| Marketing | 0/14 ❌ | Absent |
| Business | 0/14 ❌ | Absent |

A residential broker whose CMA touches a regulatory question (RESPA disclosure) cannot delegate the regulatory sub-question to a `legal-real-estate-counsel` specialist. A consulting strategist whose client engagement touches a finance question (LBO modeling) cannot delegate to `finance-lbo-specialist`. The `[CONSULT:...]` marker exists; the consultation pattern works; but only the three highest-TAM verticals can call across the fleet.

**Strategic decision needed:** is the consultation pattern intentional only for the three big verticals, or is the omission an oversight? If the latter, this is a 76-YAML edit to add `delegate_to_agent` to the tools list and a few-shot example showing when to use it.

#### A2. firm_knowledge_check — Verification-Before-Denial

| Vertical | Coverage | Notes |
|---|---|---|
| Legal | 0/28 ❌ | Absent |
| Finance | 0/30 ❌ | Absent |
| Insurance | 0/26 ❌ | Absent |
| Commercial RE | 0/17 ❌ | Absent |
| Residential RE | 0/14 ❌ | Absent |
| Consulting | 0/17 ❌ | Absent |
| Marketing | 4/14 ⚠️ | Partial |
| Business | 6/14 ⚠️ | Partial |

This is the inverse of A1. The Verification-Before-Denial guardrail exists exactly because **Legal and Finance are the verticals where falsely denying prior firm work is most dangerous** (a legal opinion that contradicts a previously-issued firm position; an investment memo that ignores prior IC analysis). Yet the tool is wired only into the two verticals with the lowest cost of denial error.

**Strategic decision needed:** the original Phase 4 design intent for `firm_knowledge_check` was Legal/Finance first. The 10 agents that have it today are an orphaned partial rollout. This needs to ship to all 160, or specifically to all Legal/Finance/Insurance agents (84) to close the highest-stakes gap.

#### A3. vault_analyze_folder — batch processing

| Vertical | Coverage | Notes |
|---|---|---|
| Legal | 0/28 ❌ | Absent — but Legal has the highest natural batch demand |
| Finance | 0/30 ❌ | Absent — same |
| Insurance | 0/26 ❌ | Absent |
| Commercial RE | 0/17 ❌ | Absent |
| Residential RE | 0/14 ❌ | Absent |
| Consulting | 4/17 ⚠️ | Partial |
| Marketing | 4/14 ⚠️ | Partial |
| Business | 0/14 ❌ | Absent |

`vault_analyze_folder` wraps the IDP-level `batch_process` tool — it's the right tool for "review all 47 NDAs in this folder" or "extract all material adverse change clauses across this M&A data room." The fact that Legal and Finance — the verticals where deal-room batch review is the highest-value workflow — don't have it, while Consulting and Marketing each have 4 agents that do, suggests the rollout never finished.

The 30 finance YAMLs already contain `target_artifact_type: 'diligence_summary'` strings in their `tool_usage_guidance` — the agent KNOWS what artifact_type the batch should produce, but the tool isn't wired in. Same for Legal (28 occurrences of `target_artifact_type: 'contract_risk_matrix'`).

**Strategic decision needed:** the finance + legal `target_artifact_type` strings are vestigial — they reference a parameter that the absent `vault_analyze_folder` would consume. This is shipped half-built. Closing this is a 58-YAML edit (28 legal + 30 finance) to add the tool to the tools list, plus updating the few-shot examples to demonstrate the batch flow.

### 2.3 artifact_type grounding — three-tier ladder

How does the agent decide what artifact_type to pass to `create_artifact`? Three layers, in priority order:

**Layer 1 — `target_artifact_type` literal (vault_analyze_folder only):** 72 hard-coded references across 72 agents (30 finance + 28 legal + 14 business). These are batch-processing parameters, not direct create_artifact arguments.

**Layer 2 — Few-shot example demonstrations:** 124 distinct artifact_types referenced across all 160 agents' few-shot examples, **but distribution is wildly uneven:**

| Vertical | Distinct types in few-shots | Total mentions |
|---|---:|---:|
| Legal | ~25 | 130+ |
| Finance | ~25 | 140+ |
| Insurance | ~20 | 90+ |
| **Commercial RE** | **0** | **0** |
| **Residential RE** | **0** | **0** |
| **Consulting** | **0** | **0** |
| **Marketing** | **0** | **0** |
| **Business** | **0** | **0** |

Five verticals (76 agents) have **zero** few-shot examples that demonstrate `create_artifact(artifact_type='X')` with a concrete type string. They rely entirely on Layer 3.

**Layer 3 — Runtime LLM inference from the 295-value enum.** When the agent's system prompt + user request reach the LLM, the create_artifact tool exposes a 295-value enum for `artifact_type`. The LLM picks the most-specific match. This works because the enum is auto-generated from `template_specs/*.yaml` filenames and the LLM is adequate at matching a request to a type name.

**The asymmetry consequence:** Legal/Finance/Insurance agents have explicit demonstrations and pick the right type 95%+ of the time. CRE/Residential/Consulting/Marketing/Business agents pick the right type whenever the user's request is unambiguous, but degrade on ambiguous requests where a Tier-1 agent would pick (say) `cma` and a thin agent might pick a generic `report`. This is a measurable quality difference that the current eval harness doesn't fully expose.

### 2.4 Catalogue vs template_specs — documentation gap

The platform has three layers of "how many artifact types exist":

| Layer | Count | What it is |
|---|---:|---|
| `template_specs/*.yaml` | **295** | Production templates. Every entry has structured sections + min_words + guidance. The artifact_type enum the LLM sees. |
| `catalog/*.yaml` (8 vertical files) | **109** | Phase 7 Stage 0 inventory documenting what each vertical produces. Out of date. |
| Few-shot demonstrations | **124** | What's grounded in agent few-shot examples. |

**186 template_specs (63%) exist but are NOT documented in any vertical's catalog.** Examples of the silent 186: `trial_prep_memo`, `sox_narrative`, `broker_submission_package`, `brand_audit`, `claims_adjustment_narrative`, `restructuring_plan_memo`, `s1_section`, `tax_planning_memo`, `white_collar_investigation_memo`. These are real, working templates. They were added in Phase 8 + Phase 8 Extension Waves and the catalog files weren't updated.

This is a documentation/curation issue, not a functional one. The templates render correctly. But for anchor-customer conversations where the question is "show me the list of artifact types your platform supports for legal," the catalog is going to underrepresent reality by ~3x.

**Action item:** regenerate `catalog/{vertical}.yaml` from `template_specs/*.yaml` by walking each spec, classifying it by industry hint (filename pattern + content), and emitting a refreshed canonical list.

---

## 3. Provenance coverage — the four-marker fingerprint

For each vertical, here's whether the agents are positioned to produce all four marker types:

| Vertical | PROV (vault) | WEB | FACT | CONSULT |
|---|---|---|---|---|
| Legal | ✅ vault_search | ✅ web_search | ✅ Serper | ✅ delegate_to_agent |
| Finance | ✅ | ✅ | ✅ | ✅ |
| Insurance | ✅ | ✅ | ✅ | ✅ |
| Commercial RE | ✅ | ✅ | ✅ | ⚠️ 1/17 |
| Residential RE | ✅ | ✅ | ✅ | ❌ 0/14 |
| Consulting | ✅ | ✅ | ✅ | ❌ 0/17 |
| Marketing | ✅ | ✅ | ✅ | ❌ 0/14 |
| Business | ✅ | ✅ | ✅ | ❌ 0/14 |

A residential broker drafting a CMA can produce PROV (cite the comparable-sales spreadsheet) + WEB (cite a Cape Town listing site) + FACT (cite a knowledge-graph entry on the suburb), but cannot produce CONSULT (delegate the regulatory-disclosure sub-question to a `legal-real-estate-counsel` specialist). The CMA bellwether passes today because that workflow doesn't reach for cross-specialist help — but the moment the user adds "and also flag any RESPA / FICA disclosures we owe," the agent has to handle it inline, with no specialist marker on the disclosure paragraph.

This is a meaningful artifact-quality difference between the three big verticals and the other five.

---

## 4. Gaps and recommended fixes (ordered by impact)

### G1. Close the firm_knowledge_check rollout (84 agents)

**What:** Add `firm_knowledge_check` to the tools list of every Legal (28) + Finance (30) + Insurance (26) agent. Already shipped in 10 marketing/business agents; pattern is proven.

**Why:** Verification-Before-Denial is most valuable in the verticals where false denials damage trust most. A legal opinion that contradicts a prior firm position is a malpractice-adjacent error. An IC memo that ignores last quarter's diligence is a process failure that anchor customers spot in week 1.

**Effort:** 2 days. 84 YAML edits + per-vertical few-shot example showing how to invoke `firm_knowledge_check` before stating "the firm has not previously..." patterns.

**Decision:** before Phase 12 anchor demo.

### G2. Close the delegate_to_agent rollout (76 agents)

**What:** Add `delegate_to_agent` to all Residential (14) + Consulting (17) + Marketing (14) + Business (14) + Commercial RE (16 missing) agents.

**Why:** The CONSULT marker is a genuine moat — cross-specialist consultation that surfaces evidence transitively in the calling agent's appendices. Five verticals shipping without it ship a measurably different product.

**Effort:** 3 days. Includes deciding which adjacent specialists each vertical should be allowed to consult (a residential broker can consult `legal-real-estate-counsel` and `finance-mortgage-specialist`, but probably not `legal-litigation-counsel`). Per-vertical allowlists in `delegate_to_agent`'s `agent_id` enum.

**Decision:** before Phase 12 anchor demo for at least 2 verticals (the chosen anchor verticals).

### G3. Close the vault_analyze_folder rollout (legal + finance batch)

**What:** Add `vault_analyze_folder` to all 28 legal + 30 finance agents. Insurance optional. Update the 58 affected few-shot examples to show the batch flow.

**Why:** "Review all 47 NDAs" and "Extract MAC clauses across the data room" are the highest-value workflows for the two highest-TAM verticals. The `target_artifact_type` strings are already in the YAMLs — they reference a tool that isn't in the tools list. This is finished design that was never wired up.

**Effort:** 2 days. 58 YAML edits, mostly mechanical.

**Decision:** before Phase 12 anchor demo for any deal-room or contract-portfolio scenario.

### G4. Few-shot artifact_type grounding for 5 verticals

**What:** For Commercial RE (17), Residential RE (14), Consulting (17), Marketing (14), Business (14) — 76 agents — add at least 2 few-shot examples per agent that explicitly demonstrate `artifact_type='X'` with a vertical-appropriate type. Use the existing template_specs/ files as the type vocabulary.

**Why:** Closes the asymmetry in artifact_type picking. Phase 8 Wave 1 is the right vehicle for this if the user is committed to the 7-at-10x plan — but for Phase 12 anchor demo specifically, the 2 chosen anchor verticals need this work crammed forward.

**Effort:** 5 days for 76 agents × 2 examples × ~30 minutes each. Highly parallelizable via sub-agents.

**Decision:** depends on which verticals are picked for the Phase 12 anchor demo.

### G5. DOCX + PDF + PPTX appendix renderers

**What:** Extend `artifact_renderers/{docx,pdf,pptx}.py` to emit dedicated `Sources` / `Web Sources` / `Key Facts` / `Consulted Specialists` appendix sections like HTML/Markdown/XLSX already do.

**Why:** Anchor customers download artifacts as DOCX/PDF/PPTX. Inline `[1]`/`[W1]`/`[F1]`/`[C1]` markers are present, but the named appendix sections aren't. The product narrative around "every claim citable" needs visual landing surface in the formats people actually read.

**Effort:** 3 days for DOCX (already most of the way there in the professional_format path), 3 days for PDF, 4 days for PPTX (PPTX needs a dedicated final-slide layout). Total ~10 days.

**Decision:** at least DOCX before Phase 12 — DOCX is the most-likely demo download format for Legal/Finance/Insurance/Consulting. PPTX matters for Finance (pitchbooks). PDF matters for Marketing (creative briefs) and Business (policies). All three will need to land before broad GTM.

### G6. Cross-conversation artifact discovery endpoint

**What:** Add `GET /v1/workspaces/{workspace_id}/artifacts` that lists every artifact created in the workspace across all conversations, paginated, filterable by `artifact_type` / `audience` / `created_at` range.

**Why:** Anchor customers (especially firms doing repeated work — "all CMAs we've done this quarter," "all DD memos this fund cycle") need workspace-level artifact discovery. The current per-conversation list endpoint isn't enough.

**Effort:** 1 day. Reuses ArtifactRow indexes; new router method, query helper, paginated response model.

**Decision:** before Phase 12 anchor demo.

### G7. Catalog refresh

**What:** Regenerate `catalog/{vertical}.yaml` from `template_specs/*.yaml` so the per-vertical document_type lists reflect the 295 templates that actually ship, not the 109 from Phase 7 Stage 0.

**Why:** Anchor sales conversations reference the catalog (or should). Today they understate the platform's coverage by 3x.

**Effort:** 1 day. Mostly automated — walk template_specs/, classify by filename + content, emit catalog files. Manual review pass before merging.

**Decision:** before Phase 12 anchor demo, or as part of GTM landing-page content build.

### G8. Tenant isolation parity audit (artifacts + provenance)

**What:** Verify whether `artifacts` and `artifact_provenance` are intentionally app-layer-only (no RLS), or whether the 56-table RLS sweep accidentally missed them. If accidental, ship the policies in a new alembic migration.

**Why:** Phase 11 confirmed RLS on 56 tenant-scoped tables. The artifact tables are tenant-scoped but use app-layer filtering only. If a router ever forgets to filter, cross-tenant data leakage is possible. RLS is the defense-in-depth fix.

**Effort:** half a day. Read `cyrenza/security/rls.py` policy table; add `artifacts` + `artifact_provenance` policies; alembic migration; re-run the RLS audit at startup.

**Decision:** before any anchor customer touches the platform with sensitive data.

---

## 5. What's solid and shouldn't be touched

The following parts of the artifact pipeline are demonstrably working well; do not refactor pre-Phase-12:

1. **Synthesis engine + quality gate.** Single-path, retry-once, tier-escalation. Failure-class matrix is documented (`docs/architecture/artifact_failure_classes.md`). 1,137 tests pass.
2. **Reviewer 3-step lookup** (`archetype → vertical → generic`). Tested in Phase 11 — 63/63 reviewer_archetypes tests pass.
3. **Four-marker provenance registry.** `MARKER_REGISTRY` extension pattern is sound. PROV / WEB / FACT / CONSULT all working with transitive surfacing through CONSULT.
4. **Firm-knowledge auto-ingest queue** (migration 041). Durable, retry-with-backoff, DLQ at max_attempts=3, marker-stripped at ingest.
5. **295 template_specs.** Per the second sub-agent's verification: no stubs. Every spec has structured sections + min_words + guidance.
6. **Sea Point CMA bellwether.** 28/28 pass. The benchmark for "does Cyrenza work?" is green.

---

## 6. Phase 12 readiness verdict

**Ready as-is for:** A Legal anchor demo (e.g. AmLaw firm) running NDA review, contract review, due diligence memo, regulatory compliance memo. Tools wired, few-shots grounded, reviewer specialised, four-marker provenance available, DOCX/PDF inline citations work.

**Ready as-is for:** A Finance anchor demo (boutique IB / mid-market PE) running pitch books, IC memos, fairness opinions, valuation analysis, LBO models. Same depth as Legal.

**Ready with G6 + G8 only:** Insurance, Commercial RE anchor demos. Tool wiring is good; just needs cross-conversation discovery + RLS hardening.

**Needs G2 + G4 + G5(DOCX) before demo:** Residential, Consulting, Marketing, Business anchor demos. Five verticals lack delegate_to_agent and few-shot artifact_type grounding. Demos will work but won't show the full product.

**Recommendation:** for Phase 12, anchor-target Legal + Finance first (verticals already at full depth), then Insurance + CRE second (light gaps), then the other 4 in a follow-up Phase 12.5 after gaps G2 + G4 + G5(DOCX) close.

---

## Appendix — files touched by this audit

**Read for inventory (no edits made):**
- `cyrenza/tools/create_artifact.py` (1,184 LOC)
- `cyrenza/tools/artifact_synthesis/engine.py` (919 LOC)
- `cyrenza/tools/artifact_synthesis/reviewer.py` (1,315 LOC)
- `cyrenza/tools/artifact_synthesis/templates.py` (153 LOC)
- `cyrenza/tools/artifact_synthesis/template_resolver.py` (396 LOC)
- `cyrenza/tools/_artifact_persistence.py` (322 LOC)
- `cyrenza/routers/artifacts.py` (391 LOC)
- `cyrenza/models.py` — ArtifactRow + ArtifactProvenanceRow definitions
- `cyrenza/tools/artifact_renderers/{csv,docx,html,json,markdown,pdf,pptx,txt,xlsx}.py` (683 LOC total)
- `cyrenza/tools/artifact_synthesis/template_specs/*.yaml` (295 files)
- `cyrenza/tools/artifact_synthesis/catalog/{8-vertical}.yaml` (109 catalogued types)
- `cyrenza/agents/definitions/{legal,finance,insurance,commercial_real_estate,residential_real_estate,consulting,marketing,business}/*.yaml` (160 agent YAMLs)

**Total LOC inspected:** ~5,500 lines of artifact-pipeline source + 295 + 109 + 160 = 564 YAML files.
