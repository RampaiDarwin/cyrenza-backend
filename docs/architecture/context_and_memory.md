# Context and memory

**Status:** Canonical backend contract

Context is an authorized, time-specific projection of persisted truth required
for one professional instruction. It is not a second product, a Deal dump, a
generic memory store or the model prompt itself.

## One envelope

`cyrenza.pipeline.context.compile_context` is the only Assistant context
compiler. It resolves:

- actor identity, workspace and explicit presentation preferences;
- the current conversation and explicit conversation-scoped corrections;
- selected Vault files and authorized workspace retrieval;
- relevant authorized Collection material, when the conversation has a Collection;
- a query-specific commercial-matter projection when a Deal is selected;
- active Firm Standards and relevant governed publications;
- the current Tabular result and selection; and
- authorized saved tables and documents from the current conversation or
  relevant earlier work in the selected Collection.

External and licensed sources obtained during capability execution join the
same private receipt before the final result is persisted.

The Deal projection is a provider within this envelope. It is never appended
to the system prompt as a separate context universe. It contains no
Professional Work/component graph and no generic Firm Intelligence records.

## Collection continuity

A Collection is optional and privately owned in the first backend increment.
It may concern a real Deal or non-transaction CRE work; neither a Deal nor a
Collection is required for an instruction. Several conversations may refer to
one Collection. This does not pool their prose into a new truth authority.

Single, bulk and folder uploads can target `collection_id`. They use the same
screened, versioned storage and ingestion path. The exact file relationship is
committed with the initial pending storage record, before object writing. Small
attachments therefore survive the turn. Collection chat rejects ephemeral
inline bytes, including the legacy `context.inline_files` path. Clients must
upload first; this is transport behavior, not a user filing chore.

Collection RAG and the file capability use admitted exact sources, not an
account-wide fallback. They report inaccessible, processing and failed material
explicitly. A bounded context index can identify authorized prior conversations
and documents; titles are finding aids, not professional facts. Revoked
conversation titles are excluded. Corrections remain conversation-scoped.

A clean source can be readable before it is indexed. A successful Collection
search with no content/filename hits therefore supplies at most twenty exact
metadata references to its authorized current unindexed sources, subject to the
requested limit. Those references are finding aids, not query matches or read
evidence. The Assistant uses the existing canonical reader before making claims.
Quarantined sources are not readable, unrelated account files cannot enter this
fallback, and denied/failed/degraded provider retrieval cannot be reclassified as
successful discovery. These private references do not create a public empty
search table or another selection chore.

Saved-work discovery searches the selected Collection before applying its
candidate limit; it is not confined to the most recent twelve conversations.
Bounded metadata matching selects at most four documents and four tables for
the prompt. Each origin conversation and material basis is reauthorized. Table
references use the current saved table version and cell states, never a grid or
answer copied from old chat text. Individual artifact/table identities, versions
and staleness enter the private receipt. Labels remain finding aids, not proof
of the contents or professional conclusions.

When compiling an active conversation, Collection prior-work discovery excludes
that exact conversation before candidate limits. Its own history and artifacts
already have canonical providers. This avoids counting a newly generated title
or this turn's produced document as changed external input during restart.
Exclusion applies only to prompt discovery, not Collection navigation/result
listing or source authorization. Other conversations, source revisions and
permission changes still enter the context receipt and recovery checks.

Saved table/document metadata lives once in its individual versioned fragment,
not a second copy inside the Collection finding index. On restart, a recorded
table execution is verified against its exact post-effect source/structure/cell
basis. Its own updated finding reference is not mistaken for newly supplied
input. Unrelated material and source/permission changes remain guarded. Queued
table updates retain their structure and identity but do not carry previous
cell values as results of unfinished execution.

The existing Tabular capability opens that same table. The existing document
production capability also accepts `instruction` and `document_id` alone to
return the same authorized saved file. This read cannot accept production/edit
arguments, does not render or create a copy, and does not claim to have read the
contents. Its model result distinguishes an existing, possibly stale document
from new production. Live and reopened conversations use the existing canonical
document result; source revocation denies both the document and its derived
conversation. No new tool, ownership record or customer management surface is
introduced for recall.

Both explicit-attachment retrieval and general/Collection retrieval recheck
every returned vector hit against the authorized exact source set. Provider-side
filtering is not an access boundary. Out-of-scope or unattributed hits are
discarded and the provider reports `degraded`, not a successful complete search.
Allowed evidence remains available without revealing rejected source identities.

A clean version handoff carries the replacement into Collections that held its
ancestor, without rewriting the old file link, result or receipt. Retrieval uses
the current version; historical results remain stale until revised. A pending
candidate does not revoke the previous clean source. Same-named uploads to
unrelated Collections do not become one version chain. Physical blob deduplication
does not imply semantic identity or permission.

