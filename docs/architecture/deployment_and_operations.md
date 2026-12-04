# Deployment and Operations Architecture

**Status:** US target geography confirmed; cloud/account/region decision pending.
Deployment and provisioning are explicitly prohibited by the user's current instruction.

## Deployment Shape

Cyrenza remains one FastAPI service and one process. Long-running execution
uses supervised tasks and durable records within that service, not separately
deployed worker services or internal HTTP boundaries. Database identities have
different privileges; that does not imply different applications.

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

The current Tabular and Vault ingestion paths persist the request before
dispatch, use renewable ownership-fenced leases, reclaim expired work and
retain terminal failure state. Process-local task dispatch is only a latency
optimization; startup and scheduler recovery re-dispatch durable queued work.
The live Vault infrastructure gate exercises quarantine, ClamAV, OCR, object
promotion, vector indexing and byte-for-byte recovery across the real local
dependencies.

Connector imports additionally keep a session-level PostgreSQL advisory lock
on the exact connection used by all import writes. Commits between files do
not release ownership. Each new transaction verifies the backend identity; a
lost connection may not reconnect and continue writing. Redis remains dispatch
coordination, not the sole write fence. Unfinished imports are reconsidered
during ordinary synchronization checks without rewriting live receipts.

Partial or selected imports preserve the source-wide watermark. A successful
full-source scan advances only to its start time, retaining changes arriving
during the scan. Provider download errors and page/depth limits fail explicitly
instead of reporting complete observation. Durable files from an interrupted
attempt remain available for idempotent retry. File download bodies are bounded
during reading, redirected downloads drop OAuth headers/cookies, and Graph
pagination cannot leave the authenticated API origin. Page-limit continuation,
wider connector-response bounds and hosted egress/provider acceptance remain pending.
Connection activity and rotated credentials are re-read before each import HTTP
request. A disconnection blocks the next request; it cannot undo an HTTP request
already sent. Runtime licensed queries require an explicit workspace boundary.

This lock design requires direct PostgreSQL connections or session pooling,
not transaction-pooling middleware. Pool capacity and connection-loss behavior
must be verified in the selected hosted environment before release. No hosted
configuration or deployment is authorized by these local tests.

## Model dispatch and provider receipts — current boundary

`llm.providers.stream_model` is the single text-generation dispatch boundary.
The Assistant loop, title generation, document section selection and synthesis
all pass through it. The existing fallback function invokes this same boundary
for each attempt; an unapproved fallback cannot receive firm context.

Outside the explicit development/test environments, `AI_EGRESS_POLICY_JSON`
must contain per-tenant provider contracts. Each contract declares:

- exact HTTPS `endpoints` (including the deployment path);
- allowed routing `regions`;
- allowed `data_classes`;
- `zero_training: true`, `max_retention_days: 0`;
- an operator-supplied `contract_reference`.

These contract declarations require external evidence. Setting a boolean is
not proof that a provider account has those terms enabled. Hosted release
approval must verify them. The runtime checks the initialized SDK endpoint,
including environment overrides, rather than trusting the adapter's name.
Routing scopes such as `global`, `eu`, `unspecified` and `cross-region:eu` are
not interchangeable. A Bedrock inference profile spanning regions cannot be
authorized as a single AWS region. Routing scope alone is not a residency
guarantee. There is no global configuration label that establishes residency.

Before a deployed text-generation attempt, a private `provider_attempt` entry
is committed independently in the existing tenant-isolated usage table. It
records the actual wire model, endpoint, contract, policy fingerprint, purpose,
data class and state. It stores no prompts, source passages or error bodies.
Reported token counts, including available cache counters, are recorded on
completion. Missing provider usage remains `unknown`, including after failure.
A process death can leave a `started` receipt for reconciliation; no zero-cost
claim is inferred. Settlement is terminal and idempotent. Failure to establish
the receipt blocks dispatch. Failure to settle an already dispatched attempt
is logged and leaves its durable receipt pending, without replaying the model.

Provider-attempt receipts are operational accounting, not customer invoice
events. Their billing counters remain zero, and customer usage summaries
exclude them. Existing customer billing is unchanged. Per-attempt cost estimates
and exact request-ID statement reconciliation are implemented as described
below; provider invoice verification and spend reservations remain incomplete.
Model SDK retries are disabled on the chat and embedding adapters; the existing
fallback/retry boundary owns dispatch attempts. Tenant denials do not count as
shared provider outages.

Embeddings and general research search also enforce endpoint policy. Search
queries are treated as professional context, not presumed public merely
because a public search service receives them. Embedding cache identities now
include firm, model, dimensions, configured endpoint, region and policy. The
OpenAI embedding destination is explicit rather than inherited accidentally
from chat SDK environment overrides.

Embedding batches, individual native Bedrock embedding calls, and each Parallel
or Serper HTTP attempt use the same receipt table. Cache hits do not dispatch or
create a paid-call receipt. Native Bedrock bodies are closed after consumption.
SDK retries are disabled; explicit search retries recheck policy on every
attempt. Cancellation can leave a synchronous Bedrock request running in its
thread; the attempt remains interrupted with unknown usage, never assumed free.
The unused synchronous embedding API has been removed, including test-only
callers. There is one asynchronous embedding execution path.

