# Menlo Demo — "The Verification Catch" (90-second cut)

> Written 2026-06-26, off a real, proven run. Everything below traces to an actual
> Bedrock run on a real broker document — not a mockup. Record this, cut to 90s, ship it.

---

## The reframe (read this first)

Your original demo concept was the **compounding moat** ("watch deal 2 use deal 1's memory").
That's real and it's in here as the closing beat — but it is **not** the strongest 90-second
hook for a cold investor. The strongest hook is the **verification catch**: a system that
reads a broker's marketing PDF and catches what it hides, with every number traceable.
It's visceral, it's immediate, and a CRE person feels it in their gut. Lead with the catch;
the compounding is the "...and it gets smarter" follow-on. If you disagree after watching it
once, flip them — but record the catch first.

---

## The premise (one breath)

A broker is selling a 25-unit apartment building for **$3,150,000**. Their package says the
income supports **$3.47M** — so it looks like a $300K discount, a steal. Cyrenza rebuilds the
income from the broker's *own* rent roll and catches two things the PDF buries: the "discount"
is a mirage, and the property-tax bill is about to jump the day you close. Re-underwritten,
the deal is priced at par. Every number traces to a page or a public record.

---

## Numbers cheat-sheet (for on-screen callouts — keep them exact)

| Thing | Number |
|---|---|
| Asking price | **$3,150,000** · 25 units · Port Orchard WA |
| Broker **Pro Forma** NOI | $173,589 → implies **$3.47M** @ 5% cap |
| Broker **"Actual"** NOI | $158,410 |
| Cyrenza **rebuilt in-place** NOI | **$158,356** — ties to broker Actual within **$54** |
| Pro-forma overstatement | **+$15,179/yr = +$303,576 of value** @5% cap (it's unrealized rent hikes on ~14 units, not income) |
| Tax trap | seller's $17,450 = implied **0.554%** vs Kitsap County median **0.85%** → conservative **0.90%** → **$28,350** forward tax = **+$10,900/yr** the seller hides |
| Re-underwritten verdict | priced at **par** (~5.03% going-in cap), **NOT** a discount |

The "ties within $54" line matters: it shows Cyrenza isn't just contrarian — it **confirms what's
right** and flags only what's wrong. That's credibility.

---

## Before you hit record (~5 min setup)

1. **Backend** is up on `:8000` (Bedrock + ollama embeddings). Currently running. (`pkill -f 'uvicorn cyrenza.app'` to stop.)
2. **Frontend** pointed at `:8000`. Log in as the user that already has the OM in vault
   (the `bedrock-proof3` demo user / workspace `b2d1e369`), **or** upload it live in the FE for
   the ingest beat — the OM PDF is bundled at `docs/demo/lund_pointe_OM.pdf`.
3. Pick the agent: **CRE Credit Memo** (lender-side underwriter).
4. Open a second tab on the **finished output** so you can cut to it instead of waiting on synthesis:
   `docs/demo/lund_pointe_verification_output.md` (the full proven analysis) and artifact `6d5c244a`.
5. **Critical timing note:** the streaming *analysis* lands in ~1-2 min; the full *docx synthesis*
   takes ~11 min. **Do not record the synthesis wait.** Record the upload + prompt + streaming catch,
   then cut to the pre-generated docx for the closing 5 seconds.

---

## The exact prompt to type

```
You're underwriting the Lund Pointe Apartments acquisition ($3,150,000, 25 units) — the
broker's Offering Memorandum is in the vault. Do NOT trust the broker's NOI. Pull the actual
rent roll and the operating statement, rebuild the in-place NOI from scratch, and tie it out
against BOTH the broker's Actual and Pro Forma NOI. Flag every figure that doesn't tie —
especially (1) whether the Pro Forma upside is real in-place income or just a rent-increase
projection, and (2) whether the property-tax line survives a post-sale reassessment at the
$3,150,000 purchase price. Give me the dollar and the value-at-5%-cap impact of each gap, and
tell me what the deal is really priced at. When you use the calculator, send pure arithmetic only.
```

---

## Shot list + narration (90s)

**[0:00–0:08]** SCREEN: the broker's OM PDF — scroll the glossy cover, land on the "Pro Forma" page showing **$173,589**.
> "This is a broker's offering memorandum for a 25-unit apartment deal. Like every broker package, it leads with the upside."

**[0:08–0:16]** SCREEN: drop the OM into Cyrenza; the file ingests (or it's already in the vault).
> "We hand Cyrenza the whole document and ask the one question a lender actually asks."

**[0:16–0:24]** SCREEN: type the prompt, hit enter.
> "Don't trust the broker's number. Rebuild the income from the rent roll, and tell me what doesn't tie."

**[0:24–0:50]** SCREEN: the agent streams — tool chips fire: reading the OM, a **web search for the county tax rate**, the calculator running. *Speed this 3–4× in editing.*
> "Watch what it does. It reads the actual rent roll — not the broker's summary. It rebuilds the operating expenses. And — unprompted — it goes and pulls the county's real property-tax rate, because it knows the seller's tax number is about to change."

**[0:50–1:15]** SCREEN: the catch lands — the NOI bridge table + the two flagged variances. *Overlay the dollar figures as text as you say them.*
> "Here's what the PDF buries. One: the broker's 'pro forma' isn't income — it's a bet on raising rents across fourteen units. Strip it out, and three hundred thousand dollars of 'discount' disappears. Two: even the broker's *actual* NOI uses a property-tax basis that dies the day you close. At the real county rate, the bill jumps eleven thousand a year. Re-underwritten, this deal is priced at par — not a steal."

**[1:15–1:30]** SCREEN: hover a citation marker → the provenance card shows the exact source page / county record; then flash the docx deliverable.
> "And every number traces back — to a page in the broker's own document, or a public record. That's the difference between a chatbot that summarizes a PDF and a system that verifies it. That's Cyrenza."

---

## Editing notes

- Speed up the tool-call streaming 3–4×; keep the **numbers** at full speed — that's the payload.
- Overlay each dollar figure as on-screen text when the VO says it. Investors skim; the numbers must be legible without audio.
- Hard cut from the streaming catch to the pre-generated docx — never show the 11-min wait.
- Total ≤ 95s. If it runs long, cut the ingest beat (0:08–0:16), not the catch.
- End card: the logline + "Cyrenza — the verification layer for the CRE deal desk."

---

## How it extends to the 3–5 min cuts (for pilots / deeper diligence)

1. **Depth cut** — let the full post-sale normalization play (tax + vacancy 3%→5% + management 3%-of-GRI→4%-of-EGI), narrate each adjustment. Shows it's a real underwrite, not a parlor trick.
2. **Artifact cut** — open the finished docx, scroll the NOI bridge + the Sources appendix, hover citations to show the provenance trust layer (the FE's strongest asset).
3. **Compounding-moat cut** — run a *second* deal and show it pulling the first deal's findings from memory ("proceeding from those anchors" — it literally did this in the proven run). This is your original concept; it's the "and it compounds" closer once the catch has hooked them.

---

## Provenance of this script

Built from two live Bedrock runs on `docs/demo/lund_pointe_OM.pdf` (a real public broker OM):
- Run A (tie-out): caught the pro-forma overstatement, rebuilt NOI to within $54 of the broker's Actual.
- Run B (deep): caught the post-sale tax trap with a live web-search of the county rate; produced artifact `6d5c244a` (193KB docx) and pulled Run A's findings from memory.

Full proven output: `docs/demo/lund_pointe_verification_output.md`.
