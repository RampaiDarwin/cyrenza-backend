"""
Load agent YAML definitions at startup. Lookup by ID, industry, archetype.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import structlog
import yaml

from cyrenza.assistant.contract import (
    CYRENZA_ASSISTANT_ID,
    CYRENZA_ASSISTANT_NAME,
    CapabilityFamily,
    DefinitionKind,
    capability_family_for,
    definition_kind_for,
    validate_production_definition,
)

logger = structlog.get_logger(__name__)

CRE_CONCIERGE_AGENT_ID = CYRENZA_ASSISTANT_ID
CRE_CONCIERGE_AGENT_NAME = CYRENZA_ASSISTANT_NAME


def is_cre_skill(agent: Any) -> bool:
    return getattr(agent, "industry", None) == "commercial_real_estate"


def public_agent_id(agent: Any) -> str:
    return CRE_CONCIERGE_AGENT_ID if is_cre_skill(agent) else str(agent.agent_id)


def public_agent_name(agent: Any) -> str:
    return CRE_CONCIERGE_AGENT_NAME if is_cre_skill(agent) else str(agent.name)

# Archetype defaults
ARCHETYPE_DEFAULTS: dict[str, dict[str, Any]] = {
    "research":     {"temperature": 0.2,  "max_tokens": 16000, "thinking": True,  "thinking_budget": 10_000},
    "analysis":     {"temperature": 0.15, "max_tokens": 16000, "thinking": True,  "thinking_budget": 15_000},
    "drafting":     {"temperature": 0.4,  "max_tokens": 16384, "thinking": True,  "thinking_budget": 10_000},
    "review":       {"temperature": 0.15, "max_tokens": 16000, "thinking": True,  "thinking_budget": 15_000},
    "intelligence": {"temperature": 0.2,  "max_tokens": 16000, "thinking": True,  "thinking_budget": 12_000},
    "planning":     {"temperature": 0.3,  "max_tokens": 16000, "thinking": True,  "thinking_budget": 12_000},
    "valuation":    {"temperature": 0.1,  "max_tokens": 16000, "thinking": True,  "thinking_budget": 15_000},
    "advisory":     {"temperature": 0.3,  "max_tokens": 16000, "thinking": True,  "thinking_budget": 10_000},
    "risk_analyst": {"temperature": 0.1,  "max_tokens": 16000, "thinking": True,  "thinking_budget": 12_000},
    "underwriting": {"temperature": 0.1,  "max_tokens": 16000, "thinking": True,  "thinking_budget": 12_000},
    "analyst":      {"temperature": 0.15, "max_tokens": 16000, "thinking": True,  "thinking_budget": 12_000},
    "compliance":   {"temperature": 0.1,  "max_tokens": 12000, "thinking": True,  "thinking_budget": 10_000},
    "investigator": {"temperature": 0.15, "max_tokens": 16000, "thinking": True,  "thinking_budget": 12_000},
    "workflow":     {"temperature": 0.1,  "max_tokens": 12000, "thinking": False},
    "qa":           {"temperature": 0.1,  "max_tokens": 12000, "thinking": False},
    "operations":   {"temperature": 0.15, "max_tokens": 14000, "thinking": False},
    "support":      {"temperature": 0.2,  "max_tokens": 12000, "thinking": False},
    "hybrid":       {"temperature": 0.2,  "max_tokens": 16000, "thinking": True,  "thinking_budget": 10_000},
}


@dataclass
class LoadedAgent:
    agent_id: str
    name: str
    description: str
    version: str
    industry: str
    archetype: str
    status: str
    tools: list[dict[str, Any]]
    spec: dict[str, Any]
    source_path: str
    routing_profile: str = ""

    @property
    def temperature(self) -> float:
        model = self.spec.get("model") or {}
        if "temperature" in model:
            return model["temperature"]
        return ARCHETYPE_DEFAULTS.get(self.archetype, {}).get("temperature", 0.2)

    @property
    def max_tokens(self) -> int:
        model = self.spec.get("model") or {}
        if "max_tokens" in model:
            return model["max_tokens"]
        return ARCHETYPE_DEFAULTS.get(self.archetype, {}).get("max_tokens", 16000)

    @property
    def plan_mode_policy(self) -> str:
        """Phase G — per-agent Plan Mode policy: auto / always / never.

        "auto" defers to the intent classifier and workflow deliverable_type;
        "always" forces every plan-worthy turn through clarification +
        planning + checkpointed execution; "never" disables plan-mode.
        """
        raw = (self.spec.get("plan_mode_policy") or "auto").strip().lower()
        if raw not in ("auto", "always", "never"):
            return "auto"
        return raw

    @property
    def produces(self) -> list[str]:
        """The artifact_type values this agent ships (from the YAML).

        CRITICAL (2026-06-05): the production gate
        (:mod:`cyrenza.pipeline._production_gate`) reads ``agent.produces``
        to decide whether to force a deliverable when the model narrates
        instead of calling ``create_artifact``. ``produces`` lives in the
        spec dict but was never promoted to a ``LoadedAgent`` attribute,
        so ``getattr(agent, "produces", None)`` always returned None and
        the gate NEVER fired for any agent — the fleet-wide "sometimes
        there isn't even a deliverable" failure. This property closes it.
        """
        raw = self.spec.get("produces") or []
        if not isinstance(raw, list):
            return []
        return [str(x) for x in raw if x]

    @property
    def is_cre_skill(self) -> bool:
        return is_cre_skill(self)

    @property
    def public_agent_id(self) -> str:
        return public_agent_id(self)

    @property
    def public_agent_name(self) -> str:
        return public_agent_name(self)

    @property
    def definition_kind(self) -> DefinitionKind:
        return definition_kind_for(self)

    @property
    def capability_family(self) -> CapabilityFamily | None:
        return capability_family_for(self)

class AgentRegistry:
    """Thread-safe agent registry. Loaded once at startup."""

    def __init__(self, definitions_path: str):
        self._path = definitions_path
        self._agents: dict[str, LoadedAgent] = {}
        self._by_industry: dict[str, list[LoadedAgent]] = {}

    def load(self) -> None:
        """Scan definitions directory for YAML files and load them.

        Skips authoring-only directories that hold reference / archived /
        defaults YAMLs not meant for runtime registration:
          - `_archetype_references/` — authoring exemplars
          - `_archive_history/` — pre-rewrite versions retained for rollback
          - `_defaults/` — house-style + workflow library starters
        Runtime definitions are CRE skills only. Review and validation
        controls are code-owned services and are not loaded from YAML.
        """
        base = Path(self._path)
        if not base.exists():
            logger.warning(f"Agent definitions path does not exist: {base}")
            return

        skip_dirs = {
            "_archetype_references",
            "_archive_history",
            "_archived",
            "_defaults",
        }

        yaml_files: list[Path] = []

        # Support both flat and industry-nested structures
        for ext in ("*.yaml", "*.yml"):
            for path in base.rglob(ext):
                # Exclude authoring-only directories
                if any(part in skip_dirs for part in path.parts):
                    continue
                yaml_files.append(path)

        loaded = 0
        errors = 0

        for filepath in sorted(yaml_files):
            try:
                agent = _load_agent_file(filepath)
                if not agent:
                    continue
                if agent.status != "active":
                    continue

                # Detect duplicate agent_id
                if agent.agent_id in self._agents:
                    existing = self._agents[agent.agent_id]
                    logger.error(
                        f"Duplicate agent_id '{agent.agent_id}': "
                        f"{filepath} conflicts with {existing.source_path}. Skipping."
                    )
                    errors += 1
                    continue

                self._agents[agent.agent_id] = agent
                self._by_industry.setdefault(agent.industry, []).append(agent)
                loaded += 1
            # rationale: registry lookup guard; falls back to empty result on load error
            except Exception as e:
                logger.error(f"Failed to load {filepath}: {e}")
                errors += 1

        logger.info(f"Agent registry: {loaded} loaded, {errors} errors from {len(yaml_files)} files")

    def get(self, agent_id: str) -> LoadedAgent | None:
        return self._agents.get(agent_id)

    def get_by_industry(self, industry: str) -> list[LoadedAgent]:
        return self._by_industry.get(industry, [])

    def list_all(self) -> list[LoadedAgent]:
        return list(self._agents.values())

    def list_skills(self) -> list[LoadedAgent]:
        return [
            definition for definition in self._agents.values()
            if definition.definition_kind == DefinitionKind.SKILL
        ]

    def get_for_tenant(
        self,
        disabled_agents: list[str] | None = None,
    ) -> list[LoadedAgent]:
        """Return active CRE skills, excluding firm-disabled skills."""
        agents = self.get_by_industry("commercial_real_estate")

        if disabled_agents:
            agents = [a for a in agents if a.agent_id not in disabled_agents]

        return agents

    @property
    def count(self) -> int:
        return len(self._agents)

    @property
    def skill_count(self) -> int:
        return len(self.list_skills())

    @property
    def industries(self) -> list[str]:
        return sorted(self._by_industry.keys())

    def reload(self) -> tuple[int, int]:
        """
        Reload all agent YAMLs from disk atomically.

        Builds a brand-new registry from scratch and swaps it in all at
        once so no request can see a half-loaded state. This is called
        by the admin `/v1/admin/reload-agents` endpoint and is the ONLY
        safe way to pick up YAML changes without a process restart.

        Callers should also recompute agent embeddings after reload; the
        routing_version hash derived from the new YAMLs will differ, and
        the old embedding matrix becomes stale.

        Returns:
          (loaded_count, error_count) for the new registry.
        """
        new_agents: dict[str, LoadedAgent] = {}
        new_by_industry: dict[str, list[LoadedAgent]] = {}

        base = Path(self._path)
        if not base.exists():
            logger.warning(f"Agent definitions path does not exist: {base}")
            return (0, 0)

        # Skip authoring-only directories (see load() for rationale)
        skip_dirs = {
            "_archetype_references",
            "_archive_history",
            "_archived",
            "_defaults",
        }

        yaml_files: list[Path] = []
        for ext in ("*.yaml", "*.yml"):
            for path in base.rglob(ext):
                if any(part in skip_dirs for part in path.parts):
                    continue
                yaml_files.append(path)

        loaded = 0
        errors = 0
        for filepath in sorted(yaml_files):
            try:
                agent = _load_agent_file(filepath)
                if not agent or agent.status != "active":
                    continue
                if agent.agent_id in new_agents:
                    existing = new_agents[agent.agent_id]
                    logger.error(
                        f"Duplicate agent_id during reload: '{agent.agent_id}' "
                        f"({filepath} vs {existing.source_path}). Skipping."
                    )
                    errors += 1
                    continue
                new_agents[agent.agent_id] = agent
                new_by_industry.setdefault(agent.industry, []).append(agent)
                loaded += 1
            # rationale: registry lookup guard; falls back to empty result on load error
            except Exception as e:
                logger.error(f"Failed to reload {filepath}: {e}")
                errors += 1

        # Atomic swap: replace the mappings in a single statement each.
        # Any routing request that reads self._agents or self._by_industry
        # sees either the old or new state, never a torn mix.
        self._agents = new_agents
        self._by_industry = new_by_industry

        logger.info(
            "agent_registry_reloaded",
            loaded=loaded,
            errors=errors,
            total_files=len(yaml_files),
        )
        return (loaded, errors)


def _load_agent_file(filepath: str | Path) -> LoadedAgent | None:
    """Parse a single agent YAML file and validate against AgentSpec."""
    filepath = Path(filepath)
    raw_content = ""
    try:
        with open(filepath) as f:
            raw_content = f.read()
        spec = yaml.safe_load(raw_content)
    # rationale: YAML syntax errors used to fall through to the outer load()
    # handler with a truncated error; capture the raw tail so ops can
    # diagnose from logs alone.
    except yaml.YAMLError as e:
        logger.error(
            "agent_yaml_parse_failed",
            filepath=str(filepath),
            error=str(e)[:500],
            raw_preview=raw_content[:500],
        )
        return None

    if not spec or not isinstance(spec, dict):
        return None

    agent_id = spec.get("agent_id")
    if not agent_id:
        return None

    if filepath.parent.name in {"commercial_real_estate", "_system"}:
        validate_production_definition(
            definition_id=str(agent_id),
            industry=str(spec.get("industry", "")),
            spec=spec,
            source_path=str(filepath),
        )

    # Validate against AgentSpec (strict schema) — reject if invalid
    from cyrenza.agents.spec import AgentSpec
    try:
        AgentSpec(**spec)
    # rationale: registry lookup guard; falls back to empty result on load error
    except Exception as e:
        logger.error(
            "agent_spec_validation_failed",
            agent_id=agent_id,
            filepath=str(filepath),
            error=str(e)[:500],
        )
        return None

    # Normalize tools list
    tools_raw = spec.get("tools") or []
    tools: list[dict[str, Any]] = []
    for t in tools_raw:
        if isinstance(t, str):
            tools.append({"tool_id": t})
        elif isinstance(t, dict):
            tools.append(t)

    # Merge archetype defaults into model config (YAML values take priority)
    archetype = spec.get("archetype", "hybrid")
    arch_defaults = ARCHETYPE_DEFAULTS.get(archetype, {})
    model_cfg = spec.get("model") or {}
    if isinstance(model_cfg, dict):
        for key in ("temperature", "max_tokens", "thinking", "thinking_budget"):
            if key not in model_cfg and key in arch_defaults:
                model_cfg[key] = arch_defaults[key]
        spec["model"] = model_cfg

    loaded_name = spec.get("name")
    if not isinstance(loaded_name, str) or not loaded_name.strip():
        loaded_name = agent_id

    return LoadedAgent(
        agent_id=agent_id,
        name=loaded_name,
        description=spec.get("description", ""),
        version=spec.get("version", "1.0.0"),
        industry=spec.get("industry", "general"),
        archetype=archetype,
        status=spec.get("status", "active"),
        tools=tools,
        spec=spec,
        source_path=str(filepath),
        routing_profile=spec.get("routing_profile", ""),
    )


# Module-level singleton
_registry: AgentRegistry | None = None


def get_registry() -> AgentRegistry:
    assert _registry is not None, "Agent registry not initialized"
    return _registry
