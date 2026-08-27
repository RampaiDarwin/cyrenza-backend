# Runbook — Amazon Bedrock model access + quota (Cyrenza)

**Date:** 2026-06-20
**Owner:** founder / infra
**Context:** the charter pins all inference on Bedrock ([`../architecture/infrastructure_charter.md`](../architecture/infrastructure_charter.md)).
This runbook is the path to get Claude + embeddings live on Bedrock in **us-east-1** and to size quota — written after a cold quota request to AWS went silent.

> **Historical provider runbook:** Current provider configuration and deployment
> state must be verified before following it. Do not reuse the external company
> descriptions below; current company and claim authority is
> [`../strategy/cyrenza_company_decisions_2026-08-24.md`](../strategy/cyrenza_company_decisions_2026-08-24.md).

---

## Why the earlier request went silent (the uncomfortable truth)

Straight from the Bedrock quota docs: *"Due to overwhelming demand, priority will be given to
customers who generate traffic that consumes their existing quota allocation. Your request might be
denied if you don't meet this condition."* Cyrenza is pre-traffic on Bedrock, so a **cold quota
increase is designed to be deprioritized/denied.** The order is backwards: you build on the default
quota, generate traffic that saturates it, *then* the increase request has the evidence AWS wants —
**or** you route a business-justified request through the AWS Activate / Startups channel, which can
expedite a pre-traffic startup. The cold Service Quotas form from a zero-traffic account is the one
that gets ignored.

Two more corrections:
- It's **Service Quotas**, not a generic Support case. Service Quotas is free on any support plan
  (a Basic-plan account can file). If a cold *Support Center* case was opened instead, it likely
  landed in the wrong queue. (After you file the Service Quotas request, AWS support reaches out to
  bundle the related quotas — that secondary contact is the only "support case" in the flow.)
- **Model access ≠ quota.** They are different gates. Access is fast; quota is the ceiling on top.

Sources (read 2026-06-20): Bedrock → Quotas, Quotas for the bedrock-runtime endpoint, Request an
increase, Request access to models (docs.aws.amazon.com/bedrock/latest/userguide/).

---

## Step 0 — verify MODEL ACCESS first (this may be the real blocker)

Claude on Bedrock is enabled **by default in all commercial regions** once these three are true.
Access is granted *immediately* — if it's not done you get `AccessDeniedException`, which is easy to
mistake for "quota."

1. **AWS Marketplace IAM permissions** on the role: `aws-marketplace:Subscribe`,
   `aws-marketplace:Unsubscribe`, `aws-marketplace:ViewSubscriptions`.
2. **Valid payment method** on the account (Marketplace purchases).
3. **Anthropic First-Time-Use (FTU) form** — required once per account (or once at the org
   management account, inherited org-wide). It asks for a use-case description + a URL
   (`cyrenza.com` works). Submit it in the Bedrock console (select an Anthropic model from the
   catalog) or via the `PutUseCaseForModelAccess` API. Access is granted on submission.

**Verify (us-east-1):**
```bash
# Anthropic models visible to the account?
aws bedrock list-foundation-models --region us-east-1 --by-provider anthropic \
  --query 'modelSummaries[].modelId'

# Smoke an actual invoke (use the exact id / cross-region inference profile from the
# console catalog — newest Claude models are invoked via a "us." inference profile).
aws bedrock-runtime converse --region us-east-1 \
  --model-id <us.anthropic.claude-...-from-catalog> \
  --messages '[{"role":"user","content":[{"text":"ping"}]}]'
```
If the converse returns text → access is done; the only remaining question is quota. If it returns
`AccessDeniedException` → fix the three prerequisites above first; that was probably the real stall.

---

## Path A (recommended now) — Activate / Startups BD expedite email

The pre-traffic path that actually works. Send to the AWS Activate / Startups BD contact (or open
via the Activate console). Fill the bracketed bits.

