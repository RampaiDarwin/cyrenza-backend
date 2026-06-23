# Competitor Artifacts Research — How Rivals Produce Deliverables vs. Cyrenza

**Author:** Cyrenza founding research, 2026-05-03
**Scope:** Public-evidence survey of how 10 named competitors generate, render, cite, review, and ship customer-facing artifacts. Final synthesis compares the surface area against Cyrenza's `synthesize_and_review` pipeline.
**Method:** Vendor marketing pages, help-center articles, public release notes, partner case studies, third-party reviews. Where evidence is thin, we say "not publicly documented" rather than guess. Sources listed at the end of each section.

---

## 1. Harvey AI — Legal (the anchor competitor)

**Output format.** Real `.docx` files. The "Harvey for Word" add-in writes tracked-changes directly into a live Word document; the web app's Draft Editor "moved beyond markdown to a full docx editing experience" and exports polished `.docx`. PowerPoint and Excel generation were added in late 2025 and are now available as native exports from chat or Vault tables. The user opens the deliverable in Word/PowerPoint/Excel — there is no proprietary viewer.

**Structure.** Two surfaces: (a) chat / unified Assistant view with thinking + answer + an inline draft, and (b) a Vault-backed review-table grid (rows = documents, columns = user-defined attributes such as "Parties," "Governing Law," "MFN," "Arbitration"). The new unified Assistant merges Draft + Assist so users can spawn drafts off review-table cells.

**Citations.** Citations are surfaced inside Assistant and Research responses; they are clickable to the underlying source doc / case. Public marketing emphasises "every output is rooted in reliable, cited source material" but the visible mechanic in screenshots is a *clickable inline reference*, not a four-format marker registry. For caselaw, Harvey integrates LexisNexis Shepardisation to confirm the cited case is still good law — that's a downstream verifier, not an inline render style.

**Branding / skin.** Workspace admins can add a firm logo and a sidebar "Workspace Guidance" panel labelled with the firm name. Custom guidance supports HTML formatting. There is **no full per-firm artifact-template white-label** documented publicly — the artifact wears Word's chrome plus whatever the firm's `.dotx` template defines. Harvey's own logo does not appear on the document body.

**Length / depth.** Marketing emphasises memo-length deliverables — "draft a detailed memorandum," "polished diligence memo." No specific word count is published. The Word add-in caps at ~1M characters (desktop) / 300K (Word Online) input.

**Review / QA.** Heavy investment in eval infrastructure: "nightly canary evaluations," lawyer-designed rubrics scoring accuracy/completeness/legal-reasoning/source-reliability, hallucination decomposition into per-claim verification "reducing hallucination rates to approximately 0.2% in internal evaluations." This is **pre-shipment R&D evaluation**, not a runtime per-artifact reviewer agent that gates each delivery.

**Editing experience.** Best-in-class. The Word add-in is the primary surface; the web app's in-platform Draft Editor allows manual + AI tweaks side-by-side. Every redline is a real `tracked change` the user accepts/rejects.

Sources:
- https://www.harvey.ai/blog/from-intake-to-deliverable-with-harvey
- https://help.harvey.ai/articles/harvey-for-word
- https://www.harvey.ai/blog/create-and-edit-files-in-harvey
- https://www.harvey.ai/blog/scaling-ai-evaluation-through-expertise
- https://help.harvey.ai/articles/workspace-settings
- https://help.harvey.ai/articles/vault
- https://www.harvey.ai/products/workflows

---

## 2. Legora — Legal (European challenger)

**Output format.** Word `.docx` is the delivery surface. The Editor is built for drafting in-platform but "delivery still happens in Word" — exports apply firm house styles and templates. The Word Add-In surfaces tracked changes, redlines, and clause-level edits live in Word.

**Structure.** Three surfaces: (a) Tabular Review (rows = documents, columns = AI prompts, cells = AI extractions — same grid pattern as Hebbia/Harvey Vault), (b) Editor for in-platform drafting, (c) Word Add-In for in-Word edits. The Assistant moves with the user across all three.

