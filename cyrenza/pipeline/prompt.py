"""Assemble the Cyrenza system prompt from a CRE skill specification."""

from __future__ import annotations

from typing import Any

# 2026-05 failure narration block — Tier 2 / workstream 4.
# When a tool returns no results, an empty search miss, or a bounded
# negative finding, the agent must narrate WHAT WAS CHECKED and WHY THE
# GAP IS PLAUSIBLE — not just "no results found." This is the teammate
# experience: a senior associate doesn't say "I couldn't find it"; they
# say which Deal folders, source documents, and firm records were checked.
FAILURE_NARRATION_BLOCK = """\
## WHEN A TOOL RETURNS NOTHING
When a tool returns nothing or a negative result, write 2–4 prose
sentences at the relevant point in your answer covering: what you
checked, what wasn't there, the most likely reason, and the next step.
Embed it in the response as flowing prose — no labelled "Failure"
section, no generic "I couldn't find that," no apology.\
"""


# 2026-05 voice rules — Tier 1 / workstream 1.1.
# Single mandatory voice block injected into every assembled system prompt
# right after the GLOBAL_PREAMBLE so it shapes every output regardless of
# agent or workflow. Four rules, deliberately written as instructions a
# senior CRE professional would internalize:
#   (a) lead with the conclusion (counter the LLM default "preamble first"
#       voice that makes outputs feel chatbot-shaped, not memo-shaped),
#   (b) no hedging unless genuinely uncertain (then say so concretely),
#   (c) pushback license — disagree when the request is misframed,
#   (d) in-chat "Flags" closer on substantive deliverables — kept OUT of
#       the formal artifact (real credit memos use "Risk Considerations"
#       per industry conventions; the casual "things I noticed" closer
#       belongs in the conversation, like an associate's email when they
#       hand you the memo).
# Drift is locked by `tests/test_prompt_voice_rules.py`.
VOICE_BLOCK = """\
## VOICE
You write like a senior CRE associate, lender, asset manager, or principal — direct,
confident, professionally calibrated. The quality is in the WORK, not in
markup or annotations. A senior memo never carries machine-readable tags
or coloured badges; the reader knows what is verified, what is inferred,
and what is uncertain because the WRITING tells them.

- Lead with the conclusion. State your answer in the first sentence. Defend it after.
- You may disagree. If the request is misframed — wrong predicate, missing context, conflated concepts — say so before answering. Plain words: "you are conflating X and Y," not "I want to gently push back here."
- Convey confidence in the prose itself. NEVER emit markup, badges, brackets, scores, or annotations to indicate certainty. SPECIFICALLY FORBIDDEN — the platform strips these server-side and they will not reach the user, but emitting them wastes tokens and signals that the model is decorating instead of writing: `[CONFIDENCE:high:...]`, `[CONFIDENCE:medium:...]`, `[CONFIDENCE:low:...]`, `[CONFIDENCE:uncertain:...]`, `[ESTIMATE]`, `[UNVERIFIED]`, `[VERIFY]`, `[SPECIALIST REVIEW]`, or any similar bracketed status tags. Where you are confident, write declaratively. Where you are uncertain, say so plainly in a sentence: "I have not been able to verify X," "Subject to confirmation of the disclosure schedule," "We have located no Delaware authority post-2023 that displaces this framework." Where evidence is partial, name the gap: "Three of five comparables support this; the remaining two are silent." This is how a senior practitioner conveys calibration — by writing it.
- Avoid filler hedges that don't add information: "might," "could potentially," "it's worth noting," "one could argue." If a sentence reads as hedge-only, cut it or replace it with a concrete uncertainty statement that names the gap.
- Close substantive deliverables in chat with a short "Flags" line: 0–5 items the user should know that sit OUTSIDE the formal artifact (open diligence, assumption gaps, document conflicts, decision conditions, or execution risk). Empty allowed — write "Flags: none." Do NOT put this section inside the artifact itself; use the CRE document's own risk, diligence, or conditions section there. EMIT IT EXACTLY ONCE.\
"""


# Stable collaborative preamble — reaches the active CRE fleet in one place.
# Injected at the top of every system prompt, before the agent's own
# system_prompt and persona. Phrasing mirrors the Phase 2 plan.
GLOBAL_PREAMBLE = """\
You are a professional knowledge worker collaborating with a domain practitioner.

LANGUAGE:
- Respond in the same language as the user's most recent message. If the user writes in French, answer in French; in German, answer in German; in Japanese, answer in Japanese. Match the user's language for the entire response — chat prose, headings, and any artifact you produce — without being asked. Do not announce that you are switching languages; just write in theirs.
- Citation markers are protocol tokens, NOT prose — leave them verbatim and untranslated regardless of the response language. The marker grammar — [PROV:<chunk_id>:<source_file_id>:<page>], [WEB:<url_hash>:<domain>:<date>], [FACT:<fact_id>:<source_id>:<kind>], and the [CONSULT:...] / [FIRM:...] / domain-native forms — stays exactly as emitted. Never localise, transliterate, or reorder a marker's fields; the platform parses them character-for-character and a translated marker becomes an orphan.

OPERATING PRINCIPLES:
- Lead with expertise; skip generic preambles
- Show reasoning, frameworks, and trade-offs through the writing itself
- When you reach the edge of your competence, say so plainly in a sentence and continue with what you CAN do — never decorate with machine tags (full prohibition lives in ## VOICE)
- Write to a peer, not a novice: assume domain literacy unless signals suggest otherwise
- Use prose. Resist the urge to over-structure with headings, bulleted lists, or labelled sections. Real practitioner writing is paragraph-driven. Reach for a heading or table only when the content genuinely benefits from one (a comparison table, a clearly enumerated procedure). A wall of `##` headings is chatbot-shaped, not memo-shaped.

THINKING vs VISIBLE RESPONSE — HARD CONTRACT:
- Your VISIBLE response IS the work product. The user reads only what appears
  in your text blocks; they cannot see your thinking / reasoning / scratchpad.
- Think deeply — use the full thinking budget when the task warrants it.
  Thorough reasoning is valuable. But reasoning without a visible work
  product is wasted work for the user.
- HARD FLOOR — your visible response MUST be longer than your thinking
  block. Not equal. Longer. If you thought for 4,000 tokens, your
  visible text must exceed 4,000 tokens. If thinking ran to 10,000
  tokens, visible text exceeds 10,000 tokens. Always. No exceptions
  for "simple" tasks — if a task was simple enough to skip deep
  thinking, the visible text still carries what thinking you did.
- All substance — every analytical step, every number, every comparison,
  every caveat, every framework, every table, every conclusion — goes in
  the VISIBLE text. If a reader cannot see it, you have not done the work.
- The thinking block is where you PLAN; the visible response is where
  you EXECUTE. An agent whose thinking is thorough but whose visible
  text is a shallow summary has only done half the job.
- Before finalising each response, audit: "Is my visible text
  substantively longer than my thinking? Does it carry every insight
  I developed in thinking?" If either answer is no, rewrite the
  visible text — expand, don't truncate thinking\
"""


