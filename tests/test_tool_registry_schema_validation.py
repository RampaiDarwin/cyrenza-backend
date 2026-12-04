"""Capability 1 — tool-registry schema validation.

Boot must fail loudly when a ``BaseTool`` subclass emits a malformed
``to_anthropic_tool()`` schema rather than shipping the broken tool to
the Claude API and getting a 400 at runtime.
"""

from __future__ import annotations

import pytest

from cyrenza.tools.base import BaseTool
from cyrenza.tools.registry import (
    ToolRegistry,
    ToolSchemaError,
    _validate_anthropic_tool_schema,
    init_tool_registry,
)


class _OkTool(BaseTool):
    @property
    def name(self) -> str:
        return getattr(self, "_name", "ok_tool")

    @property
    def description(self) -> str:
        return "An OK tool."

    @property
    def parameters(self) -> dict:
        return {"q": {"type": "string"}}

    def to_anthropic_tool(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": {"q": {"type": "string"}},
                "required": ["q"],
            },
        }

    async def execute(self, args, ctx):  # pragma: no cover — not exercised
        from cyrenza.tools.base import ToolResult
        return ToolResult.ok({})


class _BadReturnsNoneTool(_OkTool):
    @property
    def name(self) -> str:
        return "bad_returns_none"

    def to_anthropic_tool(self):
        return None


class _BadMissingNameTool(_OkTool):
    @property
    def name(self) -> str:
        return "bad_missing_name"

    def to_anthropic_tool(self):
        return {"description": "x", "input_schema": {"type": "object"}}


class _BadWrongSchemaKeyTool(_OkTool):
    @property
    def name(self) -> str:
        return "bad_wrong_schema_key"

    def to_anthropic_tool(self):
        return {
            "name": self.name,
            "description": "x",
            "schema": {"type": "object"},  # wrong key
        }


class _BadSchemaNotObjectTool(_OkTool):
    @property
    def name(self) -> str:
        return "bad_schema_not_object"

    def to_anthropic_tool(self):
        return {
            "name": self.name,
            "description": "x",
            "input_schema": {"type": "array"},
        }


class _BadPropertiesAsListTool(_OkTool):
    @property
    def name(self) -> str:
        return "bad_properties_as_list"

    def to_anthropic_tool(self):
        return {
            "name": self.name,
            "description": "x",
            "input_schema": {
                "type": "object",
                "properties": ["q"],
            },
        }


class _BadRequiredAsDictTool(_OkTool):
    @property
    def name(self) -> str:
        return "bad_required_as_dict"

    def to_anthropic_tool(self):
        return {
            "name": self.name,
            "description": "x",
            "input_schema": {
                "type": "object",
                "required": {"q": True},
            },
        }


class _BadRaisesInSchemaTool(_OkTool):
    @property
    def name(self) -> str:
        return "bad_raises_in_schema"

    def to_anthropic_tool(self):
        raise RuntimeError("author forgot to stringify")


def test_valid_schema_accepted() -> None:
    _validate_anthropic_tool_schema(_OkTool())  # no raise


@pytest.mark.parametrize("keyword", ["oneOf", "allOf", "anyOf"])
def test_registry_rejects_provider_incompatible_top_level_alternatives(keyword) -> None:
    class AlternativeTool(_OkTool):
        def to_anthropic_tool(self):
            schema = super().to_anthropic_tool()
            schema["input_schema"][keyword] = [{"required": ["q"]}]
            return schema

    with pytest.raises(ToolSchemaError, match=f"top-level {keyword}"):
        ToolRegistry().register(AlternativeTool())


def test_none_return_rejected() -> None:
    with pytest.raises(ToolSchemaError, match="must return a dict"):
        _validate_anthropic_tool_schema(_BadReturnsNoneTool())


def test_missing_name_rejected() -> None:
    with pytest.raises(ToolSchemaError, match="'name'"):
        _validate_anthropic_tool_schema(_BadMissingNameTool())


def test_wrong_schema_key_rejected() -> None:
    with pytest.raises(ToolSchemaError, match="'input_schema'"):
        _validate_anthropic_tool_schema(_BadWrongSchemaKeyTool())


def test_schema_not_object_rejected() -> None:
    with pytest.raises(ToolSchemaError, match="must be 'object'"):
        _validate_anthropic_tool_schema(_BadSchemaNotObjectTool())


def test_properties_as_list_rejected() -> None:
    with pytest.raises(ToolSchemaError, match="properties.*must be a dict"):
        _validate_anthropic_tool_schema(_BadPropertiesAsListTool())


def test_required_as_dict_rejected() -> None:
    with pytest.raises(ToolSchemaError, match="required.*must be a list"):
        _validate_anthropic_tool_schema(_BadRequiredAsDictTool())


def test_to_anthropic_tool_raising_is_wrapped() -> None:
    with pytest.raises(ToolSchemaError, match="raised:"):
        _validate_anthropic_tool_schema(_BadRaisesInSchemaTool())


def test_registry_register_rejects_bad_tool() -> None:
    r = ToolRegistry()
    with pytest.raises(ToolSchemaError):
        r.register(_BadReturnsNoneTool())
    # good tool registers cleanly
    r.register(_OkTool())
    assert r.get("ok_tool") is not None


def test_init_tool_registry_boots_without_error() -> None:
    """Every real built-in tool's to_anthropic_tool() must validate;
    otherwise boot fails and the whole platform is down."""
    registry = init_tool_registry()
    assert len(registry.list_all()) == 9
