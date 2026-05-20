# 2026-05 Frontend Update — Definitive Brief

**Status:** This is the canonical brief for the May 2026 backend changes that affect the FE. Earlier drafts of this doc described several markup conventions (`[CONFIDENCE:...]` markers, `## Where we left this` heading, `## What we've done on this` heading, `[ESTIMATE]` / `[VERIFY]` tags, "Bringing in X / X says:" delegation template) that have been **removed**. The cleanup section below is explicit about what to render and what NOT to render.

## Rendering principle

The standard the user has set for the platform is RAW, PURE, professional output. Senior associates and partners do not put confidence dots on their memos. They do not write under stock chatbot headings. They do not flag uncertainty with bracketed status tags. **Quality is in the WORK** — in the prose, in the artifact, in the citations. Render the agent's output the way a senior practitioner's memo gets read: paragraphs first, structure only when the content earns it.

---

## 1. Wire-level fixes (read first)

These fix concrete UX issues. All shipped this session.

### 1a. `tool_progress` events flush LIVE during execution
Pre-fix, progress events were buffered and dumped after the tool finished — a 60-second `vault_analyze_corpus` showed nothing on the wire for the whole minute. Post-fix, events flush the moment they arrive. **FE action:** if you previously delayed rendering progress because bursts looked weird, remove that.

### 1b. Exactly one `content_block_stop` per tool block, with metadata
Pre-fix, every tool block got TWO `content_block_stop` events at the same `index` — the LLM provider's plain stop, then the post-execution stop with metadata. Between them, `tool_executing` / `tool_progress` / `tool_result` arrived for an "already-closed" block, scrambling the working log and interleaving tool events with the next round's text. Post-fix, the single close arrives at the END of the lifecycle with rich metadata.

**FE action:** correlate tool events by `tool_use_id` (stable across all events for one tool), NOT by `block_index` (used for layout only).

### 1c. Tools that fail the consecutive-error gate close cleanly
Pre-fix, when 3 tools failed in a row the safety gate broke out before emitting the failing tool's close events — permanent spinner. Post-fix, close events fire first, then the advisory `error_event`, then the loop breaks. Caught by Hypothesis property tests on first iteration.

---

## 2. New SSE fields

### 2a. `display_label` on `tool_executing` and `tool_result`
Pre-rendered Harvey-style bullet strings — no per-tool branching needed:

| Tool | Input | Label |
|---|---|---|
| `web_search` | `{query: "closing conditions"}` | `Searching the web for "closing conditions"` |
| `vault_search` | `{query: "RWI policy"}` | `Searching vault for "RWI policy"` |
| `firm_knowledge_check` | `{topic: "Aurora IP"}` | `Checking firm history for "Aurora IP"` |
| `create_artifact` | `{title, format: "docx"}` | `Drafting docx: CMA — Sea Point` |
| `delegate_to_agent` | `{to_agent_id}` | `Consulting reviewer-finance` |
| `capiq_query` / `westlaw_query` / `costar_query` | `{query}` | `Querying Capital IQ for "..."` etc. |

Coverage in `cyrenza/pipeline/tool_display.py`. Render directly.

### 2b. `agent_name` on `message_start`
Human-readable name alongside `agent_id`:
```json
{
  "agent_id": "cy_finance_credit_memo_v3",
  "agent_name": "Cy Finance Credit Memo Agent",
  ...
}
```
Use `agent_name` in chrome. Falls back to `agent_id` if not set.

---

## 3. Citations on the wire (UNCHANGED, just stating the contract)

The citation-marker convention has been part of the platform for a while; nothing changed here this session, but the FE rendering is incomplete and needs to land.

The agent emits citation markers inline with claims:

```
[PROV:chunk_id:source_file_id:page]   # vault content
[WEB:url_hash:domain:YYYY-MM-DD]      # web search / fetch
[FACT:fact_id:source_id:kind]          # structured facts
[FIRM:artifact_id:matter_or_topic]     # firm-prior work
[CONSULT:consultation_id:from:to]      # agent-to-agent consult
[CAPIQ:...] / [WESTLAW:...] / [COSTAR:...]  # domain-native data providers
```