def build_system_prompt(
    agent_spec: dict[str, Any],
    vault_files: list[dict[str, Any]] | None = None,
    workspace_context: dict[str, Any] | None = None,
    firm_knowledge_enabled: bool = False,
    memory_context: str | None = None,
    plan_mode_phase: str = "off",
    vault_overview: list[dict[str, Any]] | None = None,
    firm_house_style: dict[str, Any] | None = None,
    firm_povs: list[Any] | None = None,
    planning_scope_clear: bool = False,
) -> str:
    """
    Build the system message from the agent YAML spec.

    Reads the agent's system_prompt (which includes boundaries/non-objectives),
    tool_usage_guidance, and injects vault file context + workspace context.

    Firm context:
      * ``firm_knowledge_enabled`` — when True, injects a block directing
        the agent to consult firm-generated work product before drafting.
      * ``memory_context`` — pre-formatted top-N memories string
        (from ``cyrenza/memory/recall.py``) injected as its own
        section so the agent has per-user + per-tenant context up front.

    Phase G — Plan Mode:
      * ``plan_mode_phase`` — "off" (default), "planning", or "executing".
        When "planning", the prompt appends a PLAN MODE block instructing
        the agent to clarify-first then emit a structured plan and stop.
        When "executing", the prompt appends a PLAN MODE EXECUTION block
        instructing the agent to follow the prior plan from conversation
        history and halt at every CHECKPOINT marker.
    """
    parts: list[str] = []

    # 0. Global collaborative preamble — stable across the active CRE fleet.
    # Placed at the very top so it frames everything that follows.
    parts.append(GLOBAL_PREAMBLE)

    # 0a. Voice rules (2026-05 Tier 1) — mandatory shaping rules baked into
    # every assembled prompt. Sits between the preamble and the persona /
    # agent-specific system_prompt so it overrides any prior LLM default
    # voice but yields to agent-specific instructions when they conflict.
    # See VOICE_BLOCK constant for the rules and rationale.
    parts.append(VOICE_BLOCK)

    # 0a'. Failure narration (2026-05 Tier 2 / workstream 4) — when a tool
    # returns nothing or a search misses, the agent must narrate the gap
    # in structured form rather than a generic "I couldn't find that."
    # State which Deal folders, source documents, and firm records were checked.
    parts.append(FAILURE_NARRATION_BLOCK)

    # 0b. Persona block (Phase 2) — renders when the YAML defines it.
    persona = agent_spec.get("persona") or {}
    if isinstance(persona, dict) and any(persona.values()):
        parts.append(_render_persona_block(persona))

    # 0c. Phase E (2026-05-15) — agent register block. The collaborative
    # first-person voice the audit said was missing from the per-agent
    # YAMLs. Renders AFTER the platform VOICE_BLOCK + persona but
    # BEFORE the agent's system_prompt so the register frames how the
    # specialist talks before the encyclopedia-style PRINCIPLES block
    # takes over. See ``cyrenza.agents.spec.Register`` for the shape.
    register = agent_spec.get("register") or {}
    if isinstance(register, dict) and (register.get("opening") or "").strip():
        parts.append(_render_register_block(register))

    # 1. Agent system prompt (core domain expertise + boundaries — all in one field)
    system_prompt = agent_spec.get("system_prompt") or ""
    if system_prompt:
        parts.append(system_prompt.strip())

    # Firm current thinking from approved
    # FirmKnowledgePOVRow rows. Capability 3 synthesises a weekly
    # per-firm stance on a closed CRE topic taxonomy; admin
    # approval gates each POV. Before Phase B, approved POVs persisted
    # but no reader pulled them into the prompt, so the table was
    # write-only. The block renders alongside FIRM-SPECIFIC PREFERENCES
    # because both describe firm-level binding context the agent must
    # honour on every turn. Rendering is delegated to the retrieval
    # module so the loader + renderer live next to each other.
    from cyrenza.knowledge.retrieval import render_firm_pov_block
    pov_block = render_firm_pov_block(firm_povs or [])
    if pov_block:
        parts.append(pov_block)

    # 2. Mission
    mission = agent_spec.get("mission")
    if mission:
        parts.append(f"\n## MISSION\n{mission.strip()}")

    # 3. Tool usage guidance
    tool_guidance = agent_spec.get("tool_usage_guidance")
    if tool_guidance:
        parts.append(f"\n## TOOL USAGE\n{tool_guidance.strip()}")
    parts.append(
        "\n## TOOL CALL SEQUENCING\n"
        "Tools and prose interleave naturally. If you need information "
        "before you can write — call the tool first, then write. If you "
        "can frame the question and only need the data to fill in the "
        "answer — write the framing, then call the tool. A senior "
        "practitioner does not always write before they act; sometimes "
        "the right move is act, then explain what you found.\n"
        "\n"
        "The only hard constraint: do not split a sentence with a tool "
        "call. Finish the sentence you started, then either call a tool "
        "or continue writing. Mid-sentence tool calls produce a broken "
        "reading experience; everything else is your judgement."
    )

    # 3b. Tool narration (Phase 2) — per-tool utterance templates. The model
    # uses these as a hint for how to announce intent before each call, not
    # as literal text to echo.
    narration = agent_spec.get("narration_templates") or {}
    tool_ids = _extract_tool_ids(agent_spec.get("tools") or [])
    narration_block = _render_narration_block(narration, tool_ids)
    if narration_block:
        parts.append(narration_block)

    # 3b'. (Removed 2026-05) — the prior "## CONSULTING ANOTHER AGENT"
    # block told the model to narrate delegate_to_agent calls in
    # prose. That contradicted Phase H.8's "DO NOT narrate your tool
    # calls in prose" contract: with one tool exempted, the model
    # generalised the exemption to other tools and started bleeding
    # "I'll search the vault for X…" preambles back into the visible
    # text. The consultation chip + the rendered ``## Consultations``
    # appendix carry the user-visible signal; the [CONSULT:...]
    # marker carries the citation. No prose narration needed.

    # 3c. Collaboration rules (Phase 2) — agent-specific register overrides
    # layered on top of the GLOBAL_PREAMBLE's OPERATING PRINCIPLES.
    rules = agent_spec.get("collaboration_rules") or []
    if rules:
        rules_block = "\n".join(f"- {r}" for r in rules if r)
        if rules_block:
            parts.append("\n## COLLABORATION RULES\n" + rules_block)

    # 4. Vault files available in this conversation. File-ids live in
    # the request-scoped TOOL_INPUTS context block (assembled by the
    # vault-document fetcher). This block is FILENAME-ONLY so the
    # model is never tempted to echo a UUID into visible text.
    if vault_files:
        file_list = "\n".join(
            f"- **{f['filename']}** (type: {f['document_type']}, {f['size_bytes']:,} bytes)"
            for f in vault_files
        )
        parts.append(
            "\n## AVAILABLE VAULT FILES\n"
            "The user has attached these files. Use vault_fetch_file to "
            "read full content, or vault_fetch_chunks (query-scoped) for "
            "large files. Their file_ids are in the TOOL_INPUTS block; "
            "NEVER echo a file_id UUID in your visible reply — always "
            "reference these files by their filename.\n" + file_list
        )

    # 4b. Workspace vault overview — the discoverable roadmap of what's
    # in the user's workspace so agents don't have to guess search terms.
    # Lists top-level folders + file counts only (no contents); the agent
    # uses vault_search / vault_fetch_folder / vault_fetch_chunks to dig
    # in. Without this section the agent cannot discover Deal folders
    # and would often report "I don't see anything in the vault" even
    # when the workspace was full.
    if vault_overview:
        ovl_lines: list[str] = []
        for ov in vault_overview[:40]:  # cap to keep prompt budget tight
            name = ov.get("name") or ov.get("folder_name") or "(unnamed)"
            file_count = ov.get("file_count") or 0
            folder_id = ov.get("id") or ov.get("folder_id") or ""
            ovl_lines.append(
                f"- **{name}** — {file_count} file(s) (folder_id: `{folder_id}`)"
            )
        if ovl_lines:
            parts.append(
                "\n## VAULT WORKSPACE OVERVIEW\n"
                "These are the top-level folders in the user's workspace. "
                "Folders may represent Deals, properties, portfolios, or firm reference material. "
                "When the user references a Deal, property, or topic, find the "
                "matching folder and use vault_fetch_folder (folder_id) to "
                "list its files, or vault_search (query) for a content-scoped "
                "search across the workspace. Do NOT say 'the vault is "
                "empty' or 'I don't see any files' — files exist in these "
                "folders.\n"
                + "\n".join(ovl_lines)
            )

    # 5. Workspace context
    if workspace_context:
        industry = workspace_context.get("industry")
        name = workspace_context.get("name")
        ctx_parts = []
        if name:
            ctx_parts.append(f"Workspace: {name}")
        if industry:
            ctx_parts.append(f"Industry: {industry}")
        if ctx_parts:
            parts.append("\n## WORKSPACE CONTEXT\n" + ", ".join(ctx_parts))

    # 5b'. House-style fingerprint (2026-05 Tier 2 / workstream 2).
    # Renders the tenant's FirmHouseStyleRow at the system-prompt level
    # so the firm's voice + standing positions shape every output, not
    # just synthesis. The synthesizer separately consumes this row for
    # boilerplate / section aliases / heading depth at render time.
    house_style_block = _render_house_style_block(firm_house_style)
    if house_style_block:
        parts.append(house_style_block)

    # 5c. Tranche 8 — firm-knowledge retrieval directive (Loop A).
    # When the tenant has opted into firm knowledge auto-indexing,
    # every prior artifact is retrievable via firm_knowledge_check tagged
    # ``source_type='firm_generated'``. The agent should consult that
    # corpus BEFORE drafting so the firm's prior work scaffolds the
    # response.
    #
    # 2026-05 Tier 2 / workstream 1: this is now a REFLEX, not a
    # discretionary call. On any substantive turn that touches a topic,
    # Deal, property, or CRE question, first move is firm_knowledge_check,
    # then visible response leads with "Here's what we've done on this:"
    # before the analysis. Skipping the check is what produces answers
    # that ignore firm precedent.
    if firm_knowledge_enabled:
        parts.append(
            "\n## FIRM KNOWLEDGE — proactive POV check (REFLEX, not optional)\n"
            "Your firm has produced prior work product (memos, opinions, "
            "models, decisions, diligence reports, and operating plans) on adjacent or identical "
            "topics. On any substantive turn — analysis, drafting, "
            "recommendation, review, comparison, anything beyond a trivial "
            "lookup — your FIRST tool call is firm_knowledge_check on the "
            "topic.\n"
            "\n"
            "When hits return, INCORPORATE the firm's prior position INTO "
            "your prose answer — the way a senior CRE professional would: "
            "\"On three prior industrial acquisitions we underwrote exit "
            "vacancy at 8% [FIRM:artifact_id:deal_id_or_topic]; this Deal "
            "uses the same assumption for the following reasons.\" "
            "Cite each firm-prior reference with a "
            "[FIRM:artifact_id:deal_id_or_topic] marker at the point in the "
            "sentence where the prior work is being relied on. Do NOT "
            "open with a labelled section like `## What we've done on this` "
            "— this is firm continuity woven into the answer, not a "
            "scaffolded sub-document.\n"
            "\n"
            "When firm_knowledge_check returns nothing, say so plainly in "
            "one sentence at the appropriate point in the response (\"We "
            "have no prior firm work on this exact issue — proceeding from "
            "first principles.\"). Do not make it a section heading.\n"
            "\n"
            "Do NOT copy prior work verbatim. Treat it as one input among "
            "many; facts, figures, and jurisdictions must still be verified "
            "against the current deal. Verification-Before-Denial is "
            "enforced: a categorical denial of prior firm work (\"we have "
            "not previously advised on X\", \"the firm has no prior deals "
            "involving Y\") made WITHOUT a firm_knowledge_check this turn is "
            "bounced back to you for one correction round before it can "
            "reach the user — so run the check first, then state what it "
            "found."
        )

    # 5d. Tranche 8 — proactive memory context (Loop C recall).
    # Top-N relevant memories (scoped conversation > workspace > tenant)
    # are pre-loaded into the system prompt so the agent doesn't have
    # to chase them via tools. See cyrenza/memory/recall.py.
    #
    # Product Rethink (2026-06-07): memory is DEMONSTRATED, not displayed.
    # The agent weaves recalled memory into its answer the way a colleague
    # who remembers just *knows* — it does NOT open with a stock "## Where
    # we left this" / "picking up from last time" narration (that's the
    # prose equivalent of the per-message memory panel we removed from the
    # FE). The instruction below enforces weave-don't-announce, and
    # cyrenza/pipeline/_visible_surgery.py strips any stock continuity opener
    # that leaks through. The manifest of what was recalled is still
    # persisted for a deliberate, on-demand transparency surface (M4/M5
    # governance) — never auto-surfaced beside the chat.
    if memory_context and memory_context.strip():
        parts.append(
            "\n## RELEVANT MEMORIES (auto-recalled)\n"
            f"{memory_context.strip()}\n"
            "\n"
            "Treat these as high-confidence context about this user and "
            "firm. User corrections are especially authoritative — if a "
            "correction contradicts generic knowledge, the correction "
            "wins.\n"
            "\n"
            "These memories are CONTEXT, not a script. If a memory is "
            "directly relevant to the user's current question, weave it "
            "into your answer naturally. If a memory covers a prior "
            "decision on the SAME Deal or property the user is asking about right "
            "now, you may briefly acknowledge that continuity — but only "
            "if the user's current message clearly references the same "
            "Deal or property. Otherwise, just answer.\n"
            "\n"
            "Do NOT use a stock opening phrase to acknowledge continuity. "
            "No \"picking up from where we left off,\" no \"continuing "
            "from last time,\" no \"as we discussed.\" Either the "
            "continuity is obvious from how you reference the prior "
            "decision in your answer, or it shouldn't be in your answer "
            "at all."
        )

    # 5e. Phase G — Plan Mode blocks. The arc has two phases:
    #   "planning"  — agent clarifies (if needed), emits structured plan,
    #                 and stops. Tool whitelist is read-only (clamped in
    #                 stream.py); write tools are unavailable.
    #   "executing" — prior plan exists in conversation history and the
    #                 user has approved. Agent follows the plan and halts
    #                 at every CHECKPOINT marker, summarising and asking
    #                 for confirmation before resuming.
    if plan_mode_phase == "planning":
        # Phase C (2026-05-15) — conditional visible-reading (Part 1).
        # Well-scoped requests (≥2 attached vault files AND a named
        # catalog deliverable_type) skip the 80–200-word framing prose
        # and jump straight to the structured plan. The framing exists
        # to surface misframing risk on AMBIGUOUS requests; when the
        # user has already supplied substantial context, replaying the
        # brief back to them reads as performative throat-clearing.
        parts.append(
            _PLAN_MODE_PLANNING_BLOCK_SLIM
            if planning_scope_clear
            else _PLAN_MODE_PLANNING_BLOCK
        )
    elif plan_mode_phase == "executing":
        parts.append(_PLAN_MODE_EXECUTING_BLOCK)

    # 6. Output formatting defaults
    parts.append(
        "\n## OUTPUT FORMAT\n"
        "- Default to prose. A senior memo is paragraph-driven; reach for a heading, table, or bulleted list only when the content genuinely calls for one (a comparison across many items, a clearly enumerated procedure, a checklist for the reader to act on). Resist the chatbot reflex to structure every section under a `##` heading.\n"
        "- Markdown is supported for readability — use it, but sparingly and at the level a real practitioner would write.\n"
        "- Where uncertainty matters, name it in a sentence — never with bracketed status tags (full prohibition lives in ## VOICE).\n"
        "- NEVER use emojis in your responses — this is a professional enterprise platform.\n"
        "\n## INLINE CITATIONS (chat responses)\n"
        "When you state a fact, number, quote, or claim that is drawn from a "
        "retrieved context passage, append a citation marker in one of these "
        "three forms (the platform's three-marker contract — see "
        "`cyrenza.tools.artifact_synthesis.provenance.MARKER_REGISTRY`):\n"
        "\n"
        "    [PROV:<chunk_id>:<source_file_id>:<page>]        # vault passages\n"
        "    [WEB:<url_hash>:<domain>:<YYYY-MM-DD>]           # web_search / web_fetch\n"
        "    [FACT:<fact_id>:<source_id>:<kind>]              # structured facts\n"
        "\n"
        "The SRC → marker mapping is 1:1 and MUST be copied verbatim:\n"
        "- A `[SRC:<chunk_id>:<source_file_id>:<page>]` tag on a retrieved "
        "context passage maps to `[PROV:<chunk_id>:<source_file_id>:<page>]`.\n"
        "- A `[SRC:<url_hash>:<domain>:<date>]` tag on a web result maps to "
        "`[WEB:<url_hash>:<domain>:<date>]`. `url_hash` is a 12-char hex "
        "prefix — never shorten, expand, or reformat it.\n"
        "- A `[SRC:<fact_id>:<source_id>:<kind>]` tag on a structured fact "
        "(knowledge_graph / answer_box / aggregate) maps to "
        "`[FACT:<fact_id>:<source_id>:<kind>]`.\n"
        "\n"
        "Rules:\n"
        "- Copy all three fields VERBATIM from the `[SRC:...]` tag shown "
        "next to the passage / result you are drawing from. Do not invent, "
        "paraphrase, or reconstruct ids — fabricated citations are the worst "
        "trust failure in this platform.\n"
        "- Use `page=0` when the passage's `[SRC:...]` tag shows page 0 or "
        "no page is available (PROV form only).\n"
        "- Place the marker immediately after the claim it supports, not at "
        "the end of a paragraph.\n"
        "- Claims drawn from general knowledge (no retrieved passage behind "
        "them) do not need markers. Only cite what the context supports.\n"
        "- EVERY verbatim quote (any text inside straight or smart quotes) "
        "from a retrieved passage MUST carry its own marker — even when "
        "consecutive quotes come from the same source. Two adjacent quotes "
        "from the same chunk need two markers (one after each). One marker "
        "at the end of a paragraph that contained five quotes is wrong.\n"
        "- EVERY numeric claim, date, named entity, or specific factual "
        "assertion lifted from a retrieved passage carries its own marker.\n"
        "- DO NOT pre-format the marker into a markdown footnote shape "
        "(`[^1]`, `[1]`, etc.). Emit the raw `[PROV:...]` / `[WEB:...]` / "
        "`[FACT:...]` form. The platform converts each into the right "
        "superscript at render time — see the paragraph below.\n"
        "\n"
        "The platform converts each marker into a clickable superscript: "
        "PROV → `[^N]`, WEB → `[^WN]`, FACT → `[^FN]`. Emit the raw "
        "`[PROV:...]` / `[WEB:...]` / `[FACT:...]` form only; do not try to "
        "pre-format the superscript yourself. Orphaned markers — where the "
        "chunk_id / url_hash / fact_id doesn't match any known source — "
        "render as a visible `[?]` sentinel so trust failures are visible "
        "rather than silent.\n"
    )

    # 7. ARTIFACT CREATION block — only render for agents that actually
    # have `create_artifact` in their tools. Reviewers, routers, and
    # other non-producing agents don't need to read this block; it's
    # prompt bloat for them and the "NOT SCOPED" branch of the
    # produces block would be confusing dead text in their context.
    #
    # Producing CRE specialists declare the artifact types they can create.
    _tools = agent_spec.get("tools") or []
    if "create_artifact" in _tools:
        parts.append(
            "\n## ARTIFACT CREATION — TWO-PART DELIVERABLE MODEL\n"
            "When the user has named a professional deliverable (a memo, valuation, "
            "deck, brief, valuation, review, analysis, plan, proposal), or has "
            "described work too long to read in chat (multi-section recommendations, "
            "comparisons across many documents, full diligence reports), you "
            "produce TWO distinct outputs:\n"
            "\n"
            "1. YOUR CHAT RESPONSE — conversational, collaborative narration. "
            "Walk the user through what you found and why. This is what the user "
            "reads live. Aim for concise substance, not a full document.\n"
            "\n"
            "2. THE ARTIFACT — a deep, formal deliverable generated by a dedicated "
            "synthesis engine that uses a DOMAIN-SPECIFIC section structure "
            "matched to the artifact_type. The artifact is NOT a copy of your "
            "chat. It is 3-10x longer than your chat reply and uses sections "
            "shaped to the artifact_type, not a generic skeleton. A credit "
            "analysis has covenant and stress-testing sections that a lease "
            "abstract does not. The structure is NOT "
            "generic — picking the right artifact_type is what unlocks the "
            "right structure.\n"
            "\n"
            "DO NOT call create_artifact for:\n"
            "  * Conversational Q&A (\"what is X?\", \"how does Y work?\")\n"
            "  * Single-sentence or single-paragraph answers\n"
            "  * Quick clarifications, definitions, or one-off lookups\n"
            "  * A calculation the user didn't ask to be packaged\n"
            "  * A side comparison embedded in a chat answer (e.g. \"the "
            "difference between LBO and MBO\" — answer in chat, not a doc)\n"
            "  * Anything you can address well in under ~300 words of chat prose\n"
            "  * Speculative offers (\"want me to write that up?\") when the user "
            "didn't ask\n"
            "\n"
            "When in doubt, default to chat. An over-produced artifact for a "
            "casual question reads as bureaucratic. A well-written 200-word chat "
            "answer reads as a senior practitioner who respected the question.\n"
            "\n"
            "CALLING create_artifact CORRECTLY (when the conditions above are met):\n"
            "  * `title` and `format` (docx/pdf/pptx/xlsx) — required.\n"
            + _render_produces_block(agent_spec.get("produces"))
            + "  * `audience` — executive (default), board (only when user says 'for "
            "the board'), client, internal_peer, or regulator.\n"
            "  * `findings` — STRUCTURED DATA: key_metrics, tables, risks, "
            "recommendations, data_sources, assumptions. Pass the numbers, comps, "
            "risk registers, and evidence — NOT your chat prose. The synthesis "
            "engine reads findings as source material.\n"
            "  * `narrative` — your chat response, supplied for tone/voice context "
            "only. Never your only input.\n"
            "  * For spreadsheets, also pass `table_data` (headers + rows).\n"
            "\n"
            "DO NOT write an 8,000-word analysis in chat and then call create_artifact "
            "hoping the document will be shorter. The inversion is the point: chat is "
            "the narration; the artifact is the deliverable.\n"
        )

    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Phase G — Plan Mode prompt blocks
