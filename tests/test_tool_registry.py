"""
Tool registry tests — init, lookup, listing, Anthropic schema generation.
"""

from __future__ import annotations

import pytest

from cyrenza.tools.registry import ToolRegistry, init_tool_registry


EXPECTED_TOOL_NAMES = sorted([
    "web_search",
    "calculator",
    # Tranche 7: old vault_fetch split into three tools.
    "vault_fetch_file",
    "vault_fetch_chunks",
    "vault_fetch_folder",
    "vault_search",
    "rag_query",
    "create_artifact",
    "document_extract",
    "batch_process",
    "delegate_to_agent",
    "vault_analyze_folder",  # Tranche 6 — folder-wide analysis shortcut
    "remember",               # Tranche 8 Loop C — agent-facing memory-save tool
    "create_watcher",         # Tranche 9 9B — agent-facing watcher-setup tool
])


class TestInitToolRegistry:
    def test_registers_all_expected_tools(self):
        registry = init_tool_registry()
        registered = sorted(t.name for t in registry.list_all())
        assert registered == EXPECTED_TOOL_NAMES
        assert len(registered) == 14


class TestGet:
    def test_returns_tool_by_id(self):
        registry = init_tool_registry()
        tool = registry.get("calculator")
        assert tool is not None
        assert tool.name == "calculator"

    def test_returns_none_for_unknown_id(self):
        registry = init_tool_registry()
        assert registry.get("nonexistent_tool_xyz") is None


class TestListAll:
    def test_returns_all_registered_tools(self):
        registry = init_tool_registry()
        tools = registry.list_all()
        # Tranche 9 added the ``create_watcher`` tool → 14 tools.
        assert len(tools) == 14
        names = {t.name for t in tools}
        assert names == set(EXPECTED_TOOL_NAMES)


class TestGetAnthropicTools:
    def test_subset_returns_correct_schemas(self):
        registry = init_tool_registry()
        subset = ["calculator", "web_search", "vault_fetch_file"]
        schemas = registry.get_anthropic_tools(subset)

        assert len(schemas) == 3
        for schema in schemas:
            assert "name" in schema
            assert "description" in schema
            assert "input_schema" in schema
            assert isinstance(schema["description"], str)
            assert isinstance(schema["input_schema"], dict)

        schema_names = {s["name"] for s in schemas}
        assert schema_names == {"calculator", "web_search", "vault_fetch_file"}

    def test_unknown_tool_id_excluded(self):
        registry = init_tool_registry()
        schemas = registry.get_anthropic_tools(["calculator", "fake_tool", "rag_query"])

        assert len(schemas) == 2
        schema_names = {s["name"] for s in schemas}
        assert schema_names == {"calculator", "rag_query"}

    def test_empty_list_returns_empty(self):
        registry = init_tool_registry()
        schemas = registry.get_anthropic_tools([])
        assert schemas == []

    def test_all_unknown_returns_empty(self):
        registry = init_tool_registry()
        schemas = registry.get_anthropic_tools(["fake_a", "fake_b"])
        assert schemas == []


class TestRegistryManualRegister:
    def test_register_and_retrieve(self):
        from cyrenza.tools.calculator import CalculatorTool

        registry = ToolRegistry()
        assert registry.list_all() == []

        calc = CalculatorTool()
        registry.register(calc)

        assert len(registry.list_all()) == 1
        assert registry.get("calculator") is calc
