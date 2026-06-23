"""Production-gate input-shape tolerance (2026-06-10, found live in the 6b
walk): stream.py passed `_turn_tool_results` — a dict[tool_name, list[...]]
of COMPACT projections (web tools only) — into a gate that iterated it as a
flat list of dicts. Iterating the dict yielded its string KEYS →
`'str' object has no attribute 'get'` → the deliverable backstop crashed
mid-turn the first time a tool-calling model ran. The gate now accepts every
surface the pipeline produces, and stream.py passes the authoritative
`all_tool_calls` log.
"""

from __future__ import annotations

from cyrenza.pipeline._production_gate import _create_artifact_succeeded


class TestDictShape:
    def test_compact_projection_dict_does_not_crash(self):
        # The exact live-crash repro: dict keyed by tool name.
        turn = {"web_search": [{"url_hash": "abc123", "domain": "sec.gov"}]}
        assert _create_artifact_succeeded(turn) is False

    def test_empty_dict_is_no_evidence(self):
        assert _create_artifact_succeeded({}) is False


class TestAllToolCallsShape:
    def test_successful_create_artifact_detected(self):
        calls = [
            {"name": "web_search", "result_is_error": False},
            {"name": "create_artifact", "result_is_error": False},
        ]
        assert _create_artifact_succeeded(calls) is True

    def test_failed_create_artifact_not_counted(self):
        calls = [{"name": "create_artifact", "result_is_error": True}]
        assert _create_artifact_succeeded(calls) is False

    def test_non_dict_entries_skipped(self):
        calls = ["create_artifact", {"name": "create_artifact"}]
        assert _create_artifact_succeeded(calls) is True


class TestLegacyShape:
    def test_tool_name_success_shape_still_works(self):
        calls = [{"tool_name": "create_artifact", "success": True}]
        assert _create_artifact_succeeded(calls) is True

    def test_explicit_failure_excluded(self):
        calls = [{"tool_name": "create_artifact", "success": False}]
        assert _create_artifact_succeeded(calls) is False

    def test_none_and_empty(self):
        assert _create_artifact_succeeded(None) is False
        assert _create_artifact_succeeded([]) is False
