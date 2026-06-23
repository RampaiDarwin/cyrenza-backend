# FE Restructure — Tier 2C / 2D handoff

**Status:** prepped 2026-05-10. NOT YET EXECUTED. Needs FE-team time with the dev server running, because these are pure code-relocation refactors and the only meaningful verification is runtime regression testing.
**Why this is staged separately:** Tier 1 + Tier 2A + Tier 2B (660 LOC of cleanup + a pure resolver + DRY of 5 emit sites) all passed `tsc --noEmit` cleanly without runtime risk. Tier 2C/2D move thousands of lines across files; static type-check is necessary but not sufficient. Run the dev server, exercise chat / streaming / artifact / plan-mode flows after each split, and roll back any commit that breaks behaviour.

---

## Tier 2C — Split `chatStore.ts` (3,120 lines → 4-5 files)

The store has accumulated to 3,120 lines and is the single most-edited file in the FE. Splitting reduces cognitive load by ~70% (any open file is bounded) without changing behaviour.

### Target structure

```
apps/workspace/src/stores/chat/
├── chatStore.ts               # ~700 lines — composition + non-domain actions
├── chatStore.streamHandlers.ts   # ~1,400 lines — every SSE event handler (onMessageStart, onBlockStart, etc.)
├── chatStore.artifacts.ts        # ~400 lines — startArtifactStream, addArtifact, updateArtifactMetadata, finalizeArtifact, _emitOpenDocPanel
├── chatStore.toolCalls.ts        # ~300 lines — addToolCall, updateToolCall, startToolCall, markToolExecuting, endToolCall
├── chatStore.persistence.ts      # ~300 lines — finalizeStream, loadConversation, breadcrumb persistence, reload reconciliation
└── types.ts                       # unchanged
```

### How to split (preserving Zustand's `set`/`get` semantics)

The challenge: Zustand actions are closures over `set` and `get`. They can't be defined in a separate module that doesn't have access to those closures. Two options:

**Option A — Slice pattern (recommended).** Each split file exports a *slice creator* function that takes `set` and `get` and returns a partial slice. The main `chatStore.ts` composes them:

```typescript
// chatStore.artifacts.ts
import type { StateCreator } from 'zustand';
import type { ChatStore } from './types';

export const createArtifactsSlice: StateCreator<
  ChatStore,        // full store type
  [],
  [],
  Pick<ChatStore, 'startArtifactStream' | 'addArtifact' | 'updateArtifactMetadata' | 'finalizeArtifact'>
> = (set, get) => ({
  startArtifactStream: (artifactId, type, title, format) => { /* ... */ },
  addArtifact: (artifact) => { /* ... */ },
  updateArtifactMetadata: (artifactId, updates) => { /* ... */ },
  finalizeArtifact: (artifactId, downloadUrl, sizeBytes) => { /* ... */ },
});

// chatStore.ts
import { createArtifactsSlice } from './chatStore.artifacts';
import { createToolCallsSlice } from './chatStore.toolCalls';
// ...

export const useChatStore = create<ChatStore>()((set, get, api) => ({
  // initial state
  ...initialState,
  // sliced actions
  ...createArtifactsSlice(set, get, api),
  ...createToolCallsSlice(set, get, api),
  ...createPersistenceSlice(set, get, api),
  ...createStreamHandlersSlice(set, get, api),
  // top-level / cross-cutting actions remain inline
}));
```

**Option B — Module-level helpers.** Pull the per-action body out as a pure function `addArtifactImpl(state, artifact)` that takes the current state and returns the new state. Keep the action wrapper inline in chatStore.ts, just calling the helper. Simpler; doesn't need StateCreator types but produces less clean files. Use only if the slice pattern proves too invasive.

### Migration steps (do in this exact order)

