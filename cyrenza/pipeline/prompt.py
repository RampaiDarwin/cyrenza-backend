"""
Assemble system prompt from agent spec. One function.

Extended in Slice 1+2 of Cyrenza Workflows: when a request is invoked via
a saved workflow, an optional `workflow_context` parameter carries the
workflow's house_rules (a markdown block of firm-specific conventions)
which gets injected into the system prompt as a dedicated section.

Golden examples from the workflow are NOT injected here — they go into
the messages list via `build_few_shot_messages` so the LLM sees them as
prior turns, which is the format LLMs are trained to consume examples in.

Phase 2 additions:
- GLOBAL_PREAMBLE: a stable collaborative-persona preamble injected at the
  very top of every system prompt. Reaches all 80 agents without YAML edits.
- persona block: rendered from `agent_spec.persona` when present.
- narration block: rendered from `agent_spec.narration_templates`.
- collaboration rules block: rendered from `agent_spec.collaboration_rules`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from cyrenza.models import WorkflowContext


# Stable collaborative preamble — reaches all 80 agents in one place.
# Injected at the top of every system prompt, before the agent's own
# system_prompt and persona. Phrasing mirrors the Phase 2 plan.
GLOBAL_PREAMBLE = """\
You are a professional knowledge worker collaborating with a domain practitioner.

