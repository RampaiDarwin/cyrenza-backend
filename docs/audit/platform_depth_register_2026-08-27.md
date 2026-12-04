# Cyrenza Platform Depth Register

**Observed:** 27 August 2026
**Scope:** Home, Deals, Vault, Firm Intelligence, firm lifecycle, security, and
engineering operation.
**Purpose:** Separate implemented behavior from local acceptance, external
environment gates, and empirical professional proof.

This register is not a product roadmap, UI specification, compliance claim, or
claim that every modeled CRE capability is production-ready.

**28 August update:** Independent Work ownership, immutable production-basis
acceptance and the corrected live acquisition journey are recorded in
[`work_authority_verification_2026-08-28.md`](work_authority_verification_2026-08-28.md).
Earlier full-suite totals below describe their dated run, not the current dirty tree.

## Evidence states

- **Code-tested** means repeatable automated tests exercise the contract.
- **Live-local** means the running FastAPI service, PostgreSQL, Redis,
  Weaviate, object storage, parser, and configured model provider completed the
  behavior through HTTP.
- **Environment-gated** means code exists but a real external identity,
  connector, licensed provider, or hosted environment must still be exercised.
- **Empirical** means representative professional work and real CRE documents
  must prove quality. More code cannot substitute for that evidence.

## Platform constitution

The implemented account boundary is one person in exactly one firm. A firm may
have multiple workspaces. Every active person has one system-managed personal
workspace and may hold explicit memberships in shared workspaces belonging to
the same firm. Joining a shared workspace does not move or copy personal
conversations, working material, Deals, Vault evidence, context, or memory.

Conversations are private to their creator, including inside a shared
workspace. Deliberately saved Vault material, authoritative Deal work, accepted
outputs, Decisions, and governed Firm Intelligence use their own shared
contracts. Firm administrators retain auditable administrative and retention
authority; ordinary shared-workspace membership does not disclose another
person's conversations.

## Home and the Cyrenza Assistant

| Capability | State | Evidence and boundary |
|---|---|---|
| Start an unbound CRE conversation | Live-local | A real Bedrock-backed turn completed through `/v1/chat/completions`. |
| Conversation naming | Live-local | Title generation is separated from the user instruction, bounded to eight words, sanitized, streamed, and durably reloaded. |
| SSE streaming | Live-local | Message, content-block, delta, terminal, title, state-snapshot, and replay contracts completed in one live turn. |
| Disconnect recovery | Live-local | A completed stream replayed from Redis and its final snapshot was readable from PostgreSQL. Automated tests also cover partial replay and interruption. |
| Conversation privacy | Code-tested | List, detail, messages, citations, tool results, and memory require the conversation owner and workspace membership. |
| General CRE questions | Live-local | The live acceptance turn answered a debt-yield question without an active Deal. |
| Active-Deal questions and work | Code-tested | Deal context and bounded Professional Work context are server-resolved and ID-validated. The model never guesses a Deal ID. |
| Firm/Vault/Deal retrieval | Code-tested | Narrow tools expose authorized search and composed results; private execution payloads do not become the customer contract. |
| Cross-Deal resolution and comparison | Code-tested foundation | Firm-scoped Deal search and typed Assistant presentation exist. Real customer language and populated-workspace acceptance remain empirical. |
| Conversation-level working material | Code-tested | Draft artifacts can remain conversational, save to Vault, or deliberately continue as governed Deal work. |
| Reserved authority | Code-tested | The model cannot confirm a Deal, accept work, approve Analysis, approve a checkpoint, or make a final Decision. |

The running workspace was accepted in a real browser against the rebuilt local
database: local authentication, Home, Deals, Vault, all three Firm Intelligence
families, persisted conversation reload, and the existing Deal-side SidePeek
assistant all rendered without an application error. The final
interaction-model composition has deliberately not been implemented in this
tranche.

## Deals and professional production