1. **Define the full ChatStore type** explicitly in `types.ts` (it's currently inferred from the implementation).
2. **Extract artifacts** first — it's the most self-contained slice, ~400 lines, depends only on `streaming.artifacts`. Verify chat works end-to-end before continuing.
3. **Extract toolCalls** — similar isolation level. Verify.
4. **Extract persistence** — the loadConversation + breadcrumb logic. Verify reload-mid-stream still works (the gnarliest path).
5. **Extract streamHandlers last** — the largest, most cross-cutting. Splitting this needs care because handlers call into ALL other slices via `get()`. After this lands, chatStore.ts is ~700 lines of composition + cross-cutting actions.

### Risk

- Medium. Zustand's `subscribe`/`getState` semantics are preserved, but circular dependency risk is real if slices import each other. If you hit a circular import, the answer is to push shared logic into a `chatStore.helpers.ts` module that both slices import.
- The eventBus subscribers at the bottom of chatStore.ts (`workspace:changed`, `auth:logout` listeners) must stay in chatStore.ts itself — they reference `useChatStore.getState()` and need the file to be the import boundary.

### Verification per step

After each slice extraction, run:

```bash
# In apps/workspace:
npm run dev
# Manually exercise:
# 1. Send a chat message; tool chip + artifact card render correctly
# 2. Reload mid-stream; conversation reconstructs
# 3. Switch workspace; chatStore resets cleanly
# 4. Logout; chatStore resets cleanly
```

If any of these regress, revert the slice and re-plan.

---

## Tier 2D — Split `Session.tsx` (1,762 lines → ~5 files)

`Session.tsx` is the parent of `MessageItem`. The render tree inside MessageItem is large because every chat surface (routing chip, presence, header, working log, prose, plan card, artifacts, footer, follow-ons) is inlined.

### Target structure

```
apps/workspace/src/components/workspace/
├── Session.tsx                                 # ~400 lines — top-level: layout, scroll, conversation routing
├── chat/MessageItem.tsx                        # ~400 lines — composition of the sub-components
├── chat/MessageItem.RoutingChip.tsx            # ~50 lines (extracted from Session.tsx:565-570)
├── chat/MessageItem.Presence.tsx               # ~50 lines (the "Thinking" shimmer block)
├── chat/MessageItem.WorkingLog.tsx             # ~250 lines (segments → tool / consultation / reasoning bullets)
├── chat/MessageItem.Prose.tsx                  # ~200 lines (text + plan card + audience variants)
├── chat/MessageItem.Artifacts.tsx              # ~200 lines (the resolvedArtifacts.map + ArtifactDownloadCard / Placeholder)
├── chat/MessageItem.Footer.tsx                 # ~150 lines (feedback, actions, follow-ons)
└── chat/MessageItem.SafetyBanners.tsx          # ~50 lines (live + persisted safety warning render)
```

### Strategy

Extract subcomponents one by one. Each extraction:
1. Pulls a contiguous JSX block out of MessageItem
2. Wraps it in a `React.memo`'d component that takes only the props it needs
3. Replaces the inline JSX with `<SubComponent {...props} />`
4. Verify visually (dev server) before next extraction

**Order (lowest → highest risk):**

1. **SafetyBanners** — already a contiguous block, two-line render. ~50 LOC. ~5 min.
2. **Presence** — the "Thinking" shimmer. ~50 LOC. ~5 min.
3. **RoutingChip** — the auto-routed indicator. ~50 LOC. ~5 min.
4. **Footer** — feedback + actions + follow-ons. ~150 LOC. ~20 min.
5. **Artifacts** — the artifact card renderer loop. ~200 LOC. ~30 min.
6. **WorkingLog** — segment iteration + tool / consultation / reasoning rendering. ~250 LOC. ~45 min.
7. **Prose** — StreamingText + PlanCard + audience variants. ~200 LOC. ~45 min.

After all extractions, MessageItem itself is ~400 lines of orchestration: prop derivation + sub-component composition. Session.tsx top-level (around it) is unchanged.

### Common pitfall

`React.memo` requires stable prop references. Some current Session.tsx code computes objects inline:

```tsx
<SubComponent options={{ a: 1, b: 2 }} />  // breaks memo
```

When extracting, wrap such props with `useMemo` or pull them up into stable references.

### Risk

- Low. Pure JSX extraction with explicit prop passing. Type errors caught at compile time; render bugs caught visually in 30 seconds of dev-server testing per extraction.

### Verification per extraction

After each subcomponent extraction:

```bash
# In apps/workspace:
npm run dev
# Page should render identically. If it doesn't, the props you passed
# don't include something the inline version implicitly closed over.
```

---

## What I already did (so the next person doesn't repeat it)

This session shipped:

| Change | LOC | Files |
|---|---|---|
| Deleted `agentHandler.ts` + `useAgentStream.ts` (dead chain — never wired to a component) | -460 | 2 deleted, 3 re-exports cleaned |
| Removed deprecated `artifact_block` consumers in chatStore (BE no longer emits) | ~30 | chatStore.ts |
| Removed deprecated `artifact_content_delta` consumer (BE never emitted) | ~10 | chatStore.ts |
| Updated `ContentBlockType` + `ContentDelta` union types to drop dead variants | small | types.ts |
| Created `lib/conversation/messageState.ts` pure resolver | +85 (new file) | new |
| Wired Session.tsx to use `resolveMessageState` for toolCalls + artifacts | -30 net | Session.tsx |
| DRY'd 5 inlined `chat:open_doc_panel` emit sites into `_emitOpenDocPanel` helper | -30 net | chatStore.ts |
| **`tsc --noEmit` passes with zero errors** | | |

## What's NOT done

- Tier 2C: chatStore.ts split → 4-5 files
- Tier 2D: Session.tsx split → 5+ subcomponents

Both require dev-server verification per step. Allocate one focused FE-team session (a single afternoon, ~4-6 hours total) and follow the migration steps above strictly. Don't stack 2C and 2D in the same commit — split them so a regression in one doesn't block the other.