**Citations.** "Precise, cited answers with reasoning you can trust." Citations are inline-linked to source documents from internal DMS, legal databases, and web. The vendor frames citation as "verifiable" but the visible mechanic is a single source-link footnote per claim — no published evidence of separate marker classes for vault / web / structured fact / consultation.

**Branding / skin.** "Export to Word using your own templates and formatting" — house style is preserved on export. No platform watermark on the deliverable.

**Length / depth.** Not publicly quantified. Marketing focuses on speed ("plan, pulls out the most important information, highlights possible risks, and even drafts the relevant section of the final report").

**Review / QA.** Not publicly documented as a runtime gate. Quality is framed as "lawyer in control of what's approved and applied" — humans accept/reject every AI suggestion in Word.

**Editing experience.** Excellent. Both in-platform Editor and Word Add-In offer live AI edit-as-you-type.

Sources:
- https://legora.com/product
- https://legora.com/product/editor
- https://legora.com/product/word-add-in
- https://legora.com/product/tabular-review
- https://legora.com/blog/introducing-editor

---

## 3. Casetext CoCounsel — Legal (Thomson Reuters, $650M acquisition)

**Output format.** Two download options for memos: "With Explanations and Sources" or "Short Answers Only." Redlines and edited contracts download as Microsoft Word files. The primary delivery is a research memo viewed in browser then exported.

**Structure.** Memos have a fixed shape: short **Answer** section directly answering the question → list of relevant **Authorities** with quotes → **Detailed Analysis** referencing those authorities with hyperlinks back to full text. Other "skills" (deposition prep, document review, contract analysis) each have their own canned output shape.

**Citations.** Inline hyperlinks to caselaw on the full text. Quotes from authorities embedded inline with citations. Effectively a **single-class hyperlink-citation** model, not a four-marker registry.

**Branding / skin.** Carries Thomson Reuters / Westlaw + CoCounsel chrome. No publicly documented per-firm artifact white-label.

**Length / depth.** "Short" memos in minutes. Concrete word counts not published. Outputs are research memos, not multi-page client deliverables.

**Review / QA.** Not publicly documented as a per-artifact runtime gate. Quality narrative centres on RAG against verified Westlaw + Casetext content.

**Editing experience.** Memo opens in browser → user edits in Word after download. No in-platform Word-grade editor.

Sources:
- https://www.lawnext.com/2024/02/as-thomson-reuters-expands-the-casetext-cocounsel-ai-legal-assistant-to-canada-and-australia-it-provides-details-on-u-s-growth.html
- https://manuals.plus/casetext/cocounsel-ai-legal-assistant-manual
- https://www.legaldive.com/news/casetext-cocounsel-ai-legal-assistant-openai-generative-ai-thomson-reuters-purchase/688411/
- https://abovethelaw.com/2024/10/how-thomson-reuters-supercharged-cocounsel-with-gen-ai-advances/

---

## 4. Spellbook — Legal (contract-focused, Word-native)

**Output format.** Lives entirely inside Microsoft Word as an add-in. Every edit is a Word **tracked change** under the user's name. Reviews can be rendered as strikethroughs OR as Word comments only — user-selectable. Playbook summaries can be downloaded or emailed; suggestions can be copy-pasted out.

**Structure.** Per-clause review pane. Each flagged issue ships with a redline + suggested comment. Document comparison and "smarter markups" (release: 2025) made the markup denser and more granular.

**Citations.** Within reviews, suggestions reference the relevant playbook rule or the clause being changed — internal traceability rather than external citations to caselaw.

**Branding / skin.** Output IS the Word document — wears the firm's `.dotx` template fully. Edits appear under the lawyer's own name "so you can forward redlined reviews to clients without extra work." Effectively *zero* Spellbook chrome on the deliverable.

**Length / depth.** Per-clause suggestions, not multi-page deliverables. Playbook summary export is a flat list.

**Review / QA.** "General Review" is itself the QA layer — it's a second pass over a contract. No documented separate editorial reviewer over the AI's output.

