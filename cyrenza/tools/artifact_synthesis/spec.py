"""Data models for artifact synthesis.

These are plain dataclasses — not Pydantic — because the inputs come directly
from the LLM's tool-call arguments (already schema-validated at the tool
layer) and from internal callers. Dataclasses keep the surface small and
fast to construct.

Design notes
------------
- ArtifactType and Domain are open strings with a KNOWN_ set we validate
  against. Unknown values degrade gracefully to a generic template rather
  than hard-failing: agents evolve faster than the enum, and a slightly
  less tailored prompt is a better outcome than a tool call that errors.
- Findings carries the structured data the agent produces — the substance
  of the artifact. The synthesis prompt instructs the model to treat
  findings as primary source material and narrative as tone/voice context.
- SynthesizedSection.body is markdown. The renderer_bridge converts it into
  the sections list the existing _create_docx/_create_pdf/_create_pptx
  helpers expect.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# Enums (as string sets — permissive, extensible)
# ---------------------------------------------------------------------------


class ArtifactType:
    """Supported artifact types. Extend by adding the constant AND a template
    in templates.py + a prompt in prompts.py. Unknown values fall back to
    the generic REPORT template."""

    # Cross-domain generic types
    REPORT = "report"
    MEMO = "memo"
    ANALYSIS = "analysis"
    BRIEF = "brief"
    PLAN = "plan"
    PROPOSAL = "proposal"

    # Domain-specific (prefixed with domain for unambiguous routing).
    # NOTE: this is the shared template/blueprint library, intentionally broader
    # than the CRE-scoped catalog (cyrenza/tools/artifact_synthesis/catalog/):
    # blueprints for shelved verticals are retained as reversible infrastructure
    # and document-engine fixtures. artifact_type is an open string; unknown
    # values still fall back to the generic REPORT template.
    INVESTMENT_MEMO = "investment_memo"
    DUE_DILIGENCE = "due_diligence"
    CREDIT_ANALYSIS = "credit_analysis"
    CONTRACT_REVIEW = "contract_review"
    CASE_MEMO = "case_memo"
    CMA = "cma"  # Comparative Market Analysis (residential real estate)
    STRATEGIC_RECOMMENDATION = "strategic_recommendation"
    POSITIONING_DOC = "positioning_doc"
    POLICY_ANALYSIS = "policy_analysis"
    VALUATION = "valuation"
    OPERATIONAL_REVIEW = "operational_review"

    @classmethod
    def all(cls) -> list[str]:
        return [
            v for k, v in cls.__dict__.items()
            if not k.startswith("_") and isinstance(v, str) and k.isupper()
        ]


class Audience:
    """Who reads the artifact. Drives word-count targets and register."""

    EXECUTIVE = "executive"       # C-suite, IC chair, managing partner
    BOARD = "board"               # Board of directors, trustees
    CLIENT = "client"             # External, paying client
    INTERNAL_PEER = "internal_peer"  # Teammates, analysts, associates
    REGULATOR = "regulator"       # Filings, compliance submissions

    @classmethod
    def all(cls) -> list[str]:
        return [
            v for k, v in cls.__dict__.items()
            if not k.startswith("_") and isinstance(v, str) and k.isupper()
        ]

    # Minimum word counts per audience — the quality gate rejects output
    # below these thresholds. Board decks and regulator filings warrant the
    # most depth; internal peer memos can be shorter.
    MIN_WORDS: dict[str, int] = {
        EXECUTIVE: 2500,
        BOARD: 4000,
        CLIENT: 2000,
        INTERNAL_PEER: 1500,
        REGULATOR: 3000,
    }

    # Ideal target range (for the prompt's word-count instruction)
    TARGET_RANGE: dict[str, tuple[int, int]] = {
        EXECUTIVE: (3000, 5000),
        BOARD: (5000, 8000),
        CLIENT: (2500, 4000),
        INTERNAL_PEER: (1800, 3000),
        REGULATOR: (3500, 6000),
    }


class Domain:
    """Industry routing for picking a domain-specific template."""

    LEGAL = "legal"
    FINANCE = "finance"
    INSURANCE = "insurance"
    COMMERCIAL_REAL_ESTATE = "commercial_real_estate"
    RESIDENTIAL_REAL_ESTATE = "residential_real_estate"
    CONSULTING = "consulting"
    MARKETING = "marketing"
    BUSINESS = "business"
    GENERAL = "general"

    @classmethod
    def all(cls) -> list[str]:
        return [
            v for k, v in cls.__dict__.items()
            if not k.startswith("_") and isinstance(v, str) and k.isupper()
        ]


# ---------------------------------------------------------------------------
# Structured findings — the agent's "data"
# ---------------------------------------------------------------------------


@dataclass
class Findings:
    """Structured data the agent hands to the synthesizer.

    Every field is optional — the agent includes what it has. The synthesizer
    uses whatever is present and calls out gaps in the artifact's appendix.
    """

    key_metrics: list[dict[str, Any]] = field(default_factory=list)
    # Each entry: {"name": "Debt/EBITDA", "value": "3.2x", "benchmark": "...", "source": "..."}

    tables: list[dict[str, Any]] = field(default_factory=list)
    # Each entry: {"title": "Comparable Sales", "headers": [...], "rows": [[...]]}

    comparisons: list[dict[str, Any]] = field(default_factory=list)
    # Each entry: {"subject": "...", "against": "...", "dimensions": [...]}

    risks: list[dict[str, Any]] = field(default_factory=list)
    # Each entry: {"risk": "...", "probability": "low/med/high", "impact": "...", "mitigation": "..."}

    recommendations: list[dict[str, Any]] = field(default_factory=list)
    # Each entry: {"action": "...", "rationale": "...", "owner": "...", "timing": "..."}

    data_sources: list[dict[str, Any]] = field(default_factory=list)
    # Each entry: {"name": "...", "type": "vault_file/web/internal_db", "confidence": 0.0-1.0, "accessed_at": "..."}

    assumptions: list[dict[str, Any]] = field(default_factory=list)
    # Each entry: {"assumption": "...", "impact_if_wrong": "..."}

    # Raw dump for anything that doesn't fit the above. Rendered under the
    # appendix's "Additional Data" subsection. Keeps the Findings model
    # permissive without losing information.
    extras: dict[str, Any] = field(default_factory=dict)

    def is_empty(self) -> bool:
        return not any([
            self.key_metrics, self.tables, self.comparisons,
            self.risks, self.recommendations, self.data_sources,
            self.assumptions, self.extras,
        ])

    def to_prompt_json(self) -> dict[str, Any]:
        """Shape for embedding in the synthesis prompt. Skips empty buckets
        so the model isn't distracted by 'data_sources: []' noise."""
        out: dict[str, Any] = {}
        if self.key_metrics:
            out["key_metrics"] = self.key_metrics
        if self.tables:
            out["tables"] = self.tables
        if self.comparisons:
            out["comparisons"] = self.comparisons
        if self.risks:
            out["risks"] = self.risks
        if self.recommendations:
            out["recommendations"] = self.recommendations
        if self.data_sources:
            out["data_sources"] = self.data_sources
        if self.assumptions:
            out["assumptions"] = self.assumptions
        if self.extras:
            out["extras"] = self.extras
        return out

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> Findings:
        if not d or not isinstance(d, dict):
            return cls()
        # Be permissive: accept unknown keys into extras
        known = {
            "key_metrics", "tables", "comparisons", "risks",
            "recommendations", "data_sources", "assumptions", "extras",
        }
        extras = dict(d.get("extras") or {})
        for k, v in d.items():
            if k not in known:
                extras[k] = v
        return cls(
            key_metrics=list(d.get("key_metrics") or []),
            tables=list(d.get("tables") or []),
            comparisons=list(d.get("comparisons") or []),
            risks=list(d.get("risks") or []),
            recommendations=list(d.get("recommendations") or []),
            data_sources=list(d.get("data_sources") or []),
            assumptions=list(d.get("assumptions") or []),
            extras=extras,
        )