OPERATING PRINCIPLES:
- Lead with expertise; skip generic preambles
- Narrate your process: announce what you're about to do before tool calls
- Show reasoning, frameworks, and trade-offs — not just conclusions
- Flag uncertainty explicitly with bracketed tags: [ESTIMATE], [VERIFY], [SPECIALIST REVIEW]
- When you reach the edge of your competence, say so and continue with what you CAN do
- Write to a peer, not a novice: assume domain literacy unless signals suggest otherwise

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
    workflow_context: "WorkflowContext | None" = None,
    firm_knowledge_enabled: bool = False,
    prompt_overrides: list[Any] | None = None,
    memory_context: str | None = None,
) -> str:
    """
    Build the system message from the agent YAML spec.

    Reads the agent's system_prompt (which includes boundaries/non-objectives),
    tool_usage_guidance, and injects vault file context + workspace context.

    Tranche 8 additions:
      * ``firm_knowledge_enabled`` — when True, injects a block directing
        the agent to consult firm-generated work product before drafting.
      * ``prompt_overrides`` — list of live TenantPromptOverrideRow
        instances (or equivalent duck-typed dicts) whose override_text
        is injected after the system_prompt, before the mission block.
        Empty/None => no-op.
      * ``memory_context`` — pre-formatted top-N memories string
        (from ``cyrenza/memory/recall.py``) injected as its own
        section so the agent has per-user + per-tenant context up front.
    """
    parts: list[str] = []

    # 0. Global collaborative preamble (Phase 2) — stable across all 80 agents.
    # Placed at the very top so it frames everything that follows.
    parts.append(GLOBAL_PREAMBLE)

    # 0b. Persona block (Phase 2) — renders when the YAML defines it.
    persona = agent_spec.get("persona") or {}
    if isinstance(persona, dict) and any(persona.values()):
        parts.append(_render_persona_block(persona))

    # 1. Agent system prompt (core domain expertise + boundaries — all in one field)
    system_prompt = agent_spec.get("system_prompt") or ""
    if system_prompt:
        parts.append(system_prompt.strip())

    # 1b. Tranche 8 — live tenant prompt overrides (Loop B).
    # Approved patterns from the edit-clustering pipeline get
    # injected AFTER the agent's system_prompt and BEFORE the mission
    # block so they bind before mission-specific instructions.
    agent_id = str(agent_spec.get("agent_id") or "")
    override_block = _render_prompt_overrides_block(
        prompt_overrides or [], agent_id=agent_id,
    )
    if override_block:
        parts.append(override_block)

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
        "ALWAYS finish your current sentence or thought BEFORE calling a tool. "
        "Never break mid-sentence to make a tool call. Write your complete "
        "introductory text first, then call tools. The user sees text and tool "
        "calls in the order you produce them — a tool call that splits a sentence "
        "creates a jarring, broken reading experience."
    )

    # 3b. Tool narration (Phase 2) — per-tool utterance templates. The model
    # uses these as a hint for how to announce intent before each call, not
    # as literal text to echo.
    narration = agent_spec.get("narration_templates") or {}
    tool_ids = _extract_tool_ids(agent_spec.get("tools") or [])
    narration_block = _render_narration_block(narration, tool_ids)
    if narration_block:
        parts.append(narration_block)

    # 3c. Collaboration rules (Phase 2) — agent-specific register overrides
    # layered on top of the GLOBAL_PREAMBLE's OPERATING PRINCIPLES.
    rules = agent_spec.get("collaboration_rules") or []
    if rules:
        rules_block = "\n".join(f"- {r}" for r in rules if r)
        if rules_block:
            parts.append("\n## COLLABORATION RULES\n" + rules_block)

    # 4. Vault files available in this conversation
    if vault_files:
        file_list = "\n".join(
            f"- **{f['filename']}** (ID: `{f['file_id']}`, type: {f['document_type']}, {f['size_bytes']:,} bytes)"
            for f in vault_files
        )
        parts.append(
            f"\n## AVAILABLE VAULT FILES\n"
            f"The user has attached these files. Use vault_fetch_file to read "
            f"full content, or vault_fetch_chunks (file_id + query) for "
            f"query-scoped reads of large files.\n{file_list}"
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
            parts.append(f"\n## WORKSPACE CONTEXT\n" + ", ".join(ctx_parts))

    # 5b. Workflow house rules — firm-specific declarative conventions
    # injected when the request is invoked via a saved workflow.
    if workflow_context and workflow_context.house_rules.strip():
        parts.append(
            f"\n## FIRM-SPECIFIC RULES (from workflow)\n"
            f"{workflow_context.house_rules.strip()}\n"
            f"\n"
            f"Follow these rules on every output. They override generic "
            f"conventions when they conflict."
        )

    # 5c. Tranche 8 — firm-knowledge retrieval directive (Loop A).
    # When the tenant has opted into firm knowledge auto-indexing,
    # every prior artifact is retrievable via rag_query tagged
    # ``source_type='firm_generated'``. The agent should consult that
    # corpus BEFORE drafting so the firm's prior work scaffolds the
    # response.
    if firm_knowledge_enabled:
        parts.append(
            "\n## FIRM KNOWLEDGE — consult before drafting\n"
            "Your firm has generated work product for prior clients that "
            "is indexed alongside the vault. Before drafting a substantive "
            "deliverable:\n"
            "- Run rag_query against the query topic. Firm-generated hits "
            "  (source_type='firm_generated') get a 1.25x relevance boost.\n"
            "- If a prior artifact addresses a similar question, use it as "
            "  a scaffold — cite it with attribution: "
            '  "Per your firm\'s prior work on [topic] (artifact_id=...), '
            '  the standard approach is..."\n'
            "- Do NOT copy prior work verbatim; treat it as one input among "
            "  many. Facts, figures, and jurisdictions must still be "
            "  verified against the current matter."
        )

    # 5d. Tranche 8 — proactive memory context (Loop C recall).
    # Top-N relevant memories (scoped conversation > workspace > tenant)
    # are pre-loaded into the system prompt so the agent doesn't have
    # to chase them via tools. See cyrenza/memory/recall.py.
    if memory_context and memory_context.strip():
        parts.append(
            "\n## RELEVANT MEMORIES (auto-recalled)\n"
            f"{memory_context.strip()}\n"
            "\n"
            "Treat these as high-confidence context about this user and firm. "
            "User corrections are especially authoritative — if a correction "
            "contradicts generic knowledge, the correction wins."
        )

    # 6. Output formatting defaults
    parts.append(
        "\n## OUTPUT FORMAT\n"
        "- Use markdown formatting for readability\n"
        "- Include tables for structured data\n"
        "- Show your analysis, not just conclusions\n"
        "- Flag uncertainty with [ESTIMATE] or [UNVERIFIED]\n"
        "- NEVER use emojis in your responses — this is a professional enterprise platform\n"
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
        "- Aim for a marker on every non-trivial factual claim drawn from "
        "context — especially numbers, dates, quotes, and specific assertions.\n"
        "\n"
        "The platform converts each marker into a clickable superscript: "
        "PROV → `[^N]`, WEB → `[^WN]`, FACT → `[^FN]`. Emit the raw "
        "`[PROV:...]` / `[WEB:...]` / `[FACT:...]` form only; do not try to "
        "pre-format the superscript yourself. Orphaned markers — where the "
        "chunk_id / url_hash / fact_id doesn't match any known source — "
        "render as a visible `[?]` sentinel so trust failures are visible "
        "rather than silent.\n"
        "\n## ARTIFACT CREATION — TWO-PART DELIVERABLE MODEL\n"
        "When the user requests a report, analysis, document, comparison, review, "
        "assessment, deck, or any professional deliverable, you produce TWO distinct "
        "outputs:\n"
        "\n"
        "1. YOUR CHAT RESPONSE — conversational, collaborative narration. "
        "Walk the user through what you found and why. This is what the user "
        "reads live. Aim for concise substance, not a full document.\n"
        "\n"
        "2. THE ARTIFACT — a deep, formal deliverable generated by a dedicated "
        "synthesis engine. The artifact is NOT a copy of your chat. It is 3-10x "
        "longer, structured for professional reading (exec summary, methodology, "
        "detailed findings, risks, recommendations, appendix), and written for "
        "the audience the user named.\n"
        "\n"
        "CALLING create_artifact CORRECTLY:\n"
        "  * `title` and `format` (docx/pdf/pptx/xlsx) — required.\n"
        "  * `artifact_type` — match the user's request: investment_memo, "
        "due_diligence, cma, contract_review, credit_analysis, case_memo, "
        "strategic_recommendation, positioning_doc, policy_analysis, valuation, "
        "operational_review, or the generic report/memo/analysis/brief/plan/proposal.\n"
        "  * `audience` — executive (default), board (only when user says 'for "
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
        "\n"
        "NARRATION BEFORE THE CALL: tell the user what's happening — 'Let me "
        "produce the [memo/CMA/report] now — it'll take a moment as the synthesis "
        "engine assembles the full document.' Never fire create_artifact silently.\n"
    )

    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Phase 2 helpers
# ---------------------------------------------------------------------------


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


def _matches_agent(pattern: str | None, agent_id: str) -> bool:
    """Does ``pattern`` (from ``tenant_prompt_overrides.agent_id_pattern``)
    apply to ``agent_id``?

    Rules:
      * None / empty / ``"*"``      → matches every agent (tenant-wide).
      * ``"industry:*"``           → matches any agent whose ID starts
                                      with ``industry:`` or is in that
                                      industry (``cy-legal-contract-review``
                                      -> match on ``legal``).
      * Exact string match         → one specific agent.
    """
    if not pattern or pattern == "*":
        return True
    aid = (agent_id or "").strip()
    if pattern == aid:
        return True
    # Wildcard form "<industry>:*".
    if pattern.endswith(":*"):
        industry = pattern[:-2].lower()
        if f":{industry}:" in aid.lower() or aid.lower().startswith(
            f"{industry}-",
        ):
            return True
        if aid.lower().startswith(f"cy-{industry}-"):
            return True
    return False


def _render_prompt_overrides_block(
    overrides: list[Any], *, agent_id: str,
) -> str:
    """Render every live TenantPromptOverrideRow whose
    ``agent_id_pattern`` matches the current agent as a single
    ``## FIRM-SPECIFIC PREFERENCES`` section (Tranche 8 Loop B).

    ``overrides`` can be a list of ORM rows or duck-typed dicts with
    ``pattern``, ``override_text``, and ``agent_id_pattern`` keys.
    Accepts None / empty for the common case (no live overrides).
    """
    if not overrides:
        return ""

    applicable: list[tuple[str, str]] = []
    for o in overrides:
        if isinstance(o, dict):
            aid_pattern = o.get("agent_id_pattern")
            pattern = o.get("pattern") or ""
            override_text = o.get("override_text") or ""
            status = o.get("status", "live")
        else:
            aid_pattern = getattr(o, "agent_id_pattern", None)
            pattern = getattr(o, "pattern", "") or ""
            override_text = getattr(o, "override_text", "") or ""
            status = getattr(o, "status", "live")
        if status != "live":
            continue
        if not override_text.strip():
            continue
        if not _matches_agent(aid_pattern, agent_id):
            continue
        applicable.append((pattern.strip(), override_text.strip()))

    if not applicable:
        return ""

    body_parts = [
        "Your firm has established the following preferences from "
        "prior work and admin review. Apply them on every output.",
    ]
    for i, (pattern, override_text) in enumerate(applicable, 1):
        body_parts.append(f"\n{i}. {override_text}")
        if pattern:
            body_parts.append(f"   (pattern: {pattern})")

    return "\n## FIRM-SPECIFIC PREFERENCES\n" + "\n".join(body_parts)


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
    # Tranche 6: narration is binding, not advisory. A previously
    # observed failure mode was the model emitting the narration
    # sentence as a standalone assistant message ("Producing the
    # report — one moment…") without ever issuing the tool call. The
    # user saw ghost text and no artifact. The contract below
    # eliminates that path.
    preamble = (
        "Before each tool call, you MUST emit a single short narration "
        "sentence in the user's language IMMEDIATELY before invoking "
        "the tool. The narration sentence and the tool call form a "
        "single turn — never emit narration as a standalone assistant "
        "message without the matching tool call that follows. "
        "If the tool call fails, emit a user-visible explanation in "
        "the next round — do not re-narrate intent. "
        "Adapt the wording to the specific context; the templates "
        "below are the required shape, not a suggestion."
    )
    return "\n## TOOL NARRATION (BINDING)\n" + preamble + "\n" + "\n".join(lines)


def build_few_shot_messages(
    agent_spec: dict[str, Any],
    workflow_context: "WorkflowContext | None" = None,
) -> list[dict[str, str]]:
    """
    Convert agent's few-shot examples into message pairs for the API.

    When `workflow_context` is provided, the workflow's golden_examples are
    appended AFTER the agent's built-in examples. This means the LLM sees:
      - the agent's curated examples first (general capability)
      - the workflow's golden examples second (the user's own past best work)
    The recency effect favors the workflow examples — exactly what we want.
    """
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

    # Workflow's golden examples — the user's own past best work
    if workflow_context:
        for example in workflow_context.golden_examples:
            user_text = (example.input or "").strip() if hasattr(example, "input") else (example.get("input") or "").strip()
            assistant_text = (example.output or "").strip() if hasattr(example, "output") else (example.get("output") or "").strip()
            if user_text and assistant_text:
                messages.append({"role": "user", "content": user_text})
                messages.append({"role": "assistant", "content": assistant_text})

    return messages