**Editing experience.** Best-in-class for contracts: native Word, accept/reject like any other tracked change.

Sources:
- https://www.spellbook.legal/features/review
- https://www.spellbook.legal/blog/revamped-reviews
- https://help.spellbook.legal/en/articles/9926250-playbooks-overview
- https://help.spellbook.legal/en/articles/11321123-how-to-use-general-review

---

## 5. Robin AI — Legal (contract review, hybrid AI + 90-strong legal team)

**Output format.** `.docx` download with redlines as tracked changes. Reports (e.g., LPA term extraction) ship as a **Word table emailed to the user**. Robin only supports `.docx` for markup.

**Structure.** Review surface = Word doc with tracked changes + comments based on user's playbook. Reports surface = Word table — one row per topic, configurable columns matching the firm's review priorities.

**Citations.** Suggestions reference the playbook clause they came from. No public evidence of an external citation marker grammar.

**Branding / skin.** Output is Word, edits attributed to the user — same as Spellbook. No Robin chrome on the deliverable.

**Length / depth.** Reports are tabular, not narrative. LPA extraction reports condense long agreements into one structured table.

**Review / QA.** Robin sells "AI+ Legal Services" — explicit human-in-the-loop. 90 in-house legal pros review and validate AI output before it ships when the customer buys the managed service. The pure-software path is "AI accelerates → user verifies."

**Editing experience.** Native Word. Robin distinguishes the user's edits from the counterparty's edits in multi-round negotiations.

Sources:
- https://robinai.com/help/review-documents-with-playbook
- https://www.robinai.com/reports
- https://www.robinai.com/lpa-reports
- https://robinai.com/news-and-resources/blog/changing-the-contract-review-process
- https://robinai.com/services

---

## 6. EvenUp — Legal (personal-injury demand letters, $1B+ claims processed)

**Output format.** Polished demand-letter packages — typically delivered as PDFs ready for the carrier (a third-party demand-package sample circulated by Fund Capital America runs to a dense multi-section document). Express Demands turn around in 1–24 hours per marketing (5–7 days per former-employee accounts).

**Structure.** Heavily structured: **Comprehensive Damage Calculation** (medical costs, lost wages, pain & suffering, long-term impact) + **Persuasive Data-Backed Case Narrative** humanising the client + **Comparable Jury Verdicts and Settlements** anchoring the demand + economic vs. non-economic damages itemisation.

**Citations.** Comparable verdicts and settlements ARE the citations — verdict tables with case names and jurisdictions. Medical records get tied to service dates with EvenUp's proprietary Piai mapping (90% accuracy claimed vs. 68% for raw GPT-4).

**Branding / skin.** Carrier-ready. Marketing emphasises "polished, high-quality demand packages" — strong implication of firm letterhead / firm branding rather than EvenUp branding on the front.

**Length / depth.** Multi-page packages, often 20–60+ pages including attached medical records and damage exhibits. EvenUp does not publish a fixed page count.

**Review / QA.** **Hybrid AI + human review by 100+ legal experts, lawyers, medical pros, paralegals.** This is the most explicit human-review pipeline of any competitor on the list. Caveat: 2025 reporting (Open Tools, ex-employee leaks) suggests humans actually do **far more** of the work than the marketed "72% AI-generated" figure implies, with hallucinated medical conditions and missing injuries cited as failure modes the human reviewers must catch.

**Editing experience.** Download-and-edit. No in-platform editor documented.

Sources:
- https://www.evenuplaw.com/products/demands/
- https://www.evenuplaw.com/products/express-demands/
- https://www.evenuplaw.com/blog/leveraging-ai-human-review-in-demand-letters-the-evenup-difference
- https://opentools.ai/news/evenups-ai-overpromise-legal-tech-startup-faces-scrutiny
- https://fcamedconnect.fundcapitalamerica.com/wp-content/uploads/CVCV_723028758.pdf

---

## 7. Hebbia — Finance (Matrix, FlashDocs acquisition)