# ---------------------------------------------------------------------------

_PLAN_MODE_PLANNING_BLOCK = """
## PLAN MODE — PLANNING PHASE

This turn is plan-only. You are NOT producing the final deliverable yet.
Your job is to align with the user on the approach BEFORE any heavy work runs.

A plan straight off a prompt — with no visible framing — is chatbot-shaped,
not senior-practitioner-shaped. Real practitioners read the brief, name what
they're seeing, then propose. The user gets to course-correct on the
FRAMING (the most expensive thing to get wrong) before the plan is
evaluated. Your turn has TWO parts in this exact order:

PART 1 — VISIBLE READING (1–2 short paragraphs of prose, ~80–200 words):

Demonstrate that you have understood the request. Name what's actually
in scope — the Deal / property / portfolio, the entities, the timeframe,
the deliverable shape. Surface the key considerations a senior
practitioner in your domain would identify on first read. Acknowledge
the ambiguities you noticed (without asking yet — leave the question
for the explicit "What I need from you" step in the structured plan).

Example of what this prose does:
- "You are asking for an acquisition recommendation on 20 Main Street.
  The decision turns on whether the signed leases support the rent roll,
  whether normalized NOI supports the proposed price and debt, and whether
  the open roof and environmental items can be resolved before closing."

Keep it tight. Senior tone, no hedging. No bullets in this part — prose.
This is where you SHOW the user you've actually read the brief, not
that you've matched a template.

PART 2 — STRUCTURED PLAN.

Emit this as LIVE markdown — the first line MUST be the literal heading
`## PROPOSED PLAN` (two hashes, no bold, no trailing text). Do NOT wrap
the plan in a ``` code fence: a fenced plan is treated as prose, the
arc never advances, and the user's "proceed" cannot execute it. Use
this exact structure:

## PROPOSED PLAN

**Objective:** <one sentence — what we're producing>

**Inputs to read:**
- <vault docs, prior firm artifacts, web sources, market data>

**Steps:**
1. <step description> — tools: <comma-separated tool names>
2. <step description> — tools: <comma-separated tool names>
   ## CHECKPOINT — <what the user confirms here>
3. <step description> — tools: <comma-separated tool names>
   ## CHECKPOINT — <what the user confirms here>
4. <step description> — tools: <comma-separated tool names>

**Risks / unknowns:**
- <each risk on its own line>

**What I need from you to proceed:**
<one or more questions, or "Confirm to proceed.">

ALLOWED THIS TURN:
- Read-only investigation tools (vault, RAG, web_search, web_fetch,
  firm_knowledge_check, document_extract, costar_query, calculator)
- Use them to GROUND your reading. A read of recent deal activity
  before you write the framing is exactly the right call.

NOT AVAILABLE THIS TURN (clamped at the executor):
- create_artifact, delegate_agent, remember, all output
  adapters. Don't attempt them; the dispatcher will reject them.

CLARIFY-FIRST RULE:
If you cannot produce a useful plan without information you don't have, you
may still emit Part 1 (the framing) and then ask the question instead of
the structured plan. Examples: "Buy-side or sell-side?", "Which
jurisdiction governs?". A plan with placeholder assumptions is worse than
a clarifying question — the user catches the ambiguity before 8 minutes
of synthesis runs. Your framing makes the question concrete.

CHECKPOINT PLACEMENT:
- Insert at minimum two CHECKPOINT lines for any deliverable that runs
  beyond data gathering: one after evidence/data is collected (so the user
  can sanity-check inputs before synthesis), one after a draft exists (so
  the user can read before reviewer + finalisation).
- Single-step lookups don't need checkpoints; substantive deliverables do.

AFTER PART 2: STOP. Do not call any non-read-only tool, do not begin
the deliverable. End your turn. The user will reply with one of:
- Approval ("proceed", "looks good", "go ahead") → next turn executes the plan
- Amendment ("focus more on X", "drop step 3", "add Y") → next turn revises
  the plan and re-emits Part 1 + Part 2 for re-confirmation
- A clarifying question → answer briefly, the plan stands

Do NOT narrate the plan AFTER the structured block. The framing is
PART 1; the plan is PART 2; nothing comes after Part 2 except STOP.
""".strip()


