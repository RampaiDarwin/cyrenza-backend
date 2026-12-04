# Design-Partner Onboarding — zero to first cited memo

> **Superseded pilot runbook — do not use for a current design partner.** It
> predates the current product architecture and the locked acquisition
> assignment. The governing client, scope, responsibility, evidence, and claim
> decisions are in
> [`../strategy/cyrenza_company_decisions_2026-08-24.md`](../strategy/cyrenza_company_decisions_2026-08-24.md).

Audience: whoever runs a pilot onboarding (founder or engineer).
Outcome: the partner firm has a tenant, their documents are indexed,
and they have seen one fully-cited deliverable produced from THEIR
documents. Time budget: ~15 minutes of operator work + one
8-30 minute model turn.

This runbook encodes what the proof campaign actually proved
(`docs/demo/PROOF_REGISTER.md`): five deliverable types baked against
real documents with verifiable footnotes, server-side resolution gates
that fail fabricated citations, and the operational quirks of the
current model runtime. Nothing below is aspirational.

---

## 0. Prerequisites

| Thing | Check |
|---|---|
| A running deployment | `curl $BASE/readyz` → `{"ready":true,...}` with postgres/embeddings/chat all up. Local stack or Azure pilot (`azure_pilot_deploy.md`). |
| Model provider configured | `LOCAL_MODEL` + endpoint key in the deployment's env (DeepSeek-V4-Pro on Azure AI Foundry today; Bedrock is an `.env` flip). |
| Embeddings | `EMBEDDING_PROVIDER` configured — indexing silently stalls without it; `/readyz` surfaces it. |
| The partner's documents | A folder of their real deal documents. Best first set for CRE: rent roll + trailing-12 operating statement + anchor lease (+ term sheet / JV docs). 3-5 documents is the sweet spot for a first session. |

## 1. One-command onboarding

```bash
CYRENZA_BASE_URL=https://<pilot-host> \
.venv/bin/python -m scripts.onboard_design_partner \
    --firm "Mallory Property Finance" \
    --email partner@malloryproperty.com \
    --docs /path/to/their/documents \
    --smoke
```

What it does, in order: tenant + admin user created (CRE vertical
enabled), workspace resolved, every file in the folder uploaded to the
vault, indexing awaited (10-min timeout), and — with `--smoke` — one
short vault-grounded retrieval question through the `cre-rent-roll`
agent to prove the read path end to end. Prints the login + a
generated password (share once, rotate after first login). Re-running
with the same email logs in instead of failing; pass the original
`--password`.

The script exits non-zero on ANY failed step. Do not improvise around
a failure in front of a partner — the troubleshooting table below
covers the known ones.

## 2. The first memo (the moment that sells)

Run this as the partner watches — their documents, their numbers.
Two routes:

**Chat UI route (preferred with the partner present).** Log in as the
partner admin, select the `cre-credit-memo` specialist (lender-side)
or `cre-investment-memo` (equity IC), and use the prompt shape below.
These agents run Plan Mode (`plan_mode_policy: always`): the first
turn produces a PROPOSED PLAN and waits — that is a feature in front
of a partner (the system asks before it writes). Reply `proceed`.

**API route (rehearsal / unattended).** Same payload the bake harness
uses — `POST /v1/chat/completions` with `"skip_planning": true`.

**Prompt shape — this exact structure is what the proof campaign
validated.** State every deal parameter the documents do NOT contain
inline as mandate parameters; never reference a document that is not
in the vault (that invites fabricated citations); direct the agent to
the uploaded documents for every fact:

> You are preparing the internal credit memo for [LENDER]'s credit
> committee. Facility under consideration (mandate parameters — treat
> as given, no citations needed): R[X] senior term loan at [Y]% LTV,
> [Z]% all-in, [term], minimum DSCR covenant [N]x.
>
> The deal documents are in this workspace's vault: [name them].
> Using the vault tools, pull tenancy, income, operating costs and
> lease terms FROM THOSE DOCUMENTS and cite every fact with [PROV]
> markers. Do not use web sources. If a market-level claim has no
> uploaded source, state it as an assumption rather than attributing
> it to a source. Produce the credit memo as a DOCX artifact
> (artifact_type credit_memo) for a lender credit-committee audience.

**Expected timing: 8-30 minutes for a full memo turn.** Observed
range across the proof campaign on the current runtime. Set the
expectation BEFORE you hit enter; the working log streams the
agent's progress (vault reads, calculations, synthesis) so there is
something to narrate throughout.

## 3. What good looks like (grade it like we do)

Download the DOCX and check what the proof register checks:

- **Native footnotes, dozens of them** — the register exemplars run
  56-137 footnotes. Spot-click three: each resolves to a real
  uploaded document (`Source file <id>, chunk <id>`).
- **Honest non-citations** — derived metrics footnote as
  "Estimate — derived analysis…"; assumptions as "Assumption — …".
  These are correct behavior, not gaps.
- **Zero `[?]` sentinels, zero raw `[PROV:...]` tokens** in the body.
- **`review_status`** on the artifact: `passed` or `not_reviewed` are
  shippable (`not_reviewed` = the editorial reviewer failed open —
  current pilot posture runs it in gating-shadow). **`failed` means a
  resolution gate caught a fabricated citation — do NOT show that
  artifact; re-run the turn.** The gates exist so that failure is
  loud instead of silent; if a partner asks, that is the trust story,
  tell it proudly.

## 4. Known operational behavior (read before the live session)

| Behavior | What you'll see | What to do |
|---|---|---|
| Model variance (DeepSeek parse-crashes) | Engine retries, may fall back to grok-4.3; fallback drafts come out thin (~2k words, <10 footnotes) | Re-run the turn. The proof campaign's observed rate: a register-grade bake within 1-3 attempts. Rehearse before the live session. |
| Plan Mode pause | First turn ends with PROPOSED PLAN | Reply `proceed` (UI). API: `skip_planning: true`. |
| Gate-failed artifact | `review_status=failed`, issues banner | Fabricated citation caught — re-run; never present it. |
| Indexing stall | Files stuck `pending`/`processing` past ~5 min | With local Ollama embeddings (the default): check the Ollama container is up (`curl <ollama>/v1/models`). With a hosted provider: almost always 429s — `/readyz` can show embeddings UP because its single probe succeeds while bulk chunking is throttled (observed live 2026-06-12 on free-tier Gemini, which is why local is the default). Either way the reconciler re-drains stuck rows every 15 min once the provider recovers — no manual requeue needed. |
| Two artifacts in one turn | Agent saw gate issues and voluntarily re-baked | Use the gate-clean one (later artifact, `review_status != failed`). |

## 5. Demo rehearsal

The bake harness
The unattended CRE credit-memo acceptance flow is the rehearsal:
point `CYRENZA_BASE_URL` at the pilot deployment and it runs the
entire credit-memo flow with self-inspection — run it the night
before any live session.

## 6. After the session

- Rotate the partner's password; confirm they can log in themselves.
- Their artifacts auto-index into firm knowledge (the compounding
  moat — second memo cites the first via `[FIRM:...]`, and those
  citations are now resolution-gated like everything else).
- Capture verbatim what they said while watching — that goes in the
  design-partner notes, not a survey afterward.
