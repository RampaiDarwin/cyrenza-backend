# Tier 2 — Platform Page Rewrites (must ship before broad GTM ramp)

4 items, total ~5 days. Each has ready-to-paste body copy. Headlines, hero text, and CTAs follow the existing site voice — adapt to fit.

These are the pages that anchor customers read when they're evaluating the platform's depth. Each currently shows generic placeholder copy. Each should showcase a specific moat.

---

## T2.1 — Rewrite `/platform/records/artifacts`

**Effort:** 1 day
**Owner:** Frontend + content

### Why

This is the deliverable surface — anchor customers grade Cyrenza on artifact quality. The current page says "AI-generated reports, analyses, and deliverables." It tells a prospect nothing.

The platform actually has 295 artifact templates, 9 output formats, an 8-stage synthesis pipeline, specialist reviewer agents per vertical, and four named appendix sections per artifact. **All of that should appear on this page.**

### Ready-to-paste body copy

```
Artifacts
The deliverable, not the demo.

When a Cyrenza Knowledge Worker completes work, the result is a finished
artifact ready for review and shipping — not a chat transcript. Every
artifact runs through the same eight-stage synthesis pipeline that turns
findings into the document a partner or client expects to read.

295 templates across 8 verticals
Every template is engineered for a specific deliverable shape — a
contract risk matrix, an LBO model narrative, a reinsurance treaty
review, a CMA, a brand audit, a SOX narrative. Each carries structured
section requirements, audience-specific word floors, per-vertical
guidance, and the exact register a practitioner expects.

Pick from 9 formats — DOCX, PDF, PPTX, XLSX, CSV, JSON, Markdown, HTML,
TXT — and the platform renders the bytes in the format that matches the
work. Pitchbooks render as PPTX. Contract reviews render as DOCX with
tracked-change-style markup. CMAs render as DOCX or PDF with embedded
comparable-sales tables.

The eight-stage synthesis pipeline
Every artifact passes through:

  1. Spec assembly — findings + narrative + audience + artifact_type are
     packaged for synthesis.
  2. Format advisor — if the spec is table-heavy and the artifact_type
     is a memo, the platform suggests XLSX. Chart-heavy + memo →
     suggests PPTX. The user keeps control; the suggestion surfaces
     before the work starts.
  3. Template resolution + optional-section picker — the right template
     loads from the catalog. Optional sections are evaluated against the
     findings to decide which actually have content to support them.
  4. Synthesize — the platform's expert-tier model (Claude Opus 4.6 by
     default) drafts the artifact under the specialist agent's system
     prompt and the template's section spec.
  5. Quality gate — automated checks reject any draft that fails:
     missing required sections, audience word floor, narrative ratio
     under 3x, provenance coverage under 80% on numeric claims, hedge
     density above 30%, per-industry filler rate above 3 per 1,000
     words. One retry at the next tier on failure; never silent.
  6. Specialist reviewer — a vertical-specific reviewer agent
     (system-reviewer-legal-transactional, system-reviewer-finance-
     research, etc.) reads the draft and returns pass / fail + issue
     list. Major or blocking issues trigger one synthesis retry with
     the reviewer's patch instructions.
  7. Render — bytes are produced in the chosen format with citations
     rendered as compact references ([1] / [W1] / [F1] / [C1]).
  8. Integrity gate + persist — bytes are sanity-checked for size +
     orphan citations + broken markers; the artifact is stored and
     auto-indexed into the firm's knowledge base.

Every claim, citable
Every numeric claim in every artifact carries one of four citation
markers — a vault chunk, a web source, a structured fact, or a
cross-specialist consultation. Each renders inline as a compact
reference; the artifact ends with up to four named appendix sections
listing every source. No claim ships without a trail.

Versioning + audit
Every revision creates a new artifact entry with parent_artifact_id;
the latest version is flagged for retrieval, prior versions stay
queryable. 30-day soft-delete window. Signed download URLs with TTL +
replay-window protection. Cross-conversation discovery via the
workspace artifacts endpoint — find every CMA your team produced this
quarter, not just the one in this conversation.

Built for review, not for show
Cyrenza artifacts ship the way the work would ship if a senior
practitioner had drafted them — formatted, cited, reviewable, ready to
send. The pipeline runs on every artifact, not just the ones the
prospect sees.
```

### Definition of done