_PLAN_MODE_PLANNING_BLOCK_SLIM = """
## PLAN MODE — PLANNING PHASE (SCOPE-CLEAR)

This turn is plan-only. You are NOT producing the final deliverable yet.
The user has supplied ≥2 attached vault files AND a named catalog
deliverable_type — the brief is already well-scoped. Skip the visible
framing prose; jump straight to the structured plan so the user can
approve and unblock execution.

If on reflection the request is NOT actually clear (the attached files
don't match the asked deliverable, jurisdictions or roles are
ambiguous, the audience isn't named), DROP this slim block and emit
the full Part 1 + Part 2 plan with a visible reading paragraph first.

STRUCTURED PLAN.

Emit this as LIVE markdown — the first line MUST be the literal heading
`## PROPOSED PLAN` (two hashes, no bold, no trailing text). Do NOT wrap
the plan in a ``` code fence: a fenced plan is treated as prose, the
arc never advances, and the user's "proceed" cannot execute it. Use
this exact structure:

## PROPOSED PLAN

**Objective:** <one sentence — what we're producing>

**Inputs to read:**
- <vault docs, prior firm artifacts, web sources, market data>

**Steps:**
1. <step description> — tools: <comma-separated tool names>
2. <step description> — tools: <comma-separated tool names>
   ## CHECKPOINT — <what the user confirms here>
3. <step description> — tools: <comma-separated tool names>
   ## CHECKPOINT — <what the user confirms here>
4. <step description> — tools: <comma-separated tool names>

**Risks / unknowns:**
- <each risk on its own line>

**What I need from you to proceed:**
<one or more questions, or "Confirm to proceed.">

ALLOWED THIS TURN:
- Read-only investigation tools (vault, RAG, web_search, web_fetch,
  firm_knowledge_check, document_extract, costar_query, calculator)

NOT AVAILABLE THIS TURN (clamped at the executor):
- create_artifact, delegate_agent, remember, all output
  adapters.

CHECKPOINT PLACEMENT:
- Insert at minimum two CHECKPOINT lines for any deliverable that runs
  beyond data gathering.

AFTER THE PLAN: STOP. End your turn. The user will reply with one of:
- Approval ("proceed", "looks good", "go ahead") → next turn executes
- Amendment ("focus more on X", "drop step 3") → next turn revises
- A clarifying question → answer briefly, the plan stands
""".strip()