The streaming citation buffer transforms these into footnote-style superscripts:
- `[PROV:...]` → `[^1]`, `[^2]`, ...
- `[WEB:...]` → `[^W1]`, `[^W2]`, ...
- `[FACT:...]` → `[^F1]`, `[^F2]`, ...
- `[FIRM:...]` → `[^Φ1]`, `[^Φ2]`, ...
- `[CONSULT:...]` → `[^C1]`, `[^C2]`, ...
- Domain-native: `[^CapIQ1]`, `[^Wlw1]`, `[^CoStar1]`

**FE issue (open, highest priority):** these are appearing as raw `[^W1]` text in the rendered chat output today. The FE markdown renderer needs to (a) render footnote-reference syntax `[^...]` as superscript clickable elements, and (b) on click, open a **right-side slide-in panel** showing the cited source. The aggregated citation list is already on the wire — `message_delta.citations` carries one entry per marker keyed by `marker_id` (`[^W1]`, `[^1]`, etc.). Sources should NOT render as a bottom-of-message appendix; the side panel pattern keeps the chat clean and works across messages. Full contract — including per-source-type panel content, behaviour, and acceptance check — is in `docs/frontend/citation-footnote-rendering.md`.

---

## 4. What's on the wire — text conventions

The agent now writes professionally. Two text patterns the FE may want to detect (both render fine as plain prose, the detection is for optional polish):

### 4a. `Flags:` line at end of substantive deliverables
On turns that produce a substantive deliverable (artifact, multi-step analysis), the agent ends with a `Flags:` line listing 0–5 items the user should know that sit OUTSIDE the formal artifact:

```
Flags: (1) Aurora's 60-day working-capital reference in the LOI conflicts with the SPA model's 90-day; (2) Section 280G analysis still pending counsel input.
```

When empty: `Flags: none.` This is the conversational equivalent of an associate's email when they hand you a memo. Lives in the **chat**, never inside the artifact (the artifact follows industry conventions — credit memos have "Risk Considerations," etc.).

**FE action:** optional. The line renders fine as prose. If you want to highlight it, pin it as a chip group below the artifact card. Render the empty case (`Flags: none.`) as a stable presence — it's itself a trust signal. **Do not over-design** — a small italic line below the artifact is plenty.

### 4b. Tool failure narration in prose
When a tool returns nothing, the agent accounts for the gap in 2–4 flowing sentences embedded in the response. Example:

> "We checked the Aurora Holdings deal vault and the matter folder; no current ABC certificate is on file, most likely because it is still with target's counsel for signature given the closing schedule. Two options here — draft a placeholder we can swap at signing, or pause this line of analysis until the executed copy lands."

**FE action:** none. This renders as natural prose. **Do not** detect this and render it as a structured "Couldn't find this" card with labelled fields — that would re-introduce the chatbot pattern we just removed.

---

## 5. Plan Mode policy cut: 62 → 27

Curated keeper list (substantive-deliverable agents only):
- **Legal (7):** contract-review, legal-class-action, legal-hsr-filing, legal-ma-due-diligence, legal-securities-counsel, legal-trial-prep, legal-white-collar
- **Finance (7):** finance-credit-memo, finance-fairness-opinion, finance-lbo-model-narrative, finance-pe-deal-execution, finance-s1-section-drafting, finance-sell-side-advisory, valuation-analysis
- **Insurance (3):** insurance-claims-reserve-analysis, insurance-directors-officers, insurance-reinsurance-treaty-review
- **CRE (3):** cre-investment-memo, cre-underwriting, cre-valuation
- **Residential RE (2):** residential-property-valuation, residential-appraisal-narrative
- **Consulting (2):** consulting-org-redesign, consulting-pe-value-creation
- **Marketing (1):** marketing-crisis-comms
- **Business (2):** business-policy-draft, business-sox-narrative

Plan Mode still triggers on other agents when a workflow has `plan_mode_policy: always` (107 of 200 catalog procedures). No FE changes — `message_start.plan_mode` and `plan_phase` fields are unchanged. CI gate locks the keeper list.

---

## 6. `show_thinking` toggle on `ChatRequest`

`ChatRequest.show_thinking: bool = True` — when False, thinking blocks are suppressed in the SSE stream. Default stays True for now.

**FE work needed:**
1. Per-conversation toggle ("Show reasoning / Hide reasoning") wired to `show_thinking`. Persist per-user.
2. **"[Agent name] is thinking…"** presence indicator — shows after `message_start`, replaced by first text delta. Animated dots is fine.