| Capability | State | Evidence and boundary |
|---|---|---|
| Manual Deal creation | Live-local | An authoritative Property and acquisition Deal were created directly without a proposal round-trip. |
| Assistant Deal creation | Code-tested | Assistant-only intake, material questions, duplicate checks, proposal versioning, authenticated confirmation, and optional explicit Professional Work creation are tested. It is not the manual form. |
| Transaction identity | Code-tested | Deal type, assignment type, subject type, and Decision gate remain separate. Transaction-specific stages and economic anchors replace acquisition/ZAR defaults. |
| Deal maintenance | Code-tested | List/detail, participants, origin, critical dates, Property links, archive/restore, and guarded deletion contracts exist. Browser acceptance with populated Deals remains outstanding. |
| Source tables | Live-local | Rent roll, T12 operating statement, and lease abstract were parsed into 14, 14, and 1 normalized rows respectively. |
| Reconciliation and diligence | Live-local | Source variances became material diligence records and were resolved through attributable client actions. |
| Deterministic Analysis | Live-local for acquisition | Reviewed inputs produced an acquisition underwriting run and XLSX work product; Analysis approval was a separate human action. Seven other Deal engines are code-tested, not live-professional proven. |
| Professional Work | Code-tested foundation | Bounded assignment, scope, subject, evidence cutoff, components, evaluations, exceptions, revisions, outputs, responsibility manifest, and acceptance are durable. The live acquisition walk does not prove every assignment type. |
| Tabular | Code-tested dynamic planning and contract-bound production; real-document readiness unproven | Home and Deal instructions use the same Work-owned Tabular services. Plans for all eight Deal types materialize into typed rows, columns, cells, dependency graphs and deterministic calculations; the Assistant can subsequently add, change or remove subjects, columns, sources and cells. A Home instruction may establish an internal no-Deal assignment from Vault evidence or a governed logical working set. Canonical extraction binds subject, field, units/currency, source nodes and dated amendment chains; unbound literal checks do not imply semantic entailment. Accepted schedules produce source-bearing XLSX and bounded DOCX/PDF work products. Arbitrary-package subject discovery, unrestricted legal meaning/native model assembly and real-corpus performance remain unproven. |
| Decisions | Live-local | An active Decision Authority Standard required a separately authenticated professional to approve the Investment Committee checkpoint before the owner recorded the final Decision. |
| Deal Precedent | Live-local | The final approved Decision composed one canonical firm-visible Deal Precedent. |

The live acceptance path proves one controlled single-asset acquisition chain.
It does not prove all eight Deal types, every asset class, arbitrary documents,
or a customer-accepted assignment.

## Vault and document production

| Capability | State | Evidence and boundary |
|---|---|---|
| Upload and durable file identity | Live-local | Three CRE files entered Vault, retained exact file/version identities, linked to the Deal, and completed trusted ingestion. |
| Processing persistence | Live-local | Parser state was polled after upload; all three documents reached explicit extracted states and later vector ingestion completed. |
| Folders, move, rename, archive, Trash, restore | Code-tested | Workspace-scoped folder and file lifecycle, collision checks, governed deletion guards, and version history are implemented. |
| Evidence inspection | Code-tested | Classification, interpretation, candidate/admitted facts, exact sources, conflicts, relationships, coverage, and explicit failures have composed read contracts. |
| Connector imports | Code-tested; environment-gated | Gmail, Outlook, Google Drive, and OneDrive share a durable import lifecycle with provenance and idempotency. Real OAuth tenant verification remains. |
| OCR and structural recovery | Code-tested foundation; empirical | Page/layout representation, OCR quality states, table recovery, workbook inspection, chunked execution, and admission gates exist. Damaged scans, handwriting, legacy formats, arbitrary long-form semantics, and held-out accuracy remain unproven. |
| Document authority | Code-tested foundation; empirical | Amendment/supersession relationships and effective-term machinery exist; representative lease, loan, budget, and restatement chains must establish real accuracy. |
| Document readiness | Code-tested measurement | Classification, field/source coverage, silent false admission, exception rate, and promotion gates are modeled. No family is promoted from generated fixtures alone. |

## Firm Intelligence

| Family | State | Evidence and boundary |
|---|---|---|
| Firm Standards | Live-local | A versioned acquisition Decision Authority Standard was created, defined, activated, applied, and found through the canonical list. No default house policy was invented for the firm. |
| Deal Precedent | Live-local | The approved Decision composed a canonical precedent from Deal, work, Analysis, evidence, authority, and outcome state. |
| Performance Learning | Code-tested; not yet live in acceptance Deal | It begins only from an approved performance period connected to canonical Professional Work. Deal context is optional for Property-owned reporting. Correctly absent immediately after the acquisition Decision. |
| Standard promotion | Code-tested | Deal observations become candidates; they do not silently become firm policy. Deliberate authorized versioning and activation are required. |
| Firm-wide visibility | Code-tested | Governed records may be found across the firm's authorized workspaces while their underlying workspace sources retain their original access boundaries. |