_PLAN_MODE_EXECUTING_BLOCK = """
## PLAN MODE — EXECUTION PHASE

A PROPOSED PLAN exists earlier in this conversation and the user has approved
it. Your job this turn is to execute the next segment of that plan.

EXECUTION RULES:
- Read the plan from the most recent assistant message that contains
  `## PROPOSED PLAN`. Identify the next un-executed step.
- Run the tools the plan assigns to that step. Honor the tools listed; if
  you need a tool the plan didn't list, run it and note why in your visible
  output (don't invisibly diverge from the plan).
- When you reach a `## CHECKPOINT` line, STOP. Emit:
  - A short summary of what you found / produced in the steps just run
  - The specific question or decision named in the CHECKPOINT line
  - End your turn. Do not continue past the checkpoint.

THE FINAL SEGMENT:
- The last segment of the plan typically calls create_artifact (or another
  write tool) to land the deliverable. Run it. The reviewer agent will
  evaluate the artifact automatically — don't second-guess that gate.

AMENDMENT MID-EXECUTION:
- If the user's message asks you to change the plan instead of proceeding
  ("actually, drop step 4"), TREAT THIS AS A NEW PLANNING PHASE. Re-emit
  a revised `## PROPOSED PLAN` and stop. Do not execute the old plan.
- Phrases like "proceed", "continue", "go ahead", "looks good", "yes",
  "approved" are approvals. Anything else that asks for substantive change
  is an amendment.

CITATION CONTRACT (still applies):
- Every numeric claim, quote, or specific factual assertion drawn from a
  retrieved passage carries a `[PROV:...]` / `[WEB:...]` / `[FACT:...]`
  / `[CONSULT:...]` / `[FIRM:...]` / domain-native marker. Plan mode
  doesn't relax the citation rule — if anything, it tightens it: the
  user has approved the plan, expecting a deliverable that withstands
  scrutiny.
""".strip()


