# Context North Star — the best context layer in professional-services AI

> Status: SPEC (2026-06-13). The build-against target for Cyrenza's
> context system. Companion to `docs/CYRENZA_HONEST_AUDIT.md` (current
> state) and `docs/demo/LIVE_VERIFICATION_LOG.md` (what's proven).

## The thesis

"Best context" is **not** the most context, the biggest window, or the
most retrieval. For a verification/trust product it is the most
**trustworthy, precise, and provable** context: the right firm material,
labeled by authority, with the task's own documents guaranteed present,
the firm's prior work compounding in, nothing crossing an ethical wall,
and every claim of quality backed by a measurement. Defined this way,
context is Cyrenza's moat — not a feature horizontal tools can copy,
because they lack firm-authority structure, firm-knowledge compounding,
and verification gates.

## Win condition

For any real CRE turn, the context layer must be able to answer "yes" —
**with a number** — to:

1. Did the documents this turn is *about* reach the model, in full or
   with an explicit fetch breadcrumb? (never silently dropped)
2. Was every piece labeled with its **authority tier** so the model
   knows gospel (signed lease) from hint (a memory)?
3. Did the firm's relevant prior work product surface and get cited?
4. Did anything cross an ethical wall? (must be: no)
5. Did it fit the live model's real budget without a quality cliff?

## The eight pillars

1. **Provenance-native + authority tiers.** Every fragment carries a
   tier — `firm_work_product > firm_document > firm_received >
   external_reference > model_inference` — that drives BOTH selection
   (what survives budget) AND instruction (how the model is told to
   weight it). Extends the existing marker registry + `Provenance`.

2. **The current task's documents are sacred.** A hard tier seated
   before any scoring contest: what the user attached/referenced this
   turn + the matter's core documents. The contest runs only on the
   remainder. Overflow truncates with a tool-fetch breadcrumb; it is
   never dropped. *(Pillar 1+2 = the first build; see Status.)*

3. **Retrieval precision over recall — agentic + signposted.** A
   high-precision starting set + a complete **corpus manifest** (what
   matters/documents/prior work exist) so the agent knows what to
   reach for, then re-ranked, deduped, diversified retrieval. Context
   is a conversation with the corpus, not a one-shot snapshot.

4. **Compounding memory as a living layer.** Every memo measurably
   improves the next: prior work product retrieved, authority-weighted,
   cited via `[FIRM:...]`. The model is told "here is what the firm has
   already concluded — build on it." Pipeline alive as of 0ce059c;
   north-star adds the *measurement* that memo N+1 improves.

5. **Structured for attention + cache.** Typed sections (have it),
   ordered so most-authoritative + most-relevant sit nearest the
   instruction, token-dense, and **cache-aligned**: stable firm/agent
   prefix cacheable, volatile task material last. Quality AND ~90% cost
   cut on Claude prompt caching.

6. **Budget as economics, not a guillotine.** Per-source quotas +
   value-density (info per token), scaled to the *live model's* real
   window, degrading least-authoritative-first and NEVER the sacred
   tier. Replaces today's 50%-hardcode + all-or-nothing cliff
   (`pack_fragments_to_budget`).

7. **Confidentiality woven into selection.** Ethical walls applied
   DURING selection, so confidential matter content cannot surface in
   the wrong user's context — not a downstream filter.

8. **Provable — the context eval.** A harness that, for real CRE turns,
   asserts the win-condition questions above and yields grounding-
   precision numbers. Nobody in the space publishes this; it's both an
   internal regression gate and a sales weapon.

## Current state → target (grounded in code)

| Pillar | Today | Gap |
|---|---|---|
| 1 authority tiers | 4 flat `_LAYER_WEIGHT` layers; `individual 1.15 > firm 1.10` | tiers backwards for the use case; not surfaced to the model as authority |
| 2 sacred tier | none — attached docs compete in a global pack | a stale memory can crowd out the rent roll |
| 3 precision/manifest | start-pack + tool-fetch bones exist | no corpus manifest; no diversify/dedup-across-source |
| 4 compounding | pipeline alive (0ce059c), FIRM cites paste-ready (8279f45) | not measured |
| 5 attention/cache | DONE (caching): `cacheable_system_blocks` tags the stable agent prefix + per-turn context with ephemeral cache_control (8aa0af4); Anthropic + Bedrock. Live savings pending Bedrock quota. Positional-ordering-by-authority still TODO | within-system ordering refinement |
| 6 budget | DONE (enabler): `context_budget_fraction` setting replaces the 50% hardcode (8aa0af4) | per-source quotas + value-density scoring still TODO |
| 7 walls | walls resolver exists | not confirmed wired into source #4 (other users' convos) |
| 8 eval | none | the keystone — build second |

## Build sequence

1. ~~**Sacred tier + authority-tier weights** (pillars 1–2)~~ — DONE (fb6a637).
2. ~~**Context eval harness** (pillar 8)~~ — DONE (3c6e0e5), the keystone.
3. ~~**Budget economics + cache alignment** (pillars 5–6)~~ — DONE (8aa0af4):
   prompt caching shipped (live savings pending Bedrock quota); budget
   fraction is now a setting. STILL TODO in 5–6: positional ordering by
   authority, per-source quotas + value-density scoring.
4. **Corpus manifest + retrieval precision** (pillar 3) — NEXT.
5. **Compounding measurement + wall-aware selection** (pillars 4, 7).

The recurring lesson of the codebase applies here too: the machinery is
real; the gap is *proof it does the right thing*. Pillar 8 closes that.