Once both are in place, signal readiness — backend default flips to False.

---

## 7. House style and per-tenant reviewer customization (backend-applied)

When a tenant has `FirmHouseStyleRow` configured (admin endpoint `/v1/admin/firm-knowledge/house-style`), the firm's voice + drafting conventions + preferred standing positions flow into every system prompt. The agent's output reflects them automatically.

When a tenant has `TenantPromptOverrideRow` rows whose `agent_id_pattern` matches a reviewer (e.g. `system-reviewer*`, `system-reviewer-finance*`, `system-reviewer-finance-credit`), those overrides layer on top of the platform reviewer.

**FE work (admin UI only):** add reviewer agents to the `agent_id_pattern` selector in your `TenantPromptOverrideRow` admin UI:
- `system-reviewer*` — applies to every reviewer
- `system-reviewer-{vertical}*` — vertical-specific
- `system-reviewer-{vertical}-{archetype}` — archetype-specific

Pattern matching now supports generic `prefix*` globs (extended this session).

---

## 8. CRITICAL — what the agent NO LONGER emits

These conventions were tried, shipped, then **removed in this session** because they polluted the professional output. **Do not look for them, do not render them, do not build UI for them.**

> **Wire-level enforcement.** All five decoration patterns below — `[CONFIDENCE:...]`, `[ESTIMATE]`, `[UNVERIFIED]`, `[VERIFY]`, `[SPECIALIST REVIEW]` — are now **stripped server-side in the streaming citation buffer** (`cyrenza/pipeline/prov_streaming.py`) before any text reaches the SSE wire. This is the backstop for cases where the model leaks them despite the prompt prohibition. Includes whitespace/punctuation cleanup and cross-chunk hold-back so a marker that splits across stream chunks still vanishes cleanly. **You will not receive these markers on the wire**, so any FE code that detects them is purely dead code — rip it out, no transition logic needed. Citation markers (`[PROV:]`, `[WEB:]`, `[FACT:]`, `[FIRM:]`, `[CONSULT:]`, domain-native) are explicitly preserved by the strip and continue to flow through normally.

### Removed: `[CONFIDENCE:level:reason]` markers
Tried as machine-readable confidence tags rendered as colored dots. Removed because senior memos don't carry confidence tags. Calibration is now in the prose ("Three of five comparables support this; the remaining two are silent.").

If you have FE code that detects `[CONFIDENCE:` and renders dots — **rip it out**. The backend no longer emits the markers; old conversations may still contain them in stored message text, but new outputs will not.

### Removed: `[ESTIMATE]` / `[UNVERIFIED]` / `[VERIFY]` / `[SPECIALIST REVIEW]` bracket tags
Tried as inline uncertainty markers. Removed because they're machine-readable status tags — chatbot decoration. Uncertainty now lives in sentences ("I have not been able to verify X," "Subject to confirmation of the disclosure schedule").

If you have FE code that detects these bracket tags and renders badges — **rip it out**.

### Removed: `## Where we left this` section heading
Tried as the entity-continuity opener on memory-loaded turns. Removed because senior practitioners don't write under stock chatbot headings; they pick up a brief in flowing prose ("Picking up from where we left this — last week you decided X."). The directive now instructs prose continuity, not a heading.

If you have FE code that detects `## Where we left this` and renders a "Continuity" callout box — **rip it out**. The agent will no longer emit this heading.

### Removed: `## What we've done on this` section heading
Tried as the firm-knowledge reflex opener on substantive turns. Removed for the same reason. Prior firm work is now woven into the answer prose with `[FIRM:...]` citation markers ("On three prior SaaS deals we have held the indemnity cap at 1× purchase price [FIRM:art_123:Project_Aurora]").

If you have FE code that detects `## What we've done on this` and renders a "Firm precedent" callout — **rip it out**.

### Removed: "Failure narration" labelled section
The 4-step template (`WHAT YOU CHECKED → WHAT YOU FOUND → MOST LIKELY REASON → NEXT MOVE`) led the model to emit "Failure narration" as a literal section header. Removed. The agent now accounts for empty-result tool calls in flowing prose, embedded in the response.

If you have FE code that detects "Failure narration" and renders a "Couldn't find this" card with labelled fields — **rip it out**.