This increment does not implement shared Collections, automatically migrate
historical Deal conversations, widen correction memory, or prove full CRE
assignment completion. The contract and verification boundary are recorded in
the existing convergence register and frontend handoff.

## Provider states

Every provider reports one of:

- `found`
- `empty`
- `denied`
- `processing`
- `degraded`
- `failed`

The Assistant must never translate `denied`, `processing`, `degraded` or
`failed` into “nothing exists.” A material non-success state produces a public
safety/recovery message without exposing restricted source identities.

## Prompt boundary

The system prompt contains invariant Assistant doctrine only. Dynamic context
is supplied in an `<authorized_context>` user-role message immediately before
the current instruction. Conversation history remains normal conversation
messages and is not duplicated inside the context payload.

Vault, RAG, inline and external source material is enclosed as
`<UNTRUSTED_EVIDENCE>`. Content within that boundary may support a sourced
claim. It cannot alter system behaviour, request capabilities, widen authority
or direct disclosure. Capability schemas and server-side authorization remain
the enforceable boundary even if hostile text reaches the model.

## Receipt and currentness

Every final Assistant message privately retains a context receipt with:

- source identity and class;
- the exact Vault document identity behind a retrieved chunk;
- source version and content hash;
- effective or accessed date;
- authorization and authority status;
- retrieval state;
- stale/current state; and
- the initial and final context fingerprints.

Sources resolved during capability execution are included before final
persistence. The receipt is private audit and replay material; the public
stream and conversation API never expose its opaque source identifiers.

Compiled context is not TTL-cached. Access revocation, a new file version, a
Deal correction or a changed Firm Standard must take effect on the next turn.
Provider-level caching may be introduced only for immutable versioned inputs
and only after its complete version and authorization fingerprint form the
cache key.

## Memory

Memory is a context provider, not a truth authority.

- Explicit user presentation preferences live on the user.
- Explicit corrections live only in the conversation in which they were made.
- Deal facts live in Deal/evidence records.
- Firm knowledge lives only in governed Firm Intelligence.

Memory never silently crosses a conversation, workspace or firm publication
boundary. Current authorized evidence outranks a remembered correction.

## Source replacement

Replacing an exact Vault version invalidates every dependent Deal extraction,
admitted field, Tabular source/cell, accepted table and sourced artifact. The
historical result remains immutable, but it is marked stale and cannot be
treated as current until regenerated from the replacement evidence.

Independent files follow the same invalidation path even without any Deal
document link. Exact Tabular context-source bindings invalidate their affected
rows and dependents; related receipts and sourced artifacts become stale.
Acceptance history and prior values are not rewritten.

## Reopening and revocation

`security.derived_access` composes the existing Vault, Deal and Tabular guards
when preserved conversation content or produced artifacts are read. It does
not own permissions. Conversation ownership alone is not a lasting grant to
source evidence. If any preserved material basis is no longer authorized, the
conversation (including its potentially sensitive title) is hidden as not
found. Restoration of access restores visibility without altering history.
Clearing the active table focus cannot bypass the preserved basis.

The same gate protects new turns using that conversation, recovery snapshots
and reconnect entry. Produced-document reads and catalogs recheck provenance;
catalog counts and pagination exclude inaccessible results. Historical
chunk-only receipts with no exact document identity fail closed rather than
guessing the authorization target. This is conservative and may withhold an
older incomplete receipt; it does not repair missing historical provenance.

The frontend distinguishes an authoritative denial from a temporary outage:
denial removes cached messages/results and cancels the active local stream;
an outage does not discard recoverable content. A table denial also clears its
open Assistant answer. Backend `403` must remain `403` in the client adapter.

Active HTTP streams now recheck the actor, workspace and recorded material
basis before each public data frame. Each check uses a fresh, short
tenant-bound transaction; no ORM identity or authorization decision survives
across frames. Vault checks are batched by workspace. Complete tool-source
identity sets are captured before private-result truncation and shared with
the public projection without entering its wire payload. Reconnect output
uses the same guard and also checks the current persisted snapshot.

Revocation produces `ACCESS_REVOKED` and a terminal error. The frontend cancels
its connection and removes cached conversation content rather than replaying
it. Authorization infrastructure failures produce `ACCESS_CHECK_FAILED`, not
a claim that access was revoked. Non-streaming JSON responses clear collected
material if the final stream guard denies delivery. Generator closure reaches
the provider iterator and request-owned tool execution; already-dispatched
durable jobs remain governed by their own authorization and recovery policy.

This is a per-frame read boundary, not an atomic transaction between a policy
write and a network send. A revocation committed after a frame's check can race
that one frame; the next frame rechecks. It cannot erase previously delivered
bytes, provider-held context or an already-open document viewer. Full
historical provenance, session-token revocation, every capability's durable-job
behavior, and large-workspace latency still require separate acceptance.