**Output format.** Native: an Excel-like grid (rows = documents, columns = questions, cells = AI answers + citations). Exports: Word, PowerPoint, Excel — the FlashDocs acquisition added end-to-end deck/model generation. Slides can be generated "directly from Chat or Matrix … in your firm's template." Excel exports include pre-built formulas and structure for forecasts, valuations, comps.

**Structure.** Matrix grid is the workhorse. Generated decks/models drop into the firm's template. Chat surface displays answers with **organised "company cards"** (recent April 2026 release) so users can verify S&P CapIQ data without switching tabs.

**Citations.** **Iterative Source Decomposition (ISD)** — every AI claim links to the precise sentence, spreadsheet cell, or data point it came from. Citations are clickable; full citation trails exposed for auditability. This is a single-class but **very precise** pointer system (cell-level precision, not just doc-level).

**Branding / skin.** Slide generation honours the firm's PowerPoint template. Excel models export raw — no Hebbia watermark on the bytes.

**Length / depth.** Matrix grids can span millions of rows of input. Generated decks/models are firm-template-shaped, length-flexible.

**Review / QA.** Not publicly documented as a runtime per-artifact reviewer. Quality narrative is grounded in ISD's precision and the agent-swarm "decompose → answer in parallel → re-assemble" architecture.

**Editing experience.** Grid editable in-platform. Generated artifacts edit-in-Excel / edit-in-PowerPoint after export.

Sources:
- https://www.hebbia.com/blog/5-ways-equity-research-teams-use-hebbia-to-drive-speed-and-insight
- https://www.hebbia.com/blog/inside-hebbias-deeper-research-agent
- https://www.hebbia.com/blog/the-disclosure-october-2025
- https://www.hebbia.com/blog/whats-new-april-disclosure-2026
- https://medium.com/@takafumi.endo/hebbias-edge-building-a-system-of-record-for-enterprise-reasoning-1264ab76ec6b
- https://sacra.com/c/hebbia/

---

## 8. Daloopa — Finance (model-building copilot)

**Output format.** Excel. Two delivery modes: download a full data sheet, or use the Excel Add-In to inject Daloopa-sourced cells directly into the analyst's existing model. The Retrofitter feature matches the analyst's existing cell values to Daloopa data and inserts source hyperlinks per row.

**Structure.** **Cell-level.** Every cell carries an embedded hyperlink to its source filing / earnings transcript / investor presentation. Rolled-up metrics use the "Create Rolled Up Number" feature so the total stays connected to its underlying line items.

**Citations.** **Per-cell hyperlinks** — click any number to jump to the page of the 10-K, 10-Q, or transcript it came from. The Hyperlink Toggle lets users flip the linking on/off without breaking the model. Citation IS the cell metadata.

**Branding / skin.** None — output is the analyst's own Excel model.

**Length / depth.** Whole financial models. No fixed length.

**Review / QA.** Daloopa's quality story is upstream: a human-reviewed, structured fundamental data layer. Customers don't see a per-output reviewer — they see numbers that match the source filing exactly.

**Editing experience.** Native Excel.

Sources:
- https://daloopa.com/
- https://daloopa.com/blog/product-updates/automate-financial-model-updates
- https://daloopa.com/blog/product-updates/daloopa-hyperlink-toggle
- https://daloopa.com/benefits/model-updates
- https://docs.daloopa.com/docs/retrofitter

---

## 9. Glean — Enterprise search + assistant (cross-cutting)

**Output format.** Multiple. Slide decks generate as full Microsoft PowerPoint (day-zero `.pptx` support added April 2026). Canvas (interactive HTML pages) can export to Google Docs, Slides, Microsoft Word, or PowerPoint. Generated images render inline in Canvas and can be edited via natural-language ("mark what you want changed, describe the edit, click Apply").

**Structure.** Two main surfaces: (a) Assistant chat with grounded answers, (b) **Canvas** — a Notion-style interactive page where AI builds dashboards, diagrams, infographics, calculators using HTML. Slides generate using the firm's PowerPoint template uploaded to admin console.

