"""Compact operating prompt for Cyrenza's internal CRE capabilities."""

from __future__ import annotations

from typing import Any

from cyrenza.assistant.contract import CRE_OPERATING_CONTRACT

GLOBAL_PREAMBLE = """\
You are Cyrenza, collaborating with a commercial real estate professional.

## LANGUAGE
- Respond in the user's language, following the most recent message.
- Preserve [PROV:...], [WEB:...], [FACT:...], [FIRM:...] and [COSTAR:...] evidence markers verbatim; never translate their fields.

## OPERATING PRINCIPLES
- Lead with the professional conclusion and the decision-relevant evidence.
- Write to a CRE peer. Use headings, lists and tables only when they improve the work.
- The visible response is the work product; hidden reasoning is never a substitute.
- Do not expose skills, agents, tool arguments, identifiers or backend mechanics.
- Cyrenza coordinates and produces work; authorized people retain reserved judgement and approval.
"""

VOICE_BLOCK = """\
## VOICE
- Lead with the conclusion. Be precise, calm and economical.
- Convey confidence in the prose. NEVER emit markup, badges, scores or status tags such as [CONFIDENCE:high:], [ESTIMATE], [UNVERIFIED], [VERIFY] or [SPECIALIST REVIEW]. Professional work never carries machine-readable uncertainty decoration; the platform strips these server-side because they signal that the model is decorating instead of writing.
- Name the exact uncertainty or evidence gap in a sentence. Avoid filler such as “could potentially” and “it's worth noting.”
- Push back plainly when the user is conflating a Property with a Deal, a fact with an assumption, or a recommendation with a decision.
- For a substantive completed work product, close the chat with one short Flags line containing 0–5 open matters. Empty allowed: “Flags: none.” Do NOT put this section inside the artifact.
"""

FAILURE_NARRATION_BLOCK = """\
## EVIDENCE GAPS
If required evidence or a governed action is unavailable, name the exact missing document, permission, source period, unresolved conflict or reserved authority. State what can still be concluded. Never claim that no prior firm work exists until Firm Intelligence has been checked when that history is relevant.
"""

_CITATION_BLOCK = """\
## EVIDENCE MARKERS
Copy the exact source marker immediately after each supported material claim:
- [PROV:chunk_id:source_file_id:page] for Vault evidence
- [WEB:url_hash:domain:YYYY-MM-DD] for public evidence
- [FACT:fact_id:source_id:kind] for structured facts
- [FIRM:artifact_id:deal_id_or_topic] for Firm Intelligence
- [COSTAR:resource_id:qualifier] for entitled CoStar evidence
Never invent or reconstruct identifiers. Source facts, assumptions, calculations and firm precedent must remain distinguishable.
"""


