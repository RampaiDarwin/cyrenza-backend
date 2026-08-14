"""
Tool registry tests — init, lookup, listing, Anthropic schema generation.
"""

from __future__ import annotations

from cyrenza.tools.registry import ToolRegistry, init_tool_registry

# Five dialogue-control tools — ``ask_user``,
# ``present_options``, ``pause_at_checkpoint``, ``propose_next_step``,
# ``request_vault_upload``. Each emits a structured ``choice`` SSE
# event via the dialogue-bridge hook in ``_tool_execution`` so
# back-and-forth between agent and user is mediated by structured
# affordances instead of prose. All five are ``user_visible=False`` —
# the affordance IS the surface, the chip would clutter.
EXPECTED_TOOL_NAMES = sorted([
    "ask_user",
    "build_underwriting_model",
    "deal_workspace",
    "batch_process",
    "calculator",
    "costar_query",
    "create_artifact",
    "delegate_to_agent",
    "document_extract",
    "firm_knowledge_check",
    "firm_knowledge_corpus_search",
    "pause_at_checkpoint",
    "present_options",
    "propose_next_step",
    "remember",
    "request_vault_upload",
    "tabular_review",
    "vault_analyze_corpus",
    "vault_analyze_folder",
    "vault_corpus_cluster_details",
    "vault_entity_search",
    "vault_fetch_chunks",
    "vault_fetch_file",
    "vault_fetch_folder",
    "vault_search",
    "web_fetch_url",
    "web_search",
])


class TestInitToolRegistry:
    def test_registers_all_expected_tools(self):
        registry = init_tool_registry()
        registered = sorted(t.name for t in registry.list_all())
        assert registered == EXPECTED_TOOL_NAMES
        assert len(registered) == len(EXPECTED_TOOL_NAMES)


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
        assert len(tools) == len(EXPECTED_TOOL_NAMES)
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
        schemas = registry.get_anthropic_tools(
            ["calculator", "fake_tool", "vault_search"],
        )

        assert len(schemas) == 2
        schema_names = {s["name"] for s in schemas}
        assert schema_names == {"calculator", "vault_search"}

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