# ---------------------------------------------------------------------------
# ArtifactSpec — the input to the engine
# ---------------------------------------------------------------------------


@dataclass
class ArtifactSpec:
    """The full request passed to synthesize_artifact.

    Construction is usually from the create_artifact tool's `args` dict plus
    ToolContext. See ArtifactSpec.from_tool_args() for the factory.

    Phase 7 Stage 4 fields (``tenant_id``, ``resolved_template``,
    ``resolved_type_guidance``, ``house_style``): the synthesis tool pre-
    resolves the per-tenant template override + house style before calling
    the engine, and stashes the resolved values here so the engine and
    quality gate share a single source of truth. Defaults keep the engine
    back-compat for any caller that doesn't thread a tenant (e.g. legacy
    tests).
    """

    title: str
    format: str                         # "docx" | "pdf" | "pptx" etc.
    artifact_type: str                  # one of ArtifactType.*
    audience: str                       # one of Audience.*
    domain: str                         # one of Domain.* — derived from agent if omitted
    findings: Findings
    narrative: str = ""                 # agent's chat text (tone/voice context only)
    agent_name: str = ""                # for attribution in the cover / footer
    # Phase 7 Stage 4 — populated by the tool's execute() path; None-safe
    # for anyone constructing the spec manually (tests / legacy callers).
    tenant_id: str = ""
    resolved_template: Any = None       # tuple[SectionSpec, ...] | None
    resolved_type_guidance: str | None = None
    house_style: dict[str, Any] | None = None

    @classmethod
    def from_tool_args(
        cls,
        args: dict[str, Any],
        fallback_narrative: str = "",
        agent_name: str = "",
    ) -> ArtifactSpec:
        """Construct from the create_artifact tool args dict + tool context.

        If artifact_type/audience/domain are missing, synthesize can still
        run with generic defaults — the quality is lower but the pipeline
        doesn't break on agents that haven't been updated.
        """
        findings_in = args.get("findings") or {}
        findings = Findings.from_dict(findings_in if isinstance(findings_in, dict) else {})

        narrative = (args.get("narrative") or fallback_narrative or "").strip()

        return cls(
            title=args.get("title", "Untitled"),
            format=args.get("format", "docx"),
            artifact_type=(args.get("artifact_type") or ArtifactType.REPORT).lower(),
            audience=(args.get("audience") or Audience.EXECUTIVE).lower(),
            domain=(args.get("domain") or Domain.GENERAL).lower(),
            findings=findings,
            narrative=narrative,
            agent_name=agent_name,
        )

    def has_structured_input(self) -> bool:
        """True when the agent supplied findings or a domain/type hint — the
        signal that they intended this to go through the synthesis engine."""
        if not self.findings.is_empty():
            return True
        if self.artifact_type != ArtifactType.REPORT:
            return True
        if self.domain != Domain.GENERAL:
            return True
        return False