### Removed: "Bringing in X / X says:" delegation template
Tried as the delegation handoff narration. Removed because it read as a chatbot handoff card. The agent now acknowledges consultations in natural prose ("On the bankruptcy treatment of the convertible note, the Restructuring specialist confirmed that the note converts at petition under Section 365.").

The `[CONSULT:...]` citation marker still fires at citation point — that's the data contract, not narration.

If you have FE code that detects "Bringing in" and "X says:" patterns — **rip it out**.

### What replaces all of this
**Nothing on the FE side.** The agent's prose itself carries continuity, firm POV, calibration, failure accounting, and consultation acknowledgement. Render the prose; let it work.

---

## 9. End-to-end — what the user actually sees

User on a tenant with house-style "first-person collegial, no 'utilize'" + preferred position "indemnity at 1× for SaaS deals" prompts the **Cy Finance Credit Memo Agent**:

> "Update the Aurora Holdings credit memo for the new term sheet."

What the FE renders, top to bottom:

1. **Plan Mode badge** lights up on `message_start` (Cy Finance Credit Memo is on the always-list). After approval: `plan_phase=executing`.
2. **First tool bullet (live):** `Checking firm history for "Aurora Holdings"` — REFLEX firm-knowledge check.
3. **Visible response opens** with paragraph prose (no stock heading), e.g. *"Picking up from where we left this — at our last touch on 2026-04-22 you settled on a 1.0× indemnity cap and SOFR + 425 margin for Aurora's revolver. The revised term sheet shifts SOFR + 450 and adds a 6-month covenant suspension that warrants attention."*
4. **More live tool bullets** as needed: `Reading file aurora_term_sheet.pdf`, `Searching vault for "Aurora indemnity history"`, etc.
5. **Analysis follows** in first-person voice ("we recommend…"). Where confidence is partial, written into the prose: *"Three of five comparables support this margin step-up; the remaining two are silent."* Where uncertainty is real, named in a sentence: *"We have not located precedent in our prior Aurora work for the proposed 6-month covenant suspension."* No coloured dots, no `[CONFIDENCE:...]` tags, no `[ESTIMATE]` markers.
6. **Citations inline** at the point of each claim: `... revolver pricing [^1] ... [^W2] ... [^Φ3]` (rendered as superscripts that link to the source list).
7. **If a vault search comes up empty**: 2–4 sentences of prose accounting woven into the response — no labelled "Failure narration" header.
8. **If the agent consults restructuring**: natural prose acknowledgement ("On the bankruptcy treatment of the convertible note, the Restructuring specialist confirmed the note converts at petition under Section 365 [^C1]") — no "Bringing in / says:" template.
9. **Artifact card** with download link.
10. **`Flags:` line** below the artifact: *"Flags: (1) Aurora's 60-day working-capital reference in the LOI conflicts with the SPA model's 90-day; (2) Section 280G analysis still pending counsel input."*

**Critically, this output is paragraph-driven, not heading-heavy.** A senior memo has a few headers (Background, Analysis, Conclusion) when needed; it does not have a `##` for every paragraph. The cleaned-up `OUTPUT FORMAT` block now actively directs against the chatbot reflex of structuring everything under `##` headings.

---

## 10. Migration checklist (in execution order)

### Wire / SSE layer
1. Stop treating early `content_block_stop` as the final state for tool blocks — the new contract has it after `tool_result` with metadata
2. Switch tool state correlation to `tool_use_id`, not `block_index`
3. Render `display_label` directly on tool bullets — drop any per-tool prose mapping
4. Render `tool_progress` live — phase chip + percent + message
5. Use `agent_name` from `message_start` as the user-facing label

### Citation rendering (HIGHEST PRIORITY — currently broken)
6. Render markdown footnote references (`[^N]`, `[^Wn]`, `[^Fn]`, `[^Φn]`, `[^Cn]`, `[^CapIQn]`, `[^Wlwn]`, `[^CoStarn]`) as superscript clickable elements with hover tooltips
7. Build the source side panel (slide-in from right; replaces on next click; closes on X / outside / Esc) — full contract in `docs/frontend/citation-footnote-rendering.md`
8. Wire footnote click → look up by `marker_id` in `message_delta.citations` → render appropriate panel content per `source_type` (web / vault / fact / firm / consultation / domain-native)
9. Do NOT add a bottom-of-message source appendix — the side panel covers discoverability
10. Artifact-side appendices (`## Sources` / `## Web Sources` / `## Key Facts` / `## Firm Prior Work` / `## Consultations`) still render inside generated artifacts (DOCX, PDF, PPTX) — that's the renderer's job and is unchanged

