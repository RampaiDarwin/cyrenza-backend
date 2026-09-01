# Cyrenza Backend

## Product

The company is **Cyrenza, Inc.** The public brand is **Cyrenza**. Do not
reclassify the company or product as a South African entity or geographically
limited offering.

Cyrenza is building software-delivered professional-production capacity for
commercial real estate firms. A professional gives the Assistant an
instruction. The Assistant resolves authorized context, obtains what it can,
performs and validates the work, and returns a result the professional can
question, correct, accept or reject. The client's professionals retain
institutional judgment and final authority.

The canonical product constitution is
`docs/product/cyrenza_product_constitution.md`. It supersedes earlier product
documents wherever they conflict.

Cyrenza is the company and complete product. It is not the name of an agent or
backend component. The Assistant is the continuous interaction throughout the
product.

The visible product has four entries:

- **New instruction**: a fresh Assistant interaction.
- **Deals**: find a named commercial matter; opening one continues the same
  Assistant with that matter already understood.
- **Vault**: files and folders that professionals explicitly organize and
  manage; selected material becomes Assistant context.
- **Firm Intelligence**: the firm's readable, deliberately governed
  institutional book.

The Assistant is the one continuous interaction. Tabular is a global
structured form of the Assistant's work. It may appear in any instruction or
Deal when rows and columns are clearer than prose. A Deal does not
automatically become Tabular.
The Assistant constructs and changes Tabular from professional instructions;
professionals do not manage schemas, execution runs or table workflow.

Analysis, diligence, recommendations, documents and Tabular are capabilities
or result forms, not separate user-facing applications. `Professional Work`,
`Brief`, workpaper and component records are legacy/internal authority
constructs under convergence review. Do not extend them into new ownership
spines or customer-facing terminology.

A Deal is durable commercial context, not Deal-management software. The user
must not reproduce stages, tasks, components or real-world transaction
administration in Cyrenza. Deal type, instruction objective, subject and human
authority event remain distinct internally without becoming product modes.

Internal CRE experts work on Cyrenza, not on client Deals. They define and
validate evidence contracts, deterministic methods, professional-work
standards, evaluation corpora, materiality, and capability-readiness gates.
They do not prepare, review, approve, or clear exceptions for customer work and
must never become a hidden manual-production fallback. A system-production
exception is resolved by the product or fails explicitly; client-evidence and
reserved professional-judgment exceptions return to the client's authorized
professional.

## Runtime

Cyrenza is one FastAPI service and one process. It uses PostgreSQL, Redis,
Weaviate, object storage, and streaming SSE. Do not introduce microservices or
internal HTTP boundaries.

Core packages:

- `cyrenza/routers/chat.py`, `conversations.py`: New instruction and the
  Assistant.
- `cyrenza/routers/cre_*.py`: Deals, tabular review, underwriting, diligence,
  decisions, and precedents.
- `cyrenza/routers/vault.py`, `artifacts.py`, `citations.py`: Vault, work
  products, and evidence.
- `cyrenza/routers/firm_knowledge*.py`: Firm Intelligence.
- `cyrenza/cre/`: deterministic CRE transaction services.
- `cyrenza/pipeline/`: agent loop, context, tools, and SSE.
- `cyrenza/tools/`: CRE analysis, Vault, evidence, and artifact tools.
- `cyrenza/agents/definitions/commercial_real_estate/`: CRE skills.
- `cyrenza/agents/definitions/_system/`: code-owned concierge or automated
  evaluation definitions where present; never human CRE-expert delivery.
- `cyrenza/connectors/`: Gmail, Outlook, Google Drive, OneDrive, and CoStar.
- `cyrenza/security/`: authentication, tenant isolation, RLS, walls, audit,
  retention, and data sovereignty.

## Deal Production

The engine can support this full transaction path where the Deal requires it:

1. Create a property and Deal.
2. Upload Deal documents to Vault.
3. Classify documents and extract source-linked fields.
4. Build rent-roll, lease, and operating-statement tables.
5. Reconcile documents and record variances.
6. Convert material variances and review findings into the diligence issue
   register.
7. Resolve blocking issues or explicitly accept them.
8. Run deterministic underwriting and produce the live XLSX model.
9. Prepare the investment or credit decision package.
10. Record approval checkpoints and the final decision.
11. Record Decision precedent and eventual performance learning in Firm
    Intelligence.

This is not a universal frontend workflow. A Deal may have several bounded
professional assignments and several Decision gates, and not every Deal must
pass through every step. Observed Deal experience must never silently become a
Firm Standard. The governed path is candidate, authorized review, draft policy
version, and deliberate activation.

