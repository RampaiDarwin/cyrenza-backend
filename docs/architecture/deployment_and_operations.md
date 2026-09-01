# Deployment and Operations Architecture

**Status:** Target requirements; cloud decision pending Phase 0 closure

## Deployment Shape

Cyrenza remains one modular application and one source repository. API and
long-running execution may use separately scaled runtime roles from the same
image and codebase, but they do not communicate through internal HTTP and do
not become independently owned microservices.

Required managed dependencies are:

- PostgreSQL
- Redis
- private object storage
- tenant-isolated vector retrieval
- managed identity and secrets
- controlled model and embedding providers
- centralized logs, metrics, traces and security events

The selected cloud must be implemented in one authoritative Terraform root.
The current GCP Terraform and historical AWS charter may not both be described
as the production architecture.

## Runtime Security

- multi-stage minimal container
- explicit `.dockerignore`
- non-root user and read-only filesystem where supported
- dropped capabilities and constrained resources
- no development tools or local secrets in the runtime image
- runtime identity with least-privilege, resource-scoped permissions
- separate migration identity with no standing application access
- private data services and controlled outbound egress
- edge TLS, WAF, request limits and denial-of-service controls
- internal-only diagnostics, metrics and detailed health information

## Durable Work

Long-running document, extraction, connector, embedding, workbook, and package
operations require a persisted job record with:

- tenant and authorization context
- idempotency key
- input and implementation version
- status, progress and timestamps
- bounded retries and backoff
- lease/heartbeat or equivalent duplicate protection
- cancellation policy
- stable failure classification
- dead-letter and operator recovery path
- audit and metrics

Authoritative work may not depend solely on an in-memory task surviving.

## Software Supply Chain

The release pipeline must enforce:

- locked and hashed dependencies
- unit, integration, real-database and CRE acceptance tests
- formatting and static analysis
- secret scanning
- dependency and license scanning
- SAST
- container and IaC scanning
- generated SBOM
- immutable image tags and digest deployment
- image signing and build provenance
- protected deployment environments and approvals
- automated post-deployment smoke tests
- documented rollback
- commit- and environment-bound customer-data release evidence, independently
  reviewed and reverified by production startup

## Reliability

Define service-level indicators and objectives for:

- API availability and latency
- conversation streaming success
- upload and ingestion completion
- extraction and OCR completion
- search availability and latency
- underwriting and output generation
- connector synchronization

Each dependency has timeouts, bounded retries, circuit behavior, capacity
limits, alerts and a tested degradation policy. Financial correctness and data
isolation take precedence over availability.

## Recovery and Governance

- point-in-time database recovery
- versioned object storage and tested restoration
- documented vector-index reconstruction
- encrypted backups with access logging
- retention and legal-hold-aware deletion
- defined RTO and RPO based on customer requirements
- scheduled restoration exercises
- incident severity, ownership, communications and post-incident review
- data and subprocessors mapped by region and purpose

No availability, residency, disaster-recovery, or incident-response claim is
made until the corresponding exercise or operational evidence exists.