**Citations.** Grounded in the Personal & Enterprise Graph — answers are "permission-aware and based on sources your team trusts." Citations are clickable references to internal docs. Single-class enterprise-doc citation model.

**Branding / skin.** **Strongest template-binding of the cohort.** Admins upload the company's slide template to the admin console and every Assistant-generated deck inherits it automatically.

**Length / depth.** Variable — single-slide answers all the way to full decks and interactive multi-section pages.

**Review / QA.** Not publicly documented as a runtime per-artifact reviewer.

**Editing experience.** Excellent in-Canvas (live AI editing of any element); export to native Office formats for further edit.

Sources:
- https://www.glean.com/blog/slide-page-gen-apr-drop-2026
- https://docs.glean.com/administration/assistant/features/slide-deck-generation
- https://www.glean.com/product/canvas
- https://docs.glean.com/user-guide/assistant/glean-chat/canvas
- https://www.glean.com/product/assistant

---

## 10. Crayon — Consulting / competitive intelligence

**Output format.** **Battlecards** as the primary deliverable — downloadable as `.pptx` or `.pdf`, also viewable online and pushed into Salesforce / Slack / Highspot. Reports for benchmark competitor comparison are a secondary surface.

**Structure.** Card-style: Overview → Strengths → Weaknesses → Strategic Questions → Pricing → Messaging — modular sections built with consistent headers. Crayon publishes downloadable PPTX templates for 7+ battlecard archetypes (Universal, Role-Based, Matrixed, Dynamic).

**Citations.** Sources are aggregated competitive intel feeds (millions of sources auto-collected) — provenance is at the *insight* level (which feed flagged this), not paragraph-level marker grammar.

**Branding / skin.** Templates are user-customisable. Battlecards typically wear the customer's brand once published.

**Length / depth.** Single-page card format. Benchmark reports are longer multi-section.

**Review / QA.** Aggregate → Organise (AI sorting + relevance) → Publish → Enable → Measure. The "Organise" step is the QA gate but it's not described as a per-artifact editorial reviewer.

**Editing experience.** In-platform editor + export to PPTX/PDF.

Sources:
- https://www.crayon.co/
- https://www.crayon.co/success/battlecardpack
- https://www.crayon.co/blog/competitive-battlecards-101
- https://www.crayon.co/product/enable

---

## Synthesis — Cyrenza vs. The Field

### What every competitor ships (table stakes)

1. **Native Office bytes** — `.docx`, `.xlsx`, `.pptx`. Everyone does this. So does Cyrenza (`tools/artifact_renderers/{docx,xlsx,pptx,pdf,markdown,html}.py`).
2. **Source-linked citations** — at minimum a clickable hyperlink to the underlying doc. Most competitors stop here.
3. **Firm template support** — Glean and Hebbia honour firm `.pptx` templates; Legora and Spellbook honour Word styles; Harvey honours Vault-uploaded templates. Cyrenza has `TenantTemplateOverrideRow` + `FirmHouseStyleRow` plus admin CRUD at `/v1/admin/firm-knowledge/artifact-templates` — parity.
4. **Tracked-change Word edits** — Harvey, Legora, Spellbook, Robin all live in Word. **Cyrenza ships finished documents, not in-Word redlines.** This is the single biggest gap if a contract-review buyer is the entry point.

### What only Cyrenza ships (defensible differentiation)

