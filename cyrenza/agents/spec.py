"""Strict, deliberately small schema for internal Cyrenza CRE capabilities."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator


class AgentSpec(BaseModel):
    """
    Strict compatibility schema for internal skill and review definitions.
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

    model_config = {
        "extra": "forbid",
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

    model_config = {"extra": "forbid"}


class ToolRef(BaseModel):
    tool_id: str

    model_config = {"extra": "forbid"}
