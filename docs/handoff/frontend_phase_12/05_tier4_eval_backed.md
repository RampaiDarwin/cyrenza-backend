# Tier 4 — Eval-Backed Numeric Claims

1 work-stream, ~2-3 days. Either ship eval evidence or soften the copy.

---

## T4.1 — Verify or soften specific numeric accuracy claims

**Effort:** 2-3 days for eval pass + page updates (if going eval-backed) OR 0.25 days copy-only (if softening)
**Owner:** Eval team + Frontend (depending on path chosen)

### The problem

Several solution pages cite specific accuracy thresholds and numeric claims that, if challenged by an anchor customer, currently lack public evidence to back them.

| Page | Claim | Concern |
|---|---|---|
| `/solutions/legal` | "0.9 faithfulness threshold — the highest of any vertical" | Need to verify the actual quality-gate threshold for legal artifacts; show eval that legal outputs hit it |
| `/solutions/legal` | "99%+ relevance accuracy" | No public benchmark backs this |
| `/solutions/legal` | "100% privilege capture" | An absolute claim — needs eval evidence or soften to qualitative |
| `/solutions/finance` | "$50,000 human review threshold" | Confirm this threshold is actually wired in the artifact pipeline |
| `/solutions/finance` | "0.95 confidence floor for SEC filings" | Need eval backing |
| `/solutions/insurance` | "99.9% premium calculation precision" | Extraordinary claim, needs benchmark |
| `/solutions/insurance` | ">95% first-submission filing approval" | Needs eval data |
| `/solutions/commercial-real-estate` | "99%+ lease abstraction accuracy" | Same — needs benchmark |
| `/solutions/commercial-real-estate` | "$100 pro forma tolerance" | What's the eval that validates this? |
| `/solutions/consulting` | "+5–10% improvement in win rates" | Hard to claim without controlled-trial evidence |
| `/solutions/consulting` | "±15% TAM/SAM/SOM validation" | Needs methodology |
| `/solutions/consulting` | ">40% proposal win rate target" | Needs measurement |
| `/solutions/marketing` | "0.72 retrieval similarity threshold / 4 max expansions / 0.25 recency weighting" | Too-internal numbers; either explain or remove |
| `/solutions/business` | "70-85% optimal capacity planning range" | Not tied to a specific eval; sounds like guidance not a measured outcome |

### Two paths

**Path A: Ship a public eval scoreboard (preferred — it's a moat)**

Cyrenza already has an eval harness (`cyrenza/eval/`) with weekly automated runs against per-agent datasets. Phase 8 verification gate #3 produced a baseline measured against Harvey / Hebbia / Legora / Glean.

The work to ship this publicly:
1. Generate per-vertical eval-result pages (e.g. `/eval/legal`, `/eval/finance`)
2. Show the actual measured numbers against the claims on solution pages
3. Cite the methodology + dataset sizes
4. Update solution pages to link directly to eval pages

This turns "trust us, 99%" into "here's the eval scoreboard with N=400 prompts, here's our score, here's the comparison to Harvey." Anchor customers love this. It's a moat that competitors can't immediately match.

**Path B: Soften the copy (faster but loses moat opportunity)**

If shipping the public eval is out of scope for now, soften every numeric claim to qualitative language. Examples:

| Current | Replacement |
|---|---|
| "99%+ relevance accuracy" | "industry-leading relevance" |
| "100% privilege capture" | "rigorous privilege capture protocol" |
| "99.9% premium calculation precision" | "tight tolerance on premium calculations" |
| "0.95 confidence floor for SEC filings" | "high-confidence threshold for SEC filings" |
| ">95% first-submission filing approval" | "strong first-submission approval rate" |
| "99%+ lease abstraction accuracy" | "high-fidelity lease abstraction" |
| "+5-10% improvement in win rates" | "measurable improvement in win rates" |
| "±15% TAM/SAM/SOM validation" | "validation against external benchmarks" |
| "$100 pro forma tolerance" | "tight tolerance on pro forma alignment" |

Qualitative language doesn't lose deals on its own. Specific unsubstantiated numbers DO lose deals when challenged.

### Recommendation

**Path A** (ship public eval scoreboard) is the right answer for Phase 12. It is also a competitive moat in its own right — Harvey publishes opinion polls, not eval scoreboards; Hebbia doesn't publish anything substantive. A live eval page with per-vertical scores against named competitors becomes a sales-call-ready artifact.

**Sequencing:**
1. Eval team produces an `eval_scoreboard.json` file with one entry per claim on the audit list above, showing measured value + dataset size + methodology + last-run timestamp
2. Frontend renders the scoreboard at `/eval/<vertical>` per-vertical (8 pages)
3. Solution-page numeric claims become hyperlinks to the corresponding eval entry
4. Monthly eval re-runs auto-update the scoreboard

Estimated 2-3 days for the eval team to produce the scoreboard data + 1 day for the FE team to render. Total: 1 working week.

If Path A isn't feasible by Phase 12 anchor pitch dates, **default to Path B**. Soften the copy globally; restore the specific numbers only when eval evidence backs them.

### Definition of done

Path A:
- Public `/eval/<vertical>` pages live (8 of them)
- Solution-page numeric claims hyperlink to eval evidence
- Eval scoreboard auto-updates on monthly cadence
- Methodology + dataset size visible on every eval page

Path B:
- All Tier 4 numeric claims are softened to qualitative language
- No solution-page makes a specific accuracy claim that lacks public evidence
- Solution pages remain credible without claiming numbers anchors will challenge