On successful search responses, `requests: 1` records an observed request,
not a claim that the vendor charged one credit. Search usage is `request_only`
unless an independently supported token count exists. Embedding usage records
the provider's token count where present. Missing counts remain unknown.
Provider request IDs are retained when supplied by the adapter. Prompts,
queries, snippets and credentials remain absent from accounting receipts.

### Cost estimates and reconciliation

A `pricing` map inside each deployed provider contract maps **exact wire model
or product IDs** to a rate card. Search product IDs are `search:fast` for Parallel
and `search` for Serper. There is no generic or nearest-model pricing fallback.
Each rate card requires a `version`, `source_reference`, `currency: "USD"` and
`usd_per_unit` decimal strings. Supported units are `input_tokens`,
`output_tokens`, `cache_read_tokens`, `cache_write_tokens` and `requests`.
Token rate cards also declare `input_includes_cache`, because provider token
counter conventions differ. Operators must supply rates that cover the actual
deployment, caching terms and workload. New deployed dispatch requires covered
rates and a conservative usage reservation; historical unpriced receipts remain
unresolved rather than being treated as free. No live rates were invented or activated
in this tranche.

The rate card is copied into the receipt before dispatch. Later configuration
changes cannot reprice an existing attempt. Exact decimal arithmetic produces
an **estimate**, never an invoice charge. Missing rate cards, counters, cache
prices or inconsistent counts produce explicit unresolved cost states.

The read-only operator command is:

```sh
python -m scripts.reconcile_provider_usage statement.json \
  --tenant-id FIRM_ID --start 2026-09-01T00:00:00Z --end 2026-10-01T00:00:00Z
```

The supplied JSON uses `schema_version: "provider-statement-v1"`, `tenant_id`,
`currency: "USD"`, `source_reference`, and `lines`. Each line provides `provider`,
`provider_request_id` and an `amount_usd` decimal string. Matching uses only the
specified firm's attempt receipts in the half-open time interval. Duplicate
statement IDs are rejected; duplicate receipts, missing IDs, missing statement
lines, price variances and unmatched external charges are explicit. The command
never edits receipts, allocates aggregate charges to customers, changes billing,
or authenticates the supplied statement. Exit 2 means the comparison is not
fully matched. Access requires an authorized operator's configured database
identity; this is not a new public API or customer dashboard.

### Concurrent provider spending — 7 September 2026

The existing provider-attempt receipt also holds its pre-dispatch reservation.
A short `FOR NO KEY UPDATE` firm lock serializes competing reservations without
conflicting with a caller's tenant foreign-key references. The committed receipt
survives caller rollback and counts against the existing positive daily provider
cap. Settlement releases only reported unused capacity; interrupted/unknown usage
remains reserved across day rollover. Unpriced historical usage blocks new paid
dispatch until its accounting basis is resolved.

Text reservations conservatively use the registered model context/output limits
and all potentially charged cache units. Embedding reservations currently use
UTF-8 input bytes plus per-item framing allowance as a conservative token estimate;
search/licensed-query reservations require request-based rates. These bounds need
provider-specific empirical validation and calibration before hosted acceptance.
They are not a vendor invoice guarantee or a substitute for accurate contracted
rates. Over-reported provider usage must not be described as an enforced physical
vendor-side cap. The real PostgreSQL test proves concurrent admission arithmetic:
12 competing $0.30 requests against $1 capacity admit only three receipts.

CoStar's actual HTTP boundary now uses the same policy/receipt path and stops on
non-success or malformed responses. An error no longer becomes an empty search.
The endpoint and schema still require validation against the licensed contract;
no paid CoStar call or entitlement acceptance occurred locally.

