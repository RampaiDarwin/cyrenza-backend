# Deferred — `pipeline/stream.py` residual extraction

**Status**: Deferred. Not scheduled.
**Owner**: TBD when triggered.
**Related plans**: `federated-doodling-hippo-2.md` (the close-out plan that shipped PR-S1/S2/S3).

This spec exists so a future maintainer can fire the work confidently — with criteria for *when* and a scope plan for *how* — instead of relitigating the question.

---

## Why this is deferred

[cyrenza/pipeline/stream.py](../../cyrenza/pipeline/stream.py) is **2,955 lines** today, down from **3,579 lines** before PR-S1/S2/S3. The three helpers extracted then (`_tool_execution.py` 695 lines, `_continuation.py` 142 lines, `_finalization.py` 290 lines — 1,127 total) accounted for the cleanly-bounded blocks. What remains is tightly-woven control flow: SSE protocol setup, agentic-loop scaffolding, the citation buffer's interaction with the streaming text path, retry-decision logic, and the message-envelope flush.

Pulling more out today would force one of two anti-patterns:

1. **Dataclass-per-helper explosion** — every extraction needs the helper to receive 15+ scalars and return a sentinel dataclass that the caller unpacks back into locals. We already have three such sentinels (`ToolExecutionOutcome`, `ContinuationJoinOutcome`, `ForcedCompletionOutcome` / `CitationFlushOutcome`); a fourth and fifth would make the orchestrator harder to read, not easier.
2. **Behaviour drift** — the SSE-event sequencer reads model events, decides whether to emit text vs. citation vs. tool_use frames, manages block-index increments, and feeds the citation buffer in the same loop. Splitting these concerns risks subtle event-ordering changes that the replay-corpus tests would catch but that would still cost a full debug cycle to chase.

The remaining ~1,500 lines are doing real work that's hard to factor without a real reason.

---

## Trigger conditions

Fire a follow-up extraction when **any** of the following becomes true:

### T1. File grows back above 3,200 lines

Regression budget. We earned ~625 lines back; if growth eats more than half of that gain, the file is sliding back to its prior bloat.

```bash
wc -l cyrenza/pipeline/stream.py
```

### T2. A new SSE block-type is added

Today the [ContentBlockType enum](../../cyrenza/pipeline/events.py) has 4 members: `text`, `thinking`, `tool_use`, `artifact`. Adding a fifth member forces touching the SSE sequencer (it has explicit `if isinstance(event, BlockStart) and event.block_type == "..."` branches). Don't add the branch inline — extract the sequencer first, then add the branch in the extracted module.

### T3. Retry-classification gains a 4th leg

Today there are three retry branches (search [cyrenza/pipeline/stream.py](../../cyrenza/pipeline/stream.py) for `retry`):
1. **Tool-error retry** — a tool failed mid-round and the agent should try again
2. **Max-rounds force-completion** — the agentic loop hit `MAX_TOOL_ROUNDS` and forces one final no-tools round (now lives in `_finalization.run_forced_completion_round`)
3. **Thinking-visible imbalance retry** — when `output_tokens_delivered < total_thinking_tokens`, fire one retry asking the model to expand the visible response

A 4th leg means the in-flight decision tree is no longer "small enough to read inline" — extract the dispatcher first.

---

## Scope when fired

Order matters. Do these in sequence; each lands as its own PR.

### Phase 1 (preferred extraction): retry-classification block

**Target**: ~150 lines. Lifts cleanly because the inputs (output_tokens, thinking_tokens, current round number, tool-failure flags) are scalars and the output is a discrete decision.

**New module**: `cyrenza/pipeline/_retry_decision.py`

**Public surface**:
```python
from enum import Enum
from dataclasses import dataclass

class RetryDecision(Enum):
    NONE = "none"
    TOOL_ERROR = "tool_error"
    MAX_ROUNDS_FORCE = "max_rounds_force"
    THINKING_VISIBLE_IMBALANCE = "thinking_visible_imbalance"

@dataclass
class RetryContext:
    decision: RetryDecision
    rationale: str  # for logging
    extra_messages: list[dict] | None = None  # for THINKING_VISIBLE_IMBALANCE

def classify_retry(*, ...) -> RetryContext:
    ...
```

The orchestrator becomes a `match` statement on the returned `decision`. Each branch dispatches to the existing helper (`run_forced_completion_round` etc.) without inline reasoning.

### Phase 2 (force-multiplier extraction): SSE sequencer

**Target**: ~400 lines. The block that consumes provider events and turns them into SSE frames.

**New module** (proposed, not yet created): a `_sse_sequencer` module under `cyrenza/pipeline/`

**Public surface**: an async generator that yields SSE strings + sentinel dataclasses (mirrors the `_tool_execution.py` pattern). The sentinel encodes block-index increments, citation-buffer state mutations, and accumulated counts.

**Risk**: high. The sequencer co-mutates ~10 loop-local variables. Do this only when forced (T2 trigger) and only behind the full replay corpus.

### Phase 3 (only if absolutely necessary): citation-buffer integration

**Target**: ~150 lines. The interleaving of `citation_buffer.feed()` calls with text-delta emission.

This is the deepest entanglement and should be touched last. If T1/T2/T3 don't force it, leave it alone.

---

## Verification

For every phase:

1. **Replay corpus** — `pytest tests/replay_corpus/test_replay_full.py` must produce **byte-identical SSE streams** pre- and post-extraction. This is the hard gate.
2. **Smoke replay** — `pytest tests/replay_corpus/test_replay_smoke.py` for fast feedback during development.
3. **Bellwether** — `pytest -m cma_bellwether` must pass (the Sea Point CMA test from CLAUDE.md bottom-of-file).
4. **Line count** — record before/after for the PR description; the goal is *clarity*, not a number, but recording it keeps honest accounting.

---

## Anti-patterns explicitly called out

### Don't chase a line-count target

If a future maintainer extracts purely to push `stream.py` under 2,500 lines, they'll re-create the deeply-nested glue under another name. The trigger conditions above are the only legitimate reasons to extract further.

### Don't extract a helper that takes >10 keyword arguments

If the call signature would have 10+ kwargs, the helper isn't a helper — it's the same code in a new file. Either factor differently or leave it alone.

### Don't introduce new dataclasses without a clear sentinel role

The existing pattern (`*Outcome` dataclasses returned via final yield from async generators) works because the sentinel is the *only* way the helper communicates back. If a new helper would return a dataclass that the caller barely uses, it's not pulling its weight — inline it instead.

### Don't break the replay corpus contract

The replay corpus is the only safety net for behavioural changes in this module. If a refactor would change SSE byte output even in edge cases, it's not a refactor — it's a behaviour change. Treat it as such (separate PR, explicit behaviour discussion).

---

## Estimate when fired

| Phase | Effort | Risk |
|-------|--------|------|
| Phase 1 (retry-classification) | ~3-4 hours | Low |
| Phase 2 (SSE sequencer) | ~1-2 days | High — full replay corpus required |
| Phase 3 (citation buffer) | ~1 day | Medium-High |

Ship Phase 1 anytime the maintainer has the appetite — it's a cheap clarity win even without a trigger. Phase 2 / Phase 3 require a real trigger.