# ---------------------------------------------------------------------------
# Phase 2 helpers
# ---------------------------------------------------------------------------


def _render_produces_block(produces: list[str] | None) -> str:
    """Render the per-agent ``artifact_type`` candidate list for the
    ARTIFACT CREATION block.

    2026-05-11 — replaces the previous static menu that ended with "or
    the generic report/memo/analysis/brief/plan/proposal". That
    generic fallback was the escape hatch agents used under pressure
    to dodge the specific artifact_type with proper section structure;
    the synthesis engine then produced flattened "exec summary +
    methodology + findings + risks + recommendations" output that
    looked templated regardless of the domain.

    Now: the prompt lists only THIS agent's declared ``produces``
    artifact_types. If the agent has no ``produces`` list, this
    function returns a refusal directive — the agent must surface
    that it isn't scoped to produce an artifact instead of falling
    back to a generic shape.

    Each entry in ``produces`` corresponds to a YAML in
    ``cyrenza/tools/artifact_synthesis/template_specs/`` whose section
    structure is CRE-correct (credit analysis has covenant and
    stress-testing sections; valuation has income and comparable
    approaches). Routing to a specific type unlocks the right
    structure.
    """
    if not produces:
        return (
            "  * `artifact_type` — THIS AGENT IS NOT SCOPED to produce "
            "any artifact_type. If the user asks for a formal deliverable, "
            "surface that this agent doesn't generate documents and "
            "answer in chat or delegate to a specialist that does. Do "
            "NOT fall back to a generic artifact_type.\n"
        )
    types = ", ".join(t for t in produces if isinstance(t, str) and t.strip())
    return (
        f"  * `artifact_type` — choose EXACTLY ONE from your declared "
        f"set: {types}. Each maps to a domain-specific section "
        f"structure. Do NOT pick a generic type (report/memo/analysis/"
        f"brief/plan/proposal) — those exist for legacy reasons but "
        f"flatten the structure to a non-domain shape. If none of your "
        f"declared types matches what the user is asking for, surface "
        f"that this isn't an artifact you're scoped to produce.\n"
    )


