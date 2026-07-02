# Multi-Region Deployment Playbook

> **STATUS: NEVER SHIPPED / RETIRED (historical).** This was a Phase 8 Extension
> Wave 10 aspiration on the old GCP stack. The data-residency / data-sovereignty
> modules it depends on (the Wave 6.2 `data_residency_zone` schema, the
> region-routing middleware, the region env vars below) were removed or never
> built, and Cyrenza's infrastructure has since moved to AWS. Nothing in this
> document describes a live capability — keep it only as a record of the retired
> design.

**Phase 8 Extension Wave 10** — closed the "your data stays in the EU"
architectural gap (proposed, never shipped).

This playbook covers standing up a regional Cyrenza deployment (EU,
APAC, etc.) so that a tenant pinned to that region's
`data_residency_zone` (Wave 6.2 schema) is served exclusively from
within-region infrastructure: Cloud Run, Postgres, Weaviate, GCS,
LLM inference, embeddings.

---

## When to stand up a regional deployment

Stand up a new region when ANY of the following is true for a
prospect or anchor customer:

1. **Regulatory residency requirement** — UK ICO / EU DPA / APAC
   regulator demand on-soil data processing for personal data.
2. **Customer contractual requirement** — anchor LOI or DPA
   includes "EU data residency" / "no data leaves the UK" as a
   non-negotiable.
3. **Latency requirement** — primary user base is > 100ms RTT from
   us-east-1 and the customer can't tolerate the round-trip cost.
4. **Inference VPC requirement** — Wave 6.5 BYO-VPC LLM inference
   (`tenant_provider_override`) covers chat completions but
   embeddings still flow through the platform default path; for
   strict-residency customers, both inference + embeddings must
   stay in-region.

A new region typically pays for itself when 3+ anchor customers
in that region are signed; 1-2 customers can pilot via
single-tenant deployment.

---

## Architecture overview

```
                    ┌─────────────────────────────────┐
                    │  api.cyrenza.com (DNS routing)  │
                    └──────────────┬──────────────────┘
                                   │
            ┌──────────────────────┼──────────────────────┐
            │                      │                      │
  ┌─────────▼──────────┐ ┌─────────▼──────────┐ ┌────────▼──────────┐
  │ us.api.cyrenza.com │ │ eu.api.cyrenza.com │ │apac.api.cyrenza.com│
  │  CYRENZA_REGION=   │ │  CYRENZA_REGION=   │ │  CYRENZA_REGION=  │
  │  us-east-1         │ │  eu-west-1         │ │  ap-southeast-1   │
  ├────────────────────┤ ├────────────────────┤ ├───────────────────┤
  │ Cloud Run × 2      │ │ Cloud Run × 2      │ │ Cloud Run × 2     │
  │ (api + worker)     │ │ (api + worker)     │ │ (api + worker)    │
  │ Postgres us-east-1 │ │ Postgres eu-west-1 │ │ Postgres ap-se-1  │
  │ Weaviate us-east-1 │ │ Weaviate eu-west-1 │ │ Weaviate ap-se-1  │
  │ GCS us-east-1      │ │ GCS eu-west-1      │ │ GCS ap-southeast-1│
  │ Redis us-east-1    │ │ Redis eu-west-1    │ │ Redis ap-se-1     │
  └────────────────────┘ └────────────────────┘ └───────────────────┘
            │                      │                      │
            │                      │                      │
        OpenAI                Azure OpenAI            Azure OpenAI
       us-east-1            Sweden Central          Australia East
       (default)             (per-tenant             (per-tenant
                              override)               override)
```

**Routing principle**: each tenant has a single home region
(`tenants.data_residency_zone` from Wave 6.2 migration 068). A
request sent to the wrong region's URL is rejected with HTTP 421
or redirected with HTTP 307 by the
`RegionRoutingMiddleware` (see below).

**Storage isolation principle**: each region's deployment uses
region-pinned storage. There is NO cross-region replication of
customer data. A tenant in eu-west-1 has its Postgres rows,
Weaviate vectors, GCS files, and LLM inference all in eu-west-1.

---

## Standing up a new region — concrete steps

These steps assume GCP Cloud Run as the deployment target. AWS
equivalents in parentheses.

### Step 1 — Provision regional infrastructure (1 day)

