"""2026-06-11 (XLSX live proof): Azure DeepSeek flaked its internal DSML
tool-call markup into the text channel; the loop shipped raw markup as the
final message. The detector + loop retry guard against that class."""

from cyrenza.pipeline._retry_decision import is_malformed_provider_markup


class TestMalformedProviderMarkup:
    def test_observed_dsml_flake_detected(self):
        # The literal shape persisted by the failed XLSX proof run.
        text = (
            '<｜DSML｜tool_calls>\n<｜DSML｜invoke name="deal_analysis">\n'
            '<｜DSML｜parameter name="expression" string="true">(592000*4.083)'
            "</｜DSML｜parameter>\n</｜DSML｜invoke>\n</｜DSML｜tool_calls>"
        )
        assert is_malformed_provider_markup(text)

    def test_ascii_bar_variant_detected(self):
        assert is_malformed_provider_markup('<|DSML|invoke name="deal_analysis">')

    def test_tool_call_fence_variant_detected(self):
        assert is_malformed_provider_markup("<|tool_calls_begin|>...")

    def test_normal_prose_not_flagged(self):
        assert not is_malformed_provider_markup(
            "The WALT is 4.2 years, income-weighted. DSCR binds at R107.5m."
        )

    def test_prose_mentioning_markup_name_not_flagged(self):
        assert not is_malformed_provider_markup(
            "DeepSeek's DSML format and tool calls are internal details."
        )

    def test_markdown_tables_not_flagged(self):
        assert not is_malformed_provider_markup(
            "| Suite | Tenant |\n|---|---|\n| G01 | National Grocer |"
        )