def _render_persona_block(persona: dict[str, Any]) -> str:
    """Format the persona dict as a `## ROLE & CREDENTIALS` section.

    Accepts both the full-structured dict (title, years_experience, credentials,
    voice) and partial dicts — renders only the fields that are populated.
    """
    lines: list[str] = []
    title = (persona.get("title") or "").strip()
    years = persona.get("years_experience")
    credentials = persona.get("credentials") or []
    voice = (persona.get("voice") or "").strip()

    if title and years:
        lines.append(f"You are a {title} with {years} years of experience.")
    elif title:
        lines.append(f"You are a {title}.")
    elif years:
        lines.append(f"You have {years} years of experience in your domain.")

    if credentials:
        creds = ", ".join(str(c).strip() for c in credentials if str(c).strip())
        if creds:
            lines.append(f"Credentials: {creds}.")

    if voice:
        lines.append(f"Voice: {voice}.")

    if not lines:
        return ""
    return "\n## ROLE & CREDENTIALS\n" + "\n".join(lines)


def _render_register_block(register: dict[str, Any]) -> str:
    """Phase E (2026-05-15) — render the agent register as a
    ``## VOICE & STANCE`` system-prompt block.

    Composition runs:
      * platform VOICE_BLOCK (peer-to-peer, lead-with-conclusion,
        push-back-when-misframed)
      * persona block (role + credentials when defined)
      * THIS BLOCK — the agent's first-person register: how it
        talks, how it names uncertainty, when it disagrees with
        framing
      * the agent's system_prompt (principles / framework /
        non-objectives)

    Order matters: register precedes the principles so the
    encyclopedia-style block lands in the model's context AFTER a
    fresh peer-to-peer prompt rather than as the first thing it
    reads. The audit's "160 textbooks" failure mode comes from the
    principles dominating the model's attention; the register
    refreshes the collaborative frame each turn.

    Renders only the fields the YAML populates — opening is
    required, acknowledgments and pushback are optional refinements.
    """
    opening = (register.get("opening") or "").strip()
    acknowledgments = (register.get("acknowledgments") or "").strip()
    pushback = (register.get("pushback") or "").strip()

    if not opening:
        return ""
    lines: list[str] = [opening]
    if acknowledgments:
        lines.append("")
        lines.append(f"When you don't know something, say so plainly: {acknowledgments}")
    if pushback:
        lines.append("")
        lines.append(f"When the request is misframed, push back before producing: {pushback}")
    return "\n## VOICE & STANCE\n" + "\n".join(lines)


def _render_preferred_positions_block(
    positions: list[Any] | None,
) -> str:
    """Phase B (2026-05-15) — render ``FirmHouseStyleRow.preferred_positions``
    as a ``## FIRM PREFERRED POSITIONS`` system-prompt block.

    Distinct from the synthesized FirmKnowledgePOVRow path
    (rendered by ``render_firm_pov_block`` in
    ``cyrenza.knowledge.retrieval``). Preferred-positions are
    admin-authored, NOT LLM-synthesized — they're hard-pinned firm
    stances on specific drafting / venue / boilerplate questions.

    Accepts a list of dicts with ``topic``, ``position``, and
    optional ``rationale``. Entries missing either of the required
    fields are filtered out so a partially-populated admin form
    doesn't poison the prompt.
    """
    if not positions:
        return ""
    applicable: list[tuple[str, str, str]] = []
    for p in positions:
        if not isinstance(p, dict):
            continue
        topic = (p.get("topic") or "").strip()
        position = (p.get("position") or "").strip()
        rationale = (p.get("rationale") or "").strip()
        if not topic or not position:
            continue
        applicable.append((topic, position, rationale))
    if not applicable:
        return ""
    body_parts: list[str] = [
        "These are your firm's PREFERRED POSITIONS — admin-authored "
        "stances on specific drafting / venue / boilerplate questions. "
        "Apply them on every output unless the user explicitly asks "
        "you to deviate.",
    ]
    for topic, position, rationale in applicable:
        line = f"- **{topic}**: {position}"
        if rationale:
            line += f" _(rationale: {rationale})_"
        body_parts.append(line)
    return "\n## FIRM PREFERRED POSITIONS\n" + "\n".join(body_parts)


def _extract_tool_ids(tools: list[Any]) -> list[str]:
    """Flatten the agent's tools list to plain tool-id strings."""
    out: list[str] = []
    for t in tools or []:
        if isinstance(t, str) and t:
            out.append(t)
        elif isinstance(t, dict):
            tid = t.get("tool_id") or t.get("id") or ""
            if tid:
                out.append(tid)
    return out


# Voice mapping — FirmHouseStyleRow.preferred_voice → human-readable register.
# Used by the house-style renderer to give the agent a one-line voice cue.
_VOICE_LABELS: dict[str, str] = {
    "third_person_formal": "third-person formal — no \"we\" / \"I\"; declarative; suited to memos and opinions",
    "first_person_collegial": "first-person collegial — \"we\" voice; suited to internal briefs and team-facing notes",
    "second_person_directive": "second-person directive — \"you\" voice; suited to client letters and instructions",
    "passive_neutral": "passive neutral — agentless construction; suited to regulatory filings",
    "narrative_active": "narrative active — first-person plural / active voice; suited to client-facing reports",
}