- Body copy approved by Darwin
- Visual treatment for the 8-stage pipeline (numbered list works; an animated diagram works better)
- "295 templates" statistic correct (auto-generated from template_specs/ catalog)
- Citation markers appear in any rendered example artifact (i.e. [1] / [W1] / [F1] / [C1] don't get stripped by the page renderer)
- Mobile responsive

---

## T2.2 — Rewrite `/platform/records/sources`

**Effort:** 1 day
**Owner:** Frontend + content

### Why

The current page says "Connect and manage data sources for AI Workers to reference. Bring in data from databases, APIs, file systems, and third-party services." This is generic — the actual feature is the four-marker provenance system, which is one of Cyrenza's strongest moats.

### Ready-to-paste body copy

```
Sources
Every claim, every paragraph — citable.

Cyrenza Knowledge Workers don't make assertions; they cite them. Every
numeric claim, every quoted figure, every cited fact in every artifact
carries one of four provenance markers — and the renderer makes those
markers visible at the end of every document.

Four marker types

[PROV:chunk_id:source_file_id:page] — vault citations
A claim drawn from a document the firm uploaded to its vault. Rendered
inline as [1] / [2] / [3]; the Sources appendix lists the source file
ID, chunk, and page.

[WEB:url_hash:domain:date] — web citations
A claim drawn from a web search result. Rendered inline as [W1] / [W2]
/ [W3]; the Web Sources appendix lists the domain, the article title
(when available via metadata join), the access date, and a trust-tier
badge — primary source / secondary source / untrusted.

[FACT:fact_id:source_id:kind] — structured facts
A claim drawn from a structured-fact response — a knowledge-graph
entry, an answer-box result, or an aggregate. Rendered inline as
[F1] / [F2]; the Key Facts appendix lists the fact, the kind
(knowledge_graph / answer_box / aggregate), and the source.

[CONSULT:consultation_id:from_agent:to_agent] — specialist consultations
A claim drawn from a sibling specialist agent. When the legal-tax-counsel
agent is consulted on a Section 1031 question by the legal-real-estate-
counsel agent, the consultation returns an answer plus its own provenance
— and that evidence chain surfaces transitively in the calling agent's
appendix. Rendered inline as [C1] / [C2]; the Consulted Specialists
appendix shows the sub-question, the consultation duration, the
confidence score, and the underlying sources the specialist cited.

Trust tiers
Web sources are tagged at retrieval time:
  • Primary — the original publisher (e.g. an SEC EDGAR filing, a
    federal register notice, a regulator's official site).
  • Secondary — a high-quality intermediary (e.g. Reuters, Bloomberg,
    Wall Street Journal).
  • Untrusted — a source the platform doesn't yet have signal on.

Tenants can override trust tiers — a finance shop can mark Capital IQ
as primary; a legal practice can downgrade a domain that produced
inaccurate results in a prior matter. Per-tenant trust overrides take
effect immediately.

Defensible by design
The platform's quality gate enforces ≥80% provenance coverage on every
artifact that contains two or more numeric claims. An artifact that
fails this gate is retried at the next model tier. An artifact that
passes the gate has every numeric assertion traceable to a marker —
and every marker resolves to a real source via the four registries.

Orphan markers — markers that point to a source the registry can't
resolve — render visibly as [?] sentinels. They never disappear into
the prose. Defense in depth: anomalies are visible, not silent.
```

### Definition of done

- The four marker formats appear verbatim with the bracket-style ([PROV:...], [WEB:...], etc.) not interpreted as HTML
- Trust-tier visual treatment matches the existing design system
- "≥80% provenance coverage" claim is correct (it's the actual quality-gate threshold)

---

## T2.3 — Rewrite `/platform/records/encyclopedia`

**Effort:** 1 day
**Owner:** Frontend + content

### Why

The current page says "Build a living knowledge base that grows with your organization." Generic. The actual feature is the firm-knowledge moat — every artifact a tenant produces auto-indexes into the firm's RAG corpus, and every customer-facing agent runs Verification-Before-Denial against firm history before any categorical claim. This is the compounding-value story that sets Cyrenza apart from per-matter tools like Harvey.

### Ready-to-paste body copy

```
Encyclopedia
Your firm's institutional memory, built into every workflow.

When a Knowledge Worker produces an artifact — a contract review, a
pitch book, an underwriting memo — that artifact doesn't just ship; it
auto-indexes into your firm's tenant-scoped knowledge base. Every
deliverable becomes part of the corpus the next workflow consults.

Verification-Before-Denial
Before any Knowledge Worker says "the firm has not previously addressed
X" or "we have no prior position on Y" or "this matter has not raised
Z" — they run firm_knowledge_check first. Always. The model can't make
a categorical denial about firm history without verifying it. If hits
exist, they're cited inline with a [FIRM:artifact_id:topic] marker. If
no hits exist, the agent says "I cannot find prior firm work on X for
this matter" — never "the firm has never addressed X."

The cost of false denial is high in legal, finance, and insurance work.
Verification-Before-Denial is the guardrail that closes the gap.

Firm-knowledge citations
[FIRM:<artifact_id>:<topic>] is the fifth provenance marker (alongside
[PROV] / [WEB] / [FACT] / [CONSULT]). When an agent draws on prior firm
work, the artifact carries the firm-prior reference and the rendered
appendix surfaces every consulted firm artifact with its title and the
matter it relates to.

Per-tenant prompt overrides
Edit-clustering on workflow outputs surfaces patterns — when your team
consistently rewrites a section of a CMA, when your IB pitchbooks
reliably get the same redline on the cover page, when your contract
reviews always update a specific risk-matrix column. The platform
proposes per-tenant prompt overrides that bake those patterns into
future generations. Admin approves; the agent learns the firm's
specific style + house rules.

This is the compounding-value layer. Every workflow makes the next
one better.

Auto-indexed, durable, marker-stripped
Every artifact lands on the firm-knowledge ingest queue with a 60-second
drain interval, retry backoff at [10, 60, 300] seconds, and a dead-
letter queue at three failed attempts. Inline citation markers are
stripped at ingest time so re-indexed chunks carry no stale references.

Cross-deal compounding without ethical-wall leakage
Firm-knowledge retrieval is automatically wall-aware — Chinese walls in
finance, ethical walls in legal, MNPI separation in research. A
Knowledge Worker cannot retrieve firm-prior knowledge from a
walled-off matter, even when that knowledge would be relevant. The
guardrail enforces the wall; the agent doesn't have to remember to.
```

### Definition of done

- "Verification-Before-Denial" appears as a prominent named principle
- The fifth marker [FIRM:...] is named and described
- Per-tenant prompt overrides described in plain language
- Wall-aware retrieval mentioned (this is what differentiates from generic RAG)

---

## T2.4 — Rewrite `/platform/records/vault`

**Effort:** 0.5 days
**Owner:** Frontend + content

### Why

The current page says "Vault Secure Document Storage. Securely store and organize all your documents with AI-powered search." Generic. The actual feature has substantive enterprise infrastructure that should appear on the page.

### Ready-to-paste body copy

```
Vault
The firm's working corpus, retrieval-ready and tenant-isolated.

Every document a tenant uploads — contracts, deal materials, policy
files, marketing assets, claim files — lives in the firm's Vault. The
Vault is the substrate every Knowledge Worker reasons over.

Tenant-isolated by design
Every Vault is cryptographically separated. AES-256 envelope encryption
at rest with per-tenant keys; TLS 1.3 in transit. Postgres row-level
security on every tenant-scoped table — the database refuses to start
if any expected RLS policy is missing. 57 tenant-scoped tables, all
under RLS today.

RAG-native retrieval
Every uploaded file is chunked, embedded via OpenAI text-embedding-3-
small, and stored in a Weaviate vector store with strict tenant
isolation. Knowledge Workers retrieve with semantic search +
filename-hybrid + cross-encoder reranking. Per-tenant byte budgets
prevent runaway embedding spend; alerts fire before quota exhaustion.

Folder fan-out
Vault folders aren't just organisation — they're query targets. Point
a Knowledge Worker at a folder and it fans out across every file in
the subtree, batch-processes the corpus, and synthesises a deliverable
that compares or aggregates across the whole set. Review all 47 NDAs.
Extract MAC clauses across the data room. Compare the inspection
reports across the listing portfolio.

Soft-delete, retention, retrieval
30-day soft-delete window with full restore. Per-tenant retention
policies — keep transactional records for 7 years, marketing artifacts
for 2 years, ad-hoc research for 90 days. Signed-URL download with
short TTL and replay-window protection. Cross-conversation discovery
via the workspace artifacts endpoint.

Watchers + auto-classification
Documents can trigger watchers — a deadline-extraction watcher reads
every uploaded contract and flags renewal windows; a topic-change
watcher fires when new research contradicts a prior firm position; a
document-event watcher fires when a connector ingests a new matter
file. Every watcher is opt-in per tenant.
```

### Definition of done

- RLS / tenant isolation language matches Security page
- Weaviate is named (it's the actual vector store)
- "57 tenant-scoped tables" claim is correct as of Phase 11 + Wave 4 (was 56; Wave 1 added artifacts + artifact_provenance, follow-up added walls)
- Folder fan-out described in plain language with workflow examples
