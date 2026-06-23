# Bring Your Own VPC Inference

**Status:** scaffolding shipped (T-AE Phase 0 P0.5 + Phase 1 P1.6).
Full runtime routing is a final per-customer wire-up.
**Audience:** regulated-industry buyers whose InfoSec / compliance /
GRC teams cannot authorize SaaS LLM inference.

---

## Who this is for

If any of the following applies to you, you cannot use Cyrenza's
shared LLM chain (Anthropic / OpenAI / Google) and you need to
point Cyrenza at your own inference endpoint:

- You are a **federal / public-sector** buyer bound by FedRAMP
  moderate or above — shared SaaS inference is out.
- You are a **top-5 US law firm** or equivalent EU magic-circle
  firm with an ethics committee that disallows third-party model
  inference on client work.
- You are a **central-bank-adjacent finance** or systemically-
  important-institution buyer where MNPI-class data cannot
  traverse third-party inference.
- You are a **regulated insurer** in a state / country with strict
  data residency (California CPRA, New York SHIELD, EU GDPR under
  a contested adequacy decision) and your legal team will not
  approve cross-border SaaS inference.

For every other buyer: don't use this. The shared chain is
faster, cheaper, and has better model availability.

## What you get

A tenant-level override that points Cyrenza at an inference
endpoint **you** own. Cyrenza:

- Routes the **primary** attempt of every model call through your
  endpoint.
- Uses your API key, stored in your secret manager (Cyrenza never
  sees the raw value — only a resolver reference like
  `vault://path/to/key` or `gsm://project/llm-api-key`).
- Optionally falls back to the shared chain on endpoint failure
  (you choose — regulated buyers typically disable fallback).

What changes for Cyrenza: a single client construction step before
the stream call. Everything else — the agent system, the tool
pipeline, the artifact synthesis, the four-marker provenance, the
reviewer architecture — is unchanged. Cyrenza is an orchestration
platform; the inference endpoint is pluggable.

## Supported deployments

| Provider kind | Endpoint example | Notes |
|---|---|---|
| `azure_openai` | `https://your-tenant.openai.azure.com` | Azure OpenAI in your subscription / VNet. API version pinned to `2024-10-01-preview`. |
| `anthropic_bedrock` | `https://bedrock-runtime.us-east-1.amazonaws.com` | Claude models via AWS Bedrock in your account / GovCloud. Per-deployment region wiring required. |
| `vertex_ai` | `https://us-central1-aiplatform.googleapis.com` | Claude / Gemini via GCP Vertex AI in your project. Per-deployment project wiring required. |
| `openai` | (default OpenAI endpoint) | BYO-key without custom endpoint. Still cloud SaaS — typically only useful when your contract with OpenAI has terms Cyrenza's default agreement doesn't cover. |
| `anthropic` | (default Anthropic endpoint) | Same as above — BYO-key for contractual reasons, not residency. |
| `custom_openai_compat` | `https://llm.internal.your-company.com/v1` | Any OpenAI-compatible endpoint — on-prem Llama / Mistral / DeepSeek behind vLLM, TGI, or OpenRouter. |

## Configuration

The tenant's InfoSec team provisions:

1. **An inference endpoint** in their VPC / account / project /
   on-prem cluster.
2. **An API key** for the endpoint, stored in a secret manager
   the Cyrenza deployment can read (HashiCorp Vault / Google Secret
   Manager / environment variable / Cyrenza's internal secret
   store).
3. **A `credential_ref`** string pointing at that secret:
   `vault://secret/data/tenants/acme#llm_key` or
   `gsm://cyrenza-prod/acme_llm_key` or
   `env://ACME_AZURE_OPENAI_KEY`.

Cyrenza's admin team then writes the override via the
`/v1/admin/tenants/{tenant_id}/provider-override` endpoint:

```bash
curl -X PUT https://api.cyrenza.com/v1/admin/tenants/acme/provider-override \
  -H "Authorization: Bearer <admin-jwt>" \
  -H "Content-Type: application/json" \
  -d '{
    "override": {
      "provider": "azure_openai",
      "endpoint_url": "https://acme-prod.openai.azure.com",
      "credential_ref": "vault://secret/data/tenants/acme#llm_key",
      "model_id_map": {
        "claude-opus-4-6": "gpt-5.4-turbo",
        "claude-sonnet-4-6": "gpt-5.4"
      },
      "fallback_to_shared": false,
      "enabled": true,
      "notes": "Acme production Azure OpenAI in eastus2; rotated quarterly; contact compliance@acme.example"
    }
  }'
```

Read-back (admin-UI view):

```bash
curl https://api.cyrenza.com/v1/admin/tenants/acme/provider-override \
  -H "Authorization: Bearer <admin-jwt>"
```

Clear (revert to shared chain):

```bash
curl -X DELETE https://api.cyrenza.com/v1/admin/tenants/acme/provider-override \
  -H "Authorization: Bearer <admin-jwt>"
```

## The `model_id_map`

When your override substitutes a different family of model than
Cyrenza expects (e.g. GPT-5.4 for Claude Opus 4.6), the map
translates at call time. Cyrenza's agents reference **capability
tiers** (`basic` / `standard` / `advanced` / `expert` / `frontier`)
that resolve to Claude model IDs by default; your map replaces the
model ID without the agents knowing.

If you're running the same family (Azure OpenAI for OpenAI, or
Anthropic Bedrock for Anthropic), you can leave the map empty —
the model IDs typically match.

## The `fallback_to_shared` contract

- **`false` (default, recommended for regulated customers):** if
  your endpoint fails, the request **errors** rather than leaking
  to the shared chain. No inference ever happens outside your
  boundary.
