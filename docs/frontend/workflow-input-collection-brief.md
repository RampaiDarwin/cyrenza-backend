# Frontend Brief — Workflow Input Collection (Plan-Mode Native)

Phase G UX shift. Status: backend live. FE rework required to align the
workflow-run modal with the Plan Mode interaction model.

## TL;DR

The old upfront form ("fill 5 fields, then click Run") is the wrong primitive
for a system that already runs Plan Mode on every plan-worthy turn. We're
collapsing the form to **vault attachments only** and moving all text-input
collection into Plan Mode's clarification phase — the agent asks for context
in chat, exactly the way a senior associate would.

## What changed in the backend

[routers/workflows.py](../../cyrenza/routers/workflows.py) `_validate_required_inputs()`
now hard-requires only **`vault_file`** and **`vault_folder`** inputs. Text and
`context_value` inputs are advisory pre-fills — the validation no longer rejects
the run when they're missing.

```python
_HARD_REQUIRED_INPUT_TYPES = frozenset({"vault_file", "vault_folder"})
```

This means a workflow whose YAML declares:

```yaml
required_inputs:
  - id: acquisition_agreement
    type: vault_file
    required: true              # ← still hard-required
  - id: representation_side
    type: text
    required: true              # ← effectively advisory
```

… will now accept a run posted with `inputs: {acquisition_agreement: "..."}`
and no `representation_side`. The Plan Mode clarification phase collects the
side conversationally before drafting.

## What the FE should change

### 1. Workflow run modal — collapse the form

**Before** (rigid — the user fills out a corporate intake form before the
agent ever responds):

```
┌─────────────────────────────────────────┐
│ Draft No-Shop Provision Review          │
├─────────────────────────────────────────┤
│ Acquisition agreement *                 │
│   [ FILE PICKER ]                       │
│ Representation side *                   │
│   [ TEXT INPUT ]                        │
│ Deal context                            │
│   [ TEXT INPUT ]                        │
│                                         │
│              [ Run Workflow ]           │
└─────────────────────────────────────────┘
```

**After** (chat-native — minimum upfront, agent collects the rest):

```
┌─────────────────────────────────────────┐
│ Draft No-Shop Provision Review          │
│ Estimated 5 minutes · Plan Mode active  │
├─────────────────────────────────────────┤
│ Required:                               │
│  Acquisition agreement (PDF or DOCX)    │
│   [ DROP FILE HERE ]                    │
│                                         │
│ ▸ Optional context (skip — agent asks)  │
│                                         │
│              [ Start ]                  │
└─────────────────────────────────────────┘
```

Specifically:

- **Hard-required inputs** (rendered above the fold):
  Only `type=vault_file` and `type=vault_folder` inputs whose YAML has
  `required: true`. These show as file/folder pickers.
- **Optional context** (collapsed by default, "▸ Optional context" expander):
  All `type=text` and `type=context_value` inputs — regardless of their
  `required` flag in the YAML. Power users who know the answers can pre-fill
  to skip a clarification round-trip; everyone else leaves them blank and
  the agent asks.
- **Start button** is enabled as soon as required attachments are present.
  If the workflow has no required attachments at all, Start is enabled
  immediately (the user clicks Start, gets dropped into a chat thread, agent
  asks the first question).

### 2. After Start — it's just a Plan Mode chat

Once the user clicks Start, the FE behavior is identical to the existing
Plan Mode flow:

1. POST to `/v1/workflows/{id}/run` with `stream: true`. Inputs body contains
   only what the user pre-filled (file IDs, plus any optional context the
   user chose to provide).
2. SSE stream begins. `message_start` carries `plan_mode: true,
   plan_phase: "planning"` for plan-mode-flagged workflows (most catalog
   procedures).