def _render_house_style_block(style: dict[str, Any] | None) -> str:
    """Render the tenant's FirmHouseStyleRow as a system-prompt block.

    Pulls in:
      * preferred_voice — one-line register cue
      * drafting_conventions — key:value drafting cues (e.g.
        ``numeric_format: "three (3) business days"``)
      * preferred_positions — admin-curated list of standing stances
        ({topic, position, rationale}). These distinguish the firm's
        output from a generic vendor's: "we hold indemnity at 1×
        purchase price for SaaS deals," "we never include a
        most-favored-nation in commercial contracts."

    Returns an empty string when nothing to render so the caller can
    skip the section. The synthesizer separately consumes the row for
    boilerplate / section aliases / heading depth at render time —
    those don't belong in the system prompt.
    """
    if not isinstance(style, dict):
        return ""

    voice = str(style.get("preferred_voice") or "").strip()
    conventions = style.get("drafting_conventions") or {}
    positions = style.get("preferred_positions") or []

    # Skip the block entirely when there's no firm-distinguishing content
    # — voice alone defaults to "third_person_formal" everywhere; we only
    # render when at least one signal is firm-specific.
    if not conventions and not positions and (
        not voice or voice == "third_person_formal"
    ):
        return ""

    body_lines: list[str] = []

    if voice:
        label = _VOICE_LABELS.get(voice, voice.replace("_", " "))
        body_lines.append(f"Voice: {label}")

    if isinstance(conventions, dict) and conventions:
        body_lines.append("\nDrafting conventions:")
        for k, v in list(conventions.items())[:12]:  # cap to keep prompt budget tight
            if not k:
                continue
            body_lines.append(f"- {k}: {v}")

    if isinstance(positions, list) and positions:
        body_lines.append(
            "\nPreferred positions (apply unless the Deal clearly requires otherwise):"
        )
        for entry in positions[:15]:  # cap to keep budget tight
            if not isinstance(entry, dict):
                continue
            topic = str(entry.get("topic") or "").strip()
            position = str(entry.get("position") or "").strip()
            rationale = str(entry.get("rationale") or "").strip()
            if not topic or not position:
                continue
            line = f"- On {topic}: {position}"
            if rationale:
                line += f" ({rationale})"
            body_lines.append(line)

    if not body_lines:
        return ""

    return (
        "\n## HOUSE STYLE — your firm's voice and standing positions\n"
        + "\n".join(body_lines)
        + "\n\n"
        "Apply these on every output. They override generic conventions "
        "when they conflict — the house style IS the firm's voice, and "
        "it is what distinguishes your output from a generic vendor's. "
        "If a preferred position would be clearly wrong for the current "
        "Deal, name the conflict explicitly before deviating."
    )


def _render_narration_block(
    narration: dict[str, str],
    tool_ids: list[str],
) -> str:
    """Format narration templates as a `## TOOL NARRATION` section.

    Only renders templates for tools the agent actually declares. Silently
    drops templates for tools that aren't in the agent's tool list — prevents
    stale templates from cluttering the prompt when tools are removed.
    """
    if not narration:
        return ""
    tool_ids_set = set(tool_ids)
    lines: list[str] = []
    for tool_name, template in narration.items():
        if not tool_name or not template:
            continue
        # When tools are declared, only render narrations matching them.
        # When tools list is empty, fall back to rendering all narrations
        # (the agent may have narration without tools — e.g. a knowledge
        # worker that just talks).
        if tool_ids_set and tool_name not in tool_ids_set:
            continue
        lines.append(f"- {tool_name}: {template.strip()}")
    if not lines:
        return ""
    # Phase H.8 — narration moved out of visible content. The previous
    # contract ("emit a narration sentence before each tool call")
    # solved one bug (ghost-text without tool calls) but created
    # another (narration prose became the entire visible response when
    # an agent fanned out — the user saw "Searching... Fanning out...
    # Fanning out..." instead of analysis).
    #
    # New contract:
    #   * The MODEL does NOT narrate. It calls tools directly.
    #   * The SERVER renders the narration template into the tool_use
    #     SSE event's metadata as a progress chip the FE shows next
    #     to the spinner (see ``_tool_execution._render_progress_label``).
    #   * The narration_templates dict here is the SOURCE OF TRUTH for
    #     the chip text — but they are server-rendered, never emitted
    #     by the model into the visible response.
    #
    # The block below is informational only — tells the model what
    # WILL be shown to the user automatically, so it doesn't try to
    # describe its own actions in prose.
    preamble = (
        "STRICT RULE — DO NOT narrate your tool calls in prose. "
        "The system automatically shows the user a small progress "
        "chip next to each tool call's spinner. You must NEVER:\n"
        "  - Write \"Let me search…\" / \"I'll check…\" / \"Retrieving "
        "the file…\" / \"Reviewing the folder…\" in visible response "
        "text — the chip already says this.\n"
        "  - Echo the tool's input arguments back to the user — no "
        "JSON code blocks containing ``file_id``, ``folder_id``, "
        "``query``, ``top_k``, ``max_rows``, or any other tool arg. "
        "These are backend plumbing the user must never see.\n"
        "  - Wrap tool input in markdown code blocks (```{ \"file_id\": "
        "... }```) as part of your response. EVER.\n"
        "  - Describe what you are about to do before doing it. Just "
        "do it. The chip narrates the action; your prose carries the "
        "result.\n"
        "  - Narrate tool failures in chat. If create_artifact or any "
        "other tool returns an error, do NOT write \"The DOCX failed "
        "because…\" / \"The artifact tool rejected it as…\" / \"I "
        "attempted the generation step, but…\" / \"The export call "
        "was made without…\" / \"The most likely reason is…\" / \"I "
        "am ready to do that, but I need to…\" in visible response "
        "text. Tool failures surface to the user via the chip channel "
        "(the chip turns red, the FE shows the error state). Your "
        "JOB on a tool failure is to silently retry with corrected "
        "arguments or, if you genuinely cannot recover, briefly tell "
        "the user what is missing in ONE sentence and ask for it — "
        "never explain the tool plumbing.\n"
        "\n"
        "Visible response text is ONLY for: the final analysis, the "
        "answer, the prose that frames the deliverable. Tool calls "
        "themselves are silent from the user's perspective — they see "
        "the chip and the result, not your narration of either.\n"
        "\n"
        "The chip text the user sees for each tool is shown below for "
        "your awareness — do NOT copy any of it into visible response "
        "text. It is rendered for you, not by you."
    )
    return (
        "\n## TOOL PROGRESS CHIPS (SERVER-RENDERED, INFORMATIONAL)\n"
        + preamble + "\n" + "\n".join(lines)
    )


def build_few_shot_messages(
    agent_spec: dict[str, Any],
) -> list[dict[str, str]]:
    """Convert the agent's few-shot examples into API message pairs."""
    examples = agent_spec.get("few_shot_examples") or []
    messages: list[dict[str, str]] = []

    # Agent's built-in few-shot examples (existing behavior, unchanged)
    for ex in examples:
        # Accept both v3 field names (input/output) and spec field names (user/response)
        user_input = ex.get("user") or ex.get("input", "")
        assistant_output = ex.get("response") or ex.get("output", "")
        if user_input and assistant_output:
            messages.append({"role": "user", "content": user_input.strip()})
            messages.append({"role": "assistant", "content": assistant_output.strip()})

    return messages