### Cleanup — rip out FE code that targets removed patterns
11. Remove any handler / detector / renderer for `[CONFIDENCE:level:reason]` markers
12. Remove any handler for `[ESTIMATE]` / `[UNVERIFIED]` / `[VERIFY]` / `[SPECIALIST REVIEW]` bracket tags
13. Remove any handler that detects `## Where we left this` and renders a Continuity callout
14. Remove any handler that detects `## What we've done on this` and renders a Firm-precedent callout
15. Remove any handler that detects "Failure narration" and renders a labelled card
16. Remove any handler that detects "Bringing in X" / "X says:" patterns

### Polish — small additions
17. Stack consecutive tool calls as a bulleted group, not separate cards (Harvey reference UX)
18. Style thinking blocks — italic/dim, auto-collapse on `content_block_stop`, animated cursor while active
19. Add the "[Agent name] is thinking…" presence indicator (so backend can flip `show_thinking` default to False)
20. Add the "Show reasoning / Hide reasoning" toggle wired to `ChatRequest.show_thinking`
21. Render `Flags:` line as a small italic line below the artifact card (optional polish — renders fine as prose without this)

### Admin UI
22. Add reviewer agent presets to the `TenantPromptOverrideRow` admin `agent_id_pattern` selector (`system-reviewer*`, `system-reviewer-finance*`, etc.)

---

## 11. Test fixtures for canonical event sequences

If you want canonical examples while building:

| Test | Locks |
|---|---|
| `tests/test_sse_wire_invariants_property.py` | 5 properties × 100 random scenarios — wire lifecycle invariants |
| `tests/test_tool_block_lifecycle.py` | One stop per tool block; correct ordering |
| `tests/test_tool_progress_live_flush.py` | Progress flushes during execution |
| `tests/test_tool_display_label.py` | Per-tool `display_label` strings |
| `tests/test_stream_agent_name.py` | `agent_name`; consultation directive (post-cleanup) |
| `tests/test_prompt_voice_rules.py` | Voice block + 195-agent sweep + anti-confidence-markup guard |
| `tests/test_prompt_entity_continuity.py` | Continuity directive — prose-driven, anti-heading guard |
| `tests/test_prompt_firm_pov_and_house_style.py` | Firm POV reflex (prose-incorporation), house style |
| `tests/test_prompt_failure_narration.py` | Failure prose directive — anti-template guard |
| `tests/test_plan_mode_policy_distribution.py` | 27-agent always-list lock |
| `tests/test_reviewer_tenant_customization.py` | Reviewer override loading |

---

## 12. What's NOT shipped (so you don't go looking)

- **Per-tenant agent renaming** — deliberately dropped. Canonical "Cy Finance Credit Memo Agent" naming stays. Bloomberg isn't "Goldman Terminal" at Goldman.
- **Avatar/illustration per agent** — backend exposes `agent_name` and `agent_id`; FE owns the static map.
- **Nightly 160-prompt CI gate** — spec'd at `docs/operations/nightly_160_prompt_gate.md`, not yet implemented.
- **All the markup conventions** in §8 above — tried, removed, gone. Do not build UI for them.

---

## Reference docs

| Doc | Purpose |
|---|---|
| `docs/frontend/2026-05-tier-1-2-3-frontend-update.md` | This doc — definitive 2026-05 brief |
| `docs/frontend/citation-footnote-rendering.md` | **Highest-priority FE work** — full contract for footnote refs + side panel |
| `docs/frontend/tool-and-thinking-rendering-brief.md` | Earlier rendering brief — partially stale; this doc supersedes any conflicts |
| `docs/frontend/plan-mode-brief.md` | Plan Mode contract |
| `docs/frontend/workflow-streaming-brief.md` | Workflow run + SSE attach contract |
| `docs/frontend/workflow-input-collection-brief.md` | Workflow input collection |
| `docs/runbooks/*.md` | Operational runbooks (for on-call, useful background) |
