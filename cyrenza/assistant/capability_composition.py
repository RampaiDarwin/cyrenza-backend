"""Assignment-based composition of Cyrenza's internal CRE capabilities."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from cyrenza.agents.registry import AgentRegistry, LoadedAgent


@dataclass(frozen=True)
class CapabilityComposition:
    primary_id: str
    capability_ids: tuple[str, ...]
    tool_ids: tuple[str, ...]
    agent_spec: dict


_SIGNALS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "cre-deal-intake-lifecycle",
        (
            r"\b(?:create|open|set up|intake|import)\b.{0,35}\bdeal\b",
            r"\b(?:offering memorandum|data room|deal package)\b",
        ),
    ),
    (
        "cre-evidence-review",
        (
            r"\b(?:rent roll|t-?12|operating statement|lease|amendment|loan document)\b",
            r"\b(?:evidence|reconcile|variance|diligence|document|extract|review)\b",
        ),
    ),
    (
        "cre-analysis-capital",
        (
            r"\b(?:underwrit\w*|analy[sz]\w*|scenario|sensitivity|returns?|irr|dscr|debt yield|ltv|ltc)\b",
            r"\b(?:refinance|debt placement|development feasibility|workout recovery)\b",
        ),
    ),
    (
        "cre-market-valuation",
        (
            r"\b(?:valuation|value|dcf|direct cap|capitalization rate|cap rate|comparable|market rent)\b",
            r"\b(?:costar|market evidence|sale comp|lease comp)\b",
        ),
    ),
    (
        "cre-professional-production",
        (
            r"\b(?:memo|report|workbook|model|deliverable|materials|produce|draft|prepare)\b",
            r"\b(?:investment committee|credit committee|ic memo|credit memo)\b",
        ),
    ),
    (
        "cre-decision-governance",
        (
            r"\b(?:decision gate|checkpoint|final decision|approval|approve|decline|authority)\b",
            r"\b(?:investment decision|credit decision|record the decision)\b",
        ),
    ),
    (
        "cre-property-surveillance",
        (
            r"\b(?:surveillance|actuals?|budget variance|business plan|covenant|asset management)\b",
            r"\b(?:property performance|underwritten versus actual|noi variance)\b",
        ),
    ),
    (
        "cre-firm-intelligence",
        (
            r"\b(?:firm intelligence|precedent|prior deal|firm policy|house standard|accepted risk)\b",
            r"\b(?:what have we done|our prior|institutional knowledge|outcome)\b",
        ),
    ),
)

_ASSIGNMENT_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "deal_screening": (
        "cre-deal-intake-lifecycle", "cre-evidence-review",
        "cre-professional-production",
    ),
    "rent_roll_review": ("cre-evidence-review",),
    "lease_review": ("cre-evidence-review",),
    "operating_statement_review": ("cre-evidence-review",),
    "reconciliation": ("cre-evidence-review",),
    "diligence_review": ("cre-evidence-review",),
    "acquisition_analysis": ("cre-evidence-review", "cre-analysis-capital"),
    "refinance_analysis": ("cre-evidence-review", "cre-analysis-capital"),
    "credit_analysis": ("cre-evidence-review", "cre-analysis-capital"),
    "development_analysis": ("cre-evidence-review", "cre-analysis-capital"),
    "lease_economics": ("cre-evidence-review", "cre-analysis-capital"),
    "disposition_analysis": ("cre-evidence-review", "cre-analysis-capital"),
    "workout_analysis": ("cre-evidence-review", "cre-analysis-capital"),
    "asset_strategy_review": (
        "cre-evidence-review", "cre-analysis-capital",
        "cre-property-surveillance",
    ),
    "valuation_analysis": (
        "cre-evidence-review", "cre-market-valuation",
    ),
    "lender_comparison": ("cre-evidence-review", "cre-analysis-capital"),
    "bid_comparison": ("cre-evidence-review", "cre-analysis-capital"),
    "draw_review": ("cre-evidence-review", "cre-property-surveillance"),
    "structured_evidence_review": ("cre-evidence-review",),
    "decision_materials": (
        "cre-professional-production", "cre-decision-governance",
    ),
    "other_cre_work": ("cre-professional-production",),
}


def compose_capabilities(
    *,
    primary: LoadedAgent,
    registry: AgentRegistry,
    message: str,
    assignment_type: str | None = None,
    disabled_agents: Iterable[str] = (),
) -> CapabilityComposition:
    """Compose tools and instructions around the assignment expressed now.

    Routing still supplies a primary capability for model configuration and
    audit. Composition adds only independently signalled capabilities enabled
    for the tenant. No capability becomes a user-visible identity.
    """

    allowed = {
        item.agent_id: item
        for item in registry.get_for_tenant(list(disabled_agents))
    }
    selected: list[LoadedAgent] = []

    def add(agent_id: str) -> None:
        item = allowed.get(agent_id)
        if item is not None and all(row.agent_id != item.agent_id for row in selected):
            selected.append(item)

    add(primary.agent_id)
    for agent_id in _ASSIGNMENT_CAPABILITIES.get(assignment_type or "", ()):
        add(agent_id)
    normalized = " ".join((message or "").lower().split())
    for agent_id, patterns in _SIGNALS:
        if any(re.search(pattern, normalized) for pattern in patterns):
            add(agent_id)

    # A file-like work product is always bounded professional work even if the
    # user omits words such as "deliverable" or "memo".
    if re.search(r"\b(?:xlsx|docx|pdf|spreadsheet|presentation|committee paper)\b", normalized):
        add("cre-professional-production")

    tool_ids: list[str] = []
    for capability in selected:
        for tool in capability.tools:
            tool_id = str(tool.get("tool_id") or "")
            if tool_id and tool_id not in tool_ids:
                tool_ids.append(tool_id)

    spec = dict(primary.spec)
    supporting = [item for item in selected if item.agent_id != primary.agent_id]
    prompt_sections = [str(primary.spec.get("system_prompt") or "").strip()]
    prompt_sections.extend(
        "SUPPORTING CAPABILITY — " + item.name.upper() + "\n"
        + str(item.spec.get("system_prompt") or "").strip()
        for item in supporting
    )
    missions = [
        str(item.spec.get("mission") or "").strip()
        for item in selected
        if str(item.spec.get("mission") or "").strip()
    ]
    spec["system_prompt"] = "\n\n".join(
        section for section in prompt_sections if section
    )
    spec["mission"] = "\n".join(f"- {mission}" for mission in missions)
    spec["tools"] = [{"tool_id": tool_id} for tool_id in tool_ids]
    spec["capability_ids"] = [item.agent_id for item in selected]
    return CapabilityComposition(
        primary_id=primary.agent_id,
        capability_ids=tuple(item.agent_id for item in selected),
        tool_ids=tuple(tool_ids),
        agent_spec=spec,
    )


__all__ = ["CapabilityComposition", "compose_capabilities"]