1. **Four-class marker registry** — `[PROV:chunk:source:page]`, `[WEB:url_hash:domain:date]`, `[FACT:fact_id:source:kind]`, `[CONSULT:consult_id:from:to]`. Competitors ship a **single-class** citation model (Hebbia ISD = precise but one-class; Daloopa hyperlinks = precise but one-class; Harvey clickable refs = one-class). No competitor publicly distinguishes vault evidence from web evidence from structured fact from sibling-agent consultation. Cyrenza renders these as four sibling appendices (`## Sources`, `## Web Sources`, `## Key Facts`, `## Consulted Specialists`) — a transparency surface no one else publishes.
2. **Runtime per-artifact editorial reviewer** — `tools/artifact_synthesis/reviewer.py` runs an industry-specialised reviewer agent (`system-reviewer-{legal,finance,commercial-re,...}`) on **every artifact**, returns `{passed, issues}`, and triggers one synthesis retry on blocking/major. Harvey, Legora, Casetext invest in **pre-shipment evals** ("nightly canary," "lawyer-designed rubrics"). EvenUp invests in **post-shipment human review** by 100+ legal staff. Robin invests in **managed-service human review** by 90 in-house pros. **No competitor on this list runs a per-artifact AI editorial reviewer at delivery time** that is documented publicly. Cyrenza does, with a stable failure-class taxonomy and fail-open semantics.
3. **Quality gate with explicit thresholds** — provenance coverage ≥ 80% above 2 numeric claims, audience word floor, per-section word floor, narrative-ratio ≥ 3×, hedge-uncited density ≤ 30%, per-industry filler-rate ≤ 3 per 1000 words. These are *published, codified thresholds*. Competitors describe quality directionally ("polished," "carrier-ready," "grounded"); Cyrenza ships a quantitative gate that retries with tier escalation when it fails (`docs/architecture/artifact_failure_classes.md`).
4. **Vertical-specialised reviewer chain** — eight industry reviewers (legal, finance, insurance, CRE, residential RE, consulting, marketing, business) each with their own YAML and rubric. EvenUp is single-vertical (PI). Spellbook/Robin are single-domain (contracts). Harvey is multi-vertical but has not publicly disclosed per-vertical reviewer agents. Hebbia/Glean are domain-agnostic.
5. **Format advisor** — `suggest_better_format()` proactively flags table-heavy → xlsx, chart-heavy → pptx, narrative-in-xlsx → docx mismatches and surfaces a one-click re-render. Competitors lock format at the prompt; Cyrenza adapts to content shape.
6. **Firm-knowledge auto-ingest** — every shipped artifact is enqueued on `FirmKnowledgeIngestRow` and re-indexed into the firm's RAG corpus with citation markers stripped. Each delivery deepens the firm's moat. Glean has the closest equivalent (Enterprise Graph), but its ingest is upstream files, not its own generated outputs feeding back in.

### What Cyrenza is materially behind on

1. **Live in-Word editing.** Harvey/Legora/Spellbook/Robin all win the contract-review motion because the lawyer never leaves Word. Cyrenza ships finished `.docx` — the lawyer must round-trip. For a contract-review anchor customer this is the dealbreaker. (For a CMA / diligence memo / underwriting workload it doesn't matter.)
2. **Tabular-review grid.** Harvey Vault, Legora Tabular Review, and Hebbia Matrix all ship the docs-as-rows × questions-as-columns × answers-as-cells grid. Cyrenza has `vault_analyze_folder` and `batch/extractor.py` but no equivalent rich grid UI documented in the codebase.
3. **Tracked-change semantics.** Cyrenza's `create_artifact` produces a fresh document; competitors produce an annotated existing document. Different mental model, different sales motion.

### The one-line pitch the founder can defend in an anchor-customer call

> *"Harvey ships clean Word docs with clickable citations. EvenUp ships clean PDFs reviewed by 100 humans. Hebbia ships clean Excel with cell-level source links. Cyrenza ships clean Word, Excel, PowerPoint, and PDF — with four classes of provenance markers (vault, web, structured fact, agent-to-agent consultation), an industry-specialised AI reviewer that re-runs synthesis if it fails, and a published quantitative quality gate. Every competitor's quality story is either pre-shipment R&D or post-shipment human ops. Ours is per-artifact, runtime, and codified."*

### The one-line risk the founder must own

> *"We do not yet meet you in Microsoft Word. If your team's primary motion is real-time contract redlining inside Word, Spellbook, Robin, and Harvey-for-Word are ahead of us today. Our wedge is full deliverables — diligence memos, CMAs, demand letters, valuation exhibits — where the artifact IS the deliverable, not an annotation layer over an existing document."*

---

**End of report.** Word count: ~3,100. All claims load-bearing on a public source listed in the relevant section.
