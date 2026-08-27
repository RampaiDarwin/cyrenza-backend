# Cyrenza Backend

## Product

The company is **Cyrenza, Inc.** The public brand is **Cyrenza**. Do not
reclassify the company or product as a South African entity or geographically
limited offering.

Cyrenza is building software-delivered professional-production capacity for
commercial real estate firms. A client delegates a bounded assignment and
provides the relevant evidence, approved assumptions, and required output.
Cyrenza's system produces and validates reviewable work; the client's
professionals provide institutional judgment, approve the work, and retain
final authority. The product has four user-facing sections:

- Home: the Cyrenza assistant and conversation history.
- Deals: the system of record for CRE transactions and the bounded
  professional work used to advance them.
- Vault: firm and Deal documents, extraction, search, and evidence.
- Firm Intelligence: governed Firm Standards, Deal Precedent, and Performance
  Learning.

The interface stays small. Complexity belongs in the backend. A user can start
work from Home, but Deal state remains authoritative and must be visible in the
Deals APIs.

The domain axes must remain separate:

- `deal_type` identifies the transaction or capital matter.
- `professional_work.assignment_type` identifies the bounded CRE instruction.
- `professional_work.subject_type` identifies the Deal, Property group,
  leases, or document set the instruction concerns.
- `decision_package.decision_gate_type` identifies the human authority event.

A Deal can link several Properties as a transaction-specific Property group.
This does not create a Portfolio product. Tabular Reviews, deterministic
Analysis, diligence findings, and deliverables are native components of
professional work; Decision gates remain separate.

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

- `cyrenza/routers/chat.py`, `conversations.py`: Home and the assistant.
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

Home may invoke these actions through tools using the conversation's active
`deal_id`. Tools must never invent or ask the model to guess a Deal ID.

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
2. Keep one service and preserve existing ownership boundaries.
3. Use deterministic services for extraction, reconciliation, underwriting,
   and decision state. Agents coordinate work; they do not become the source of
   truth for calculations.
4. Tests must exercise user flows, not only model construction.
5. The visible response is the work product. Hidden reasoning is not.
6. Tools are self-contained unless a package already owns the shared domain
   service.
7. Artifact reviewer failures fail open; successful blocking findings may
   trigger one synthesis retry.
8. Every completed artifact is queued for Firm Intelligence ingestion.
9. Before denying prior firm work, use `firm_knowledge_check`.
10. Keep generic infrastructure only when it directly powers Home, Deals,
    Vault, Firm Intelligence, CRE execution, or security.
11. Do not restore schedules, webhooks, watchers, daily briefs, eval harnesses,
    public benchmarks, drift jobs, prompt-learning loops, or generic workflows.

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