Billing delivery is separate from provider cost. Committed customer UsageEvent
rows hold their pending Stripe delivery; no additional ledger/service was added.
Retries preserve the customer, event identity and timestamp. A row lock serializes
delivery; uncertain events after 23 hours require reconciliation, respecting
[Stripe's minimum 24-hour event-identity window](https://docs.stripe.com/api/billing/meter-event/create).
No live billing event was sent in local verification.

### Model release, pilot scope and rollback

Text-generation and embedding attempts must also pass the model-release check
before their provider receipt is created. Development/test remains exempt;
that exemption is not deployment approval. `MODEL_RELEASE_MANIFEST` points to
an operator-controlled JSON bundle mounted read-only to the application. The
bundle is reread for each attempt; revocation affects subsequent calls, not
work that has already been sent to a provider.

The `model-release-v1` bundle records `release_id`, exact deployed `commit_sha`
(40–64 hexadecimal characters), `environment`, timezone-aware `issued_at` and
`expires_at`, distinct `prepared_by` and `approved_by`, and `models`. Each model
entry binds an exact `provider`, HTTPS `endpoint`, wire `model_id`, approved
`purposes`, and `state` (`approved`, `canary`, or `blocked`). A canary also needs
explicit `pilot_tenant_ids`. It does not sample arbitrary customers. Every
non-pilot call remains subject to the existing fallback chain and every
fallback is checked independently.

Each allowed entry references three evidence files by `kind`, relative `path`
and `sha256`: `cre_evaluation`, `operational_acceptance`, and `provider_assurance`.
They must remain inside the bundle, exist and match their digests. Runtime
authorization preserves the bundle digest, release identity and evidence
digests in the attempt receipt. A changed commit, endpoint, model, purpose,
expired approval or altered evidence blocks dispatch. Tabular cell execution,
document interpretation and model-assisted OCR now have distinct purposes so
approval for one cannot implicitly grant approval for the others.

**Evidence integrity is not evidence validity.** This gate does not compute a
CRE score or authenticate reviewer names. Operators must verify the underlying
assessments, permission, independent review and provider contract, and protect
the bundle through deployment access controls. A fabricated report with a
matching hash does not establish professional competence. No production bundle
or real model approval was created in this tranche. The existing readiness
reports still require permissioned professional evidence.

Before deployment, an operator can validate the exact intended call without
sending data to a model:

```sh
python -m scripts.verify_model_release release.json \
  --tenant-id FIRM_ID --model-id EXACT_WIRE_MODEL --provider PROVIDER \
  --endpoint https://approved.example/v1 --purpose tabular_cell \
  --environment production --commit-sha EXACT_DEPLOYED_COMMIT
```

This command validates only the release bundle. Egress, identity and provider
availability are separate checks. Rollback consists of atomically publishing a
reviewed replacement bundle that blocks/removes the candidate while retaining
an approved incumbent, and selecting that incumbent through existing model
configuration/fallbacks. It does not rewrite historical results or replay
partially completed work. No automatic promotion, traffic controller or second
model router was added. The historical hard-coded “dead provider” redirect map
was removed; outages use the ordinary authorized fallback path.

Still required before calling the model environment complete:

- invoice-backed provider cost verification and reconciliation of unknown
  attempts, including failures without provider request IDs;
- an explicitly bounded system-probe/isolated-parser authorization path
  (absence of firm context must not authorize customer-data egress);
- provider-side contract/residency/retention verification and network egress
  controls, including redirects and indirect credentials/SDK traffic;
- concurrent budget reservations/enforcement across every outbound capability;
- actual model-specific CRE assessment, authenticated operator release approval,
  hosted pilot/rollback exercises and model-readiness integration;
- permissioned, held-out, independently adjudicated professional packages.

No live model promotion, provider experiment or customer-data deployment is
authorized merely by these code changes. They introduce no new product
surface, service, production ownership model or workflow system.

Verification on 5 September 2026 (metering, reconciliation and model release):

**6 September follow-up:** the previously pending PostgreSQL captured-price and
reconciliation test now passes. The isolated 13-case PostgreSQL run also covers
source revocation, live-frame revocation and acceptance racing a correction.
The active development database was not used. This closes the pending local
receipt verification, not invoice authenticity or hosted release acceptance.
Paid runtime-connector calls now stop when budget-policy lookup or reservation
fails; no outage soft-pass remains. Cross-capability durable spending remains
unfinished. Connector renewal/cancellation and old-owner release were proved
against isolated Redis; import commit fencing and resource uniqueness remain.

- Earlier corrected-baseline PostgreSQL run: 17 passed, one dedicated-role test
  unconfigured. A separate new PostgreSQL receipt test passed, proving
  independent commits, cross-firm invisibility and terminal settlement.
- The expanded PostgreSQL test for captured prices and reconciliation is
  implemented but its rerun was refused by the approval service because the
  account usage limit was reached. It remains pending; no alternate database
  or indirect execution was used.
- Metering/reconciliation run: 4,826 passed, 46 skipped, one task-supervision
  guard failure subsequently fixed; its 165-test focused follow-up passed.
- Later full model-release run: 4,851 passed, 46 skipped, one release-test
  failure caused by a circuit breaker left open by another test. A function-
  scoped fixture now resets circuit state around every test. The subsequent
  187-test failure-sequence run passed, including release rollback, provider
  failures, receipts, billing, Assistant execution and document production.
  The entire suite was not rerun after that test-isolation correction.
- The combined dispatch test exercises actual endpoint authorization, model
  release validation and durable receipt creation together against a fake
  transport; it proves revocation prevents a second network dispatch. It does
  not substitute for hosted provider acceptance.
- Repository static checks and compilation passed; targeted type checks passed.
- Default readiness reports still contain zero permissioned cases (two modeled
  Tabular cases and four document fixtures). Their `production_ready` remains
  false; static readiness checks do not represent new document execution.
- No live external provider contract, model rollout, permissioned professional
  corpus or customer-data release was validated by this tranche.

The SDK inspection and official data-controls documentation informed the
endpoint/routing checks and the distinction between configuration and verified
provider commitments. In particular, provider-side retention and residency
requirements remain external verification: [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data).

Embedding counters were checked against the [official embedding response
contract](https://developers.openai.com/api/reference/python/resources/embeddings/methods/create).
The implementation records reported usage and does not infer token counts from
document length or the number of vectors.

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