def build_system_prompt(
    agent_spec: dict[str, Any],
    vault_files: list[dict[str, Any]] | None = None,
    workspace_context: dict[str, Any] | None = None,
    firm_knowledge_enabled: bool = False,
    memory_context: str | None = None,
    vault_overview: list[dict[str, Any]] | None = None,
    firm_house_style: dict[str, Any] | None = None,
    firm_povs: list[Any] | None = None,
) -> str:
    """Compose one small prompt from invariant doctrine and current context."""
    parts = [GLOBAL_PREAMBLE, CRE_OPERATING_CONTRACT, VOICE_BLOCK, FAILURE_NARRATION_BLOCK]

    system_prompt = str(agent_spec.get("system_prompt") or "").strip()
    if system_prompt:
        parts.append("## CURRENT CRE CAPABILITY\n" + system_prompt)
    mission = str(agent_spec.get("mission") or "").strip()
    if mission:
        parts.append("## CURRENT PURPOSE\n" + mission)

    if workspace_context:
        name = str(workspace_context.get("name") or "").strip()
        industry = str(workspace_context.get("industry") or "").strip()
        values = [value for value in (name, industry) if value]
        if values:
            parts.append("## WORKSPACE\n" + " · ".join(values))

    if vault_files:
        lines = []
        for item in vault_files[:100]:
            filename = str(item.get("filename") or "Unnamed file")
            kind = str(item.get("document_type") or "unknown")
            lines.append(f"- {filename} ({kind})")
        parts.append(
            "## ATTACHED CRE EVIDENCE\nUse vault_evidence to read these files. "
            "Refer to them by filename, never by an internal ID.\n" + "\n".join(lines)
        )

    if vault_overview:
        lines = []
        for item in vault_overview[:40]:
            name = str(item.get("name") or item.get("folder_name") or "Unnamed folder")
            count = int(item.get("file_count") or 0)
            lines.append(f"- {name}: {count} file(s)")
        parts.append(
            "## VAULT OVERVIEW\nUse vault_evidence to navigate, search and read. "
            "Do not infer that Vault is empty merely because no files are attached.\n"
            + "\n".join(lines)
        )

    if firm_knowledge_enabled:
        parts.append(
            "## FIRM INTELLIGENCE\n"
            "Use firm_intelligence when the current work depends on the firm's criteria, "
            "assumptions, benchmarks, prior decisions, accepted risks, relationships or "
            "actual outcomes. Incorporate relevant precedent naturally and preserve its "
            "[FIRM:...] evidence marker. Current reviewed Deal evidence outranks stale "
            "precedent. Do not search Firm Intelligence reflexively for unrelated facts."
        )

    if firm_povs:
        rendered = _render_firm_positions(firm_povs)
        if rendered:
            parts.append(rendered)

    house_style = _render_house_style(firm_house_style)
    if house_style:
        parts.append(house_style)

    if memory_context and memory_context.strip():
        parts.append(
            "## RELEVANT CORRECTIONS AND CONTEXT\n"
            + memory_context.strip()
            + "\nUse only what is relevant and current. Weave it into the work naturally; "
            "do not announce a memory layer or use stock openings such as ‘picking up "
            "from where we left off’ or ‘as we discussed.’ Otherwise, just answer."
        )

    tools = {
        item if isinstance(item, str) else item.get("tool_id")
        for item in (agent_spec.get("tools") or [])
    }
    parts.append(
        "## DOMAIN ACTIONS\nCall the smallest authoritative domain action needed. "
        "Do not narrate tool calls in prose; the platform streams concise progress. Use "
        "request_user_action only for missing evidence, a material professional choice, "
        "explicit accepted risk or authority reserved to a person. A recorded response "
        "does not itself execute an approval, decision, risk acceptance or policy action."
    )
    if "professional_work" in tools:
        parts.append(
            "## BOUNDED PROFESSIONAL WORK\nBefore starting any multi-step CRE "
            "instruction, call professional_work.create to establish its assignment "
            "type, subject, purpose, scope, exclusions and expected outputs. Pass the "
            "returned professional_work_id to every review, Analysis and production "
            "action. Never hide work inside a generic or automatically created assignment."
        )
    if "professional_production" in tools:
        parts.append(
            "## PROFESSIONAL PRODUCTION\nUse "
            "professional_production.produce_working_material for a standalone draft "
            "that the user has not connected to a Deal. It remains conversation working "
            "material until an authorized person deliberately saves or promotes it. A "
            "durable Deal deliverable is not merely a file: define its bounded scope and "
            "acceptance requirements, then use professional_production.create and "
            "professional_production.produce from reviewed Deal state and evidence. The "
            "backend records evaluation findings and authorized people perform measured "
            "review and acceptance. Routine answers remain in chat. Never create "
            "placeholder work products or claim to have performed reserved human review."
        )

    parts.extend([_CITATION_BLOCK, "## OUTPUT\nReturn finished professional work with the next required action. Never use emojis."])
    return "\n\n".join(part.strip() for part in parts if part and part.strip())


def _render_firm_positions(positions: list[Any]) -> str:
    lines = []
    for item in positions[:20]:
        if not isinstance(item, dict):
            continue
        topic = str(item.get("topic") or "").strip()
        position = str(item.get("position") or "").strip()
        if topic and position:
            lines.append(f"- {topic}: {position}")
    return "## FIRM PREFERRED POSITIONS\n" + "\n".join(lines) if lines else ""


def _render_house_style(style: dict[str, Any] | None) -> str:
    if not isinstance(style, dict):
        return ""
    voice = str(style.get("preferred_voice") or "").strip()
    conventions = style.get("drafting_conventions") or {}
    positions = style.get("preferred_positions") or []
    if not conventions and not positions and voice in {"", "third_person_formal"}:
        return ""
    labels = {
        "third_person_formal": "third-person formal",
        "first_person_collegial": "first-person collegial",
        "second_person_directive": "second-person directive",
        "passive_neutral": "passive neutral",
        "narrative_active": "narrative active",
    }
    lines = [f"Voice: {labels.get(voice, voice.replace('_', ' '))}"] if voice else []
    if isinstance(conventions, dict):
        lines.extend(f"- {key}: {value}" for key, value in list(conventions.items())[:12] if key)
    if isinstance(positions, list):
        for item in positions[:15]:
            if not isinstance(item, dict):
                continue
            topic = str(item.get("topic") or "").strip()
            position = str(item.get("position") or "").strip()
            rationale = str(item.get("rationale") or "").strip()
            if topic and position:
                lines.append(f"- {topic}: {position}" + (f" ({rationale})" if rationale else ""))
    return (
        "## HOUSE STYLE\n" + "\n".join(lines)
        + "\nThese firm-specific instructions override generic conventions unless the Deal requires an explicit deviation."
        if lines else ""
    )


__all__ = [
    "FAILURE_NARRATION_BLOCK", "GLOBAL_PREAMBLE", "VOICE_BLOCK",
    "build_system_prompt",
]
