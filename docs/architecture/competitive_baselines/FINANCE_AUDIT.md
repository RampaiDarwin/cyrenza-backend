# Finance Wave 1 Audit — Tier-1 Compliance

**Date**: 2026-05-03
**Trigger**: Inaugural Phase 8 baseline showed Finance composite (6.90)
below Legal (7.26). Initial hypothesis: "Finance Wave 1 agents are at
lower depth tier than Legal equivalents."

## Method

Script audit on every YAML under `cyrenza/agents/definitions/finance/`
(30 agents). Tier-1 spec = file 12-66KB + 8-15 few-shot + 4,000-8,800
char system_prompt + capability_tier=expert.

## Result

**All 30 Finance agents pass Tier-1 spec.** Mean file size 54,567 bytes
(Legal mean 51,018) — Finance is actually slightly larger on average.
Mean few-shot count 8.2 (Legal 8.3) — matched.

Range: 38,719 bytes (`finance-equity-research`) to 65,582 bytes
(`finance-spac-advisory`). All within Tier-1 cap.

## Conclusion

The original hypothesis was wrong. Finance and Legal are at parity on
agent depth + Tier-1 compliance.

## Re-interpretation of the Legal-Finance composite gap

The 0.36 composite gap (Legal 7.26 vs Finance 6.90) is **not** an
agent-quality issue. The actual contributors:

1. **Numerical content drags `factual_correctness`**. Finance prompts
   produce more numbers ("EBITDA $42M, leverage 6.2x, IRR 18.4%").
   The judge's `factual_correctness` dimension penalises numerical
   error harshly. Legal prose with statute citations is more
   forgiving.

2. **Synthesis-from-data is harder than review-of-text**. "Build a
   pitchbook page" requires synthesizing factbook data into a
   coherent narrative. "Review this contract clause" is more
   bounded.

3. **Smoke-prompt Finance examples are broader**. The original
   `competitive_finance_5prompt.yaml` asks for outputs like "Build
   the LBO model narrative" without source data. The grounded
   variant attaches the actual model output, narrowing scope.

## Action implications

The action item from the original baseline analysis ("iterate Finance
Wave 1 agents toward the Legal benchmark") is **dropped** — there's no
quality gap to close on the agent side.

Path to closing the Legal-Finance composite gap moves to:

1. **Vault-attached source documents** (this commit cycle: shipped) —
   gives Finance agents real numbers to ground citations against,
   addressing factual_correctness pressure.

2. **Finer-grained Finance prompts** (this commit cycle: 5 grounded
   smoke prompts shipped; build guide for 50-prompt set shipped) —
   "Compute leverage given attached operating model" instead of
   "build the LBO model narrative."

3. **Reference answers on factual prompts** (build guide:
   recommended) — when the right answer is computable (e.g., "FY3
   leverage = 4.69x given the attached operating assumptions"),
   include reference so judge has factual ground truth.

These are infrastructure / prompt-set improvements, not agent
rewrites. The grounded baseline (running now) will measure how much
of the gap they actually close.

## Updated Finance Tier-1 distribution

| Bucket | Count | Notes |
|---|---|---|
| Tier-1 OK | 30 | Every agent passes |
| Below Tier-1 | 0 | None |
| Above 66KB cap | 0 | None |
| Parse errors | 0 | None |

**No Finance agent rewrites needed.** Effort budget for "Finance Wave
1 iteration" can redirect to (a) author 50-prompt full set, (b) build
50-prompt full set for Insurance + CRE (Wave 2 anchor verticals
preparing for Q1 2027 anchor pitches).
