# Current Backend State

**Observed:** 2026-07-29
**Code baseline:** `ce669b9`

This document describes repository behavior, not a production certification.
Operational configuration and external service contracts require separate
verification.

## Implemented Product Path

The current backend contains a tested CRE acquisition vertical:

```text
Property and Deal
  -> Deal-linked Vault files
  -> rent-roll, lease and operating-statement ingestion
  -> normalized source tables
  -> reconciliation variances
  -> diligence issues
  -> multi-year acquisition underwriting
  -> XLSX model and decision documents
  -> approval and final decision
  -> Firm Intelligence records and outcomes
```

Primary ownership is under `cyrenza/cre`, `cyrenza/routers/cre_*`,
`cyrenza/vault`, `cyrenza/routers/vault.py`, and the CRE database rows in
`cyrenza/models.py`.

## Current Runtime Shape

- FastAPI application with API and worker entrypoint modes
- PostgreSQL and a single squashed CRE Alembic baseline
- Redis for rate limiting, sessions, SSE and coordination
- local, GCS or S3 object-storage adapters
- Weaviate vector storage
- OpenAI-compatible, Bedrock and other provider adapters
- connector support for email, drives and CoStar
- asynchronous in-process task supervision plus persisted recovery rows

This is one codebase, but current documentation and Terraform do not identify
one consistent production cloud.

## Current Document Intelligence

- quarantine and trusted object-storage boundaries
- fail-closed malware scan and trusted-promotion gate
- restricted parser process boundary
- native PDF extraction through PyMuPDF with pdfplumber fallback
- Tesseract OCR through PyMuPDF
- vision-model OCR fallback
- DOCX, XLSX, CSV, image and text readers
- PDF table detection and spreadsheet source-table discovery
- CRE-specific rent-roll, lease and operating-statement normalizers
- page-level extraction states and OCR quality fixtures
- partial-extraction warnings and retry paths

Material gaps include live ClamAV and cloud-bucket validation, hardened Linux
parser sandbox controls, robust complex-table reconstruction, precise OCR
bounding boxes, full-page coverage guarantees, and broader real-document
corpus evidence.

## Current Retrieval

- document chunking and embeddings
- hierarchical parent/child chunks and contextual headers
- Weaviate hybrid lexical/vector queries
- mandatory native Weaviate tenant collections
- tenant metadata filters retained as defense in depth
- Vault ACL, workspace, Deal and ethical-wall source IDs resolved before
  semantic retrieval
- Firm Intelligence classification and tenant/workspace/creator visibility
  filtered before semantic retrieval
- optional HyDE and model-based reranking
- Vault, Firm Intelligence and memory-related retrieval behavior

The application now uses `CyrenzaDocumentsV2` and `CyrenzaMemoriesV2`, both
with native Weaviate multi-tenancy. The local legacy collections were copied
side by side, and all tenant sets, UUIDs, properties, vectors and per-tenant
counts were verified. The legacy shared collections remain read-only rollback
sources and are no longer used by application retrieval. Live tests prove
tenant creation, isolated query/write behavior, tenant deletion, and
application-level document and memory searches without cross-tenant matches.
Backup and restore behavior is still unproven. No comprehensive golden
retrieval benchmark yet proves that hierarchical chunks, HyDE, reranking, or
entity-graph expansion improve CRE outcomes enough to retain them.

## Current Assistant

- agent registry and commercial-real-estate definitions
- model abstraction and streaming orchestration
- tool registry, tool execution and review behavior
- conversation context, memory, routing and consultations

The capability is substantial, but ownership overlaps. It must become one
Cyrenza assistant using controlled CRE skills rather than an exposed generic
agent platform.

## Current Security Strengths

- PostgreSQL RLS on direct tenant-owned tables
- tenant context propagation and isolation tests
- endpoint authentication coverage tests
- hashed API keys
- closed API-key scopes and service-principal identities
- connector envelope encryption
- native vector-tenant isolation contract
- secure Vault quarantine and parser boundaries
- Vault quotas and safe storage paths
- OAuth state expiry
- structured logging and request identifiers
- GDPR live-data export and deletion paths

The focused security suite passed 683 tests on 2026-07-28.

## Current Security and Operational Gaps

- arbitrary web-fetch SSRF exposure and optional outbound proxy
- tenant administration mixed with platform-level tenant visibility
- local JWT authentication and inconsistent role semantics
- API-key scopes stored but not enforced
- runtime database identity expected to perform DDL and RLS administration
- live external-infrastructure validation for malware scanning, object
  storage and PostgreSQL RLS
- incomplete security-audit delivery and detection/response operations
- public diagnostics and insufficient error/log redaction
- incomplete and contradictory Terraform
- no strict container build context or minimal non-root runtime
- unlocked dependencies and incomplete software-supply-chain controls
- unsubstantiated compliance, availability and residency statements

## Complexity Indicators

At the observed baseline the repository has:

- 42 tool modules
- 25 pipeline modules
- more than 50 database row types
- 316 top-level test modules
- overlapping memory, knowledge, Firm Intelligence, corpus, batch, routing and
  consultation concepts
- stale package directories containing compiled residue

These counts are not defects by themselves. They identify areas requiring a
product-ownership and measured-value review.