```bash
REGION=eu-west1   # or eu-west2, ap-southeast1, ap-northeast1, etc.

# Postgres (Cloud SQL, regional HA)
gcloud sql instances create cyrenza-${REGION} \
  --database-version=POSTGRES_15 \
  --region=${REGION} \
  --tier=db-custom-4-16384 \
  --availability-type=REGIONAL \
  --network=projects/cyrenza-prod/global/networks/default \
  --no-assign-ip   # Private IP only

gcloud sql databases create cyrenza --instance=cyrenza-${REGION}
gcloud sql users create cyrenza_app --instance=cyrenza-${REGION} \
  --password=$(openssl rand -base64 32)

# GCS bucket (regional, customer-managed encryption key)
gcloud storage buckets create gs://cyrenza-vault-${REGION} \
  --location=${REGION} \
  --uniform-bucket-level-access \
  --default-encryption-key=projects/cyrenza-prod/locations/${REGION}/keyRings/cyrenza/cryptoKeys/vault

# Weaviate (deploy on Cloud Run or GKE in the same region)
# Reference: docs/operations/weaviate_regional_deploy.md

# Redis (Memorystore, regional)
gcloud redis instances create cyrenza-${REGION} \
  --region=${REGION} \
  --size=1 \
  --tier=STANDARD_HA \
  --redis-version=redis_7_0 \
  --network=projects/cyrenza-prod/global/networks/default \
  --connect-mode=PRIVATE_SERVICE_ACCESS
```

### Step 2 — Deploy Cyrenza Cloud Run services (1 day)

```bash
# API service (request path)
gcloud run deploy cyrenza-api-${REGION} \
  --image=gcr.io/cyrenza-prod/cyrenza:${VERSION_TAG} \
  --region=${REGION} \
  --platform=managed \
  --vpc-connector=projects/cyrenza-prod/locations/${REGION}/connectors/cyrenza \
  --vpc-egress=private-ranges-only \
  --set-env-vars="ENTRYPOINT_MODE=api,CYRENZA_REGION=${REGION/-/_/}" \
  --set-secrets="DATABASE_URL=database-url-${REGION}:latest,..." \
  --min-instances=2 \
  --max-instances=20 \
  --memory=4Gi \
  --cpu=2

# Worker service (background tasks, scheduler, eval)
gcloud run deploy cyrenza-worker-${REGION} \
  --image=gcr.io/cyrenza-prod/cyrenza:${VERSION_TAG} \
  --region=${REGION} \
  --no-allow-unauthenticated \
  --set-env-vars="ENTRYPOINT_MODE=worker,CYRENZA_REGION=${REGION/-/_/}" \
  --min-instances=1 \
  --max-instances=5
```

**Key env vars per region:**

| Env var | Purpose |
|---|---|
| CYRENZA_REGION (proposed, not implemented) | This deployment's region (e.g. `eu-west-1`). Would drive a region-routing middleware's rejection / redirect of cross-region requests. |
| CYRENZA_REGION_ROUTING_MODE (proposed, not implemented) | `redirect` (307 to correct URL) or `reject` (421 + JSON body). Federal / strict-residency: use `reject`. |
| CYRENZA_REGION_URL_PATTERN (proposed, not implemented) | URL pattern with `{region_short}` substitution, e.g. `https://{region_short}.api.cyrenza.com` resolving to `us` / `eu` / `apac`. |
| `DATABASE_URL` | Region-pinned Postgres |
| `WEAVIATE_URL` | Region-pinned Weaviate |
| `GCS_BUCKET` | Region-pinned bucket |
| `REDIS_URL` | Region-pinned Memorystore |
| `OPENAI_API_KEY` | Optional — only used as fallback if no tenant has an `embedding_endpoint_url` override (Wave 10.3) |

### Step 3 — Run Alembic migrations (5 min)

```bash
gcloud run jobs create cyrenza-migrate-${REGION} \
  --image=gcr.io/cyrenza-prod/cyrenza:${VERSION_TAG} \
  --region=${REGION} \
  --command="alembic" \
  --args="upgrade,head" \
  --set-env-vars="DATABASE_URL=...${REGION}..."

gcloud run jobs execute cyrenza-migrate-${REGION} --region=${REGION} --wait
```

### Step 4 — Configure DNS (1 hour)

```
A     us.api.cyrenza.com    → Cloud Run us-east1 LB
A     eu.api.cyrenza.com    → Cloud Run eu-west1 LB
A     apac.api.cyrenza.com  → Cloud Run ap-southeast1 LB
A     api.cyrenza.com       → Cloud Run us-east1 LB (default)
```

`api.cyrenza.com` retains the historical default (us-east-1) so
existing customers (whose `data_residency_zone='us-east-1'`)
continue working unchanged. New customers get a region-aware URL
during onboarding.

### Step 5 — Configure tenant region pin (per customer, 5 min)

```sql
-- For an EU anchor customer:
UPDATE tenants
SET
  data_residency_zone = 'eu-west-1',
  default_region = 'eu-west-1',
  preferred_jurisdictions = '["EU:DE"]'::jsonb,
  default_currency = 'EUR'
WHERE id = '<tenant-uuid>';
```

Once set, the `RegionRoutingMiddleware` enforces that this
tenant's requests only proceed on the EU deployment. A request to
`us.api.cyrenza.com` returns 307 → `https://eu.api.cyrenza.com/...`
(or 421 if strict mode).

