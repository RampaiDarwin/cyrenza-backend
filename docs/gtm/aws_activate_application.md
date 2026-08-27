# AWS Activate Founders — Application Pack (2026-06-10)

> **Historical application record — do not reuse its company or product
> claims.** Current positioning and permitted external claims are controlled by
> [`../strategy/cyrenza_company_decisions_2026-08-24.md`](../strategy/cyrenza_company_decisions_2026-08-24.md).

> Purpose: copy-paste answers for the AWS Activate **Founders** tier application
> (~$1,000 credits, self-funded eligible, no VC required, ~24h review).
> Goal: run **Anthropic Claude via Amazon Bedrock** to complete the Phase 2b
> quality proof (the full 10-section cited CRE memo). See
> [`../runbooks/phase2_cre_spine.md`](../runbooks/phase2_cre_spine.md).

## Before you apply (10 minutes)

1. **Create an AWS account** (aws.amazon.com) with your founder email.
   - A payment card is required for identity verification — you are NOT charged
     while credits cover usage. Set a **billing alarm at $5** immediately
     (Console → Billing → Budgets) so nothing silently spends past the credits.
2. Go to **aws.amazon.com/startups** → "Apply for credits" → sign in with the
   AWS account → choose **Activate Founders** (the no-VC, self-funded tier).
3. Have this doc open; paste the answers below.

## Form answers (copy-paste)

| Field | Answer |
|---|---|
| Company name | **Cyrenza, Inc** |
| Website | **https://www.cyrenza.com** |
| Founded | **January 2025** (if the form asks for legal incorporation date of "Cyrenza, Inc" specifically, use **June 2025** — the company operated from Jan 2025 and took the Cyrenza name in June 2025) |
| Country | South Africa *(if asked for HQ/operations; if the form requires the entity's registered country and Cyrenza, Inc is registered elsewhere — confirm jurisdiction before submitting)* |
| Funding stage | **Self-funded / bootstrapped** — no institutional funding |
| Employees | 1 (founder) |
| Industry | Real Estate / PropTech (AI software) |
| AWS account ID | *(from the account you created in step 1)* |

**Company description (~90 words — written to bridge the current website's
multi-vertical copy and the CRE focus, so nothing reads contradictory):**

> Cyrenza is an AI work-product platform for professional services, focused on
> commercial real estate. It turns a firm's deal documents — rent rolls, leases,
> operating statements — into verifiable, citation-backed work product:
> investment and credit memos in which every figure traces to its source
> document and passes an adversarial review before delivery. Customers are CRE
> investment teams, REITs, and property-finance lenders, launching in South
> Africa with a US expansion path. Our synthesis and adversarial review run on
> frontier models through a model-agnostic provider layer; we plan to operate
> our primary models on Amazon Bedrock.

**Form answers hit live (2026-06-10):**

- *What customers do you serve?* — **Businesses (B2B)**; free text: "Commercial
  real estate investment firms, REITs, and property-finance lenders (B2B)."
- *Does your product use AI/ML?* — **"Yes, we're in the business of building
  core AI/ML products."**
- *What are you building? (250 chars)* —
  > AI platform for commercial real estate: turns deal documents (rent rolls,
  > leases, financials) into verifiable, citation-backed investment and credit
  > memos, every figure traced to its source. Runs frontier models on Amazon
  > Bedrock.
- *Planned product launch date* — **October 1, 2026** (SA design-partner pilot,
  per North Star Phase 3).

**One-liner (if asked):**

> AI that turns commercial real estate deal documents into cited, signable
> investment and credit memos.

**Which AWS services will you use? (if asked):**

> Amazon Bedrock (Anthropic Claude) for document synthesis and adversarial
> review — our core workload. Roadmap: S3 (document vault storage), RDS
> PostgreSQL, ElastiCache (Redis).

## After approval (~24h)

1. Console → **Amazon Bedrock** → Model access → request **Anthropic Claude**
   models (region: `us-east-1` or `us-west-2`).
2. Wire Cyrenza to Bedrock: **DONE** — `AnthropicProvider` already supports the
   `AsyncAnthropicBedrock` client, so the flip is now **pure-env, no code change**.
   See the verified flip recipe + the current account status (creds fixed; blocked
   on an account-level token cap, likely payment-method verification) in
   [`../runbooks/bedrock_access_and_quota.md`](../runbooks/bedrock_access_and_quota.md).
3. Run the Phase 2b quality proof (`scripts/verify_firm_compounding.py`) once the
   account token cap clears → the complete, cited memo on Bedrock.

## Reusable for the other two applications (this month)

The same answers feed:
- **Anthropic Anthology Fund** — $25K Claude credits, no VC required, rolling
  Airtable application (~2-week review). Use the description above; emphasize
  existing Claude usage + the verification/provenance architecture.
- **Microsoft for Startups Founders Hub** — $1K→$5K Azure/OpenAI, self-serve,
  bootstrapped OK. Same answers.

## ⚠ Known mismatch to fix (Phase 3 credibility item, not an AWS blocker)

**Cyrenza is positioned as a focused commercial-real-estate platform.** Keep
the public site and application language aligned to the cited-memo wedge and
the South Africa-to-global CRE rollout.