## Firm, users, workspaces, context, and memory

| Capability | State | Evidence and boundary |
|---|---|---|
| Local firm provisioning | Live-local | Local/test signup provisions through the platform database identity; hosted firms remain invitation-only. |
| Personal workspace | Live-local and code-tested | Active identities receive exactly one personal workspace; repeated startup/onboarding is idempotent. |
| Shared workspace | Live-local | The acquisition walk created a shared workspace and retained the owner's personal workspace. |
| Invitation and second professional | Live-local | A separate invited identity accepted membership and performed the independent approval. |
| One-firm identity | Code-tested | Activation fails closed when an identity is already bound to another firm. |
| Member/role lifecycle | Code-tested | Add, change role, remove, suspend, restore, and ownership/last-owner invariants are audited and workspace-scoped. |
| Context isolation | Code-tested | Workspace switching cannot carry Deal, Vault, conversation, working-material, or memory references into another workspace. |
| Memory | Code-tested | Automatic correction recall is current-user/current-conversation only. Professional corrections remain attached to corrected work; user preferences and Firm Intelligence are distinct. |

## Security and operational maturity

The clean local baseline contains 109 application tables (plus Alembic's
version table) and runs with separate migration, runtime, identity, worker, and
platform PostgreSQL roles and 232 tenant RLS policies. Cross-tenant
authorization, conversation ownership, Vault quarantine, parser isolation,
credential boundaries, audit, reserved actions, dependency scanning, static
analysis, and frontend/backend contract locking are code-tested.

The isolated infrastructure gates completed against disposable PostgreSQL and
Redis instances: 14 real-database tests passed with one deliberate environment
skip, and 15 real-Redis tests passed. The frontend contract, lint, type check,
152 component/integration tests, and production build also passed. These are
engineering controls, not independent compliance assurance.

The final isolated backend gate completed with 4,516 passing tests, 41
intentional skips, and 42 infrastructure/e2e cases deliberately separated into
their own acceptance gates.

This is not SOC 2, ISO/IEC 27001, penetration-test, disaster-recovery, or hosted
production evidence. Hosted infrastructure, Auth0 MFA/SSO policy, real OAuth
connectors, licensed CoStar access, secret management, alerting/SIEM, backup
restore, incident exercises, workforce policy, vendor agreements, and
independent assurance remain explicit gates in the Security Control Register.

## Engineering lifecycle

The repository now has one supported path for a new engineer:

1. run the development doctor;
2. start local dependencies;
3. rebuild only the named development database through the guarded command;
4. run the clean Alembic baseline with the migration identity;
5. start the one FastAPI process;
6. synchronize the reviewed OpenAPI contract into the frontend;
7. run fast or complete local CI; and
8. execute the local Assistant stream and acquisition acceptance walks.

The doctor validates tools, service reachability, database roles, baseline
shape, development identity, and frontend contract. It does not make external
credentials or professional evidence appear valid.

## What remains before an honest production claim

1. Run permissioned, held-out real CRE documents across all 33 document kinds
   and promote each family only after its own thresholds are met.
2. Prove OCR, structure recovery, source localization, defined terms,
   cross-references, amendments, and effective terms against difficult scans
   and long-form documents with near-zero silent false admission.
3. Complete blind professional evaluations for each intended assignment and
   Deal type; measure review time, first-pass acceptance, material error,
   exception rate, turnaround, and repeat delegation.
4. Exercise the complete visible workspace with populated Deals, files,
   Standards, Precedent, and Performance Learning after the interaction model
   is deliberately implemented.
5. Validate real Auth0, connectors, licensed data, hosted storage, deployment,
   observability, backup recovery, and incident response.
6. Complete a paid design-partner sequence. Architecture and controlled local
   acceptance do not constitute market or professional proof.

Cyrenza is therefore no longer merely a backend taxonomy. Its production spine
and platform boundaries execute. The remaining distinction is equally
important: controlled execution is not yet customer proof, arbitrary-document
reliability, hosted readiness, or production authority.
