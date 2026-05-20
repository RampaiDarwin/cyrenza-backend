"""
AgentSpec — strict Pydantic model for agent YAML validation.

One way to do each thing:
- system_prompt (not prompts.system)
- tool_usage_guidance (not workflow_hints)
- non-objectives go IN the system_prompt, not as a separate field
- no behavioral_profile, behavior_preset

Phase 2 additions (2026-04-14):
- persona: optional block describing the agent's professional identity.
- narration_templates: optional per-tool narration templates that the prompt
  builder renders as guidance for the agent ("announce before you call").
- collaboration_rules: optional list of interaction rules rendered into the
  system prompt.
- few_shot_examples: validator tightened from >=0 to >=2. Every existing
  agent already ships with >=2, so this is safe; it prevents future
  regressions where a new agent forgets examples.

Phase G — Plan Mode (2026-05-08):
- plan_mode_policy: per-agent default for the plan-mode arc. "auto" (default)
  defers to the intent classifier and deliverable type; "always" forces
  every plan-worthy turn through clarification + planning + checkpointed
  execution; "never" opts the agent out entirely (pure-speed Q&A).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class Persona(BaseModel):
    """Professional identity block for an agent.

    Rendered by the prompt builder as the `## ROLE & CREDENTIALS` section,
    anchoring the model in a specific domain-expert persona before its own
    system prompt takes over. All sub-fields are optional so the block can be
    added gradually — but the audit script rewards completeness.
    """

    title: str = ""                         # e.g. "Senior M&A Attorney"
    years_experience: int | None = None     # e.g. 15
    credentials: list[str] = Field(default_factory=list)  # ["JD Harvard", "NY Bar"]
    voice: str = ""                         # e.g. "rigorous, peer-to-peer, direct"

    model_config = {"extra": "ignore"}


class Register(BaseModel):
    """Phase E (2026-05-15) — collaborative voice block.

    The audit flagged that Cyrenza's 160 specialist YAMLs sound like
    160 textbooks: every system_prompt opens with ``PRINCIPLE 1 —
    COMMERCIAL CONTRACT FRAMEWORK`` (or equivalent encyclopedia
    entry). The platform preamble at ``prompt.py`` already enforces
    a collaborative voice, but the per-agent ``system_prompt``
    overrides it and re-trains the model into checklist register.

    The fix is at the YAML level: every agent ships a ``register:``
    block with first-person, register-setting prose that runs AFTER
    the platform VOICE_BLOCK and BEFORE the agent's principles. The
    160 textbooks become one firm with 160 specialists, each with a
    recognisable voice.

    Three fields:
      * ``opening`` — 2-3 first-person sentences setting how this
        specialist talks. Must use "I" — first-person is the whole
        point. The lint at ``tests/test_agent_yaml_lint.py``
        enforces ≥30 chars and a first-person marker.
      * ``acknowledgments`` — how this specialist names uncertainty
        plainly when relevant ("I haven't seen the term sheet yet,
        so the multiple I'm anchoring on is industry-average. Bring
        me the term sheet and I'll re-grade.").
      * ``pushback`` — how this specialist disagrees with framing
        ("You're asking for an LBO model, but the deal you're
        describing is a recap. Different math, different output.
        Confirm before I proceed.").

    Required-via-CI-gate rather than required-at-schema-time so
    legacy YAMLs still load during the migration window. The
    ``tests/test_agent_yaml_lint.py`` test fails CI on any production
    YAML missing a non-empty ``register.opening``.
    """

    opening: str = ""
    acknowledgments: str = ""
    pushback: str = ""

    model_config = {"extra": "ignore"}


class AgentSpec(BaseModel):
    """
    Strict schema for agent YAML definitions.
    Validated at load time — if a YAML doesn't match, it fails loud.
    """

    # Identity
    agent_id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9_-]*$")  # Allow underscores (v3 compat)
    name: str = Field(..., min_length=1)
    description: str = ""
    version: str = "1.0.0"

    # Classification
    industry: str = Field(..., min_length=1)
    archetype: str = "hybrid"
    status: str = "active"
    tags: list[str] = Field(default_factory=list)
    routing_profile: str = ""

    # Mission (brief, what the agent does)
    mission: str = ""

    # Model configuration
    model: ModelConfig = Field(default_factory=lambda: ModelConfig())

    # The system prompt — ALL domain expertise, boundaries, non-objectives go here
    system_prompt: str = ""

    # Tools
    tools: list[str | ToolRef] = Field(default_factory=list)
    tool_usage_guidance: str = ""

    # Deliverables — the artifact_type values this agent produces when it
    # calls create_artifact. Each entry must match a YAML in
    # cyrenza/tools/artifact_synthesis/template_specs/. Optional during the
    # backfill window; tests/test_agent_produces_resolves.py will warn for
    # agents that have create_artifact in tools but no produces list, and
    # fail for any produces entry that does not match a real template_spec.
    # Source-of-truth for the Workforce Catalog and the Workforce page.
    produces: list[str] = Field(default_factory=list)

    # Few-shot examples — must have at least 2 to ship. Every agent in the
    # repo already satisfies this. The tighter floor catches future authors
    # who forget examples.
    few_shot_examples: list[FewShotExample] = Field(default_factory=list)

    # -----------------------------------------------------------------------
    # Phase 2 — professionalism overhaul fields. All OPTIONAL at the schema
    # level (the app still boots with legacy YAMLs). The scripts/audit_agents
    # CI gate enforces presence + quality at merge time.
    # -----------------------------------------------------------------------
    persona: Persona | None = None
    narration_templates: dict[str, str] = Field(default_factory=dict)
    collaboration_rules: list[str] = Field(default_factory=list)

    # Phase E (2026-05-15) — collaborative voice block. See ``Register``
    # docstring for the rationale. Optional at the schema level so
    # legacy YAMLs still load during the migration window; the lint at
    # ``tests/test_agent_yaml_lint.py`` enforces presence + quality at
    # merge time.
    #
    # YAML key: ``register:``. Pydantic alias is used because the
    # bare attribute name would shadow a BaseModel parent attribute.
    register_block: Register | None = Field(default=None, alias="register")

    # Orchestration: optional structured phase hints for autonomous execution.
    # When present, the orchestration planner uses these as templates instead of
    # LLM-generated plans. When absent, the planner generates phases dynamically.
    orchestration_phases: list[PhaseTemplate] | None = None

    # Phase G — Plan Mode policy. "auto" defers to the intent classifier and
    # the workflow deliverable_type; "always" forces plan-mode every turn
    # this agent is invoked; "never" disables plan-mode for this agent.
    # Workflow-level overrides on WorkflowSpec.plan_mode_policy take
    # precedence over this value.
    plan_mode_policy: Literal["auto", "always", "never"] = "auto"

    model_config = {
        "extra": "ignore",  # Silently drop unknown fields during migration
        # Phase E — allow construction from either the YAML alias
        # (``register``) or the internal attribute name (``register_block``).
        "populate_by_name": True,
    }

    @field_validator("tools", mode="before")
    @classmethod
    def normalize_tools(cls, v: Any) -> list:
        """Accept both string and dict tool references."""
        result = []
        for item in v:
            if isinstance(item, str):
                result.append(item)
            elif isinstance(item, dict):
                result.append(item.get("tool_id", ""))
            else:
                result.append(str(item))
        return [t for t in result if t]

    @field_validator("few_shot_examples")
    @classmethod
    def require_minimum_examples(
        cls, v: list["FewShotExample"]
    ) -> list["FewShotExample"]:
        """Reject YAMLs with fewer than 2 usable few-shot examples.

        An example is "usable" when both its user and assistant messages are
        non-empty. The v3 YAML schema allows `output` to be a dict of
        structured fields (JSON-shaped responses) — those count as usable when
        they have any content. This catches stub YAMLs with empty examples
        without rejecting legitimate structured-output shapes.
        """
        def _is_present(val: Any) -> bool:
            if val is None:
                return False
            if isinstance(val, str):
                return bool(val.strip())
            if isinstance(val, (dict, list)):
                return bool(val)
            # Numbers, booleans, etc. — treat as present
            return True

        usable = [
            ex for ex in v
            if _is_present(ex.user_message) and _is_present(ex.assistant_message)
        ]
        if len(usable) < 2:
            raise ValueError(
                f"few_shot_examples must contain at least 2 non-empty examples "
                f"(got {len(usable)} usable)"
            )
        return v

    @field_validator("narration_templates")
    @classmethod
    def validate_narration_templates(cls, v: dict[str, str]) -> dict[str, str]:
        """All keys and values must be non-empty strings. Keys are tool names;
        values are one-line narration templates (potentially with
        `{placeholder}` slots)."""
        out: dict[str, str] = {}
        for k, val in (v or {}).items():
            if not isinstance(k, str) or not k.strip():
                raise ValueError("narration_templates keys must be non-empty tool names")
            if not isinstance(val, str) or not val.strip():
                raise ValueError(
                    f"narration_templates['{k}'] must be a non-empty template string"
                )
            out[k.strip()] = val.strip()
        return out

    @field_validator("collaboration_rules")
    @classmethod
    def validate_collaboration_rules(cls, v: list[str]) -> list[str]:
        """Every rule must be a non-empty string."""
        out: list[str] = []
        for rule in v or []:
            if not isinstance(rule, str) or not rule.strip():
                raise ValueError("collaboration_rules entries must be non-empty strings")
            out.append(rule.strip())
        return out

    @property
    def tool_ids(self) -> list[str]:
        """Get flat list of tool ID strings."""
        result = []
        for t in self.tools:
            if isinstance(t, str):
                result.append(t)
            elif isinstance(t, ToolRef):
                result.append(t.tool_id)
        return result


class ModelConfig(BaseModel):
    capability_tier: str = "standard"
    temperature: float | None = None
    max_tokens: int | None = None
    thinking: bool = False              # Enable extended thinking for this agent
    thinking_budget: int = 10_000       # Max thinking tokens when enabled

    model_config = {"extra": "ignore"}


class ToolRef(BaseModel):
    tool_id: str

    model_config = {"extra": "ignore"}


class FewShotExample(BaseModel):
    """Accepts both v3 (input/output) and spec (user/response) field names. Handles dict or string inputs."""
    user: Any = ""
    response: Any = ""
    # v3 compat
    input: Any = ""
    output: Any = ""
    # extra fields from v3
    id: str = ""
    category: str = ""

    model_config = {"extra": "ignore", "populate_by_name": True}

    @property
    def user_message(self) -> str:
        return self.user or self.input

    @property
    def assistant_message(self) -> str:
        return self.response or self.output


class PhaseTemplate(BaseModel):
    """Optional structured phase hint for orchestrated execution."""
    phase_type: str = "analyze"  # gather, analyze, synthesize, verify, deliver
    description: str = ""
    tools: list[str] = Field(default_factory=list)
    success_criteria: str = ""

    model_config = {"extra": "ignore"}
