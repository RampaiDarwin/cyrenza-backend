# Retrieval and Firm Intelligence Architecture

**Status:** Target architecture and benchmark contract

Retrieval helps professionals locate authorized evidence. It does not replace
structured Deal data, deterministic calculations, or professional approval.

## Retrieval Scopes

Every query selects one or more explicit scopes:

- **Deal evidence**: documents and reviewed information for assigned Deals.
- **Vault**: authorized firm and workspace files.
- **Firm Intelligence**: approved reusable institutional records.
- **Conversation**: bounded interaction history.
- **External**: separately identified web or provider material.

Scopes are not merged into one undifferentiated vector corpus.

## Query Order

1. Resolve current user, firm, workspace, Deal and ethical-wall context.
2. Apply authorization and metadata filters before retrieval.
3. Query structured Deal data for authoritative values.
4. Use exact and lexical search for identifiers, clauses, tenants and labels.
5. Use semantic retrieval for conceptual discovery.
6. Rerank only inside the authorized result set.
7. Return source-bearing passages and stable evidence identifiers.

Authorization may not be deferred until after vector search.

## Storage Isolation

The vector layer must use native tenant isolation or an equivalently strong
approved boundary. Every object additionally carries firm, workspace, Deal,
document, version, confidentiality, and lifecycle metadata. Deleted,
superseded, quarantined, or unauthorized content must not be retrievable.

**Implemented code contract:** document and memory collections require native
Weaviate multi-tenancy. Reads bind to an existing tenant and never create one;
first writes explicitly create the tenant. Legacy shared collections are
rejected and must be rebuilt. Vault semantic queries receive only source IDs
authorized by PostgreSQL ACL, workspace, Deal and ethical-wall checks. Firm
Intelligence queries apply class and tenant/workspace/creator visibility
filters before vector retrieval. Existing post-retrieval checks remain as
defense in depth.

**Live validation:** the application uses the native-tenant
`CyrenzaDocumentsV2` and `CyrenzaMemoriesV2` collections. The local legacy
collections were migrated side by side and retained as read-only rollback
sources. Verification compares tenant sets, UUIDs, properties, vectors and
counts against those sources. A temporary collection test proves tenant
creation, isolated writes and queries, tenant deletion, and survival of the
remaining tenant. Application-level document and memory searches also prove
that a source tenant's records are not returned through another tenant.
Backup, restore and failure-recovery behavior remain unproven.

## Firm Intelligence

Firm Intelligence is curated institutional memory, not every embedded file.
Records include:

- decision
- assumption
- benchmark
- risk
- criteria
- relationship
- precedent
- actual outcome

Each record has provenance, applicability, effective dates, ownership, review
state, confidentiality and supersession. Promotion occurs only from approved
work or explicit professional curation. Actual outcomes remain linked to the
original decision and assumptions.

## Complexity Policy

Hybrid retrieval is the baseline candidate. Hierarchical chunks, contextual
headers, entity graphs, HyDE, query expansion, model-based reranking, memory
bias, and cross-document synthesis remain only when the benchmark demonstrates
a material quality improvement without unacceptable access, latency, cost, or
explainability impact.

## Benchmark

Build golden query sets for:

- exact document and Deal lookup
- tenant, suite, lease clause and date retrieval
- numeric fact and evidence retrieval
- cross-document diligence questions
- comparable firm decision discovery
- questions that must return no answer
- ethical-wall and cross-tenant negative cases
- superseded and deleted-content exclusion

Measure:

- Recall@k and precision@k
- mean reciprocal rank or nDCG where ranking matters
- evidence correctness and citation coverage
- authoritative-source preference
- abstention correctness
- cross-tenant and unauthorized-result rate
- stale/deleted-result rate
- latency and provider cost

Cross-tenant or unauthorized retrieval tolerance is zero. Enhancements are
adopted only through recorded benchmark results, not intuition.