> **Subject:** AWS Activate startup — Bedrock access + quota right-sizing for CRE AI pilot (Cyrenza)
>
> Hi [contact],
>
> Cyrenza (AWS Activate member, account [ACCOUNT_ID]) is building an AI platform for commercial real
> estate — a verification/trust layer for the deal desk. Architecture is all-AWS: a single FastAPI
> service on Fargate, **all model inference on Amazon Bedrock**, inside a VPC, Terraform-managed.
>
> We're moving from build into design-partner pilots and want our Bedrock setup right before we put
> live deal-desk traffic on it. Two asks:
>
> 1. **Model access** — please confirm Anthropic Claude (Opus 4.8 + a Sonnet tier) is fully enabled
>    in **us-east-1**. We've submitted the First-Time-Use form and have the Marketplace IAM
>    permissions + a valid payment method; flag anything missing.
>
> 2. **Quota** — our pilot workload includes **batch document processing that bursts to high
>    concurrency** (parallel extraction across a deal's document set), plus streaming agent turns and
>    artifact synthesis, so we expect short TPM spikes well above a new-account default. Could you
>    help right-size and **expedite a bedrock-runtime quota increase** for the pilot, in us-east-1,
>    for: Claude Opus 4.8 (synthesis / high-stakes reasoning), Claude Sonnet [tier] (primary agent +
>    batch extraction), and Titan / Cohere embeddings (vault ingestion + RAG)?
>
> Happy to share our projected concurrency + token profile and pilot timeline — we'd rather size
> this with your guidance than file cold and get deprioritized.
>
> Thanks, [name], [title], Cyrenza · cyrenza.com · AWS account [ACCOUNT_ID]

---

## Path B — Service Quotas self-serve (the mechanism)

Use when you have traffic saturating the default, or alongside Path A.

1. Service Quotas console → **Amazon Bedrock** → us-east-1.
2. First read the **current default** for each quota below (they vary by account/region; new accounts
   get reduced values). Request a target that's a defensible multiple of the default tied to the
   pilot, not a round huge number.
3. Request the **"Cross-Region InvokeModel tokens per minute"** quota for the model — after you file
   that one, AWS support offers to raise the related two (on-demand TPM + tokens-per-day) together.
4. Check the model isn't *Legacy/Deprecated* first (no increases granted for retiring models).

**Quotas to request (us-east-1), with the pilot justification:**

| Model | Quota (per model, per region) | Why / sizing note |
|---|---|---|
| Claude **Opus 4.8** | Cross-Region InvokeModel TPM (→ bundles on-demand TPM + TPD) | Artifact synthesis: token-heavy outputs (memos/models) with reviewer + retry = 2–3× per artifact. Lower concurrency than Sonnet but large per-call. Start ~200–400K TPM. Note: Opus 4.7/4.8 have **no RPM quota** — token-based only. |
| Claude **Sonnet** [tier] | Cross-Region InvokeModel TPM (+ RPM if the model has one) | Primary agent turns + **batch extraction** (the burst driver: parallel extraction across a deal's docs, up to ~100 concurrent). This is the spike. Start ~0.75–1M TPM; confirm against the live default. |
| **Titan / Cohere** embeddings | InvokeModel RPM + TPM | Vault ingestion + RAG queries: high request count, low tokens each. Defaults are usually generous; bump **RPM** if batch ingestion throttles. |

**Justification text to paste into the Service Quotas request (use-case field):**
> Cyrenza is an AWS Activate startup running an all-Bedrock CRE AI platform (FastAPI on Fargate, VPC,
> us-east-1). Workload: streaming agent turns + artifact synthesis + batch document extraction that
> bursts to high concurrency across a deal's document set. Requesting a runtime TPM increase for
> [model] in us-east-1 to support design-partner pilots without 429 throttling during batch runs.
> Projected steady-state [X] TPM with [N]-concurrent batch bursts to ~[Y] TPM.

---

## Notes

- **Routing is NOT blocked on any of this.** Routing embeddings + the LLM tiebreak are tiny and run
  on gemini/OpenAI today; the routing re-measure does not need Bedrock quota. Keep them decoupled.
- **Alternative — Claude Platform on AWS** (GA): Anthropic's native platform through your AWS account
  (IAM auth + Marketplace billing). Fewer quota hoops, but data is processed *outside* the AWS
  security boundary — so for the charter's VPC / data-residency posture, **Bedrock is the right call**
  and this is only a fallback for non-residency-sensitive work.
- Throttling at scale: handle `429 ThrottlingException` with backoff synced to the 60-second quota
  refresh; `503` with exponential backoff. (Bedrock scale/reliability guidance.)
- Fill the bracketed account ID / contact / target numbers before sending. Confirm the live default
  quotas in the console before naming targets.

---

## STATUS (2026-06-22) — creds fixed; throttled at an account-level cap, NOT the quota form

- **Bedrock invocation WORKS.** New IAM access key configured (`aws configure`, region us-east-1;
  user `BedrockAPIKey-lcqj`, account `399827112442`). `aws sts get-caller-identity` succeeds;
  `aws bedrock list-foundation-models --by-provider anthropic` lists Claude (Sonnet 4.6, Opus 4.6,
  Haiku 4.5, …); a `converse` to `us.anthropic.claude-sonnet-4-6` REACHES the model. `boto3` +
  `anthropic.AsyncAnthropicBedrock` import cleanly. So the dead key + wrong region (`eu-north-1`)
  were the setup bug — now fixed. (Darwin was right: setup error, not a support case.)
- **The remaining blocker is an account-level token cap, not Service Quotas.** Every invoke throttles
  with `ThrottlingException: Too many tokens per day`. Service Quotas shows a phantom TPM default of
  6,000,000 (the adjustable form forces a target >6M) while runtime behaves as 0, and `tokens-per-day`
  is **non-adjustable** and effectively 0. A normally-activated account derives TPD from TPM; TPD=0
  on a non-adjustable quota = **account activation / payment-method verification**, not a number you
  raise on the form.
- **Model notes for the flip:** newest models are inference-profile-only — use `us.anthropic.*` ids
  (the base `anthropic.claude-sonnet-4-6` throws `ValidationException: on-demand not supported`).
  the Bedrock-native claude-opus-4-8 id is `AccessDenied` for this account (it is not a
  Cyrenza registry tier); `claude-opus-4-6` IS available (the expert/synthesis tier).
- **Root cause (investigated 2026-06-22, console):** a **new-account activation/verification window** —
  IAM users created 13–14 Jun 2026 (~8–9 days old); AWS commonly caps Bedrock inference quotas at 0
  (incl. the non-adjustable per-day quotas) until a new account is fully activated. Ruled OUT: payment
  method (a valid default Visa …1509 exp 05/2031 is on file, billed via AWS South Africa — NOT a
  no-card/credits-only situation), and pending model agreements (Model-access page retired; calls
  reach the model = access fine). **One incomplete-billing gap that can keep an account in limbo:**
  Payment preferences shows **"No currency selected"** + empty billing-contact email on a non-USD (ZA)
  account.
- **Resolution path, in order:** (1) **complete the billing profile** — Billing → Payment preferences →
  set payment currency (match the account/card) + add a contact email; an incomplete billing setup can
  hold activation. (2) submit the adjustable 12,000,000 TPM request (right lever, free; won't fix TPD=0
  but removes a variable). (3) **give activation a few days** — new-account caps often lift
  automatically after first valid usage + a complete profile. (4) if per-day is still 0 after the
  profile is complete and a few days pass, open ONE targeted AWS Support case — framed as *"account not
  fully activated for Bedrock; inference quotas showing 0"* (a backend activation question, NOT a
  generic quota increase).
- **DONE (2026-06-22):** billing profile completed (currency **ZAR**, contact **darwin@cyrenza.com**,
  Visa …1509 default); **12,000,000 TPM** submitted on Sonnet 4.6 cross-region (quota **L-15B8E632**,
  **support case 178214846400853**). Everything in our control is resolved; now **waiting on the
  new-account activation window** to lift the TPD=0 cap (give it a few days; if still 0, the targeted
  activation support case above). The backend flip is staged + verified (recipe above) — apply it the
  hour the cap clears, then run `scripts/verify_firm_compounding.py` on Bedrock.

## Flip the backend to Bedrock — verified PURE-ENV recipe (no code change)

Verified in-process 2026-06-22: with `LOCAL_MODEL` unset + `ANTHROPIC_TRANSPORT=bedrock`, every Claude
tier resolves to the `claude-sonnet-4-6` family on the `anthropic` provider, which `AsyncAnthropicBedrock`
serves via `BEDROCK_MODEL_ID`. The old "remove `_DEAD_PROVIDER_REDIRECT`" step is STALE — the Bedrock
branch (`cyrenza/llm/registry.py:391`) returns *before* the redirect, so the redirect is already
bypassed; the ONLY thing that preempts the Bedrock branch is the `LOCAL_MODEL` (Azure/DeepSeek) path.

**When the token cap clears, edit `.env` and restart — no code edit:**
```
# comment OUT the local-deployment path (it preempts the Bedrock branch):
# LOCAL_MODEL=DeepSeek-V4-Pro
# LOCAL_MODEL_FALLBACKS=grok-4.3,Kimi-K2.6
# LOCAL_MODEL_BACKGROUND=grok-4.3
# (OPENAI_BASE_URL is only used by the local path — leaving it set is harmless once LOCAL_MODEL is gone)

ANTHROPIC_TRANSPORT=bedrock
BEDROCK_MODEL_ID=us.anthropic.claude-sonnet-4-6     # or the opus-4-6 us.anthropic profile for opus-tier synthesis
AWS_REGION=us-east-1
ARTIFACT_SYNTHESIS_MODEL=claude-sonnet-4-6           # was gemini-2.5-flash; a claude id routes synthesis through Bedrock
# CHAT_PROVIDER stays empty
```
AWS creds come from the shared `~/.aws` profile (no key in `.env`). Verify: `/health` shows chat
reachable, then `scripts/verify_firm_compounding.py --email dev@cyrenza.com --password …` (the
linchpin proof) should COMPLETE on Bedrock instead of throttling.

NOTE: `BEDROCK_MODEL_ID` collapses ALL tiers to one model (current implementation). Sonnet 4.6 is the
capable default; point it at the opus-4-6 profile if synthesis specifically needs Opus.