### Step 6 — Configure embedding override (per customer, 5 min)

For strict-residency customers — Wave 10.3:

```sql
UPDATE tenants
SET provider_override_config = '{
  "provider": "azure_openai",
  "endpoint_url": "https://contoso-eu.openai.azure.com/",
  "credential_ref": "env://AZURE_OPENAI_KEY_TENANT_<id>",
  "embedding_endpoint_url": "https://contoso-eu.openai.azure.com/openai/deployments/text-embedding-3-small",
  "embedding_credential_ref": "env://AZURE_OPENAI_EMBED_KEY_TENANT_<id>",
  "embedding_model_id": "text-embedding-3-small",
  "embedding_dimensions": 1536,
  "fallback_to_shared": false,
  "enabled": true,
  "notes": "EU residency — Azure OpenAI Sweden Central, rotated quarterly"
}'::jsonb
WHERE id = '<tenant-uuid>';
```

Without `embedding_endpoint_url`, vault chunks would still embed
through the platform-default OpenAI us-east-1 — a residency
violation. The override pins embeddings to in-region Azure OpenAI.

---

## Verification gates

Before claiming "your data stays in the EU" to a customer, verify:

| Test | How |
|---|---|
| Routing — wrong region returns 307/421 | `curl -H "X-Tenant-ID: <eu-tenant-id>" https://us.api.cyrenza.com/v1/conversations` → expect 307 to `eu.api.cyrenza.com` (or 421 if reject mode) |
| Tenant request flows through EU deployment | Request to `https://eu.api.cyrenza.com/v1/chat/completions` → check Cloud Run logs in eu-west1, confirm structured log line `region=eu-west-1`, `tenant_id=<eu-tenant>` |
| Postgres queries hit eu Cloud SQL | Check Postgres connection string in Cloud Run env; verify `gcloud sql instances describe cyrenza-eu-west1 --format='value(region)'` |
| Vault file uploads land in EU GCS | Upload a file → check `gs://cyrenza-vault-eu-west1/<tenant>/<file>` exists |
| Embeddings flow through Azure OpenAI EU | Check structured log line `provider=azure_openai`, `endpoint=https://...azure.com/...`; trace network egress via VPC flow logs |
| LLM inference flows through tenant's chosen provider | `tenant_provider_override.endpoint_url` is honored; verify via OpenAI / Anthropic / Azure dashboards (request volume increment) |
| GDPR DSAR + erasure work region-locally | Submit Article 17 erasure request; verify cascade deletes Postgres + Weaviate + GCS rows in eu-west1 only |
| Audit trail names the right legal basis | Check `activity_log` row has `details.legal_basis='Article 17 GDPR'` (Wave 6.9 jurisdiction labeling) |

---

## Cost estimate per region

| Component | Monthly cost (USD) |
|---|---|
| Cloud Run (api + worker, modest traffic) | $400-800 |
| Cloud SQL (db-custom-4-16384, regional HA) | $600-900 |
| Memorystore Redis (1GB STANDARD_HA) | $80-150 |
| Weaviate (Cloud Run / GKE) | $300-600 |
| GCS (1TB storage + egress) | $50-150 |
| KMS (per-region key) | $1-3 |
| Embedding overrides via Azure OpenAI EU | per-tenant (~$50-500/mo per 100k chunks) |
| **Total per region (excl. embeddings)** | **$1,400-2,600/mo** |

EU + APAC + US baseline: ~$5,000-8,000/mo. Each region typically
needs 3+ paying anchors to break even on infra alone (excluding
operational + advisor costs).

---

## What this extension does NOT do

- Does NOT enable cross-region tenant migration (tenant moves
  region = manual export + re-ingest; that's a separate playbook).
- Does NOT do dynamic geo-routing based on user IP — every tenant
  has a single fixed home region.
- Does NOT replicate audit logs across regions (each region has
  its own audit trail; cross-region forensic analysis requires
  central aggregation in a separate observability layer).
- Does NOT do failover between regions — each region is
  independent. A region outage means tenants pinned to that
  region cannot serve until the region recovers. For HA-critical
  customers, recommend multi-tenant strategy with primary +
  secondary tenant pin.

---

## Strategic implication

After Wave 10 ships across all three regions (us / eu / apac), the
founder can defensibly say to any non-US customer:

> "Your tenant is pinned to `eu-west-1`. Every component of your
> data path — Postgres, Weaviate, GCS, Redis, LLM inference,
> embeddings — runs exclusively in EU infrastructure. Cross-region
> requests are rejected at the platform-routing layer; there is no
> path by which your data leaks to us-east-1. Right-to-erasure
> requests cascade across all of these in-region. The audit log
> stamps the applicable framework (GDPR Article 17 / UK GDPR /
> LGPD / etc. per Wave 6.9) on every record."

That claim is what unblocks UK / EU / APAC anchor customers.