- **`true`:** if your endpoint fails, Cyrenza falls back to the
  shared Anthropic / OpenAI / Google chain. Useful when
  availability matters more than strict inference residency — e.g.
  non-regulated workloads on an override you've set up primarily
  for cost control.

## The `credential_ref` contract

The `credential_ref` MUST use a recognised resolver scheme:

| Scheme | Resolver | Status |
|---|---|---|
| `env://VARNAME` | `os.environ[VARNAME]` | Shipping — works everywhere. |
| `vault://path#field` | HashiCorp Vault KV | Scaffolded; needs your Vault-client wiring. |
| `gsm://project/secret` | Google Secret Manager | Scaffolded; needs the SM client wiring. |
| `secret://id` | Platform-internal secret store | Scaffolded; bring your own. |

Raw secret values (`sk-ant-...`, `sk-proj-...`) are **rejected at
validation time**. Secrets never land in the `provider_override_config`
JSONB column — that column is auditable by tenant admins and
shouldn't carry API keys.

To enable a resolver that isn't shipping yet, extend
`cyrenza.llm.tenant_provider_override.resolve_credential` in your
Cyrenza fork / deployment with the appropriate client call and a
test.

## What happens at request time

When a logged-in user of a tenant with an active override triggers
an LLM call:

1. The request handler resolves the tenant's override (one DB
   lookup, result cached in request context).
2. Cyrenza constructs a **tenant-specific client** from the
   override config — this calls `resolve_credential` on the
   `credential_ref`, then instantiates the appropriate SDK class
   (`AsyncAzureOpenAI`, `AsyncAnthropic`, `AsyncOpenAI` with a
   custom `base_url`, etc.).
3. The first `stream` attempt uses the tenant-specific client.
4. On failure AND `fallback_to_shared=true`: Cyrenza falls through
   to the platform's normal Anthropic → OpenAI → Google chain.
5. On failure AND `fallback_to_shared=false`: the request errors
   with the override's failure cause. Audit log carries the
   tenant_id + endpoint + failure class.

All four-marker provenance, reviewer, workflow, and artifact
infrastructure is downstream of the stream call, so it works
identically whether the response came from your endpoint or the
shared chain.

## Observability

Every override-routed call emits the same metrics as a shared
call, tagged with `cyrenza.active_provider="tenant_override"`:

- `cyrenza_llm_request_total{active_provider, outcome, tenant_id}`
- `cyrenza_llm_request_duration_seconds`
- `cyrenza_llm_token_usage`

Admin UI: `/v1/admin/metrics/overview` carries the per-tenant
split between override-routed and shared-routed calls so you can
confirm the override is actually catching traffic.

## Security posture

- **Credentials never land on disk unencrypted.** The DB column is
  JSONB with a resolver reference; Cyrenza resolves it at call
  time, uses the resolved value in-memory, never writes it.
- **Override lookups are tenant-scoped.** Cross-tenant queries
  return 404 (not the override — that would leak its existence).
- **RLS policies apply.** A user reading an override row via
  `/admin/...` must be an admin of that tenant; other users can
  never see it.
- **Audit events.** Every override CRUD writes an
  `ActivityLogRow` with `action="provider_override_{created,updated,
  cleared}"`.

## Rollout model

Because the override adds a single dependency (your inference
endpoint), a phased rollout looks like:

1. **Week 0:** InfoSec signs off; you provision endpoint +
   credential. Cyrenza writes the override with `enabled=false`.
2. **Week 0-1:** Cyrenza's admin UI shows the resolved default
   reason (why the override is inactive). Smoke-test your endpoint
   independently.
3. **Week 1:** Flip `enabled=true`. A single small user group
   starts routing through your endpoint. Watch the
   `active_provider` metric split + error rate.
4. **Week 2+:** Roll the flag out tenant-wide. Monitor the same
   metrics.
5. **Rollback:** single PATCH to `enabled=false`. No data migration,
   no cache invalidation.

## FAQ

**Q: Does the override apply to background jobs too?**
Yes — scheduler / watcher / eval / ingest runs all go through the
same `stream_with_fallback` machinery, so they all honour the
tenant's override.

**Q: What about embeddings?**
The override here is inference-only. Embeddings run on OpenAI's
`text-embedding-3-small` by default. Add a separate
`embedding_override` on TenantRow if you need VPC-locked
embeddings — the schema is prepared but the runtime path isn't
wired yet. File a request if you need this before we ship it.

**Q: What about my custom model?**
If it speaks the OpenAI chat-completions API, use
`custom_openai_compat`. If it speaks the Anthropic messages API,
ask us — we'll wire it as a new provider kind (one-commit change).

**Q: Can I have different overrides per workspace?**
Not today — overrides are tenant-level. Workspace-level overrides
would require a more invasive change; open a request if this
blocks a deal.

**Q: What happens on the rare occasion an agent calls a tool that
needs the shared chain (e.g. web_search → Parallel AI)?**
Web search, RAG embeddings, and a small number of utility paths
do **not** go through `stream_with_fallback` — they use the
shared chain by design (Parallel AI / Serper / OpenAI embeddings).
If your compliance posture forbids those, disable those tools in
the tenant's agent YAMLs. The rest of the platform continues to
work.

---

## Changelog

- **2026-04 (T-AE P1.6):** Initial customer-facing documentation.
  Client-construction helper (`build_provider_client_from_override`)
  shipped alongside the `resolve_credential` scaffold.
- **2026-04 (T-AE P0.5):** `TenantProviderOverride` pydantic
  contract, `provider_override_config` JSONB column (migration
  064), admin CRUD endpoints (`/v1/admin/tenants/{id}/provider-override`).