The Assistant may invoke these actions when a conversation has authorized Deal
context. Tools must never invent or ask the model to guess a Deal ID. The same
Assistant path must also work without a Deal.

## CRE Work Products

The artifact system supports CRE-native documents including:

- rent roll analysis
- lease abstract
- operating statement reconciliation
- due diligence report and issue register
- underwriting model and underwriting memo
- investment committee memo
- CRE credit memo
- offering memorandum
- valuation and market study
- debt placement, refinance, workout, and disposition memos
- property, asset management, development, zoning, and condition reports

Artifact claims must distinguish source facts, assumptions, calculations, and
firm precedent. Rendering and citation APIs must preserve evidence at the claim
level.

## Provenance

The marker registry accepts only:

- `[PROV:chunk_id:source_file_id:page]`
- `[WEB:url_hash:domain:YYYY-MM-DD]`
- `[FACT:fact_id:source_id:kind]`
- `[CONSULT:consultation_id:from_agent:to_agent]`
- `[FIRM:artifact_id:deal_id_or_topic]`
- `[COSTAR:resource_id:qualifier]`

Do not add CapIQ, Westlaw, watcher, webhook, benchmark, or eval compatibility.

## Schema

Alembic has one clean baseline:

- `alembic/versions/001_cre_baseline.py`
- `down_revision = None`

Existing historical databases are not backward-compatible and must be rebuilt.
All tenant-owned PostgreSQL tables require RLS. Any model change must be
reflected in the baseline and validated against an empty PostgreSQL database.

Primary CRE rows include:

- `PropertyRow`, `DealRow`, `DealDocumentRow`
- `DealPropertyLinkRow`, `DealProfessionalWorkRow`
- `DealProfessionalWorkSubjectRow`, `DealProfessionalWorkComponentRow`
- `ExtractedFieldRow`, `ExtractedFieldSourceRow`
- `RentRollEntryRow`, `LeaseRecordRow`, `OperatingStatementLineRow`
- `DealVarianceRow`, `DealDiligenceIssueRow`
- `DealUnderwritingRunRow`, `DealUnderwritingScenarioRow`
- `DealDecisionPackageRow`, `DealApprovalCheckpointRow`
- `DealInvestmentDecisionRow`, `DealUnderwritingPrecedentRow`
- `FirmIntelligenceRecordRow`
- `FirmStandardCandidateRow`, `FirmPolicySetRow`, `FirmPolicyVersionRow`

Supporting rows cover identity, workspaces, conversations, Vault, artifacts,
provenance, ingestion, memory, connectors, quotas, audit, templates, walls, and
security.

## Engineering Rules

1. If it does not run, it does not exist. No stubs or future directories.
2. Keep one service. Converge duplicated ownership boundaries rather than
   preserving compatibility architecture indefinitely.
3. Use deterministic services for extraction, reconciliation, underwriting,
   and decision state. Agents coordinate work; they do not become the source of
   truth for calculations.
4. Tests must exercise user flows, not only model construction.
5. The visible response is the work product. Hidden reasoning is not.
6. Tools are self-contained unless a package already owns the shared domain
   service.
7. Artifact reviewer failures fail open; successful blocking findings may
   trigger one synthesis retry.
8. Completed work or artifacts never silently become Firm Intelligence. They
   may create a candidate, but precedent, performance learning and Standards
   require deliberate authorized publication.
9. Before denying prior governed firm knowledge, use the canonical Firm
   Intelligence retrieval path. Private prior work is not firm knowledge.
10. Keep generic infrastructure only when it directly powers New instruction,
    Deals, Vault, Firm Intelligence, Assistant execution, CRE production or
    security.
11. Do not restore schedules, webhooks, watchers, daily briefs, generic eval harnesses,
    public benchmarks, drift jobs, prompt-learning loops, or generic workflows.
12. There must be one canonical Assistant result contract across live
    streaming, reconnect, reload and later reopening.
13. There must be one Tabular engine and identity. Deal context is optional
    context, never a separate Tabular ownership implementation.
14. The user manages Vault files and folders. Other backend machinery stays
    quiet unless evidence, judgment, confirmation or failure requires attention.

## Verification

Run:

```bash
python -m compileall -q cyrenza tests scripts
pytest
```

Where PostgreSQL is available:

```bash
alembic upgrade head
pytest -m real_db
```

Acceptance must include:

- only `_system` and `commercial_real_estate` agents load
- tool registry contains no removed providers or legacy systems
- connector registry is Gmail, Outlook, Google Drive, OneDrive, and CoStar
- a CoStar citation persists and renders
- one complete document-to-decision CRE transaction test
