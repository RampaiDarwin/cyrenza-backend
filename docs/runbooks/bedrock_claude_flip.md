# Bedrock / Claude flip — point Cyrenza synthesis at a frontier model

Why: Cyrenza is frontier-designed, currently run on DeepSeek-V4-Pro
(Azure Foundry). DeepSeek can't reliably emit two consecutive
gate-clean memos — it fabricates chunk ids under the coverage gate and
lands sections under word floors (audit root cause #2). Claude via
Amazon Bedrock runs on the AWS Activate credits you're approved for,
and [LIKELY] clears the compounding demo first try.

The code is wired (`AnthropicProvider` bedrock branch + the
`live_equivalent_model` bedrock route, verified 2026-06-13). This is
the operator checklist.

## CONFIRMED working config (2026-06-14 live probe)

- **Auth**: long-term Bedrock API key (`ABSK…` format) via
  `AWS_BEARER_TOKEN_BEDROCK`. The anthropic SDK reads this env var
  automatically — **zero code change**. (Short-term `bedrock-api-key-…`
  keys were rejected `403 API key invalid`; use long-term.)
- **Region**: `us-east-1` (full Claude, direct on-demand invoke). The
  account default `eu-north-1` requires inference profiles and carries
  thin Claude coverage — don't use it.
- **Model**: prefer **Claude Sonnet 4.6** &#8212; invoke id
  `us.anthropic.claude-sonnet-4-6` (current-gen; needs the `us.`
  inference-profile prefix). Catalog list + invoke sweep in us-east-1
  (2026-06-14, live key) gave the AUTHORITATIVE picture for THIS account:
  - AVAILABLE (quota-blocked &#8594; request): **Sonnet 4.6**
    (`us.anthropic.claude-sonnet-4-6`), **Haiku 4.5**
    (`us.anthropic.claude-haiku-4-5-20251001-v1:0`), **Opus 4.6**
    (`us.anthropic.claude-opus-4-6-v1`), Opus 4.5
    (`us.anthropic.claude-opus-4-5-20251101-v1:0`), plus older
    Sonnet 4 / Opus 4.1 / 3.5 Haiku.
  - In catalog but **"not available for this account"** (need AWS
    Marketplace one-time enablement before use): **Opus 4.8**, **Opus
    4.7**, **Fable 5**.
  - Recommended set: **Sonnet 4.6** (synthesis + agents), **Haiku 4.5**
    (cheap background lane), **Opus 4.6** (optional max-quality ceiling).
    Do NOT use the older 4.5/4.1 ids unless quota on the current-gen ones
    is denied. The registry bedrock branch routes ALL tiers to one
    `bedrock_model_id`; a Haiku background lane needs a tier&#8594;model
    map (small follow-up). Minimum to flip: Sonnet 4.6.
- **BLOCKER (2026-06-14)**: Bedrock on-demand **daily token quota is
  ~zero** on this new account — every call 429s "Too many tokens per
  day," independent of Activate credits. **Fix: AWS Service Quotas →
  Amazon Bedrock → request an increase** for the per-day (and
  per-minute) on-demand token quota for Claude Sonnet 4 in us-east-1.
  Until that's granted, DO NOT flip synthesis to Bedrock — it would
  429 every memo (worse than the working DeepSeek path).
- **Token economics**: a memo currently burns ~550k input tokens
  (observed). Context north-star pillars 5-6 (budget economics + prompt
  caching) cut this sharply — do them before/with the flip so Claude
  fits the quota and the credit burn stays sane.

## What YOU do in AWS (one-time)

1. **Enable model access.** AWS Console → Bedrock → **Model access** →
   request the Anthropic Claude model you want, in the region you'll
   use. Approval is usually minutes.
2. **Pick the model + region.** Note the **inference-profile id**
   (region-prefixed), e.g. `us.anthropic.claude-sonnet-4-5-v1:0` for
   `us-east-1`. The prefix (`us.` / `eu.` / `apac.`) MUST match the
   region. Recommendation: **Sonnet** for the quality/cost balance on a
   pilot; **Opus** for maximum memo quality. Both bill to credits.
3. **Credentials** with `bedrock:InvokeModel` +
   `bedrock:InvokeModelWithResponseStream`: an IAM access key
   (id + secret), or an instance/task role if deployed on AWS.

## The .env block (the whole switch)

```bash
# --- Claude via Bedrock (AWS Activate credits) ---
ANTHROPIC_TRANSPORT=bedrock
BEDROCK_MODEL_ID=us.anthropic.claude-sonnet-4-6         # verified reachable in us-east-1 (2026-06-16)
AWS_REGION=us-east-1                                    # us-east-1 only (eu-north-1 = profiles + thin Claude)

# AUTH — long-term Bedrock API key (ABSK…). The anthropic SDK reads this
# env var automatically; NO access keys / IAM role needed. This is the
# path VERIFIED working: key authenticates, only the daily quota 429s
# (re-confirmed 2026-06-16 — a live ping returned 429 "Too many tokens
# per day", NOT 403/401/404, so the ONLY blocker is the quota).
AWS_BEARER_TOKEN_BEDROCK=<paste ABSK key — e.g. the one in /tmp/bedrock_key.txt>
# (Alternative, only if NOT using the bearer token — the principal then
#  needs bedrock:InvokeModel + bedrock:InvokeModelWithResponseStream:)
# AWS_ACCESS_KEY_ID=<key>
# AWS_SECRET_ACCESS_KEY=<secret>

# --- turn OFF the local collapse so calls reach Anthropic ---
# Comment these out (or blank them). With LOCAL_MODEL set, EVERY call
# routes to DeepSeek and never reaches Claude.
# LOCAL_MODEL=DeepSeek-V4-Pro
# LOCAL_MODEL_FALLBACKS=grok-4.3,Kimi-K2.6
# LOCAL_MODEL_BACKGROUND=grok-4.3
# CHAT_PROVIDER must NOT be 'gemini' (leave empty)

# --- restore the synthesis quality gate (THE OTHER easily-missed step) ---
# It was relaxed to 0.30 so DeepSeek's weak citations wouldn't fail the
# provenance-coverage gate. Claude earns the real bar back — restore it,
# or synthesis silently ships under-cited memos:
ARTIFACT_PROVENANCE_COVERAGE_MIN=0.80
```

> THE TWO STEPS PEOPLE MISS (both above): (1) blank `LOCAL_MODEL*` or
> every call still routes to DeepSeek and never reaches Bedrock; (2)
> restore `ARTIFACT_PROVENANCE_COVERAGE_MIN=0.80`. Setting
> `ANTHROPIC_TRANSPORT=bedrock` alone is NOT enough.

Embeddings are independent of this flip — they now run on **Gemini**
(`EMBEDDING_PROVIDER=gemini`, flipped 2026-06-16; free-tier fine for a
demo, bulk indexing needs a billed Google key). This flip changes only
the chat/synthesis brain. One global model serves every tier (Bedrock exposes one id); the
registry keeps honest pricing/telemetry identity by inferring the
family from the id (haiku/sonnet/opus).

## Verify (before trusting it)

```bash
.venv/bin/python -m scripts.verify_bedrock_synthesis
```

Stage 1 (offline) confirms the .env routes every tier to Anthropic and
makes NO AWS call until it's correct. Stage 2 does one minimal streamed
Claude call and, on failure, prints the exact cause (model-access vs
region vs credentials). Then restart the app and re-run
`scripts/verify_firm_compounding.py` — the compounding demo (verification
log row 14) should go green.

## Rollback

Restore the `LOCAL_MODEL=...` lines and set `ANTHROPIC_TRANSPORT=api`.
Instant revert to DeepSeek; no code change. The dead-provider redirect
and DeepSeek collapse are untouched by this path.