3. Agent reads the attached file(s), runs initial tools, then either:
   - Asks clarifying questions in chat (e.g., "Buyer or seller side? Any
     competing-bidder context?")
   - Or emits `## PROPOSED PLAN` directly if the optional context the user
     pre-filled was enough
4. User answers in chat (or approves the plan if it's already structured)
5. Plan card renders → user approves → execution → checkpoints → final
   artifact

The conversation IS the input collection. There's no separate "form" mental
model after Start.

### 3. The workflow library card

No change to the workflow library / gallery view. Cards still show name,
description, vertical, practice area, estimated duration. Clicking a card
opens the new modal.

## Concrete decision rules for the FE

| YAML field type | YAML `required` flag | FE renders as |
|---|---|---|
| `vault_file` | `true` | Hard-required attachment slot, above the fold; Start disabled until present |
| `vault_file` | `false` | Optional attachment slot, above the fold; Start enabled regardless |
| `vault_folder` | `true` | Hard-required folder picker, above the fold; Start disabled until present |
| `vault_folder` | `false` | Optional folder picker, above the fold; Start enabled regardless |
| `text` | (any) | Inside collapsed "Optional context" expander |
| `context_value` | (any) | Inside collapsed "Optional context" expander |

The FE no longer needs to differentiate `text-required: true` from
`text-required: false` — both go in the optional expander. The backend has
deprecated text/context_value as hard-required inputs.

## What the user experiences in two scenarios

### Scenario A — workflow with required vault file (e.g., No-Shop Review)

1. Click "Draft No-Shop Provision Review"
2. Modal: drop `04_Draft_Acquisition_Agreement.docx` into the slot
3. Click Start (no other fields touched)
4. Stream opens → "Planning" badge appears
5. Agent reads document, calls `vault_search` + `firm_knowledge_check`
6. Agent in chat: *"Two questions before I plan: (1) buyer or seller side?
   (2) any competing-bidder context I should pressure-test against?"*
7. User: "Buyer-side. Rumored competing bidder."
8. Agent: emits `## PROPOSED PLAN` with two `## CHECKPOINT` markers
9. Plan card renders → user clicks Approve
10. Execution → halts at checkpoint → Confirm → final artifact

**Total user actions before the agent starts working: 1 file drop + 1 click.**

### Scenario B — workflow with no required attachments (e.g., Brand Strategy)

1. Click "Develop Brand Strategy"
2. Modal: just the description + Start button (nothing to attach)
3. Click Start
4. Stream opens → "Planning" badge appears
5. Agent in chat: *"What's the brand context? Industry, current positioning,
   key audiences, and what are you trying to achieve with this strategy?"*
6. User answers conversationally
7. Agent emits `## PROPOSED PLAN`
8. Continues from there

**Total user actions before the agent starts working: 1 click.**

### Scenario C — power user who knows the inputs

1. Click "Draft No-Shop Provision Review"
2. Drop the document
3. Expand "▸ Optional context"
4. Pre-fill: representation_side = "buyer"; deal_context = "Rumored competing bidder"
5. Click Start
6. Stream opens → agent skips the clarification round and goes directly to
   `## PROPOSED PLAN` because it has everything it needs

The optional expander is the escape hatch for power users; everyone else
ignores it.

## Backwards compatibility

- **Existing FE that submits all required text inputs** continues to work
  unchanged — the backend accepts them just like before. They're treated as
  optional pre-fills.
- **Existing FE that submits only required vault files** now succeeds (used
  to fail with 422). This is the entry point to the new UX.
- **Existing FE that omits required vault files** still fails with 422 — that
  contract is preserved.

## Tests locking the new behavior

[tests/test_workflows_unified.py](../../tests/test_workflows_unified.py):

- `test_catalog_run_text_inputs_optional_under_plan_mode` — submits empty
  `inputs: {}` to a workflow with required text fields; expects validation
  to pass (no 422)
- `test_catalog_run_vault_file_still_hard_required` — submits text-only
  inputs to a workflow with a required vault_file; expects 422 with
  `acquisition_agreement` in `missing`
- `test_catalog_run_validates_required_inputs` — original validation test
  still passes (vault attachments hard-required behavior)

## Estimated FE work

- 1-2 days for a senior FE to redesign the modal (drop the multi-field form,
  build the file-drop + collapsed expander UI)
- Reuses the existing Plan Mode rendering (plan cards, checkpoint chips) for
  the post-Start flow — no new components needed there
- Minor: workflow library card may want a small "Plan Mode" pill for plan-
  mode-flagged workflows, signalling "this one will ask clarifying questions"

## Why this is the right call

- **One input-collection pattern, not two.** The Plan Mode clarification
  phase is already the right surface for context-gathering. Forcing users
  through a second pattern (the form) duplicates work and creates rigidity
  the rest of the system doesn't have.
- **The agent is better at asking questions than the form is at predicting
  them.** The real run we just observed had the agent asking questions the
  user didn't even know to put in a form ("public-target structural anomaly
  in the SPA — should I treat as private or public?"). The form can't do that.
- **Lower bar to start.** One file drop + one click. Naive users get to
  results faster; power users still have the optional expander.
- **Aligns with how Harvey, Hebbia, and Glean work.** The market has moved
  to chat-native input collection. The form is the legacy pattern.