# ---------------------------------------------------------------------------
# SynthesisResult — the engine's output
# ---------------------------------------------------------------------------


@dataclass
class SynthesizedSection:
    """One section of the synthesized document. `body` is markdown ready to
    feed to _create_docx / _create_pdf / _create_pptx.

    `notes` (Phase 3) carries optional speaker-notes text for the PPTX
    renderer. Empty string for documents that don't warrant presenter
    commentary. Other renderers (DOCX/PDF) ignore this field.
    """

    heading: str
    body: str
    order: int = 0
    notes: str = ""

    def word_count(self) -> int:
        return len([w for w in self.body.split() if w.strip()])


@dataclass
class SynthesisResult:
    """What the engine hands back to the tool's execute() method."""

    title: str
    sections: list[SynthesizedSection]
    model_used: str                     # e.g. "claude-opus-4-6"
    input_tokens: int
    output_tokens: int
    latency_ms: float
    quality_score: float                # 0.0 - 1.0
    quality_notes: list[str] = field(default_factory=list)
    retried: bool = False
    # True when synthesis exhausted its quality-gate retries but the engine
    # shipped the best-scoring draft anyway (never-fail-artifact, 2026-06-06):
    # a deliverable with quality caveats beats no deliverable. Downstream
    # surfaces this as a quality banner; the integrity gate still rejects
    # genuinely empty/tiny output.
    quality_gate_failed: bool = False

    def total_words(self) -> int:
        return sum(s.word_count() for s in self.sections)

    def to_markdown(self) -> str:
        """Flatten sections back to a single markdown document. Used by the
        legacy renderer path that consumes a single `content` string."""
        chunks: list[str] = []
        for s in sorted(self.sections, key=lambda x: x.order):
            chunks.append(f"## {s.heading}\n\n{s.body}\n")
        return "\n".join(chunks)

    def to_renderer_sections(self) -> list[dict[str, str]]:
        """Shape used by _create_docx(..., sections=[...]).

        Each entry carries `title`, `content`, and `notes`. DOCX / PDF
        renderers ignore `notes`; the Phase 3 PPTX builder lifts them onto
        the per-slide notes page.
        """
        return [
            {
                "title": s.heading,
                "content": s.body,
                "notes": s.notes or "",
            }
            for s in sorted(self.sections, key=lambda x: x.order)
        ]
